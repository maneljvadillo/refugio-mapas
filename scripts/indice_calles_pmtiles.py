#!/usr/bin/env python3
"""Índice de calles con nombre a partir de un archivo PMTiles de Protomaps (sin dependencias externas).

Uso:
  python3 indice_calles_pmtiles.py <mapa.pmtiles> <salida.json> [zoom] [celda_grados]

Lee directamente el archivo PMTiles v3 (no hace falta el ejecutable `pmtiles`), recorre las teselas del
zoom pedido (por defecto el máximo del archivo), decodifica la capa `roads` y guarda UN punto por cada
nombre de calle y por cada celda de `celda_grados` (por defecto 0,02° ≈ 2 km). Así «Calle Mayor» sale
una vez en cada pueblo y no mil veces por cada tesela. El punto cae sobre la propia calle.

Salida, el mismo formato que `indice_lugares.py`:
  {"fuente": ..., "zoom": z, "lugares": [{"n": nombre, "k": "street", "lat": ..., "lon": ..., "capa": "roads"}]}
Datos: © colaboradores de OpenStreetMap (ODbL) vía Protomaps.
"""
import gzip
import json
import math
import struct
import sys

# --- PMTiles v3 -------------------------------------------------------------------------------


def _read_varint(buf, i):
    shift = value = 0
    while True:
        b = buf[i]
        i += 1
        value |= (b & 0x7F) << shift
        if not b & 0x80:
            return value, i
        shift += 7


class PMTiles:
    def __init__(self, path):
        self.f = open(path, "rb")
        h = self.f.read(127)
        if h[:7] != b"PMTiles" or h[7] != 3:
            raise ValueError("no es un archivo PMTiles v3")
        (self.root_off, self.root_len, _mo, _ml, self.leaf_off, _ll,
         self.data_off, _dl) = struct.unpack_from("<8Q", h, 8)
        self.internal_comp, self.tile_comp, self.tile_type, self.min_zoom, self.max_zoom = h[97], h[98], h[99], h[100], h[101]

    def _slice(self, off, length):
        self.f.seek(off)
        return self.f.read(length)

    def _dir(self, off, length):
        raw = self._slice(off, length)
        if self.internal_comp == 2:
            raw = gzip.decompress(raw)
        n, i = _read_varint(raw, 0)
        ids, runs, lens, offs = [], [], [], []
        last = 0
        for _ in range(n):
            d, i = _read_varint(raw, i)
            last += d
            ids.append(last)
        for _ in range(n):
            v, i = _read_varint(raw, i)
            runs.append(v)
        for _ in range(n):
            v, i = _read_varint(raw, i)
            lens.append(v)
        prev_end = 0
        for k in range(n):
            v, i = _read_varint(raw, i)
            o = prev_end if (v == 0 and k > 0) else v - 1
            offs.append(o)
            prev_end = o + lens[k]
        return list(zip(ids, runs, offs, lens))

    def entries(self, off=None, length=None, root=True):
        """Recorre todas las entradas de tesela: (tile_id, run_length, offset, length)."""
        if root:
            off, length = self.root_off, self.root_len
        for tid, run, o, ln in self._dir(off, length):
            if run == 0:
                yield from self.entries(self.leaf_off + o, ln, root=False)
            else:
                yield tid, run, o, ln

    def tile_bytes(self, offset, length):
        raw = self._slice(self.data_off + offset, length)
        return gzip.decompress(raw) if self.tile_comp == 2 or raw[:2] == b"\x1f\x8b" else raw


