"""Archivo inventado: fichas pendientes y hechas en cada colección, con un ejemplo de cada campo."""

from datetime import timedelta

from .runtime import load


def seed() -> None:
    lg = load("services/archive", "logic")
    today = lg.today()
    collections = {c["name"]: c for c in lg.store.collections()}

    def add(collection: str, title: str, *visits: dict, inside: int | None = None, **extra) -> int:
        """visits: day = hace cuántos días (None = no se sabe). Los campos, por su nombre en `values`."""
        fields = {f["name"]: str(f["id"]) for f in collections[collection]["fields"]}
        values = {fields[k]: v for k, v in extra.pop("values", {}).items()}
        entry = lg.save_entry(None, collection_id=collections[collection]["id"], title=title, values=values, parent_id=inside, **extra)
        for v in visits:
            day = v.get("day")
            lg.save_visit(entry["id"], None, **{**v, "day": None if day is None else (today - timedelta(days=day)).isoformat()})
        return entry["id"]

    ahead = lambda days: (today + timedelta(days=days)).isoformat()  # noqa: E731
    items = lambda *titles, done=0: [{"title": t, "done": i < done} for i, t in enumerate(titles)]  # noqa: E731

    trip = add("Viajes", "Fin de semana en Villaejemplo", tags=["escapada"], values={
        "Desde": ahead(45), "Hasta": ahead(47), "Con quién": "Ana y Bruno",
        "Transporte y reservas": "Tren de ida, viernes 17:30.\nHotel de Prueba, 2 noches: https://example.com/hotel",
        "Día a día": "Sábado: mirador y comida en Casa Ejemplo.\nDomingo: paseo por el río.",
        "Equipaje": items("Cargador", "Chubasquero", "Neceser", "Cámara", done=1), "Gastos": "Tren: 40 €\nHotel: 120 €"})
    add("Viajes", "Japón", note="Mejor en primavera u otoño.")
    add("Viajes", "Ruta en furgoneta", {"day": 130, "rating": 9, "who": ["Marta", "Hugo"], "comment": "Repetir, con un día más."},
        values={"Desde": ahead(-137), "Hasta": ahead(-130), "Equipaje": items("Saco de dormir", "Linterna", "Hornillo", done=3)})

    add("Restaurantes", "Casa Ejemplo", inside=trip, tags=["cenas"], note="Reservar con una semana. Mejor la barra.",
        values={"Ciudad": "Villaejemplo", "Cocina": "Japonesa", "Precio": "€€", "Mapa": "https://example.com/mapa"})
    add("Restaurantes", "La Terraza Inventada", values={"Ciudad": "Madrid", "Cocina": "Tapas", "Precio": "€"})
    add("Restaurantes", "Bar de Prueba", tags=["cenas"], values={"Ciudad": "Barcelona", "Cocina": "Italiana", "Precio": "€€€"})
    add("Restaurantes", "El Rincón Ficticio", {"day": 17, "rating": 8, "who": ["Ana"], "comment": "Pedir el ramen."},
        {"day": 96, "rating": 7}, values={"Ciudad": "Madrid", "Cocina": "Japonesa", "Precio": "€€"})
    add("Restaurantes", "Mesón Imaginario", {"day": None, "rating": 6}, values={"Ciudad": "Madrid"})

    add("Pelis y series", "El faro inventado", values={"Tipo": "Película", "Recomendada por": "Ana", "Enlace": "https://example.com/faro"})
    add("Pelis y series", "Los de siempre", note="Voy por la segunda temporada.", values={"Tipo": "Serie", "Dónde verla": "En la tele"})
    add("Pelis y series", "Noche de prueba", {"day": 40, "rating": 7, "who": ["Bruno"]}, values={"Tipo": "Película"})

    add("Libros", "El libro de ejemplo", values={"Autor": "Autora Inventada", "Recomendado por": "Hugo", "Enlace": "https://example.com/libro"})
    add("Libros", "Cuentos de prueba", {"day": 60, "rating": 9}, values={"Género": "Relatos"})

    add("Recetas", "Lentejas de siempre", tags=["fácil"], values={
        "Tipo": "Cuchara", "Minutos": 50, "Raciones": 4, "Enlace": "https://example.com/lentejas",
        "Ingredientes": items("Cebolla", "Pimentón", "400 g de lentejas", "2 zanahorias", done=2),
        "Pasos": "1. Sofreír la verdura.\n2. Añadir las lentejas y el agua.\n3. Cocer 40 minutos."})
    add("Recetas", "Curry de garbanzos", values={"Tipo": "Verduras", "Minutos": 30})
    add("Recetas", "Tortilla de patata", {"day": 6, "rating": 9}, {"day": 33, "rating": 8}, {"day": None}, values={"Tipo": "Verduras"})

    add("Planes", "Exposición en el Museo de Prueba", values={
        "Tipo": "Museo", "Ciudad": "Barcelona", "Hasta el día": ahead(31), "Enlace": "https://example.com/museo"})
    add("Planes", "Mirador Ficticio", inside=trip, values={"Tipo": "Lugar", "Ciudad": "Villaejemplo"})
    add("Planes", "Concierto Inventado", {"day": 75, "rating": 10, "who": ["Marta"]}, values={"Tipo": "Concierto", "Ciudad": "Madrid"})
