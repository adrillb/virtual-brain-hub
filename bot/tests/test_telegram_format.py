from app.telegram_format import plain, to_html


def test_basic_markdown():
    assert to_html("**Hoy** tienes *2* tareas") == "<b>Hoy</b> tienes <i>2</i> tareas"
    assert to_html("__negrita__ y ~~tachado~~") == "<b>negrita</b> y <s>tachado</s>"
    assert to_html("### Resumen\n- uno\n* dos") == "<b>Resumen</b>\n• uno\n• dos"


def test_escapes_html_and_keeps_code():
    assert to_html("a < b & c > d") == "a &lt; b &amp; c &gt; d"
    assert to_html("usa `x**2` aquí") == "usa <code>x**2</code> aquí"
    assert to_html("```python\nif a < b:\n    pass\n```") == "<pre>if a &lt; b:\n    pass</pre>"


def test_links_and_quotes():
    assert to_html("[MeisterTask](https://www.meistertask.com/app?a=1&b=2)") == \
        '<a href="https://www.meistertask.com/app?a=1&amp;b=2">MeisterTask</a>'
    assert to_html("> una\n> dos") == "<blockquote>una\ndos</blockquote>"


def test_does_not_break_plain_text():
    # Guiones bajos en palabras, operaciones y emojis del resumen diario se quedan como están.
    assert to_html("archivo_final_v2 y 2*3*4") == "archivo_final_v2 y 2*3*4"
    digest = "✅ ToDos\n⚠️ Atrasados\n  • Llamar · #casa (desde lun 14/12)"
    assert to_html(digest) == digest
    assert to_html("12 € * 3") == "12 € * 3"


def test_plain_fallback():
    assert plain("**Hoy** tienes *2* tareas\n- `x`\n[web](https://a.b)") == "Hoy tienes 2 tareas\n• x\nweb (https://a.b)"
