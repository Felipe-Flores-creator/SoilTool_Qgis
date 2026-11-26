# -*- coding: utf-8 -*-
"""Análisis del perfil topográfico: tramos de pendiente y movimiento de tierra.

Cálculos puros (NumPy, sin Qt) usados por el panel de análisis, la
exportación CSV y el informe PDF del perfil topográfico.

Convenciones:
- Distancias y cotas en metros; pendientes en %.
- Altura de corte/terraplén h = cota del terreno - cota de rasante
  (h > 0: corte; h < 0: terraplén).
- Volúmenes por áreas medias entre estaciones, con secciones trapezoidales
  sobre terreno transversalmente horizontal: plataforma de ancho b y taludes
  k (H:V), área = |h|·(b + k·|h|). Cuando h cambia de signo entre dos
  estaciones se interpola el punto de paso (h = 0) y se cubica cada parte.
"""

import csv
import math

import numpy as np

# (hasta %, color, etiqueta): las mismas 4 clases del gráfico de pendiente
SLOPE_CLASSES = [
    (5, "#81c784", "0–5 %"),
    (15, "#fff176", "5–15 %"),
    (30, "#ffb74d", "15–30 %"),
    (1e9, "#e57373", "> 30 %"),
]

C_CUT = "#e57373"
C_FILL = "#64b5f6"
C_GRADE = "#1565c0"


# ----------------------------------------------------------------------
# Pendientes
# ----------------------------------------------------------------------
def smoothed_profile(d, z):
    """Cotas suavizadas (ventana de 3 muestras) y pendiente en % por muestra.

    El suavizado leve evita amplificar el ruido del DEM. Devuelve (zs, slope),
    ambos del largo de ``d``, con NaN donde el DEM no tiene dato.
    """
    d = np.asarray(d, dtype=float)
    z = np.asarray(z, dtype=float)
    valid = np.isfinite(z)
    zs = np.full_like(z, np.nan)
    slope = np.full_like(z, np.nan)
    if valid.sum() >= 3:
        dv, zv = d[valid], z[valid]
        k = 3
        s = np.convolve(zv, np.ones(k) / k, mode="same")
        s[0], s[-1] = zv[0], zv[-1]
        zs[valid] = s
        slope[valid] = np.gradient(s, dv) * 100.0
    elif valid.sum() == 2:
        zs[valid] = z[valid]
        dv, zv = d[valid], z[valid]
        g = (zv[1] - zv[0]) / max(dv[1] - dv[0], 1e-9) * 100.0
        slope[valid] = g
    return zs, slope


def class_index(abs_slope, classes=SLOPE_CLASSES):
    for i, (hi, _color, _label) in enumerate(classes):
        if abs_slope < hi:
            return i
    return len(classes) - 1


