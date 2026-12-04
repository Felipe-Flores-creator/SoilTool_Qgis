import json
import os
import shutil
import tempfile
import time
import uuid

from qgis.PyQt.QtGui import QColor
from qgis.core import Qgis, QgsField, QgsMessageLog, QgsProviderRegistry
from qgis.PyQt.QtCore import QVariant
from .profile_engine import HorizonData

# Nombre del campo para el enlace (ID único)
ID_FIELD_NAME = "edafo_id"

LOG_TAG = "SoilTool"


class ProfileStorageError(Exception):
    """El archivo de perfiles existe pero no se puede leer (dañado o bloqueado)."""


def _log(message, level=Qgis.Warning):
    QgsMessageLog.logMessage(message, LOG_TAG, level)


# Caché de lectura: {ruta: (mtime_ns, tamaño, datos)}. Evita releer y
# decodificar el JSON completo por cada entidad (Explorador, vista previa).
_CACHE = {}


class HorizonManager:
    """Clase para gestionar el almacenamiento de perfiles en un archivo JSON externo
    (sidecar).
    """

    @staticmethod
    def _source_file(layer):
        """Ruta del archivo de datos de la capa, o None si no es un archivo."""
        if not layer:
            return None
        try:
            provider = layer.providerType()
            source = layer.source()
        except (AttributeError, RuntimeError):
            return None
        if not source:
            return None
        path = None
        try:
            parts = QgsProviderRegistry.instance().decodeUri(provider, source)
            path = parts.get("path") if parts else None
        except Exception:
            path = None
        if not path and provider == "ogr":
            path = source.split("|", 1)[0]
        if path and os.path.isfile(path):
            return path
        return None

    @staticmethod
    def is_supported_layer(layer):
        """True si los perfiles de la capa se pueden guardar junto a su archivo.

        Capas en memoria, bases de datos (PostGIS...) y servicios web no tienen
        una carpeta donde guardar el archivo de perfiles.
        """
        return HorizonManager._source_file(layer) is not None

    @staticmethod
    def get_storage_path(layer):
        """Ruta del archivo de perfiles (<archivo de la capa>_profiles.json)."""
        path = HorizonManager._source_file(layer)
        if not path:
            return None
        return f"{os.path.splitext(path)[0]}_profiles.json"

    @staticmethod
    def _read_all_profiles(layer, strict=False):
        """Lee el archivo JSON completo de la capa.

        Si el archivo existe pero está dañado: con strict=True lanza
        ProfileStorageError (para no sobrescribirlo al guardar); si no, registra
        el problema y devuelve {}.
        El diccionario devuelto puede estar en caché: no modificarlo.
        """
        path = HorizonManager.get_storage_path(layer)
        if not path or not os.path.exists(path):
            return {}

        try:
            st = os.stat(path)
            cached = _CACHE.get(path)
            if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
                return cached[2]
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("el contenido no es un diccionario de perfiles")
            _CACHE[path] = (st.st_mtime_ns, st.st_size, data)
            return data
        except Exception as e:
            _CACHE.pop(path, None)
            msg = f"No se pudo leer el archivo de perfiles {path}: {e}"
            _log(msg)
            if strict:
                raise ProfileStorageError(msg) from e
            return {}

    @staticmethod
    def backup_damaged_file(layer):
        """Copia el archivo de perfiles dañado a <nombre>.danado-<fecha>.json."""
        path = HorizonManager.get_storage_path(layer)
        if not path or not os.path.exists(path):
            return None
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = f"{os.path.splitext(path)[0]}.danado-{stamp}.json"
        try:
            shutil.copy2(path, backup)
            return backup
        except OSError as e:
            _log(f"No se pudo respaldar {path}: {e}")
            return None

    @staticmethod
    def _write_all_profiles(layer, data):
        """Escribe el archivo JSON completo de forma atómica.

        Se escribe primero un archivo temporal en la misma carpeta y luego se
        reemplaza el original: un corte a mitad de escritura nunca deja el
        archivo de perfiles a medias.
        """
        path = HorizonManager.get_storage_path(layer)
        if not path:
            return False
        folder = os.path.dirname(path) or "."
        tmp_path = None
        try:
            fd, tmp_path = tempfile.mkstemp(
                prefix=".soiltool_", suffix=".tmp", dir=folder
            )
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, path)
            tmp_path = None
            st = os.stat(path)
            _CACHE[path] = (st.st_mtime_ns, st.st_size, data)
            return True
        except Exception as e:
            _CACHE.pop(path, None)
            _log(f"No se pudo escribir el archivo de perfiles {path}: {e}")
            return False
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    @staticmethod
    def ensure_id_field(layer):
        """Asegura que el campo de ID existe en la capa.

        El campo se crea directamente en el archivo (no en el búfer de edición):
        así no desaparece si el usuario descarta la edición de la capa.
        """
        if not layer:
            return False

        idx = layer.fields().indexOf(ID_FIELD_NAME)
        if idx == -1:
            field = QgsField(ID_FIELD_NAME, QVariant.String, "Text", 50)
            if not layer.dataProvider().addAttributes([field]):
                return False
            layer.updateFields()
        return layer.fields().indexOf(ID_FIELD_NAME) != -1

    @staticmethod
    def get_feature_id(feature, layer, auto_generate=True):
        """Obtiene o genera un ID único para la entidad."""
        if not feature or not layer:
            return None

        idx = layer.fields().indexOf(ID_FIELD_NAME)
        if idx == -1:
            if not auto_generate:
                return None
            if not HorizonManager.ensure_id_field(layer):
                return None
            idx = layer.fields().indexOf(ID_FIELD_NAME)

        if idx >= len(feature.attributes()):
            # El campo se acaba de crear: la entidad en memoria aún no lo tiene
            fresh = layer.getFeature(feature.id())
            if fresh.isValid():
                feature = fresh
        try:
            val = feature.attribute(idx)
        except KeyError:
            val = None
        if val and str(val).strip() and str(val) != "NULL":
            return str(val).strip()

        if not auto_generate:
            return None

        # Entidad nueva aún no guardada en la capa (en edición): no tiene un
        # identificador definitivo todavía
        if feature.id() < 0:
            return None

        new_id = str(uuid.uuid4())[:8]

        # Escribir el ID directamente en el archivo: si la capa está en edición
        # y el usuario descarta sus cambios, el enlace con el perfil se conserva
        idx_provider = layer.dataProvider().fields().indexOf(ID_FIELD_NAME)
        if idx_provider == -1:
            return None
        if not layer.dataProvider().changeAttributeValues(
            {feature.id(): {idx_provider: new_id}}
        ):
            return None
        if layer.isEditable():
            # Mantener coherente el búfer de edición con lo escrito
            layer.changeAttributeValue(feature.id(), idx, new_id)
        layer.triggerRepaint()

        return new_id

    @staticmethod
    def get_profile_data(feature, layer=None):
        """Recuperamos los datos del perfil desde el archivo externo."""
        if feature is None or layer is None:
            return -1, "", []

        e_id = HorizonManager.get_feature_id(feature, layer, auto_generate=False)
        if not e_id:
            return -1, "", []

        all_profiles = HorizonManager._read_all_profiles(layer)
        profile_data = all_profiles.get(e_id)

        if not profile_data:
            return -1, "", []

        try:
            desc = profile_data.get("description", "")
            prof_id = profile_data.get("profile_id", -1)
            horiz = [
                HorizonManager.horizon_from_dict(h)
                for h in profile_data.get("horizontes", [])
            ]
            return prof_id, desc, horiz
        except Exception as e:
            _log(f"Error procesando el perfil {e_id}: {e}")
            return -1, "", []

    @staticmethod
    def ids_with_profile(layer):
        """Conjunto de edafo_id que tienen al menos un horizonte guardado.

        Lee el archivo una sola vez (para listas de muchas entidades).
        """
        profiles = HorizonManager._read_all_profiles(layer)
        return {
            key
            for key, value in profiles.items()
            if isinstance(value, dict) and value.get("horizontes")
        }

    @staticmethod
    def get_profile_cells(feature, layer=None):
        """Recupera la grilla de celdas (si existe) desde el sidecar del perfil."""
        if feature is None or layer is None:
            return []

        e_id = HorizonManager.get_feature_id(feature, layer, auto_generate=False)
        if not e_id:
            return []

        all_profiles = HorizonManager._read_all_profiles(layer)
        profile_data = all_profiles.get(e_id)
        if not profile_data:
            return []

        try:
            return profile_data.get("cells", []) or []
        except Exception:
            return []

    @staticmethod
    def get_horizons(feature, layer=None):
        """Obtiene solo la lista de horizontes para una entidad."""
        if feature is None:
            return []
        _, _, horizons = HorizonManager.get_profile_data(feature, layer)
        return horizons

    # _,_, se usa cuando no se necesita una variable al momento de recuperar los datos
    # por ejemplo en esta linea
    @staticmethod
    def horizon_to_dict(horizon, h_id=None):
        """Serializa un objeto HorizonData a un diccionario JSON."""
        return {
            "id": h_id,
            "name": horizon.name,
            "top": horizon.top,
            "bottom": horizon.bottom,
            "color": horizon.color.name(),
            "texture": horizon.texture,
            "boundary_type": horizon.boundary_type,
            "folding": horizon.folding,
            "fault_type": horizon.fault_type,
            "fault_displacement": horizon.fault_displacement,
            "image_path": horizon.image_path,
            "inclination": getattr(horizon, "inclination", 0),
            # Forma manual (lápiz): desplazamientos en cm de los puntos de control
            "bottom_offsets": getattr(horizon, "bottom_offsets", None),
            "top_offsets": getattr(horizon, "top_offsets", None),
        }

    @staticmethod
    def horizon_from_dict(data):
        """Reconstruye un objeto HorizonData desde un diccionario."""
        return HorizonData(
            name=data.get("name", "Nuevo Horizonte"),
            top=float(data.get("top", 0)),
            bottom=float(data.get("bottom", 30)),
            color=QColor(data.get("color", "#8b4513")),
            texture=data.get("texture", "Loam"),
            boundary_type=data.get("boundary_type", "abrupt"),
            folding=data.get("folding", 0),
            fault_type=data.get("fault_type", "none"),
            fault_displacement=data.get("fault_displacement", 0),
            image_path=data.get(
                "image_path", data.get("png_path", data.get("svg_path", None))
            ),
            inclination=data.get("inclination", 0),
            bottom_offsets=data.get("bottom_offsets"),
            top_offsets=data.get("top_offsets"),
        )

    @staticmethod
    def save_profile_data(
        feature, layer, profile_id, description, horizontes, cells=None
    ):
        """Guardar los datos del perfil en el archivo externo vinculado por ID.

        Lanza ProfileStorageError si el archivo de perfiles existe pero está
        dañado: nunca se sobrescribe (se perderían los demás perfiles).
        """
        if feature is None or layer is None:
            return False
        if not HorizonManager.is_supported_layer(layer):
            return False

        # Leer antes de tocar la capa: si el archivo está dañado, no seguir
        all_profiles = dict(HorizonManager._read_all_profiles(layer, strict=True))

        e_id = HorizonManager.get_feature_id(feature, layer)
        if not e_id:
            return False

        # Preparar nuevos datos
        horizons_data = [
            HorizonManager.horizon_to_dict(h, h_id=i + 1)
            for i, h in enumerate(horizontes)
        ]

        try:
            p_id = int(profile_id)
        except (ValueError, TypeError):
            p_id = profile_id if profile_id else -1

        profile_cells = (
            cells if cells is not None else all_profiles.get(e_id, {}).get("cells", [])
        )

        all_profiles[e_id] = {
            "profile_id": p_id,
            "description": description if description else "",
            "horizontes": horizons_data,
            "cells": profile_cells,
            "fid_original": feature.id(),  # Referencia útil para el usuario
        }

        # Guardar todo al archivo
        return HorizonManager._write_all_profiles(layer, all_profiles)

    @staticmethod
    def add_horizon(feature, layer, horizon):
        profile_id, description, horizons = HorizonManager.get_profile_data(
            feature, layer
        )
        horizons.append(horizon)
        HorizonManager.save_profile_data(
            feature, layer, profile_id, description, horizons
        )

    @staticmethod
    def update_horizon(feature, layer, index, new_horizon):
        profile_id, description, horizons = HorizonManager.get_profile_data(
            feature, layer
        )
        if 0 <= index < len(horizons):
            horizons[index] = new_horizon
            HorizonManager.save_profile_data(
                feature, layer, profile_id, description, horizons
            )

    @staticmethod
    def remove_horizon(feature, layer, index):
        profile_id, description, horizons = HorizonManager.get_profile_data(
            feature, layer
        )
        if 0 <= index < len(horizons):
            horizons.pop(index)
            HorizonManager.save_profile_data(
                feature, layer, profile_id, description, horizons
            )

    @staticmethod
    def clear_horizons(feature, layer):
        profile_id, description, _ = HorizonManager.get_profile_data(feature, layer)
        HorizonManager.save_profile_data(feature, layer, profile_id, description, [])

    @staticmethod
    def get_horizon_at_depth(feature, depth, layer=None):
        horizons = HorizonManager.get_horizons(feature, layer)
        for horizon in horizons:
            if horizon.top <= depth < horizon.bottom:
                return horizon
        return None

    @staticmethod
    def rechain_horizons(horizons):
        if not horizons:
            return []

        # Siempre empezar desde 0 para que el primer horizonte comience en
        # superficie
        current_top = 0
        for h in horizons:
            thickness = h.bottom - h.top
            h.top = current_top
            h.bottom = current_top + thickness
            current_top = h.bottom
        return horizons

    @staticmethod
    def validate_horizons(horizons):
        if len(horizons) < 2:
            return True, ""

        for i in range(len(horizons) - 1):
            curr = horizons[i]
            nxt = horizons[i + 1]
            if abs(curr.bottom - nxt.top) > 0.01:
                return (
                    False,
                    f"Existe un solapamiento o hueco entre '{curr.name}' y "
                    f"'{nxt.name}'.",
                )

        return True, ""

    @staticmethod
    def save_layer_profile(layer, horizons):
        if layer is None:
            return False

        horizons_data = [HorizonManager.horizon_to_dict(h) for h in horizons]
        horizons_json = json.dumps(horizons_data, ensure_ascii=False)

        layer.setCustomProperty("edafo_profile_template", horizons_json)
        return True

    @staticmethod
    def get_layer_profile(layer):
        if layer is None:
            return []

        horizons_json = layer.customProperty("edafo_profile_template")
        if not horizons_json:
            return []

        try:
            horizons_data = json.loads(horizons_json)
            if isinstance(horizons_data, list):
                return [HorizonManager.horizon_from_dict(h) for h in horizons_data]
        except (json.JSONDecodeError, TypeError):
            pass

        return []
