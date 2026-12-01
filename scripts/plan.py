#!/usr/bin/env python3
"""Planifica los paquetes de mapa: uno por país, y varios si el país no cabe en 2 GB.

Entradas (variables de entorno): BUILD_URL, TAG, REPO, ONLY (ADM0_A3 separados por comas), MAXZOOM.
Datos: ne_10m_admin_0_countries.geojson y ne_10m_admin_1_states_provinces.geojson (Natural Earth 5.1.2,
dominio público) en la carpeta DATA.
Salida: plan.json con los paquetes a construir (por lotes) y los ya publicados (reutilizados).
"""
import concurrent.futures as cf
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

DATA = os.environ.get("DATA", "data")
BUILD_URL = os.environ["BUILD_URL"]
TAG = os.environ["TAG"]
REPO = os.environ["REPO"]
MAXZOOM = int(os.environ.get("MAXZOOM", "14"))
ONLY = {x for x in os.environ.get("ONLY", "").upper().replace(" ", "").split(",") if x}
LIMIT = 1.6e9          # el límite de GitHub es 2 GiB; se deja margen porque la simulación redondea
BATCH_BYTES = 9e9      # lo que procesa un trabajo de Actions
BATCH_PACKS = 30

# Nombres de archivo ya publicados (la app y las descargas existentes los usan).
LEGACY = {"ESP": "espana", "ITA": "italia", "FRA": "francia", "CHL": "chile", "ARG": "argentina",
          "COL": "colombia", "PER": "peru", "URY": "uruguay", "PRY": "paraguay", "BOL": "bolivia",
          "ECU": "ecuador", "VEN": "venezuela", "GUY": "guyana", "SUR": "surinam", "MEX": "mexico"}
SKIP = {"ATA", "AND"}  # Andorra tiene su propia versión con buscador y rutas

# Divisiones fijas, por código postal de estado (Estados Unidos) y de estado (Brasil).
FIXED = {
    "USA": [
        ("eeuu-noreste", "Noreste", "CT ME MA NH RI VT NJ NY PA"),
        ("eeuu-grandes-lagos", "Grandes Lagos", "IL IN MI OH WI"),
        ("eeuu-llanuras", "Llanuras del norte", "IA KS MN MO NE ND SD"),
        ("eeuu-atlantico-sur", "Atlántico Sur", "DE DC FL GA MD NC SC VA WV"),
        ("eeuu-sur", "Sur", "AL KY MS TN AR LA OK TX"),
        ("eeuu-montanas", "Montañas", "AZ CO ID MT NV NM UT WY"),
        ("eeuu-pacifico", "Costa del Pacífico", "CA OR WA"),
        ("eeuu-alaska-hawai", "Alaska y Hawái", "AK HI"),
    ],
    "BRA": [
        ("brasil-norte", "Norte, Nordeste y Centro-Oeste",
         "AC AM AP PA RO RR TO AL BA CE MA PB PE PI RN SE DF GO MS MT"),
        ("brasil-sur", "Sudeste y Sur", "ES MG RJ SP PR RS SC"),
    ],
}
# Países cuyo archivo se limita a un contorno o a un zoom menor para que quepa.
OVERRIDE = {"FRA": {"zoom": 13, "bbox": [-6, 41, 10, 52], "note": "Francia metropolitana y Córcega"}}

CONTINENT_ES = {"Africa": "África", "Asia": "Asia", "Europe": "Europa", "North America": "Norteamérica",
                "South America": "Sudamérica", "Oceania": "Oceanía", "Seven seas (open ocean)": "Islas",
                "Antarctica": "Antártida"}


def slug(text):
    import unicodedata
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return "".join(ch if ch.isalnum() else "-" for ch in t).strip("-")


