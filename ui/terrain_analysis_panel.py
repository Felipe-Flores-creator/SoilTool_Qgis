# -*- coding: utf-8 -*-
"""Panel de análisis del perfil topográfico.

Dos pestañas:
- Tramos de pendiente: el perfil dividido en tramos continuos de una misma
  clase (0–5, 5–15, 15–30, > 30 %), con resumen por clase.
- Rasante y volúmenes: rasante de diseño por vértices (distancia, cota),
  sección tipo (ancho de plataforma y taludes) y volúmenes de corte y
  terraplén.

Útil para diseño vial preliminar y para la línea de base ambiental. Los
volúmenes asumen terreno horizontal en sentido transversal: son estimaciones
a partir de un solo perfil, no una cubicación final.
"""

import math

import numpy as np
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QBrush, QColor
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core import earthworks as ew

_RO = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
_RW = _RO | Qt.ItemFlag.ItemIsEditable


def _num(v, dec=2):
    if v is None or not math.isfinite(v):
        return "—"
    return f"{v:,.{dec}f}".replace(",", " ")


def _item(text, editable=False, align_right=True):
    it = QTableWidgetItem(text)
    it.setFlags(_RW if editable else _RO)
    if align_right:
        it.setTextAlignment(
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        )
    return it


def _table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(20)
    t.setAlternatingRowColors(True)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    t.setStyleSheet("QTableWidget { font-size: 11px; }")
    return t


