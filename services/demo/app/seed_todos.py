"""ToDos, Objetivos, avisos y cumpleaños inventados, con un ejemplo de cada caso que enseña la web.

Se crean con las funciones del servicio; lo que ya habría pasado (atrasados, hechos, avisos enviados) se retrasa
después en la base, porque el servicio no deja apuntar cosas en el pasado.
"""

import random
from datetime import UTC, datetime, timedelta

from . import meister
from .runtime import USER_ID, load

TAG_COLORS = {"casa": "#2f7dd1", "trabajo": "#6a5bc7", "salud": "#1f9e8f", "compras": "#3c9bb8", "viaje": "#4668d8"}
_DONE = [
    ("Comprar leche y huevos", ["compras"]), ("Llamar al seguro", ["casa"]), ("Pedir cita en el médico", ["salud"]),
    ("Enviar el presupuesto a Carla", ["trabajo"]), ("Cambiar las sábanas", ["casa"]), ("Reservar mesa para el sábado", []),
    ("Recoger el paquete", ["compras"]), ("Limpiar la bici", []), ("Preparar la reunión", ["trabajo"]),
    ("Comprar pienso", ["compras", "casa"]), ("Hacer la copia de las llaves", ["casa"]), ("Devolver el libro", []),
    ("Mirar trenes", ["viaje"]), ("Renovar el abono", ["viaje"]), ("Correr media hora", ["salud"]),
]


