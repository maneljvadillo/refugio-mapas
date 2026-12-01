#!/usr/bin/env python3
"""Índices de calles para los mapas ya publicados (buscador sin conexión).

Uso:
  calles.py plan <catalogo-mapas.json> <plan-calles.json> [ids separados por comas]
  calles.py build <plan-calles.json> <lote> <tag> <repo>
  calles.py merge <catalogo-mapas.json> <carpeta con manifest-calles-*.json> <salida.json>

`plan` reparte los paquetes sin buscador en lotes de tamaño parecido. `build` baja cada mapa de la
versión, extrae sus calles con indice_calles_pmtiles.py, sube `<mapa>.calles-v1.json` y anota tamaño y
SHA-256. `merge` añade `placesIndex` al catálogo. Solo biblioteca estándar.
"""
import glob
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LOTES = 12


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def plan(cat_path, out, only):
    cat = json.load(open(cat_path, encoding="utf-8"))
    want = {s for s in only.split(",") if s}
    packs = [p for p in cat["packs"] if not p.get("placesIndex") and (not want or p["id"] in want)]
    packs.sort(key=lambda p: -p["sizeBytes"])
    n = max(1, min(LOTES, len(packs)))
    lotes, pesos = [[] for _ in range(n)], [0] * n
    for p in packs:  # el más grande al lote más ligero
        i = pesos.index(min(pesos))
        lotes[i].append({"id": p["id"], "file": p["file"], "url": p["url"], "zoom": p["maxZoom"]})
        pesos[i] += p["sizeBytes"]
    json.dump({"batches": lotes}, open(out, "w"))
    matrix = {"batch": list(range(n))}
    print(f"{len(packs)} mapas en {n} lotes")
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"matrix={json.dumps(matrix)}\nhas_batches={'true' if packs else 'false'}\n")


def build(plan_path, batch, tag, repo):
    lote = json.load(open(plan_path))["batches"][int(batch)]
    ok, failed = [], []
    for p in lote:
        stem = p["file"].rsplit(".", 1)[0]
        salida = f"{stem}.calles-v1.json"
        try:
            subprocess.run(["curl", "-fL", "--retry", "5", "-sS", "-o", p["file"], p["url"]], check=True)
            subprocess.run([sys.executable, os.path.join(HERE, "indice_calles_pmtiles.py"), p["file"], salida],
                           check=True)
            size, digest = os.path.getsize(salida), sha256(salida)
            subprocess.run(["gh", "release", "upload", tag, salida, "-R", repo, "--clobber"], check=True)
            ok.append({"id": p["id"], "file": salida, "size": size, "sha256": digest})
            print(f"OK {salida} {size/1e6:.1f} MB", flush=True)
        except Exception as e:  # un mapa que falla no impide los demás
            failed.append({"id": p["id"], "error": str(e)[-300:]})
            print(f"FALLO {p['id']}: {e}", flush=True)
        finally:
            for f in (p["file"], salida):
                if os.path.exists(f):
                    os.remove(f)
    json.dump({"ok": ok, "failed": failed}, open(f"manifest-calles-{batch}.json", "w"))


def merge(cat_path, carpeta, out):
    cat = json.load(open(cat_path, encoding="utf-8"))
    nuevos = {}
    for path in glob.glob(os.path.join(carpeta, "**", "manifest-calles-*.json"), recursive=True):
        for ok in json.load(open(path))["ok"]:
            nuevos[ok["id"]] = ok
    cuantos = 0
    for p in cat["packs"]:
        info = nuevos.get(p["id"])
        if info and not p.get("placesIndex"):
            base = p["url"].rsplit("/", 1)[0] + "/"
            p["placesIndex"] = {"url": base + info["file"], "sizeBytes": info["size"], "sha256": info["sha256"]}
            cuantos += 1
    json.dump(cat, open(out, "w"), ensure_ascii=False, indent=1)
    print(f"{cuantos} mapas con buscador de calles nuevo; sin buscador: "
          f"{sum(1 for p in cat['packs'] if not p.get('placesIndex'))}")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "plan":
        plan(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else "")
    elif cmd == "build":
        build(*sys.argv[2:6])
    elif cmd == "merge":
        merge(*sys.argv[2:5])
    else:
        print(__doc__)
