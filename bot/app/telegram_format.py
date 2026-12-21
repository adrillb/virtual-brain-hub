"""Markdown del modelo -> HTML de Telegram.

Telegram no entiende markdown estándar: `**negrita**` sale con los asteriscos. Su modo HTML admite pocas
etiquetas (b, i, s, u, code, pre, a, blockquote) y exige escapar &, < y >. Aquí se convierte lo habitual
(negrita, cursiva, tachado, código, enlaces, títulos y viñetas). Si Telegram rechaza el resultado, quien
envía manda `plain(text)`: el mismo texto sin los símbolos de markdown.
"""

import html
import re

_FENCE = re.compile(r"```[^\n`]*\n?(.*?)```", re.S)
_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|__(?=\S)(.+?)(?<=\S)__", re.S)
_STRIKE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
# Cursiva con un solo * o _, que no esté pegada a letras (así no rompe "archivo_final_v2" ni "2*3*4").
_ITALIC = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])|(?<![\w_])_(?=\S)([^_\n]+?)(?<=\S)_(?![\w_])")
_HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$", re.M)
_BULLET = re.compile(r"^(\s*)[-*+]\s+", re.M)
_QUOTE = re.compile(r"^&gt; ?(.*)$", re.M)
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$", re.M)


def to_html(text: str) -> str:
    # 1. Se apartan el código y los enlaces para que su contenido no se toque.
    stash: list[str] = []

    def keep(fragment: str) -> str:
        stash.append(fragment)
        return f"\x00{len(stash) - 1}\x00"

    text = _FENCE.sub(lambda m: keep(f"<pre>{html.escape(m.group(1).rstrip())}</pre>"), text)
    text = _INLINE_CODE.sub(lambda m: keep(f"<code>{html.escape(m.group(1))}</code>"), text)
    text = _LINK.sub(lambda m: keep(f'<a href="{html.escape(m.group(2), quote=True)}">{html.escape(m.group(1))}</a>'), text)

    # 2. El resto se escapa y se convierte.
    text = html.escape(text, quote=False)
    text = _RULE.sub("", text)
    text = _HEADING.sub(lambda m: f"<b>{m.group(1)}</b>", text)
    text = _BULLET.sub(lambda m: f"{m.group(1)}• ", text)
    text = _BOLD.sub(lambda m: f"<b>{m.group(1) or m.group(2)}</b>", text)
    text = _STRIKE.sub(lambda m: f"<s>{m.group(1)}</s>", text)
    text = _ITALIC.sub(lambda m: f"<i>{m.group(1) or m.group(2)}</i>", text)
    text = _QUOTE.sub(lambda m: f"<blockquote>{m.group(1)}</blockquote>", text)
    text = text.replace("</blockquote>\n<blockquote>", "\n")

    return re.sub(r"\x00(\d+)\x00", lambda m: stash[int(m.group(1))], text)


def plain(text: str) -> str:
    """Texto sin símbolos de markdown, por si Telegram no acepta el HTML."""
    text = _FENCE.sub(lambda m: m.group(1).rstrip(), text)
    text = _INLINE_CODE.sub(r"\1", text)
    text = _LINK.sub(r"\1 (\2)", text)
    text = _RULE.sub("", text)
    text = _HEADING.sub(r"\1", text)
    text = _BULLET.sub(lambda m: f"{m.group(1)}• ", text)
    text = _BOLD.sub(lambda m: m.group(1) or m.group(2), text)
    text = _STRIKE.sub(r"\1", text)
    return _ITALIC.sub(lambda m: m.group(1) or m.group(2), text)
