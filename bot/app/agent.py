"""Agente: construye el prompt de sistema y ejecuta el bucle de tool calling.

No sabe nada de los dominios: las tools y las instrucciones vienen de los servicios.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config
from .services import ServiceHub

logger = logging.getLogger(__name__)

PROMPT_BASE = (
    "Eres Virtual Brain, el asistente personal del usuario. "
    "Usa las herramientas disponibles paso a paso para cumplir lo que pida y no inventes datos. "
    "Si una herramienta devuelve un error, explícalo con claridad. "
    "Responde siempre en el idioma del usuario."
)

TOO_MANY_STEPS = "Lo siento, la operación requirió demasiados pasos. Intenta ser más específico."


@dataclass
class AgentResult:
    reply: str
    tool_calls: list[dict] = field(default_factory=list)   # [{"name", "args", "result"}]
    prompt_tokens: int = 0
    completion_tokens: int = 0


def build_system_prompt(contexts: dict[str, str], unavailable: list[str], now: datetime | None = None) -> str:
    tz = ZoneInfo(config.TIMEZONE)
    now = now or datetime.now(tz)
    offset = now.strftime("%z")
    offset = f"{offset[:3]}:{offset[3:]}"
    parts = [
        PROMPT_BASE,
        f"Fecha y hora actual: {now.strftime('%Y-%m-%d (%A)')}, {now.strftime('%H:%M')} "
        f"(zona horaria {config.TIMEZONE}, UTC{offset}). Las horas que diga el usuario son locales.",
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
