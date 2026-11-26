# -*- coding: utf-8 -*-
"""Registro de errores no críticos en el panel de mensajes de QGIS.

Se usa en los bloques ``except`` donde el plugin decide seguir adelante
(p. ej. un widget ya destruido o un dato mal formado al dibujar) para que el
error quede registrado en lugar de silenciarse por completo.
"""

import sys

from qgis.core import Qgis, QgsMessageLog

LOG_TAG = "SoilTool"


def log_exception(context):
    """Registra la excepción en curso en la pestaña «SoilTool» del registro."""
    exc = sys.exc_info()[1]
    if exc is None:
        detail = "sin excepción activa"
    else:
        detail = f"{type(exc).__name__}: {exc}"
    QgsMessageLog.logMessage(f"{context}: {detail}", LOG_TAG, Qgis.Info)
