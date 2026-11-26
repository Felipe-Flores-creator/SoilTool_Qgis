# -*- coding: utf-8 -*-
"""Informe PDF del perfil topográfico: pendientes por tramo y movimiento de
tierra (rasante, sección tipo, volúmenes y estaciones).

Usa el mismo estilo y las mismas piezas que el informe de perfiles
edafológicos (encabezado, títulos de sección, tablas y mapa).
"""

import os
import shutil
import tempfile
from datetime import datetime

from qgis.core import (
    QgsFeature,
    QgsLayoutExporter,
    QgsLineSymbol,
    QgsPrintLayout,
    QgsProject,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QImage

from . import earthworks as ew
from .log_utils import log_exception
from .report_generator import (
    C_ACCENT,
    C_MUTED,
    DPI,
    MARGIN,
    PAGE_H,
    PAGE_W,
    ReportGenerator,
    _Doc,
    _version,
)

RG = ReportGenerator
CONTENT_W = PAGE_W - 2 * MARGIN
TITLE = "PERFIL TOPOGRÁFICO"


def _n(v, dec=2):
    """Número para el informe: coma decimal y espacio de miles (189 951,5)."""
    if v is None or v != v:  # None o NaN
        return ""
    return f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")


def _line_layer(geom, crs):
    lyr = QgsVectorLayer(f"LineString?crs={crs.authid()}", "soiltool_perfil", "memory")
    lyr.setCrs(crs)
    lyr.setRenderer(
        QgsSingleSymbolRenderer(
            QgsLineSymbol.createSimple({"line_color": "#c62828", "line_width": "0.9"})
        )
    )
    f = QgsFeature(lyr.fields())
    f.setGeometry(geom)
    lyr.dataProvider().addFeatures([f])
    lyr.updateExtents()
    return lyr


def _footers(doc, subtitle):
    n = doc.layout.pageCollection().pageCount()
    ver = _version()
    for p in range(n):
        doc.rect(MARGIN, PAGE_H - 13, CONTENT_W, 0.3, C_ACCENT, page=p)
        doc.text(
            MARGIN, PAGE_H - 12, 130, 6,
            f"SoilTool {ver} · Informe de perfil topográfico · {subtitle}",
            size=7, color=C_MUTED, page=p,
        )
        doc.text(
            PAGE_W - MARGIN - 40, PAGE_H - 12, 40, 6, f"Página {p + 1} de {n}",
            size=7, color=C_MUTED, halign="right", page=p,
        )


def generate_topographic_report(output_path, data):
    """Genera el PDF.

    data: dict con
        line_geometry, crs, dem_name, figure_png, length, zmin, zmax,
        stats (mean, max, up, down), segments, earth (o None), vertices,
        stations, station_interval, min_length.
    """
    project = QgsProject.instance()
    tmp_dir = tempfile.mkdtemp(prefix="soiltool_topo_")
    temp_layers = []
    try:
        layout = QgsPrintLayout(project)
        layout.initializeDefaults()
        layout.setName("SoilTool - Perfil topográfico")
        doc = _Doc(layout, tmp_dir)
        subtitle = f"DEM: {data['dem_name']}  ·  Longitud {_n(data['length'], 1)} m"

        def cont(title):
            def _c():
                RG._header(doc, f"{title} (cont.)", subtitle)
                return 32
            return _c

        # --- Página 1: ubicación, gráfico y resumen ---
        RG._header(doc, TITLE, f"Pendientes y movimiento de tierra  ·  {subtitle}")
        crs = data["crs"]
        crs_txt = crs.authid() or crs.description()
        doc.text(
            MARGIN, 29, CONTENT_W, 6,
            f"SRC: {crs_txt} · Generado el {datetime.now().strftime('%d/%m/%Y %H:%M')}",
            size=8.5, color=C_MUTED,
        )
        y = 37
        map_h = 62
        RG._section_title(doc, MARGIN, y, CONTENT_W, "Ubicación del perfil A–A'")
        line = _line_layer(data["line_geometry"], crs)
        project.addMapLayer(line, False)
        temp_layers.append(line)
        root = project.layerTreeRoot()
        background = [lyr for lyr in root.checkedLayers() if lyr]
        ext = RG._extent(
            data["line_geometry"].boundingBox(), CONTENT_W, map_h, pad=0.15,
            min_size=max(data["length"] * 0.3, 50.0),
        )
        RG._map(doc, MARGIN, y + 7, CONTENT_W, map_h, [line] + background, ext, crs)
        y += 7 + map_h + 5

        img = QImage(data["figure_png"])
        if not img.isNull():
            fig_h = min(CONTENT_W * img.height() / max(img.width(), 1), 95.0)
            RG._section_title(doc, MARGIN, y, CONTENT_W, "Perfil topográfico")
            doc.picture(MARGIN, y + 7, CONTENT_W, fig_h, data["figure_png"])
            y += 7 + fig_h + 5

        st = data["stats"]
        rows = [
            ["Longitud del perfil", f"{_n(data['length'], 1)} m"],
            ["Cota mínima / máxima", f"{_n(data['zmin'], 1)} / {_n(data['zmax'], 1)} m s.n.m."],
            ["Desnivel", f"{_n(data['zmax'] - data['zmin'], 1)} m"],
            ["Pendiente media / máxima", f"{_n(st['mean'], 1)} % / {_n(st['max'], 1)} %"],
            ["Ascenso / descenso acumulado", f"{_n(st['up'], 0)} m / {_n(st['down'], 0)} m"],
        ]
        if y + 6 * (len(rows) + 1) + 8 > PAGE_H - 22:
            doc.new_page()
            RG._header(doc, TITLE, subtitle)
            y = 32
        RG._section_title(doc, MARGIN, y, CONTENT_W, "Resumen del perfil")
        y = RG._table(doc, MARGIN, y + 7, [70, CONTENT_W - 70], ["Parámetro", "Valor"],
                      rows, row_h=5.6, on_new_page=cont(TITLE))

        # --- Tramos de pendiente ---
        doc.new_page()
        RG._header(doc, "PENDIENTES CLASIFICADAS POR TRAMO", subtitle)
        y = 30
        doc.text(
            MARGIN, y, CONTENT_W, 14,
            "Tramos continuos de una misma clase de pendiente (cotas del DEM con "
            "suavizado leve). Los tramos de menos de "
            f"{_n(data['min_length'], 0)} m se unen al vecino de clase más parecida. "
            "Pendiente neta = desnivel / longitud; media = promedio del valor "
            "absoluto ponderado por longitud.",
            size=7.5, color=C_MUTED,
        )
        y += 16
        RG._section_title(doc, MARGIN, y, CONTENT_W, "Resumen por clase")
        rows = [
            [c["label"], str(c["n"]), f"{_n(c['length'], 1)} m", f"{_n(c['pct'], 1)} %"]
            for c in ew.class_summary(data["segments"])
        ]
        y = RG._table(doc, MARGIN, y + 7, [50, 30, 50, CONTENT_W - 130],
                      ["Clase de pendiente", "Tramos", "Longitud", "% del perfil"],
                      rows, row_h=5.6)
        y += 6
        RG._section_title(doc, MARGIN, y, CONTENT_W, "Detalle de tramos")
        rows = [
            [
                str(i + 1),
                ew.fmt_chainage(s["start"]),
                ew.fmt_chainage(s["end"]),
                _n(s["length"], 1),
                _n(s["z_start"], 1),
                _n(s["z_end"], 1),
                _n(s["rise"], 1),
                _n(s["grade"], 1),
                _n(s["mean_abs"], 1),
                _n(s["max_abs"], 1),
                s["label"],
            ]
            for i, s in enumerate(data["segments"])
        ]
        RG._table(
            doc, MARGIN, y + 7,
            [9, 20, 20, 17, 17, 17, 16, 16, 16, 16, CONTENT_W - 164],
            ["N°", "Desde", "Hasta", "Long. m", "Cota ini.", "Cota fin",
             "Desniv. m", "Neta %", "Media %", "Máx. %", "Clase"],
            rows, row_h=5.2, font=6.8,
            on_new_page=cont("PENDIENTES CLASIFICADAS POR TRAMO"),
        )

        # --- Movimiento de tierra ---
        e = data.get("earth")
        if e is not None:
            title_e = "RASANTE Y MOVIMIENTO DE TIERRA"
            doc.new_page()
            RG._header(doc, title_e, subtitle)
            y = 30
            doc.text(
                MARGIN, y, CONTENT_W, 14,
                "Estimación a partir de un solo perfil: se asume terreno horizontal "
                "en sentido transversal y sección trapezoidal (plataforma + taludes). "
                "Volúmenes por áreas medias entre estaciones; en los pasos de corte a "
                "terraplén se interpola el punto de altura cero. No reemplaza una "
                "cubicación con secciones transversales.",
                size=7.5, color=C_MUTED,
            )
            y += 16
            RG._section_title(doc, MARGIN, y, CONTENT_W, "Sección tipo y resultados")
            bal = e["net"]
            rows = [
                ["Ancho de plataforma", f"{_n(e['width'])} m"],
                ["Talud de corte / terraplén",
                 f"{_n(e['cut_slope'])} H:1V / {_n(e['fill_slope'])} H:1V"],
                ["Volumen de corte", f"{_n(e['cut'], 0)} m³"],
                ["Volumen de terraplén", f"{_n(e['fill'], 0)} m³"],
                ["Balance (corte − terraplén)",
                 f"{_n(bal, 0)} m³ ({'excedente' if bal >= 0 else 'déficit'})"],
                ["Longitud en corte / en terraplén",
                 f"{_n(e['len_cut'], 0)} m / {_n(e['len_fill'], 0)} m"],
                ["Altura máxima de corte / terraplén",
                 f"{_n(e['max_cut'])} m / {_n(e['max_fill'])} m"],
            ]
            y = RG._table(doc, MARGIN, y + 7, [70, CONTENT_W - 70],
                          ["Parámetro", "Valor"], rows, row_h=5.6)
            y += 6
            RG._section_title(doc, MARGIN, y, CONTENT_W, "Vértices de la rasante")
            verts = data["vertices"]
            grades = ew.vertex_grades(verts) + [None]
            last = len(verts) - 1
            rows = [
                [
                    "A" if i == 0 else ("A'" if i == last else f"V{i}"),
                    ew.fmt_chainage(dv),
                    _n(zv),
                    _n(g) if g is not None else "",
                ]
                for i, ((dv, zv), g) in enumerate(zip(verts, grades))
            ]
            y = RG._table(doc, MARGIN, y + 7, [20, 45, 45, CONTENT_W - 110],
                          ["Vértice", "Progresiva", "Cota (m)", "Pendiente al siguiente (%)"],
                          rows, row_h=5.6, on_new_page=cont(title_e))
            y += 6
            interval = data["station_interval"]
            if y + 30 > PAGE_H - 22:
                doc.new_page()
                RG._header(doc, f"{title_e} (cont.)", subtitle)
                y = 32
            RG._section_title(
                doc, MARGIN, y, CONTENT_W,
                f"Estaciones cada {_n(interval, 0)} m (corte + / terraplén −)",
            )
            rows = [
                [
                    ew.fmt_chainage(s["prog"]),
                    _n(s["z"]),
                    _n(s["zr"]),
                    _n(s["h"]),
                    _n(s["area_cut"]),
                    _n(s["area_fill"]),
                    _n(s["cum_cut"], 0),
                    _n(s["cum_fill"], 0),
                    _n(s["mass"], 0),
                ]
                for s in data["stations"]
            ]
            RG._table(
                doc, MARGIN, y + 7,
                [22, 20, 20, 18, 19, 19, 22, 22, CONTENT_W - 162],
                ["Progresiva", "Terreno", "Rasante", "Altura", "Área C m²",
                 "Área T m²", "Vol. C acum.", "Vol. T acum.", "Masa m³"],
                rows, row_h=5.0, font=6.8, on_new_page=cont(title_e),
            )

        _footers(doc, data["dem_name"])
        exporter = QgsLayoutExporter(layout)
        settings = QgsLayoutExporter.PdfExportSettings()
        settings.dpi = DPI
        settings.rasterizeWholeImage = False
        result = exporter.exportToPdf(output_path, settings)
        if result == QgsLayoutExporter.Success:
            return True, f"Informe del perfil topográfico guardado en:\n{output_path}"
        return False, f"Error al exportar el PDF (código {result})."
    except Exception as e:
        import traceback

        return False, f"Error en el informe del perfil: {e}\n{traceback.format_exc()}"
    finally:
        for tl in temp_layers:
            if project.mapLayer(tl.id()):
                project.removeMapLayer(tl.id())
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if data.get("figure_png") and os.path.exists(data["figure_png"]):
            try:
                os.remove(data["figure_png"])
            except OSError:
                log_exception("topo_report.generate_topographic_report (temporal)")
