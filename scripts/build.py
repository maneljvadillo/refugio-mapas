#!/usr/bin/env python3
"""Construye y publica los paquetes de un lote: extrae, comprueba, calcula SHA-256 y sube a la versión.

Uso: build.py <plan.json> <número de lote>   (variable GH_TOKEN para `gh`, DATA con los contornos)
Escribe manifest-<lote>.json con tamaño y huella de cada archivo subido.
"""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

DATA = os.environ.get("DATA", "data")
HARD_LIMIT = 2_000_000_000  # GitHub admite hasta 2 GiB por archivo


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    plan = c.load(sys.argv[1])
    batch = int(sys.argv[2])
    ids = set(plan["batches"][batch])
    ne = c.load(f"{DATA}/ne10.geojson")
    ne1 = c.load(f"{DATA}/ne10-admin1.geojson")
    countries = {f["properties"]["ADM0_A3"]: f for f in ne["features"] if f["properties"].get("ADM0_A3")}
    manifest, failed = [], []
    for p in plan["packs"]:
        if p["id"] not in ids:
            continue
        try:
            geom = c.build_geometry(p, countries, ne1)
            c.write_region(geom, "region.geojson")
            c.run([c.PMTILES, "extract", plan["build_url"], p["file"], "--region=region.geojson",
                   f"--maxzoom={p['zoom']}"], retries=3)
            size = os.path.getsize(p["file"])
            if size >= HARD_LIMIT:
                raise RuntimeError(f"{p['file']} pesa {size} bytes: no cabe en una versión de GitHub")
            digest = sha256(p["file"])
            c.run(["gh", "release", "upload", plan["tag"], p["file"], "-R", plan["repo"], "--clobber"], retries=3)
            manifest.append({"id": p["id"], "size": size, "sha256": digest})
            print(f"OK {p['file']} {size/1e6:.0f} MB {digest[:12]}", flush=True)
        except Exception as e:  # un país que falla no impide los demás del lote
            failed.append({"id": p["id"], "error": str(e)[-400:]})
            print(f"FALLO {p['id']}: {e}", flush=True)
        finally:
            for f in (p["file"], "region.geojson"):
                if os.path.exists(f):
                    os.remove(f)
    json.dump({"ok": manifest, "failed": failed}, open(f"manifest-{batch}.json", "w"))
    if failed and not manifest:
        sys.exit(1)


if __name__ == "__main__":
    main()