def tile_id_to_zxy(tid):
    """Inversa de la curva de Hilbert de PMTiles."""
    acc = 0
    for z in range(0, 32):
        n = 1 << z
        num = n * n
        if acc + num > tid:
            break
        acc += num
    t = tid - acc
    x = y = 0
    s = 1
    while s < (1 << z):
        rx = 1 & (t // 2)
        ry = 1 & (t ^ rx)
        if ry == 0:
            if rx == 1:
                x, y = s - 1 - x, s - 1 - y
            x, y = y, x
        x += s * rx
        y += s * ry
        t //= 4
        s *= 2
    return z, x, y


def zxy_to_tile_id(z, x, y):
    acc = sum((1 << k) * (1 << k) for k in range(z))
    n = 1 << z
    d = 0
    s = n // 2
    while s > 0:
        rx = 1 if (x & s) > 0 else 0
        ry = 1 if (y & s) > 0 else 0
        d += s * s * ((3 * rx) ^ ry)
        if ry == 0:
            if rx == 1:
                x, y = n - 1 - x, n - 1 - y
            x, y = y, x
        s //= 2
    return acc + d


# --- MVT (Protocol Buffers mínimo) -------------------------------------------------------------


def _fields(buf):
    i, n = 0, len(buf)
    while i < n:
        key, i = _read_varint(buf, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _read_varint(buf, i)
        elif wire == 2:
            length, i = _read_varint(buf, i)
            value = buf[i:i + length]
            i += length
        elif wire == 1:
            value = buf[i:i + 8]
            i += 8
        elif wire == 5:
            value = buf[i:i + 4]
            i += 4
        else:
            raise ValueError(f"tipo de campo no soportado: {wire}")
        yield field, wire, value


def _packed(buf):
    i, out = 0, []
    while i < len(buf):
        v, i = _read_varint(buf, i)
        out.append(v)
    return out


def _zz(n):
    return (n >> 1) ^ -(n & 1)


def _line_points(geometry):
    """Vértices (x, y) de la primera línea de una geometría LINESTRING."""
    pts, i, cx, cy = [], 0, 0, 0
    while i < len(geometry):
        cmd_int = geometry[i]
        i += 1
        cmd, count = cmd_int & 7, cmd_int >> 3
        if cmd in (1, 2):
            for _ in range(count):
                cx += _zz(geometry[i])
                cy += _zz(geometry[i + 1])
                i += 2
                pts.append((cx, cy))
            if cmd == 1 and len(pts) > 1:
                break
        elif cmd == 7:
            pass
    return pts


def calles_de_tesela(raw, z, x, y):
    """Devuelve (nombre, lat, lon) de cada tramo con nombre de la capa `roads`."""
    out = []
    for field, _, layer in _fields(raw):
        if field != 3:
            continue
        name, extent, keys, values, feats = None, 4096, [], [], []
        for lf, _, lv in _fields(layer):
            if lf == 1:
                name = lv.decode("utf-8")
            elif lf == 2:
                feats.append(lv)
            elif lf == 3:
                keys.append(lv.decode("utf-8"))
            elif lf == 4:
                val = None
                for vf, _, vv in _fields(lv):
                    if vf == 1:
                        val = vv.decode("utf-8")
                values.append(val)
            elif lf == 5:
                extent = lv
        if name != "roads" or "name" not in keys:
            continue
        kname = keys.index("name")
        n = 1 << z
        for fe in feats:
            tags, gtype, geom = [], 0, b""
            for ff, _, fv in _fields(fe):
                if ff == 2:
                    tags = _packed(fv)
                elif ff == 3:
                    gtype = fv
                elif ff == 4:
                    geom = _packed(fv)
            if gtype != 2:
                continue
            label = None
            for k in range(0, len(tags) - 1, 2):
                if tags[k] == kname:
                    label = values[tags[k + 1]]
            if not label:
                continue
            pts = _line_points(geom)
            if not pts:
                continue
            px, py = pts[len(pts) // 2]  # un vértice de la propia calle, no un punto en el aire
            lon = (x + px / extent) / n * 360 - 180
            lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + py / extent) / n))))
            out.append((label, round(lat, 6), round(lon, 6)))
    return out


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    archivo, salida = sys.argv[1], sys.argv[2]
    pm = PMTiles(archivo)
    zoom = int(sys.argv[3]) if len(sys.argv) > 3 else pm.max_zoom
    celda = float(sys.argv[4]) if len(sys.argv) > 4 else 0.02

    vistos = {}
    teselas = 0
    for tid, run, off, ln in pm.entries():
        for k in range(run):
            z, x, y = tile_id_to_zxy(tid + k)
            if z != zoom:
                continue
            teselas += 1
            raw = pm.tile_bytes(off, ln)
            for nombre, lat, lon in calles_de_tesela(raw, z, x, y):
                clave = (nombre, math.floor(lat / celda), math.floor(lon / celda))
                if clave not in vistos:
                    vistos[clave] = (nombre, lat, lon)

    lugares = sorted(({"n": n, "k": "street", "lat": la, "lon": lo, "capa": "roads"}
                      for n, la, lo in vistos.values()), key=lambda d: (d["n"].lower(), d["lat"]))
    with open(salida, "w", encoding="utf-8") as f:
        json.dump({"fuente": "OpenStreetMap (ODbL) vía Protomaps", "zoom": zoom, "lugares": lugares},
                  f, ensure_ascii=False, separators=(",", ":"))
    print(f"{teselas} teselas z{zoom} -> {len(lugares)} calles -> {salida}")


if __name__ == "__main__":
    main()
