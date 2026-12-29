"""Mete en el Archivo fichas preparadas en un JSON (por ejemplo, traídas de Obsidian).

    python -m app.import_json fichas.json            # comprueba y enseña qué entraría, sin guardar nada
    python -m app.import_json fichas.json --apply    # lo guarda

Cada ficha: ref (de dónde sale; lo ya importado no se repite), collection, title y, opcionales, note, tags, done,
values (nombre del campo -> valor), visits (day, rating, who, comment) y parent (ref de la ficha que la agrupa).
El JSON lleva datos personales: no va al repositorio.
"""

import argparse
import json
from pathlib import Path

from svc_common import ServiceError

from . import logic as lg


def run(entries: list[dict], apply: bool) -> dict:
    collections = {c["name"].casefold(): c for c in lg.store.collections()}
    known = lg.store.refs()
    report = {"new": [], "skipped": 0, "problems": []}
    # Primero las que agrupan a otras, para poder enlazarlas.
    for e in sorted(entries, key=lambda e: bool(e.get("parent"))):
        if e["ref"] in known:
            report["skipped"] += 1
            continue
        collection = collections.get(e["collection"].casefold())
        fields = {f["name"].casefold(): f for f in collection["fields"]} if collection else {}
        unknown = [n for n in e.get("values", {}) if n.casefold() not in fields]
        if not collection or unknown:
            report["problems"].append(f"{e['title']}: no existe " + (f"la colección {e['collection']}" if not collection
                                                                     else f"el campo {', '.join(unknown)}"))
            continue
        values = {str(fields[n.casefold()]["id"]): v for n, v in e.get("values", {}).items()}
        report["new"].append(f"{collection['name']}: {e['title']}")
        if not apply:
            known[e["ref"]] = 0
            continue
        try:
            saved = lg.save_entry(None, collection_id=collection["id"], title=e["title"], note=e.get("note", ""),
                                  tags=e.get("tags", []), done=e.get("done", False), values=values, source_ref=e["ref"],
                                  **({"parent_id": known.get(e["parent"])} if e.get("parent") else {}))
            known[e["ref"]] = saved["id"]
            for v in e.get("visits", []):
                lg.save_visit(saved["id"], None, **v)
        except ServiceError as exc:
            report["problems"].append(f"{e['title']}: {exc.message}")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file", type=Path)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    r = run(json.loads(args.file.read_text(encoding="utf-8")), args.apply)
    print("\n".join(r["new"]))
    print(f"{'Guardadas' if args.apply else 'Entrarían'}: {len(r['new'])} · ya estaban: {r['skipped']} · problemas: {len(r['problems'])}")
    print("\n".join(f"  ! {p}" for p in r["problems"]))


if __name__ == "__main__":
    main()
