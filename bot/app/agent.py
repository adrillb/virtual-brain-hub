"""Agente: construye el prompt de sistema y ejecuta el bucle de tool calling.

No sabe nada de los dominios: las tools y las instrucciones vienen de los servicios.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import config
from .services import ServiceHub

logger = logging.getLogger(__name__)

PROMPT_BASE = (
    "Eres Virtual Brain, el asistente personal del usuario. "
    "Usa las herramientas disponibles paso a paso para cumplir lo que pida y no inventes datos. "
    "Si una herramienta devuelve un error, explícalo con claridad. "
    "Responde siempre en el idioma del usuario. "
    "Tus respuestas se leen en Telegram: puedes usar **negrita**, *cursiva*, listas con guiones y `código`, "
    "pero no tablas ni títulos largos; mejor mensajes cortos."
)

TOO_MANY_STEPS = "Lo siento, la operación requirió demasiados pasos. Intenta ser más específico."


@dataclass
class AgentResult:
    reply: str
    tool_calls: list[dict] = field(default_factory=list)   # [{"name", "args", "result"}]
    prompt_tokens: int = 0
    completion_tokens: int = 0


WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _day(d: date) -> str:
    return f"{WEEKDAYS[d.weekday()]} {d.isoformat()}"


def date_references(today: date) -> str:
    """Rangos ya calculados: los modelos pequeños fallan haciendo cuentas con fechas."""
    monday = today - timedelta(days=today.weekday())
    next_monday = monday + timedelta(days=7)
    first_next_month = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    end_of_month = first_next_month - timedelta(days=1)
    upcoming = ", ".join(_day(today + timedelta(days=i)) for i in range(1, 8))
    return "\n".join([
        "Referencias de fechas (úsalas tal cual, no las recalcules; las semanas van de lunes a domingo):",
        f"- hoy: {_day(today)}",
        f"- mañana: {_day(today + timedelta(days=1))}",
        f"- esta semana: {monday.isoformat()} a {(monday + timedelta(days=6)).isoformat()}",
        f"- el resto de esta semana: {today.isoformat()} a {(monday + timedelta(days=6)).isoformat()}",
        f"- la semana que viene: {next_monday.isoformat()} a {(next_monday + timedelta(days=6)).isoformat()}",
        f"- los próximos 7 días: {(today + timedelta(days=1)).isoformat()} a {(today + timedelta(days=7)).isoformat()}",
        f"- el resto de este mes: {today.isoformat()} a {end_of_month.isoformat()}",
        f"- próximos días: {upcoming}",
    ])


def build_system_prompt(contexts: dict[str, str], unavailable: list[str], now: datetime | None = None) -> str:
    tz = ZoneInfo(config.TIMEZONE)
    now = now or datetime.now(tz)
    offset = now.strftime("%z")
    offset = f"{offset[:3]}:{offset[3:]}"
    parts = [
        PROMPT_BASE,
        f"Fecha y hora actual: {_day(now.date())}, {now.strftime('%H:%M')} "
        f"(zona horaria {config.TIMEZONE}, UTC{offset}). Las horas que diga el usuario son locales.",
        date_references(now.date()),
    ]
    for name, text in contexts.items():
        parts.append(f"## {name}\n{text}")
    if unavailable:
        parts.append(
            f"Ahora mismo no están disponibles estos servicios: {', '.join(unavailable)}. "
            "Si el usuario pide algo de ellos, díselo."
        )
    return "\n\n".join(parts)


async def run(llm, hub: ServiceHub, user_id: str, text: str) -> AgentResult:
    """`llm` es un cliente AsyncOpenAI (o uno compatible en los tests)."""
    kit = await hub.toolkit_for(user_id)
    system_prompt = build_system_prompt(kit.contexts, kit.unavailable)
    messages: list[dict] = [{"role": "system", "content": system_prompt}, {"role": "user", "content": text}]
    result = AgentResult(reply="")

    for _ in range(config.MAX_TOOL_ROUNDS):
        kwargs = {"model": config.OPENAI_MODEL, "messages": messages}
        if config.OPENAI_REASONING_EFFORT:
            kwargs["reasoning_effort"] = config.OPENAI_REASONING_EFFORT
        if kit.tools:
            kwargs.update(tools=kit.tools, tool_choice="auto")
        response = await llm.chat.completions.create(**kwargs)
        if response.usage:
            result.prompt_tokens += response.usage.prompt_tokens
            result.completion_tokens += response.usage.completion_tokens

        msg = response.choices[0].message
        if not msg.tool_calls:
            result.reply = msg.content or "(sin respuesta)"
            return result

        messages.append({
            "role": "assistant",
            "content": msg.content,
            "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
                for c in msg.tool_calls
            ],
        })
        for call in msg.tool_calls:
            try:
                args = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                output = json.dumps({"error": "Argumentos JSON inválidos"}, ensure_ascii=False)
                args = None
            else:
                logger.info("[Acción] user=%s tool=%s args=%s", user_id, call.function.name, args)
                output = await hub.call_tool(call.function.name, args, user_id)
            if len(output) > config.MAX_TOOL_RESULT_CHARS:
                output = output[: config.MAX_TOOL_RESULT_CHARS] + "… (resultado recortado)"
            logger.info("[Resultado] user=%s tool=%s: %s", user_id, call.function.name, output[:500])
            result.tool_calls.append({"name": call.function.name, "args": args, "result": output[:2000]})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": output})

    logger.warning("[Límite] user=%s: %d rondas", user_id, config.MAX_TOOL_ROUNDS)
    result.reply = TOO_MANY_STEPS
    return result