def slope_segments(d, z, classes=SLOPE_CLASSES, min_length=0.0):
    """Divide el perfil en tramos continuos de una misma clase de pendiente.

    Cada intervalo entre muestras se clasifica por su pendiente (cotas
    suavizadas). Los intervalos consecutivos de igual clase forman un tramo.
    Los tramos más cortos que ``min_length`` se funden con el vecino de clase
    más parecida, y la clase del tramo resultante se recalcula con su
    pendiente media (ponderada por longitud).

    Devuelve una lista de dicts con: start, end, length, z_start, z_end,
    rise (desnivel), grade (pendiente neta, %, con signo), mean_abs, max_abs,
    cls (índice), label y color.
    """
    d = np.asarray(d, dtype=float)
    z = np.asarray(z, dtype=float)
    zs, _ = smoothed_profile(d, z)
    valid = np.isfinite(zs)
    dv, zsv, zv = d[valid], zs[valid], z[valid]
    if dv.size < 2:
        return []

    lengths = np.diff(dv)
    keep = lengths > 0
    grades = np.zeros_like(lengths)
    grades[keep] = np.diff(zsv)[keep] / lengths[keep] * 100.0

    # Grupos iniciales: corridas de intervalos con la misma clase
    groups = []
    for i, (L, g) in enumerate(zip(lengths, grades)):
        if L <= 0:
            continue
        c = class_index(abs(g), classes)
        if groups and groups[-1]["cls"] == c and groups[-1]["i1"] == i - 1:
            grp = groups[-1]
            grp["i1"] = i
            grp["len"] += L
            grp["sabs"] += abs(g) * L
            grp["max"] = max(grp["max"], abs(g))
        else:
            groups.append(
                {"i0": i, "i1": i, "cls": c, "len": L, "sabs": abs(g) * L, "max": abs(g)}
            )

    def recls(grp):
        grp["cls"] = class_index(grp["sabs"] / grp["len"], classes)

    def fuse_equal():
        out = []
        for grp in groups:
            if out and out[-1]["cls"] == grp["cls"]:
                prev = out[-1]
                prev["i1"] = grp["i1"]
                prev["len"] += grp["len"]
                prev["sabs"] += grp["sabs"]
                prev["max"] = max(prev["max"], grp["max"])
            else:
                out.append(grp)
        return out

    if min_length and min_length > 0:
        while len(groups) > 1:
            short = [k for k, grp in enumerate(groups) if grp["len"] < min_length]
            if not short:
                break
            k = min(short, key=lambda j: groups[j]["len"])
            cand = [j for j in (k - 1, k + 1) if 0 <= j < len(groups)]
            # Vecino de clase más parecida; a igualdad, el más largo
            j = min(
                cand,
                key=lambda j: (abs(groups[j]["cls"] - groups[k]["cls"]), -groups[j]["len"]),
            )
            a, b = sorted((j, k))
            ga, gb = groups[a], groups[b]
            ga["i1"] = gb["i1"]
            ga["len"] += gb["len"]
            ga["sabs"] += gb["sabs"]
            ga["max"] = max(ga["max"], gb["max"])
            recls(ga)
            del groups[b]
            groups = fuse_equal()

    segments = []
    for grp in groups:
        i0, i1 = grp["i0"], grp["i1"] + 1
        start, end = float(dv[i0]), float(dv[i1])
        length = end - start
        rise = float(zv[i1] - zv[i0])
        _hi, color, label = classes[grp["cls"]]
        segments.append(
            {
                "start": start,
                "end": end,
                "length": length,
                "z_start": float(zv[i0]),
                "z_end": float(zv[i1]),
                "rise": rise,
                "grade": rise / length * 100.0 if length > 0 else 0.0,
                "mean_abs": grp["sabs"] / grp["len"],
                "max_abs": grp["max"],
                "cls": grp["cls"],
                "label": label,
                "color": color,
            }
        )
    return segments


def class_summary(segments, classes=SLOPE_CLASSES):
    """Longitud y porcentaje del perfil en cada clase de pendiente."""
    total = sum(s["length"] for s in segments) or 1.0
    out = []
    for i, (_hi, color, label) in enumerate(classes):
        L = sum(s["length"] for s in segments if s["cls"] == i)
        n = sum(1 for s in segments if s["cls"] == i)
        out.append(
            {"label": label, "color": color, "length": L, "pct": L / total * 100.0, "n": n}
        )
    return out


# ----------------------------------------------------------------------
# Rasante
# ----------------------------------------------------------------------
def default_vertices(d, z):
    """Rasante inicial: recta entre las cotas del terreno en A y A'."""
    d = np.asarray(d, dtype=float)
    z = np.asarray(z, dtype=float)
    valid = np.isfinite(z)
    if valid.sum() < 2:
        return []
    zv = z[valid]
    # Los extremos van en A y A' (aunque falte el DEM justo ahí)
    return [(float(d[0]), float(zv[0])), (float(d[-1]), float(zv[-1]))]


def normalize_vertices(vertices, length):
    """Ordena, limita a [0, length] y quita vértices repetidos."""
    out = {}
    for dist, cota in vertices:
        if not (math.isfinite(dist) and math.isfinite(cota)):
            continue
        dist = min(max(float(dist), 0.0), float(length))
        out[round(dist, 3)] = float(cota)
    return sorted(out.items())


