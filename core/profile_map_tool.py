# -*- coding: utf-8 -*-
"""
Herramienta de mapa para dibujar perfiles topográficos sobre DEM.
Permite al usuario dibujar una línea poligonal con clics del mouse.
Al finalizar (doble clic / clic derecho), entrega los vértices de la línea.
"""

from qgis.gui import QgsMapTool
from qgis.PyQt.QtCore import pyqtSignal, Qt, QTimer
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QMessageBox
from .log_utils import log_exception


class ProfileMapTool(QgsMapTool):
    """
    Herramienta de mapa para dibujar una polilínea sobre el DEM.
    Cada clic izquierdo añade un punto. Doble clic o clic derecho finaliza.
    Al terminar, emite la señal profileComplete con los vértices de la línea.
    """

    profileComplete = pyqtSignal(object)  # Emite la lista de vértices (QgsPointXY)
    drawingStarted = pyqtSignal()
    pointAdded = pyqtSignal(int)

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas

        self.points = []
        self.is_drawing = False
        self.rubber_band = None
        self.temp_rubber_band = None

        self.line_color = QColor(255, 0, 0, 200)
        self.line_width = 2

        self.setCursor(Qt.CursorShape.CrossCursor)

        # Bandera para evitar recursión de paint events durante actualización
        # de rubber bands
        self._updating_rubber_band = False

    def activate(self):
        super().activate()
        self.points = []
        self.is_drawing = False

        if not self.rubber_band:
            from qgis.gui import QgsRubberBand

            self.rubber_band = QgsRubberBand(self.canvas)
            self.rubber_band.setColor(self.line_color)
            self.rubber_band.setWidth(self.line_width)
            self.rubber_band.setIconSize(8)

        if not self.temp_rubber_band:
            from qgis.gui import QgsRubberBand

            self.temp_rubber_band = QgsRubberBand(self.canvas)
            self.temp_rubber_band.setColor(QColor(255, 0, 0, 100))
            self.temp_rubber_band.setWidth(1)
            self.temp_rubber_band.setIconSize(5)

        self.rubber_band.reset()
        self.temp_rubber_band.reset()

    def deactivate(self):
        super().deactivate()
        if self.rubber_band:
            self.rubber_band.reset()
        if self.temp_rubber_band:
            self.temp_rubber_band.reset()
        self.points = []
        self.is_drawing = False

    def canvasPressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            map_point = self.toMapCoordinates(event.pos())

            if not self.is_drawing:
                self.is_drawing = True
                self.points = [map_point]
                self.rubber_band.reset()
                self.rubber_band.addPoint(map_point)
                self.rubber_band.show()
                self.drawingStarted.emit()
                self.pointAdded.emit(len(self.points))
            else:
                self.points.append(map_point)
                self.rubber_band.addPoint(map_point)
                self.pointAdded.emit(len(self.points))

        elif event.button() == Qt.MouseButton.RightButton:
            if self.is_drawing:
                self.finish_profile()

    def canvasDoubleClickEvent(self, event):
        if self.is_drawing:
            self.finish_profile()

    def canvasMoveEvent(self, event):
        if self.is_drawing and self.points and not self._updating_rubber_band:
            self._updating_rubber_band = True
            try:
                map_point = self.toMapCoordinates(event.pos())
                self.temp_rubber_band.reset()
                for pt in self.points:
                    self.temp_rubber_band.addPoint(pt)
                self.temp_rubber_band.addPoint(map_point)
                self.temp_rubber_band.show()
            finally:
                self._updating_rubber_band = False

    def finish_profile(self):
        """Termina la línea y entrega sus vértices (el panel calcula el perfil)."""
        if not self.is_drawing:
            self.deactivate()
            return

        points = list(self.points)
        self.is_drawing = False
        if self.rubber_band:
            self.rubber_band.reset()
        if self.temp_rubber_band:
            self.temp_rubber_band.reset()

        if len(points) < 2:
            QMessageBox.warning(
                self.canvas,
                "Perfil topográfico",
                "Debe dibujar al menos 2 puntos para generar un perfil.",
            )
            self.deactivate()
            return

        # Señal diferida: el tool aún está dentro del evento del mouse
        def _emit_profile_complete():
            try:
                self.profileComplete.emit(points)
            except Exception:
                log_exception("profile_map_tool.ProfileMapTool.finish_profile")

        QTimer.singleShot(0, _emit_profile_complete)
        self.deactivate()

    def cancel_drawing(self):
        self.is_drawing = False
        if self.rubber_band:
            self.rubber_band.reset()
        if self.temp_rubber_band:
            self.temp_rubber_band.reset()
        self.points = []
        self.deactivate()
