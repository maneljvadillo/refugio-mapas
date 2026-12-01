"""Funciones comunes de plan.py, build.py y catalog.py. Solo biblioteca estándar."""
import json
import math
import os
import re
import subprocess
import tempfile

PMTILES = os.environ.get("PMTILES", "pmtiles")
UNITS = {"B": 1, "kB": 1e3, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12}
SIZE_RE = re.compile(r"archive size of ([0-9.]+) ([kKMGT]?B)")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def polys_of(geom):
    return geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]


def poly_bbox(poly):
    xs = [p[0] for p in poly[0]]
    ys = [p[1] for p in poly[0]]
    return min(xs), min(ys), max(xs), max(ys)


def build_geometry(pack, countries, admin1):
    """Contorno de un paquete: un país entero, o la unión de varias provincias/estados."""
    r = pack["region"]
    if r.get("units"):
        wanted = set(r["units"])
        polys = []
        for f in admin1["features"]:
            if f["properties"].get("adm1_code") in wanted:
                polys += polys_of(f["geometry"])
    else:
        polys = polys_of(countries[r["a3"]]["geometry"])
    if r.get("bbox"):
        x0, y0, x1, y1 = r["bbox"]
        keep = []
        for p in polys:
            a, b, c, d = poly_bbox(p)
            if a >= x0 and c <= x1 and b >= y0 and d <= y1:
                keep.append(p)
        polys = keep
    if not polys:
        raise SystemExit(f"Contorno vacío para {pack['id']}")
    return {"type": "MultiPolygon", "coordinates": polys}


def viewport(geom):
    """Centro y zoom iniciales: el polígono principal (el de mayor caja)."""
    best = max(polys_of(geom), key=lambda p: (lambda b: (b[2] - b[0]) * (b[3] - b[1]))(poly_bbox(p)))
    x0, y0, x1, y1 = poly_bbox(best)
    span = max(x1 - x0, (y1 - y0) * 1.4, 0.01)
    zoom = max(2.8, min(10.5, math.log2(360 / span) - 0.3))
    return {"latitude": round((y0 + y1) / 2, 3), "longitude": round((x0 + x1) / 2, 3), "zoom": round(zoom * 2) / 2}


def write_region(geom, path):
    with open(path, "w") as f:
        json.dump({"type": "Feature", "properties": {}, "geometry": geom}, f)


def run(cmd, retries=3):
    last = ""
    for _ in range(retries):
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode == 0:
            return p.stdout + p.stderr
        last = (p.stdout + p.stderr)[-600:]
    raise RuntimeError(f"Falló {' '.join(cmd[:3])}...: {last}")


def dry_run_size(build_url, geom, zoom):
    """Tamaño aproximado del archivo (bytes) sin descargar nada."""
    with tempfile.NamedTemporaryFile("w", suffix=".geojson", delete=False) as t:
        json.dump({"type": "Feature", "properties": {}, "geometry": geom}, t)
        name = t.name
    try:
        out = run([PMTILES, "extract", build_url, "/dev/null", f"--region={name}", f"--maxzoom={zoom}", "--dry-run"])
    finally:
        os.unlink(name)
    m = SIZE_RE.search(out)
    if not m:
        raise RuntimeError("No se pudo leer el tamaño: " + out[-300:])
    return int(float(m.group(1)) * UNITS[m.group(2)])