def grade_line(d, vertices):
    """Cota de rasante en cada distancia (interpolación lineal entre vértices)."""
    if len(vertices) < 2:
        return np.full(np.shape(d), np.nan)
    vd = np.array([v[0] for v in vertices], dtype=float)
    vz = np.array([v[1] for v in vertices], dtype=float)
    return np.interp(np.asarray(d, dtype=float), vd, vz)


def vertex_grades(vertices):
    """Pendiente (%) de cada tramo de rasante entre vértices consecutivos."""
    out = []
    for (d0, z0), (d1, z1) in zip(vertices[:-1], vertices[1:]):
        out.append((z1 - z0) / (d1 - d0) * 100.0 if d1 > d0 else 0.0)
    return out


# ----------------------------------------------------------------------
# Movimiento de tierra
# ----------------------------------------------------------------------
def section_areas(h, width, cut_slope, fill_slope):
    """Áreas (m²) de corte y terraplén de secciones trapezoidales."""
    h = np.asarray(h, dtype=float)
    hc = np.where(np.isfinite(h), np.clip(h, 0, None), 0.0)
    hf = np.where(np.isfinite(h), np.clip(-h, 0, None), 0.0)
    return hc * (width + cut_slope * hc), hf * (width + fill_slope * hf)


def earthworks(d, z, zr, width, cut_slope, fill_slope):
    """Volúmenes de corte y terraplén a lo largo del perfil.

    Devuelve un dict con arrays por estación (h, area_cut, area_fill,
    cum_cut, cum_fill, mass) y totales (cut, fill, net, len_cut, len_fill,
    max_cut, max_fill).
    """
    d = np.asarray(d, dtype=float)
    z = np.asarray(z, dtype=float)
    zr = np.asarray(zr, dtype=float)
    h = z - zr
    a_cut, a_fill = section_areas(h, width, cut_slope, fill_slope)
    n = d.size
    cum_cut = np.zeros(n)
    cum_fill = np.zeros(n)
    len_cut = len_fill = 0.0
    vc = vf = 0.0

    def area1(hv):
        ac, af = section_areas(np.array([hv]), width, cut_slope, fill_slope)
        return float(ac[0]), float(af[0])

    for i in range(n - 1):
        dd = d[i + 1] - d[i]
        h0, h1 = h[i], h[i + 1]
        if dd > 0 and math.isfinite(h0) and math.isfinite(h1):
            if h0 * h1 < 0:
                t = h0 / (h0 - h1)
                d0, d1 = t * dd, (1 - t) * dd
                c0, f0 = area1(h0)
                c1, f1 = area1(h1)
                vc += c0 / 2 * d0 + c1 / 2 * d1
                vf += f0 / 2 * d0 + f1 / 2 * d1
                if h0 > 0:
                    len_cut, len_fill = len_cut + d0, len_fill + d1
                else:
                    len_fill, len_cut = len_fill + d0, len_cut + d1
            else:
                vc += (a_cut[i] + a_cut[i + 1]) / 2 * dd
                vf += (a_fill[i] + a_fill[i + 1]) / 2 * dd
                hm = h0 + h1
                if hm > 0:
                    len_cut += dd
                elif hm < 0:
                    len_fill += dd
        cum_cut[i + 1] = vc
        cum_fill[i + 1] = vf

    hv = h[np.isfinite(h)]
    return {
        "d": d,
        "z": z,
        "zr": zr,
        "h": h,
        "area_cut": a_cut,
        "area_fill": a_fill,
        "cum_cut": cum_cut,
        "cum_fill": cum_fill,
        "mass": cum_cut - cum_fill,
        "cut": vc,
        "fill": vf,
        "net": vc - vf,
        "len_cut": len_cut,
        "len_fill": len_fill,
        "max_cut": float(hv.max()) if hv.size and hv.max() > 0 else 0.0,
        "max_fill": float(-hv.min()) if hv.size and hv.min() < 0 else 0.0,
        "width": width,
        "cut_slope": cut_slope,
        "fill_slope": fill_slope,
    }


