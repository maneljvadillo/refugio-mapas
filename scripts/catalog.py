#!/usr/bin/env python3
"""Une los paquetes reutilizados y los recién construidos en catalogo-mapas.json.

Uso: catalog.py <plan.json> <carpeta con manifest-*.json> <salida.json>
"""
import datetime
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

OLD = "https://github.com/maneljvadillo/refugio-mapas/releases/download/mapas-2026-11-06/"
ANDORRA = {
    "id": "mapa-andorra", "title": "Mapa de Andorra", "continent": "Europa", "iso": "AD", "country": "Andorra",
    "file": "andorra.pmtiles", "url": OLD + "andorra.pmtiles", "sizeBytes": 8715654,
    "sha256": "ac535561ce3b70a7836394c3a8ec168617d680b1800f63cc95aa512868cf13f3",
    "viewport": {"latitude": 42.507, "longitude": 1.521, "zoom": 14.5}, "maxZoom": 15,
    "keywords": ["Andorra", "AD", "AND"],
    "placesIndex": {"url": OLD + "andorra.calles-y-lugares-v3.json", "sizeBytes": 393584,
                    "sha256": "c4c3f95cc5af2674083cfbeb99a2a1f32cb5d648f2a23833ffa27035c07b0fbb"},
    "roadGraph": {"url": OLD + "andorra.red-calles-v2.json", "sizeBytes": 8753542,
                  "sha256": "1fcc259f1b2dfd41309f63b2db8e0268ec5da7b3db3ef2c5ad7009247c580537"},
}


def main():
    plan = c.load(sys.argv[1])
    built = {}
    failed = []
    for path in glob.glob(os.path.join(sys.argv[2], "**", "manifest-*.json"), recursive=True):
        m = c.load(path)
        for ok in m["ok"]:
            built[ok["id"]] = ok
        failed += m["failed"]
    base = f"https://github.com/{plan['repo']}/releases/download/{plan['tag']}/"
    entries = []
    missing = []
    for p in plan["reuse"] + plan["packs"]:
        info = {"size": p.get("size"), "sha256": p.get("sha256")} if "size" in p else built.get(p["id"])
        if not info:
            missing.append(p["id"])
            continue
        entries.append({"id": p["id"], "title": p["title"], "continent": p["continent"], "iso": p["iso"],
                        "country": p["country"], "file": p["file"], "url": base + p["file"],
                        "sizeBytes": info["size"], "sha256": info["sha256"], "viewport": p["viewport"],
                        "maxZoom": p["zoom"], "keywords": p["keywords"]})
    if not os.environ.get("ONLY"):
        entries.append(ANDORRA)
    seen, unicos = set(), []
    for e in entries:  # dos territorios con el mismo nombre en español comparten archivo: se queda uno
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        unicos.append(e)
    entries = unicos
    entries.sort(key=lambda e: (e["continent"], e["country"], e["title"]))
    out = {"version": 1, "build": plan["build_url"].rsplit("/", 1)[-1].replace(".pmtiles", ""),
           "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "license": "ODbL © colaboradores de OpenStreetMap", "packs": entries}
    json.dump(out, open(sys.argv[3], "w"), ensure_ascii=False, indent=1)
    print(f"{len(entries)} paquetes en el catálogo; sin construir: {missing}; fallos: {failed}")
    if missing:
        sys.exit(0)


if __name__ == "__main__":
    main()