class TerrainAnalysisPanel(QWidget):
    """Tablas de tramos de pendiente y de movimiento de tierra."""

    # Algo que afecta al gráfico cambió (rasante, parámetros o tramos)
    changed = pyqtSignal()
    export_csv_requested = pyqtSignal()
    export_pdf_requested = pyqtSignal()
    # Distancia (m) a resaltar en el gráfico/mapa al elegir una fila
    locate_requested = pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.d = np.array([])
        self.z = np.array([])
        self.length = 0.0
        self.vertices = []
        self.segments = []
        self.earth = None
        self._building = False
        self._setup_ui()

    # ------------------------------------------------------------------
    # Interfaz
    # ------------------------------------------------------------------
    def _setup_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 0, 0, 0)
        lay.setSpacing(3)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        lay.addWidget(self.tabs, 1)

        # --- Tramos de pendiente ---
        tab_s = QWidget()
        ls = QVBoxLayout(tab_s)
        ls.setContentsMargins(3, 3, 3, 3)
        ls.setSpacing(3)
        row = QHBoxLayout()
        row.addWidget(QLabel("Longitud mínima de tramo"))
        self.min_len_spin = QDoubleSpinBox()
        self.min_len_spin.setRange(0.0, 100000.0)
        self.min_len_spin.setDecimals(0)
        self.min_len_spin.setSingleStep(5.0)
        self.min_len_spin.setValue(20.0)
        self.min_len_spin.setSuffix(" m")
        self.min_len_spin.setToolTip(
            "Los tramos más cortos se unen al tramo vecino de clase más parecida, "
            "para no fragmentar el perfil por el ruido del DEM. 0 = sin unir."
        )
        self.min_len_spin.valueChanged.connect(self._on_segments_param)
        row.addWidget(self.min_len_spin)
        row.addStretch()
        ls.addLayout(row)
        self.seg_table = _table(
            [
                "N°",
                "Desde",
                "Hasta",
                "Long. (m)",
                "Desnivel (m)",
                "Pend. neta %",
                "Pend. media %",
                "Pend. máx. %",
                "Clase",
            ]
        )
        self.seg_table.itemSelectionChanged.connect(self._on_segment_selected)
        ls.addWidget(self.seg_table, 1)
        self.class_label = QLabel()
        self.class_label.setWordWrap(True)
        self.class_label.setStyleSheet("font-size: 11px; color: #4e342e;")
        ls.addWidget(self.class_label)
        self.seg_table.setMinimumHeight(90)
        self.tabs.addTab(self._scrollable(tab_s), "Tramos de pendiente")

        # --- Rasante y volúmenes ---
        tab_e = QWidget()
        le = QVBoxLayout(tab_e)
        le.setContentsMargins(3, 3, 3, 3)
        le.setSpacing(3)
        self.show_grade_check = QCheckBox("Mostrar rasante y corte/terraplén en el perfil")
        self.show_grade_check.setChecked(True)
        self.show_grade_check.toggled.connect(lambda _c: self.changed.emit())
        le.addWidget(self.show_grade_check)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(3)

        def spin(value, lo, hi, dec, suffix, tip):
            s = QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setDecimals(dec)
            s.setValue(value)
            s.setSuffix(suffix)
            s.setSingleStep(0.5 if dec else 1.0)
            s.setToolTip(tip)
            s.valueChanged.connect(self._on_section_param)
            return s

        self.width_spin = spin(
            7.0, 0.0, 200.0, 2, " m", "Ancho de la plataforma (calzada + bermas)"
        )
        self.cut_slope_spin = spin(
            1.0, 0.0, 10.0, 2, " H:1V",
            "Talud de corte: metros horizontales por cada metro vertical",
        )
        self.fill_slope_spin = spin(
            1.5, 0.0, 10.0, 2, " H:1V",
            "Talud de terraplén: metros horizontales por cada metro vertical",
        )
        form.addRow("Ancho de plataforma", self.width_spin)
        form.addRow("Talud de corte", self.cut_slope_spin)
        form.addRow("Talud de terraplén", self.fill_slope_spin)
        le.addLayout(form)

        le.addWidget(QLabel("Vértices de la rasante (doble clic para editar)"))
        self.vtx_table = _table(["V", "Distancia (m)", "Cota (m)", "Pend. al siguiente %"])
        self.vtx_table.itemChanged.connect(self._on_vertex_edited)
        le.addWidget(self.vtx_table, 1)
        vb = QHBoxLayout()
        self.add_vtx_btn = QPushButton("+ Vértice")
        self.add_vtx_btn.setToolTip(
            "Añade un vértice a media distancia del tramo seleccionado "
            "(o del más largo), a la cota del terreno"
        )
        self.add_vtx_btn.clicked.connect(self.add_vertex)
        self.del_vtx_btn = QPushButton("− Quitar")
        self.del_vtx_btn.setToolTip("Quita el vértice seleccionado (no los extremos)")
        self.del_vtx_btn.clicked.connect(self.remove_vertex)
        self.reset_vtx_btn = QPushButton("Recta A–A'")
        self.reset_vtx_btn.setToolTip(
            "Restablece la rasante como recta entre las cotas del terreno en A y A'"
        )
        self.reset_vtx_btn.clicked.connect(self.reset_vertices)
        for b in (self.add_vtx_btn, self.del_vtx_btn, self.reset_vtx_btn):
            vb.addWidget(b)
        vb.addStretch()
        le.addLayout(vb)

        self.earth_label = QLabel()
        self.earth_label.setWordWrap(True)
        self.earth_label.setTextFormat(Qt.TextFormat.RichText)
        self.earth_label.setStyleSheet("font-size: 11px;")
        le.addWidget(self.earth_label)
        note = QLabel(
            "Estimación con un solo perfil: asume terreno horizontal en sentido "
            "transversal y secciones trapezoidales (áreas medias)."
        )
        note.setWordWrap(True)
        note.setStyleSheet("font-size: 10px; color: #8d6e63; font-style: italic;")
        le.addWidget(note)
        self.vtx_table.setMinimumHeight(80)
        self.tabs.addTab(self._scrollable(tab_e), "Rasante y volúmenes")

        # --- Exportar ---
        ex = QHBoxLayout()
        self.csv_btn = QPushButton("Exportar CSV…")
        self.csv_btn.setToolTip("Tramos de pendiente y estaciones de corte/terraplén")
        self.csv_btn.clicked.connect(self.export_csv_requested.emit)
        self.pdf_btn = QPushButton("Informe PDF…")
        self.pdf_btn.setToolTip(
            "Informe del perfil topográfico: mapa, gráfico, tramos de pendiente, "
            "rasante y volúmenes"
        )
        self.pdf_btn.clicked.connect(self.export_pdf_requested.emit)
        ex.addWidget(self.csv_btn)
        ex.addWidget(self.pdf_btn)
        ex.addStretch()
        lay.addLayout(ex)
        self._refresh_enabled()

    @staticmethod
    def _scrollable(widget):
        """El panel suele acoplarse abajo con poca altura: permitir desplazarse."""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidget(widget)
        return area

    def _refresh_enabled(self):
        has = self.d.size >= 2
        for w in (
            self.csv_btn,
            self.pdf_btn,
            self.add_vtx_btn,
            self.reset_vtx_btn,
            self.del_vtx_btn,
        ):
            w.setEnabled(has)

    # ------------------------------------------------------------------
    # Datos
    # ------------------------------------------------------------------
    @property
    def show_grade(self):
        return self.show_grade_check.isChecked() and self.earth is not None

    def params(self):
        return {
            "width": self.width_spin.value(),
            "cut_slope": self.cut_slope_spin.value(),
            "fill_slope": self.fill_slope_spin.value(),
            "min_length": self.min_len_spin.value(),
        }

    def set_profile(self, d, z, new_line=True):
        """Recibe el perfil muestreado. Con una línea nueva la rasante vuelve
        a ser la recta A–A'; si es la misma línea se conservan los vértices."""
        self.d = np.asarray(d, dtype=float)
        self.z = np.asarray(z, dtype=float)
        self.length = float(self.d[-1]) if self.d.size else 0.0
        if new_line or len(self.vertices) < 2:
            self.vertices = ew.default_vertices(self.d, self.z)
        else:
            # Misma línea (p. ej. otro paso de muestreo): mantener vértices,
            # los extremos siguen en A y A'
            v = list(self.vertices)
            v[0] = (0.0, v[0][1])
            v[-1] = (self.length, v[-1][1])
            self.vertices = ew.normalize_vertices(v, self.length)
        self._recompute_segments()
        self._recompute_earth()
        self._refresh_enabled()

    def clear(self):
        self.d = self.z = np.array([])
        self.length = 0.0
        self.vertices, self.segments, self.earth = [], [], None
        self.seg_table.setRowCount(0)
        self.vtx_table.setRowCount(0)
        self.class_label.clear()
        self.earth_label.clear()
        self._refresh_enabled()

    def grade_at(self, dist):
        if len(self.vertices) < 2:
            return float("nan")
        return float(ew.grade_line([dist], self.vertices)[0])

    def segment_at(self, dist):
        for s in self.segments:
            if s["start"] <= dist <= s["end"]:
                return s
        return None

    # ------------------------------------------------------------------
    # Cálculo
    # ------------------------------------------------------------------
    def _recompute_segments(self):
        if self.d.size < 2:
            self.segments = []
        else:
            self.segments = ew.slope_segments(
                self.d, self.z, min_length=self.min_len_spin.value()
            )
        self._fill_segments()

    def _recompute_earth(self):
        if self.d.size < 2 or len(self.vertices) < 2:
            self.earth = None
        else:
            zr = ew.grade_line(self.d, self.vertices)
            self.earth = ew.earthworks(
                self.d,
                self.z,
                zr,
                self.width_spin.value(),
                self.cut_slope_spin.value(),
                self.fill_slope_spin.value(),
            )
        self._fill_vertices()
        self._fill_earth()

    def _on_segments_param(self, *_):
        self._recompute_segments()
        self.changed.emit()

    def _on_section_param(self, *_):
        self._recompute_earth()
        self.changed.emit()

    # ------------------------------------------------------------------
    # Tablas
    # ------------------------------------------------------------------
    def _fill_segments(self):
        t = self.seg_table
        t.setRowCount(len(self.segments))
        for r, s in enumerate(self.segments):
            cells = [
                str(r + 1),
                ew.fmt_chainage(s["start"]),
                ew.fmt_chainage(s["end"]),
                _num(s["length"], 1),
                _num(s["rise"], 1),
                _num(s["grade"], 1),
                _num(s["mean_abs"], 1),
                _num(s["max_abs"], 1),
            ]
            for c, txt in enumerate(cells):
                t.setItem(r, c, _item(txt))
            it = _item(s["label"], align_right=False)
            it.setBackground(QBrush(QColor(s["color"])))
            it.setForeground(QBrush(QColor("#212121")))
            t.setItem(r, 8, it)
        parts = []
        for c in ew.class_summary(self.segments):
            if c["length"] > 0:
                parts.append(
                    f"<span style='background:{c['color']}'>&nbsp;&nbsp;&nbsp;</span> "
                    f"{c['label']}: {_num(c['length'], 0)} m ({c['pct']:.0f} %)"
                )
        self.class_label.setText(
            "  ·  ".join(parts) if parts else "Sin datos de pendiente."
        )

    def _fill_vertices(self):
        self._building = True
        t = self.vtx_table
        t.setRowCount(len(self.vertices))
        grades = ew.vertex_grades(self.vertices)
        last = len(self.vertices) - 1
        for r, (dist, cota) in enumerate(self.vertices):
            name = "A" if r == 0 else ("A'" if r == last else f"V{r}")
            t.setItem(r, 0, _item(name, align_right=False))
            # Los extremos quedan fijos en A y A' (solo se edita su cota)
            t.setItem(r, 1, _item(f"{dist:.2f}", editable=0 < r < last))
            t.setItem(r, 2, _item(f"{cota:.2f}", editable=True))
            g = _num(grades[r], 2) if r < last else ""
            t.setItem(r, 3, _item(g))
        self._building = False

    def _fill_earth(self):
        e = self.earth
        if e is None:
            self.earth_label.setText("Traza un perfil para calcular la rasante.")
            return
        bal = e["net"]
        bal_txt = (
            f"excedente {_num(bal, 0)} m³" if bal > 0 else f"déficit {_num(-bal, 0)} m³"
        )
        self.earth_label.setText(
            f"<b style='color:#c62828'>Corte: {_num(e['cut'], 0)} m³</b>"
            f" &nbsp;·&nbsp; <b style='color:#1565c0'>Terraplén: "
            f"{_num(e['fill'], 0)} m³</b> &nbsp;·&nbsp; Balance: {bal_txt}<br>"
            f"Longitud en corte {_num(e['len_cut'], 0)} m · en terraplén "
            f"{_num(e['len_fill'], 0)} m · Altura máx. corte {_num(e['max_cut'], 2)} m"
            f" · terraplén {_num(e['max_fill'], 2)} m"
        )

    # ------------------------------------------------------------------
    # Edición de vértices
    # ------------------------------------------------------------------
    def _on_vertex_edited(self, item):
        if self._building:
            return
        r, c = item.row(), item.column()
        try:
            val = float(item.text().replace(",", ".").replace(" ", ""))
        except ValueError:
            self._fill_vertices()  # texto inválido: volver al valor anterior
            return
        v = list(self.vertices)
        dist, cota = v[r]
        if c == 1:
            dist = val
        elif c == 2:
            cota = val
        else:
            return
        v[r] = (dist, cota)
        self.vertices = ew.normalize_vertices(v, self.length)
        self._recompute_earth()
        self.changed.emit()

    def add_vertex(self):
        if len(self.vertices) < 2:
            return
        rows = sorted({i.row() for i in self.vtx_table.selectedItems()})
        if rows and rows[0] < len(self.vertices) - 1:
            k = rows[0]
        else:  # tramo más largo
            gaps = [b[0] - a[0] for a, b in zip(self.vertices[:-1], self.vertices[1:])]
            k = int(np.argmax(gaps))
        dist = (self.vertices[k][0] + self.vertices[k + 1][0]) / 2.0
        ok = np.isfinite(self.z)
        cota = float(np.interp(dist, self.d[ok], self.z[ok])) if ok.any() else self.grade_at(dist)
        self.vertices = ew.normalize_vertices(self.vertices + [(dist, cota)], self.length)
        self._recompute_earth()
        self.vtx_table.selectRow(k + 1)
        self.changed.emit()

    def remove_vertex(self):
        rows = sorted({i.row() for i in self.vtx_table.selectedItems()}, reverse=True)
        last = len(self.vertices) - 1
        rows = [r for r in rows if 0 < r < last]
        if not rows:
            return
        v = list(self.vertices)
        for r in rows:
            del v[r]
        self.vertices = v
        self._recompute_earth()
        self.changed.emit()

    def reset_vertices(self):
        self.vertices = ew.default_vertices(self.d, self.z)
        self._recompute_earth()
        self.changed.emit()

    def _on_segment_selected(self):
        rows = sorted({i.row() for i in self.seg_table.selectedItems()})
        if rows and rows[0] < len(self.segments):
            s = self.segments[rows[0]]
            self.locate_requested.emit(s["start"], s["end"])

    # ------------------------------------------------------------------
    # Exportación
    # ------------------------------------------------------------------
    def station_rows(self, step):
        if self.earth is None:
            return [], 0.0
        interval = ew.nice_station_interval(self.length, step)
        return ew.stations(self.earth, interval), interval