def nice_station_interval(length, step, max_rows=120):
    """Equidistancia de estaciones para tablas (p. ej. cada 20 m)."""
    for f in (5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000):
        if f >= step and length / f <= max_rows:
            return float(f)
    return max(float(step), length / max_rows)


def stations(result, interval):
    """Tabla de estaciones (progresivas) cada ``interval`` m, más el final."""
    d = result["d"]
    if d.size < 2:
        return []
    progs = list(np.arange(d[0], d[-1], interval))
    if not progs or d[-1] - progs[-1] > 1e-6:
        progs.append(d[-1])
    progs = np.array(progs)
    out = []
    width, kc, kf = result["width"], result["cut_slope"], result["fill_slope"]
    zf = result["z"]
    ok = np.isfinite(zf)
    for p in progs:
        zt = float(np.interp(p, d[ok], zf[ok])) if ok.any() else float("nan")
        zr = float(np.interp(p, d, result["zr"]))
        h = zt - zr
        ac, af = section_areas(np.array([h]), width, kc, kf)
        out.append(
            {
                "prog": float(p),
                "z": zt,
                "zr": zr,
                "h": h,
                "area_cut": float(ac[0]),
                "area_fill": float(af[0]),
                "cum_cut": float(np.interp(p, d, result["cum_cut"])),
                "cum_fill": float(np.interp(p, d, result["cum_fill"])),
                "mass": float(np.interp(p, d, result["mass"])),
            }
        )
    return out


# ----------------------------------------------------------------------
# Formato y CSV
# ----------------------------------------------------------------------
def fmt_chainage(m):
    """Progresiva vial: 1234.5 m -> '1+234.50'."""
    km = int(m // 1000)
    return f"{km}+{m - km * 1000:06.2f}"


def fmt_num(v, dec=2):
    """Número con coma decimal (Excel en español)."""
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return ""
    return f"{v:.{dec}f}".replace(".", ",")


def write_csv(path, header, rows):
    """CSV separado por «;» con BOM, para que Excel en español lo abra bien."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(header)
        w.writerows(rows)


def segments_table(segments):
    header = [
        "Tramo",
        "Desde (m)",
        "Hasta (m)",
        "Progresiva inicio",
        "Progresiva fin",
        "Longitud (m)",
        "Cota inicio (m)",
        "Cota fin (m)",
        "Desnivel (m)",
        "Pendiente neta (%)",
        "Pendiente media (%)",
        "Pendiente máx. (%)",
        "Clase",
    ]
    rows = [
        [
            i + 1,
            fmt_num(s["start"]),
            fmt_num(s["end"]),
            fmt_chainage(s["start"]),
            fmt_chainage(s["end"]),
            fmt_num(s["length"]),
            fmt_num(s["z_start"]),
            fmt_num(s["z_end"]),
            fmt_num(s["rise"]),
            fmt_num(s["grade"], 1),
            fmt_num(s["mean_abs"], 1),
            fmt_num(s["max_abs"], 1),
            s["label"],
        ]
        for i, s in enumerate(segments)
    ]
    return header, rows


def stations_table(rows_st):
    header = [
        "Progresiva",
        "Distancia (m)",
        "Cota terreno (m)",
        "Cota rasante (m)",
        "Altura corte(+)/terraplén(-) (m)",
        "Área corte (m²)",
        "Área terraplén (m²)",
        "Vol. corte acum. (m³)",
        "Vol. terraplén acum. (m³)",
        "Diagrama de masas (m³)",
    ]
    rows = [
        [
            fmt_chainage(s["prog"]),
            fmt_num(s["prog"]),
            fmt_num(s["z"]),
            fmt_num(s["zr"]),
            fmt_num(s["h"]),
            fmt_num(s["area_cut"]),
            fmt_num(s["area_fill"]),
            fmt_num(s["cum_cut"], 1),
            fmt_num(s["cum_fill"], 1),
            fmt_num(s["mass"], 1),
        ]
        for s in rows_st
    ]
    return header, rows