def seed() -> None:
    folder = "services/todos"
    lg, rm, pp, st = (load(folder, m) for m in ("logic", "reminders", "people", "settings"))
    store, today, now = lg.store, lg.today(), rm.now_local()
    utc = datetime.now(UTC)
    rng = random.Random(11)

    def sql(query: str, *params) -> None:
        with store._lock, store._conn:
            store._conn.execute(query, params)

    def todo(title: str, horizon: str, tags=(), **extra) -> int:
        return rm.save_todo(None, title=title, horizon=horizon, tags=list(tags), user_id=USER_ID, **extra)["id"]

    # --- ToDos: uno o más de cada plazo
    late = [todo("Devolver los pantalones a la tienda", "today", ["compras"], note="El plazo son 30 días. El tique está en la cartera."),
            todo("Contestar a la gestora", "today", ["trabajo"])]
    todo("Comprar la cena", "today", ["compras"], items=[
        {"title": "Tomates", "done": True}, {"title": "Pasta fresca", "done": True}, {"title": "Queso"}, {"title": "Albahaca"}])
    todo("Mandar las fotos del fin de semana", "today")
    todo("Pagar la derrama de la comunidad", "today", ["casa"], note="Los datos, en [el aviso](https://example.com/aviso).")
    todo("Llevar el coche al taller", "tomorrow", ["casa"], remind_time="08:30", note="Preguntar también por el ruido al frenar.")
    todo("Preparar la mochila del gimnasio", "tomorrow", ["salud"])
    todo("Cerrar el orden del día", "next_3_days", ["trabajo"])
    todo("Cambiar el filtro del agua", "week", ["casa"])
    todo("Comparar tarifas de luz", "month", ["casa"], note="Empezar por [el comparador](https://example.com/luz) y mirar la potencia.")
    todo("Pedir cita para la revisión de la vista", "month", ["salud"])
    todo("Renovar el carné de la biblioteca", "date", due_date=(today + timedelta(days=16)).isoformat())
    todo("Declaración de la renta", "date", ["trabajo"], due_date=(today + timedelta(days=95)).isoformat(),
         remind_time="10:00", remind_date=(today + timedelta(days=88)).isoformat(), remind_urgent=True)
    todo("Aprender a hacer pan", "long_term")
    todo("Digitalizar las fotos antiguas", "long_term", ["casa"], items=[
        {"title": "Álbum rojo", "done": True}, {"title": "Caja de zapatos"}, {"title": "Diapositivas"}])
    # Uno enlazado con su tarea de Meister (la misma que ya está allí).
    boiler = next(t for t in meister.tasks() if t["name"] == "Revisión de la caldera")
    linked = rm.save_todo(None, title=boiler["name"], note=boiler["notes"], horizon="date", tags=["casa"], user_id=USER_ID,
                          due_date=(today + timedelta(days=4)).isoformat())
    store.link_task(linked["id"], boiler["id"], None, USER_ID, load(folder, "meister")._content(linked))
    # Una lista de control hecha de otros ToDos: cada uno enseña su propio progreso.
    flights = todo("Comparar vuelos", "week", ["viaje"], items=[{"title": "Con una escala", "done": True}, {"title": "Directos"}])
    hotel = todo("Elegir hotel en Kioto", "month", ["viaje"], items=[
        {"title": "Cerca de la estación", "done": True}, {"title": "Con desayuno", "done": True}, {"title": "Leer opiniones"}])
    passport = todo("Renovar el pasaporte", "today", ["viaje", "casa"])
    lg.set_done(passport, True)
    todo("Preparar el viaje a Japón", "long_term", ["viaje"], items=[
        {"title": "Comparar vuelos", "linked_id": flights}, {"title": "Elegir hotel", "linked_id": hotel},
        {"title": "Renovar el pasaporte", "linked_id": passport}, {"title": "Comprar un adaptador de enchufe"}],
        note="Ideas sueltas en [esta lista](https://example.com/japon).")
    for i, ident in enumerate(late):
        sql("UPDATE todos SET due_date = ?, created_at = ?, updated_at = ? WHERE id = ?", (today - timedelta(days=2 + 3 * i)).isoformat(),
            *[(utc - timedelta(days=6 + i)).isoformat(timespec="seconds")] * 2, ident)

    # Hechos: más de una página, repartidos en cuatro meses.
    for i in range(72):
        title, tags = _DONE[i % len(_DONE)]
        ident = todo(title, "today", tags)
        at = utc - timedelta(days=i * 1.7, hours=rng.uniform(0, 8))
        sql("UPDATE todos SET created_at = ?, updated_at = ?, done_at = ?, due_date = ? WHERE id = ?",
            *[(at - timedelta(days=2)).isoformat(timespec="seconds")] * 2, at.isoformat(timespec="seconds"), at.date().isoformat(), ident)
    for name, color in TAG_COLORS.items():
        lg.update_tag(name, color=color)

    # --- Objetivos
    lg.save_goal(None, title="Correr una media maratón", target_date=(today + timedelta(days=150)).isoformat(),
                 note="Plan de 16 semanas en [esta guía](https://example.com/plan).",
                 milestones=[{"title": "5 km sin parar", "done": True}, {"title": "10 km en menos de una hora", "done": True},
                             {"title": "15 km"}, {"title": "Inscribirme"}])
    lg.save_goal(None, title="Leer 20 libros este año", progress=65, target_date=f"{today.year}-12-31")
    lg.save_goal(None, title="Hablar japonés básico", note="Lo justo para pedir la comida.", milestones=[
        {"title": "Hiragana", "done": True}, {"title": "Katakana"}, {"title": "100 palabras"}])
    lg.save_goal(None, title="Tener un huerto en la terraza")
    lg.set_goal_done(lg.save_goal(None, title="Dejar el azúcar en el café")["id"], True)

    # --- Avisos: cada repetición y cada estado
    def remind(text: str, at: datetime, repeat: str = "none", **extra) -> int:
        return rm.save_reminder(None, user_id=USER_ID, text=text, at=at.strftime(rm.FMT), repeat=repeat, **extra)["id"]

    clock = lambda hour, minute=0, days=0: (now + timedelta(days=days)).replace(hour=hour, minute=minute)  # noqa: E731
    remind("Sacar la lasaña del congelador", now + timedelta(hours=2) if now.hour < 21 else clock(12, days=1))
    remind("Tomar la vitamina", clock(9), "daily")
    remind("Fichar la entrada", clock(8), "weekdays", urgent=True)
    remind("Sacar el contenedor amarillo", clock(21), "weekly")
    remind("Mirar los contadores", clock(19, days=6), "monthly")
    remind("Revisar los extintores", clock(11, days=40), "yearly")
    remind("Llamar a la abuela", clock(18, 30, days=2), todo_id=None)
    waiting = remind("Tomar el antibiótico", now + timedelta(hours=8), "daily", urgent=True)
    sql("UPDATE reminders SET nag_at = ?, nag_count = 2, last_sent_at = ? WHERE id = ?",
        (now + timedelta(minutes=6)).strftime(rm.FMT), (utc - timedelta(minutes=24)).isoformat(timespec="seconds"), waiting)
    snoozed = remind("Tender la lavadora", now + timedelta(hours=5))
    rm.snooze_reminder(snoozed, minutes=60)
    sql("UPDATE reminders SET last_sent_at = ? WHERE id = ?", (utc - timedelta(minutes=30)).isoformat(timespec="seconds"), snoozed)
    for text, days in (("Recoger el traje", 2), ("Comprar las entradas", 9)):
        ident = remind(text, now + timedelta(hours=1))
        sent = utc - timedelta(days=days)
        sql("UPDATE reminders SET next_at = NULL, first_at = ?, last_sent_at = ? WHERE id = ?",
            (now - timedelta(days=days)).strftime(rm.FMT), sent.isoformat(timespec="seconds"), ident)

    # --- Cumpleaños y santos
    def person(name: str, *, birthday: int | None = None, saint: int | None = None, turns: int | None = None, **extra) -> int:
        """birthday y saint: a cuántos días de hoy cae; turns: los que cumple ese día."""
        days = {}
        for kind, left in (("birthday", birthday), ("saint", saint)):
            if left is not None:
                days[kind] = (today + timedelta(days=left)).strftime("%m-%d")
        year = (today + timedelta(days=birthday)).year - turns if turns else None
        return pp.save_person(None, name=name, birth_year=year, **days, **extra)["id"]

    person("Lucía", birthday=0, turns=34, margin="1w", ideas=[
        {"title": "Clase de cerámica", "done": False}, {"title": "[Auriculares](https://example.com/auriculares)", "done": False},
        {"title": "Libro de recetas", "done": True}])
    pp.greet(person("Tomás", saint=0))
    person("Marta", birthday=5, turns=29, margin="3d", note="Vive en el 4.º B; el portal es el de la farmacia.\nEs alérgica a los frutos secos.",
           ideas=[{"title": "Planta de interior", "done": False}])
    person("Papá", birthday=19, saint=47, turns=63, margin="2w", ideas=[{"title": "Entradas para el teatro", "done": False}])
    person("Abuela Pilar", birthday=66, saint=140, turns=88, margin="1m", note="Piso 1.º A. Mejor llamar antes de las 21:00.")
    person("Carla (trabajo)", birthday=101)
    person("Diego", birthday=173, turns=8, ideas=[{"title": "Juego de construcción", "done": False}])
    person("Sam", birthday=245, turns=31)
    person("Inés", saint=290)
    person("Mi hermano", birthday=352, turns=27, margin="1w")
    pp.save_person(None, name="Leo", birthday="02-29", birth_year=2016)

    st.update({"review_enabled": True, "review_frequency": "monthly",
               "review_next_at": (now.replace(day=1) + timedelta(days=32)).replace(day=1, hour=9, minute=0).strftime(rm.FMT)})