def main():
    ne = c.load(f"{DATA}/ne10.geojson")
    ne1 = c.load(f"{DATA}/ne10-admin1.geojson")
    countries = {}
    for f in ne["features"]:
        a3 = f["properties"].get("ADM0_A3")
        if a3 and a3 not in SKIP and (not ONLY or a3 in ONLY):
            countries[a3] = f

    existing = {}
    out = subprocess.run(["gh", "api", f"repos/{REPO}/releases/tags/{TAG}", "--jq",
                          '.assets[] | "\\(.name)\\t\\(.size)\\t\\(.digest)"'], capture_output=True, text=True)
    for line in out.stdout.splitlines():
        n, s, d = line.split("\t")
        existing[n] = (int(s), d.replace("sha256:", ""))

    packs = []
    used_names = set()

    def new_pack(pid, file, title, f, region, zoom, est, keywords):
        p = f["properties"]
        geom = c.build_geometry({"id": pid, "region": region}, {f["properties"]["ADM0_A3"]: f}, ne1)
        packs.append({"id": pid, "file": file + ".pmtiles", "title": title,
                      "continent": CONTINENT_ES.get(p.get("CONTINENT"), p.get("CONTINENT")),
                      "iso": p.get("ISO_A2"), "country": p.get("NAME_ES") or p.get("NAME"),
                      "zoom": zoom, "est": est, "region": region, "viewport": c.viewport(geom),
                      "keywords": sorted({k for k in keywords if k})})

    def measure(a3):
        f = countries[a3]
        ov = OVERRIDE.get(a3, {})
        region = {"a3": a3, **({"bbox": ov["bbox"]} if "bbox" in ov else {})}
        geom = c.build_geometry({"id": a3, "region": region}, countries, ne1)
        return a3, c.dry_run_size(BUILD_URL, geom, ov.get("zoom", MAXZOOM))

    todo = [a for a in countries if a not in FIXED]
    sizes = {}
    with cf.ThreadPoolExecutor(6) as ex:
        for a3, size in ex.map(measure, todo):
            sizes[a3] = size
    print(f"Medidos {len(sizes)} países", flush=True)

    for a3, f in sorted(countries.items()):
        p = f["properties"]
        es = p.get("NAME_ES") or p["NAME"]
        names = [p.get("NAME"), p.get("NAME_ES"), p.get("NAME_LONG"), p.get("ABBREV"), p.get("ISO_A2"), a3]
        if a3 in FIXED:
            units = {u["properties"].get("postal"): u for u in ne1["features"] if u["properties"].get("adm0_a3") == a3}
            for file, label, postals in FIXED[a3]:
                codes = [units[x]["properties"]["adm1_code"] for x in postals.split() if x in units]
                kw = names + [units[x]["properties"].get("name") for x in postals.split() if x in units]
                new_pack("mapa-" + file, file, f"Mapa de {es}: {label}", f,
                         {"a3": a3, "units": codes}, MAXZOOM, 1.2e9, kw)
            continue
        ov = OVERRIDE.get(a3, {})
        zoom = ov.get("zoom", MAXZOOM)
        base = LEGACY.get(a3, slug(es) or a3.lower())
        if base in used_names:  # dos países con el mismo nombre en español: se distingue por el código ISO
            base = f"{base}-{(p.get('ISO_A2') or a3).lower()}"
        used_names.add(base)
        region = {"a3": a3, **({"bbox": ov["bbox"]} if "bbox" in ov else {})}
        if sizes[a3] <= LIMIT:
            new_pack("mapa-" + base, base, f"Mapa de {es}", f, region, zoom, sizes[a3], names)
            continue
        # País grande: se reparte por estados o provincias, de oeste a este, hasta unos 1,6 GB por trozo.
        units = [u for u in ne1["features"] if u["properties"].get("adm0_a3") == a3]
        if not units:
            print(f"AVISO {a3}: {sizes[a3]/1e9:.1f} GB y sin divisiones; se baja el zoom", flush=True)
            new_pack("mapa-" + base, base, f"Mapa de {es}", f, region, zoom - 1, sizes[a3] / 2, names)
            continue

        def center(u):
            x0, y0, x1, y1 = c.poly_bbox(max(c.polys_of(u["geometry"]), key=lambda q: (lambda b: (b[2]-b[0])*(b[3]-b[1]))(c.poly_bbox(q))))
            return (x0 + x1) / 2, (y0 + y1) / 2

        units.sort(key=lambda u: center(u)[0])

        def unit_size(u):
            g = {"type": "MultiPolygon", "coordinates": c.polys_of(u["geometry"])}
            return u, c.dry_run_size(BUILD_URL, g, zoom)

        with cf.ThreadPoolExecutor(6) as ex:
            measured = list(ex.map(unit_size, units))
        groups, cur, acc = [], [], 0
        for u, s in measured:
            if cur and acc + s > LIMIT:
                groups.append((cur, acc)); cur, acc = [], 0
            cur.append(u); acc += s
        if cur:
            groups.append((cur, acc))
        for i, (g, s) in enumerate(groups, 1):
            first = g[0]["properties"].get("name_es") or g[0]["properties"].get("name")
            last = g[-1]["properties"].get("name_es") or g[-1]["properties"].get("name")
            label = first if len(g) == 1 else f"{first} a {last}"
            codes = [u["properties"]["adm1_code"] for u in g]
            kw = names + [u["properties"].get("name") for u in g] + [u["properties"].get("name_es") for u in g]
            z = zoom if s <= 1.9e9 else zoom - 1
            new_pack(f"mapa-{base}-{i}", f"{base}-{i}", f"Mapa de {es}: {label}", f,
                     {"a3": a3, "units": codes}, z, s, kw)

    reuse, build = [], []
    for p in packs:
        have = existing.get(p["file"])
        if have and have[0] < 2.1e9 and have[1]:
            reuse.append({**p, "size": have[0], "sha256": have[1]})
        else:
            build.append(p)
    build.sort(key=lambda p: -p["est"])
    batches, cur, acc = [], [], 0
    for p in build:
        if cur and (acc + p["est"] > BATCH_BYTES or len(cur) >= BATCH_PACKS):
            batches.append(cur); cur, acc = [], 0
        cur.append(p["id"]); acc += p["est"]
    if cur:
        batches.append(cur)
    plan = {"build_url": BUILD_URL, "tag": TAG, "repo": REPO, "packs": build, "reuse": reuse, "batches": batches}
    json.dump(plan, open("plan.json", "w"), ensure_ascii=False)
    total = sum(p["est"] for p in build)
    print(f"{len(packs)} paquetes: {len(reuse)} ya publicados, {len(build)} por construir "
          f"({total/1e9:.1f} GB) en {len(batches)} lotes", flush=True)
    for b in batches:
        print(" lote:", len(b), "paquetes")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as fo:
            fo.write("matrix=" + json.dumps({"batch": list(range(len(batches)))}) + "\n")
            fo.write("has_batches=" + ("true" if batches else "false") + "\n")


if __name__ == "__main__":
    main()
