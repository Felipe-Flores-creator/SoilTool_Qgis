# -*- coding: utf-8 -*-
"""
Panel mejorado para la gestión de horizontes de suelo con botones y lista.
"""

from qgis.PyQt.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QListWidget,
    QListWidgetItem,
    QLabel,
    QMessageBox,
    QFrame,
    QScrollArea,
    QLineEdit,
    QCheckBox,
    QTextEdit,
    QFileDialog,
    QMainWindow,
    QToolButton,
    QApplication,
    QMenu,
)
import os
from qgis.PyQt.QtGui import QColor, QIcon, QKeySequence
from qgis.PyQt.QtCore import Qt, pyqtSignal, QSize, QEvent, QObject, QTimer
from qgis.utils import iface

try:  # Qt6 (QGIS 4): QShortcut vive en QtGui
    from qgis.PyQt.QtGui import QShortcut
except ImportError:  # Qt5 (QGIS 3)
    from qgis.PyQt.QtWidgets import QShortcut

from qgis.gui import QgsMapLayerComboBox
from qgis.core import QgsMapLayerProxyModel
from .profile_canvas import EdafoCanvas
from .horizon_dialog import HorizonDialog, format_depth, preferred_depth_unit
from ..core.horizon_manager import HorizonManager, ID_FIELD_NAME, ProfileStorageError
from ..core.report_generator import ReportGenerator
from ..core.log_utils import log_exception


class ExplorerListWidget(QListWidget):
    """QListWidget personalizado que detecta cambios de visibilidad."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._last_visible = False

    def showEvent(self, event):
        """Se llama cuando el widget es mostrado (incluyendo cambio de pestaña)."""
        super().showEvent(event)
        # Llamar a actualización cuando se muestra
        self._update_if_needed()

    def _update_if_needed(self):
        """Actualiza el explorador si el widget es visible."""
        try:
            # Solo actualizar si cambió el estado de visibilidad
            is_visible = self.isVisible()
            if is_visible and not self._last_visible:
                self._last_visible = True
                panel = self._find_parent_panel()
                if panel and panel.current_layer:
                    panel.schedule_explorer_refresh()
            elif not is_visible:
                self._last_visible = False
        except Exception:
            log_exception("profile_panel.ExplorerListWidget._update_if_needed")

    def _find_parent_panel(self):
        """Busca el ProfilePanel padre."""
        parent = self.parent()
        while parent:
            if hasattr(parent, "load_explorer_features"):
                return parent
            parent = parent.parent()
        return None


class ExplorerDockEventFilter(QObject):
    """Filtro de eventos para detectar cambios en el dock del explorador."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.last_visible = False

    def eventFilter(self, obj, event):
        """Procesa eventos del dock del explorador."""
        # Detectar cambios de visibilidad
        if event.type() == QEvent.Type.Show:
            if not self.last_visible:
                self.last_visible = True
                if self.panel and hasattr(self.panel, "load_explorer_features"):
                    try:
                        if self.panel.current_layer:
                            self.panel.schedule_explorer_refresh()
                    except Exception:
                        log_exception("profile_panel.ExplorerDockEventFilter.eventFilter")
        elif event.type() == QEvent.Type.Hide:
            self.last_visible = False

        return False  # Permitir que el evento continúe procesándose


class HorizonListItem(QListWidgetItem):
    """Item de lista personalizado para mostrar horizontes."""

    def __init__(self, horizon, index, parent=None):
        super().__init__(parent)
        self.horizon = horizon
        self.index = index
        self.update_text()
        self.update_color()

    def update_text(self):
        """Actualiza el texto del item."""
        h = self.horizon
        unit = preferred_depth_unit()
        thickness = format_depth(h.bottom - h.top, unit)
        top = format_depth(h.top, unit).rsplit(" ", 1)[0]
        self.setText(
            f"{h.name} | {top} - {format_depth(h.bottom, unit)} "
            f"({thickness}) | {h.texture}"
        )

    def update_color(self):
        """Actualiza el color de fondo del item."""
        # Crear un gradiente sutil para el fondo
        color = self.horizon.color
        self.setBackground(color)
        self.setForeground(
            QColor("white") if color.lightness() < 120 else QColor("black")
        )


class ProfilePanel(QWidget):
    """Panel principal para la visualización y gestión de perfiles de suelo."""

    # Señal emitida cuando se modifican los horizontes
    horizonsChanged = pyqtSignal(list)
    # Señal para solicitar activación del seleccionador en mapa
    requestMapToolActivation = pyqtSignal()
    # Señal emitida tras guardar un perfil en disco (argumento: la capa)
    profileSaved = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_feature = None
        self.current_layer = None
        self.horizons = []
        # Estado de edición: cambios sin guardar, carga en curso (no marca
        # cambios) y "guardar en la próxima entidad que se elija en el mapa"
        self._dirty = False
        self._loading = False
        self._save_on_pick = False

        # Referencias a los docks (se asignarán desde edafo_interact.py)
        self.dock_editor = None
        self.dock_canvas = None
        self.dock_explorer = None
        self.dock_dem_profile = None
        # Referencia a la instancia principal del plugin (se asignará desde
        # edafo_interact.py)
        self.plugin_instance = None

        self.setup_ui()
        # El combo elige una capa al crearse (antes de conectar su señal)
        self.current_layer = self.layer_combo.currentLayer()
        self.update_ui()

    def setup_ui(self):
        """Configura la interfaz de usuario dividida en componentes separados."""
        # --- 1. LIENZO 2D (CANVAS) con barra de edición manual (lápiz) ---
        self.canvas = EdafoCanvas()
        self.canvas_scroll = QScrollArea()
        self.canvas_scroll.setWidgetResizable(True)
        self.canvas_scroll.setMinimumHeight(250)
        self.canvas_scroll.setWidget(self.canvas)

        self.canvas_widget = QWidget()
        canvas_layout = QVBoxLayout(self.canvas_widget)
        canvas_layout.setContentsMargins(0, 0, 0, 0)
        canvas_layout.setSpacing(2)
        canvas_layout.addWidget(self._build_shape_toolbar())
        canvas_layout.addWidget(self.canvas_scroll)
        self.canvas.shapeEdited.connect(self.on_shape_edited)

        # --- 2. EDITOR DE PERFIL (Este propio widget) ---
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        scroll_content = QWidget()
        editor_layout = QVBoxLayout(scroll_content)
        editor_layout.setContentsMargins(5, 5, 5, 5)

        # Selección de capa (está en el editor pero afecta a todo)
        layer_layout = QHBoxLayout()
        layer_label = QLabel("Capa:")
        self.layer_combo = QgsMapLayerComboBox()
        # QGIS: QgsMapLayerComboBox.setFilters() está deprecated en tu versión.
        # Para evitar warnings, solo aplicamos filtros si existe una API no-deprecated
        # (setItemTypeFilters). Si no existe, dejamos el combobox sin filtros.
        layer_types = (
            QgsMapLayerProxyModel.PolygonLayer | QgsMapLayerProxyModel.PointLayer
        )
        try:
            if hasattr(self.layer_combo, "setItemTypeFilters"):
                self.layer_combo.setItemTypeFilters(layer_types)
            # else: no llamar setFilters() para evitar DeprecationWarning
        except Exception:
            # Último recurso: sin filtros para no romper la UI.
            log_exception("profile_panel.ProfilePanel.setup_ui")

        self.layer_combo.layerChanged.connect(self.on_layer_combo_changed)
        layer_layout.addWidget(layer_label)
        layer_layout.addWidget(self.layer_combo)
        editor_layout.addLayout(layer_layout)

        # Selección en el mapa + aviso de estado (qué entidad y si hay cambios)
        select_row = QHBoxLayout()
        crosshair_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "resources", "crosshair.svg"
        )
        self.select_map_button = QPushButton()
        self.select_map_button.setIcon(QIcon(crosshair_path))
        self.select_map_button.setIconSize(QSize(16, 16))
        self.select_map_button.setToolTip(
            "Seleccionar entidad en el mapa\nActiva el seleccionador y luego haz "
            "clic en la entidad del mapa"
        )
        self.select_map_button.setFixedSize(30, 30)
        self.select_map_button.setStyleSheet("""
            QPushButton {
                background-color: #3498db;
                color: white;
                font-weight: bold;
                padding: 2px;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton:checked {
                background-color: #e74c3c;
            }
        """)
        self.select_map_button.setCheckable(True)
        self.select_map_button.clicked.connect(self.on_select_map_clicked)
        select_row.addWidget(self.select_map_button, 0, Qt.AlignmentFlag.AlignTop)

        self.status_banner = QLabel()
        self.status_banner.setWordWrap(True)
        self.status_banner.setMinimumHeight(30)
        select_row.addWidget(self.status_banner, 1)
        editor_layout.addLayout(select_row)

        # Configuración del Perfil (ID y Descripción)
        profile_config_layout = QVBoxLayout()
        profile_config_layout.setSpacing(2)

        id_layout = QHBoxLayout()
        id_layout.addWidget(QLabel("ID del Perfil:"))
        self.profile_id_edit = QLineEdit()
        self.profile_id_edit.setPlaceholderText("Ej: Calicata-01")
        self.profile_id_edit.textEdited.connect(self._on_text_edited)
        id_layout.addWidget(self.profile_id_edit)
        profile_config_layout.addLayout(id_layout)

        profile_config_layout.addWidget(QLabel("Descripción / Atributos del Suelo:"))
        self.profile_desc_edit = QTextEdit()
        self.profile_desc_edit.setPlaceholderText(
            "Notas sobre la calicata, clasificación, fecha, autor, etc."
        )
        self.profile_desc_edit.setMaximumHeight(60)
        self.profile_desc_edit.textChanged.connect(self._on_text_edited)
        profile_config_layout.addWidget(self.profile_desc_edit)

        editor_layout.addLayout(profile_config_layout)

        # Lista de horizontes y botones de reordenamiento
        list_reorder_layout = QHBoxLayout()
        self.horizon_list = QListWidget()
        self.horizon_list.setMinimumHeight(150)
        self.horizon_list.itemDoubleClicked.connect(self.edit_selected_horizon)
        self.horizon_list.itemSelectionChanged.connect(self.on_selection_changed)
        list_reorder_layout.addWidget(self.horizon_list)

        reorder_btn_layout = QVBoxLayout()
        self.up_button = QPushButton("↑")
        self.up_button.setFixedSize(30, 28)
        self.up_button.setToolTip("Subir el horizonte seleccionado")
        self.up_button.clicked.connect(self.move_selected_up)
        self.down_button = QPushButton("↓")
        self.down_button.setFixedSize(30, 28)
        self.down_button.setToolTip("Bajar el horizonte seleccionado")
        self.down_button.clicked.connect(self.move_selected_down)
        reorder_btn_layout.addWidget(self.up_button)
        reorder_btn_layout.addWidget(self.down_button)
        reorder_btn_layout.addStretch()
        list_reorder_layout.addLayout(reorder_btn_layout)
        editor_layout.addLayout(list_reorder_layout)

        horiz_actions_layout = QHBoxLayout()
        self.add_button = QPushButton("＋ Añadir")
        self.add_button.setFixedHeight(31)
        self.add_button.setToolTip("Añade un horizonte debajo del último")
        self.add_button.clicked.connect(self.add_horizon)
        self.edit_button = QPushButton("Editar")
        self.edit_button.setFixedHeight(31)
        self.edit_button.setToolTip("Edita el horizonte seleccionado (o doble clic)")
        self.edit_button.clicked.connect(self.edit_selected_horizon)
        self.delete_button = QPushButton("Eliminar")
        self.delete_button.setFixedHeight(31)
        self.delete_button.clicked.connect(self.delete_selected_horizon)
        self.clear_button = QPushButton("Limpiar")
        self.clear_button.setFixedHeight(31)
        self.clear_button.setToolTip("Quita todos los horizontes del perfil")
        self.clear_button.clicked.connect(self.clear_all_horizons)

        horiz_actions_layout.addWidget(self.add_button)
        horiz_actions_layout.addWidget(self.edit_button)
        horiz_actions_layout.addWidget(self.delete_button)
        horiz_actions_layout.addWidget(self.clear_button)
        editor_layout.addLayout(horiz_actions_layout)

        self.depth_label = QLabel("Profundidad total: 0 cm")
        self.depth_label.setStyleSheet("color: gray; font-style: italic;")
        editor_layout.addWidget(self.depth_label)

        # Un único par de acciones: Guardar cambios / Descartar cambios
        save_row = QHBoxLayout()
        self.save_profile_button = QPushButton("💾 Guardar cambios")
        self.save_profile_button.setFixedHeight(34)
        self.save_profile_button.setToolTip(
            "Guarda el perfil (horizontes, ID y descripción) en la entidad (Ctrl+S)"
        )
        self.save_profile_button.setStyleSheet("""
            QPushButton {
                background-color: #27ae60;
                color: white;
                font-weight: bold;
                padding: 2px 10px;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #2ecc71;
            }
            QPushButton:disabled {
                background-color: #bdc3c7;
                color: #f4f6f6;
            }
        """)
        self.save_profile_button.clicked.connect(self.save_current_profile)

        self.discard_button = QPushButton("↶ Descartar")
        self.discard_button.setFixedHeight(34)
        self.discard_button.setToolTip(
            "Deshace todos los cambios y vuelve a la última versión guardada"
        )
        self.discard_button.clicked.connect(self.discard_changes)
        save_row.addWidget(self.save_profile_button, 3)
        save_row.addWidget(self.discard_button, 2)
        editor_layout.addLayout(save_row)

        shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Save), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.save_current_profile)

        # Acciones secundarias: exportación y plantilla de capa
        export_layout = QHBoxLayout()
        self.export_img_button = QPushButton("Exportar PNG")
        self.export_img_button.setFixedHeight(31)
        self.export_img_button.setToolTip("Exporta el perfil actual como imagen PNG")
        self.export_img_button.clicked.connect(self.export_profile_image)

        self.pdf_report_button = QPushButton("Informe PDF")
        self.pdf_report_button.setFixedHeight(31)
        self.pdf_report_button.setToolTip(
            "Genera un informe PDF con todos los perfiles de la capa"
        )
        self.pdf_report_button.clicked.connect(self.generate_layer_pdf_report)

        self.template_button = QToolButton()
        self.template_button.setText("Plantilla ▾")
        self.template_button.setFixedHeight(31)
        self.template_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        self.template_button.setToolTip(
            "Reutiliza la misma secuencia de horizontes en varias entidades"
        )
        template_menu = QMenu(self.template_button)
        self.save_template_action = template_menu.addAction(
            "Guardar estos horizontes como plantilla de la capa"
        )
        self.save_template_action.triggered.connect(self.save_layer_template)
        self.apply_template_action = template_menu.addAction(
            "Cargar la plantilla de la capa en este perfil"
        )
        self.apply_template_action.triggered.connect(self.apply_layer_template)
        self.template_button.setMenu(template_menu)

        export_layout.addWidget(self.export_img_button)
        export_layout.addWidget(self.pdf_report_button)
        export_layout.addWidget(self.template_button)
        editor_layout.addLayout(export_layout)

        # Opciones de dibujo y edición
        self.show_fault_check = QCheckBox("Visualizar Plano de Falla (Rojo)")
        self.show_fault_check.toggled.connect(self.on_show_fault_toggled)

        self.auto_chain_check = QCheckBox("Auto-encadenar profundidades")
        self.auto_chain_check.setChecked(True)
        self.auto_chain_check.setToolTip(
            "Ajusta automáticamente las profundidades para que no haya huecos ni "
            "solapamientos."
        )

        editor_layout.addWidget(self.show_fault_check)
        editor_layout.addWidget(self.auto_chain_check)

        hint = QLabel(
            "Paneles (Lienzo 2D, Explorador, Perfil topográfico): íconos de la "
            "barra de herramientas SoilTool."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8d6e63; font-size: 10px;")
        editor_layout.addWidget(hint)
        editor_layout.addStretch()

        self.scroll_area.setWidget(scroll_content)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self.scroll_area)

        # --- 3. EXPLORADOR DE ENTIDADES ---
        self.explorer_widget = QWidget()
        explorer_layout = QVBoxLayout()
        explorer_layout.setContentsMargins(5, 5, 5, 5)

        explorer_layout.addWidget(QLabel("Explorar todas las entidades de la capa:"))

        # Búsqueda y filtros
        filter_layout = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Buscar por ID o atributos...")
        self.search_edit.textChanged.connect(self.filter_explorer)
        filter_layout.addWidget(self.search_edit)

        self.profile_only_check = QCheckBox("Solo con perfil")
        self.profile_only_check.stateChanged.connect(self.filter_explorer)
        filter_layout.addWidget(self.profile_only_check)
        explorer_layout.addLayout(filter_layout)

        # Lista de entidades
        self.explorer_list = ExplorerListWidget()
        self.explorer_list.itemDoubleClicked.connect(
            self.on_explorer_item_double_clicked
        )
        explorer_layout.addWidget(self.explorer_list)

        self.refresh_explorer_btn = QPushButton("Actualizar Lista")
        self.refresh_explorer_btn.setFixedHeight(28)
        self.refresh_explorer_btn.clicked.connect(self.load_explorer_features)
        explorer_layout.addWidget(self.refresh_explorer_btn)

        self.explorer_widget.setLayout(explorer_layout)

    def on_selection_changed(self):
        """Maneja el cambio de selección en la lista."""
        selected_indices = [
            self.horizon_list.row(i) for i in self.horizon_list.selectedItems()
        ]
        has_selection = len(selected_indices) > 0
        self.edit_button.setEnabled(has_selection)
        self.delete_button.setEnabled(has_selection)

        # Habilitar botones de reordenamiento
        if has_selection:
            index = selected_indices[0]
            self.up_button.setEnabled(index > 0)
            self.down_button.setEnabled(index < self.horizon_list.count() - 1)
        else:
            self.up_button.setEnabled(False)
            self.down_button.setEnabled(False)

    def on_select_map_clicked(self, checked):
        """
        Maneja el click en el botón de selección en mapa.
        Activa o desactiva la herramienta de mapa para seleccionar entidades.
        Solo selecciona polígonos o puntos - NO abre el panel de perfil topográfico.
        """
        if checked:
            # Activar la herramienta de mapa
            if self.plugin_instance:
                self.plugin_instance.activate_map_tool()
            else:
                # Si no hay referencia al plugin, intentar usar iface directamente
                # Esto es un fallback por si el botón se usa sin la integración completa
                try:
                    from qgis.utils import iface
                    from ..core.map_tool import SoilMapTool

                    map_tool = SoilMapTool(iface.mapCanvas())
                    map_tool.featureSelected.connect(self._on_feature_selected)
                    iface.mapCanvas().setMapTool(map_tool)
                except Exception as e:
                    QMessageBox.warning(
                        self,
                        "Error",
                        f"No se pudo activar el seleccionador: {str(e)}",
                    )
                    self.select_map_button.setChecked(False)
        else:
            # Desactivar la herramienta de mapa
            if self.plugin_instance:
                self.plugin_instance.deactivate_map_tool()

    def _on_feature_selected(self, data):
        """
        Slot para manejar la selección de una entidad desde la herramienta de mapa.
        Este método se usa cuando el botón de selección se usa sin la
        integración completa.
        """
        feature = data["feature"]
        layer = data["layer"]
        self.set_feature(feature, layer)

    # ------------------------------------------------------------------
    # Edición manual de forma (lápiz) en el Lienzo 2D
    # ------------------------------------------------------------------
    def _build_shape_toolbar(self):
        """Barra sobre el Lienzo 2D: lápiz, deshacer, restablecer y ayuda."""
        bar = QWidget()
        bar.setStyleSheet(
            "QWidget#shapeBar { background: #efebe9;"
            " border-bottom: 1px solid #d7ccc8; }"
            "QToolButton { padding: 3px 6px; border-radius: 3px; }"
            "QToolButton:checked { background: #ffcc80; border: 1px solid #ef6c00; }"
        )
        bar.setObjectName("shapeBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)

        res_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "resources")
        self.shape_edit_button = QToolButton()
        self.shape_edit_button.setIcon(QIcon(os.path.join(res_dir, "pencil.svg")))
        self.shape_edit_button.setIconSize(QSize(18, 18))
        self.shape_edit_button.setCheckable(True)
        self.shape_edit_button.setToolTip(
            "Editar forma de los horizontes (lápiz)\n"
            "• Arrastra un punto para estirar el límite\n"
            "• Shift + arrastrar: mueve el límite completo\n"
            "• Doble clic en un punto: lo restablece"
        )
        self.shape_edit_button.toggled.connect(self.on_shape_edit_toggled)

        self.shape_undo_button = QToolButton()
        self.shape_undo_button.setText("↶ Deshacer")
        self.shape_undo_button.setToolTip("Deshace la última edición de forma")
        self.shape_undo_button.clicked.connect(self.canvas.undo_shape)

        self.shape_reset_button = QToolButton()
        self.shape_reset_button.setText("Restablecer forma")
        self.shape_reset_button.setToolTip(
            "Quita todas las formas manuales y vuelve a la forma automática"
        )
        self.shape_reset_button.clicked.connect(self.canvas.reset_shapes)

        self.shape_hint_label = QLabel(
            "Arrastra los puntos · Shift: límite completo · Doble clic: restablecer"
        )
        self.shape_hint_label.setStyleSheet("color: #6d4c41; font-size: 10px;")
        self.shape_hint_label.setVisible(False)

        lay.addWidget(self.shape_edit_button)
        lay.addWidget(self.shape_undo_button)
        lay.addWidget(self.shape_reset_button)
        lay.addWidget(self.shape_hint_label, 1)
        self._update_shape_buttons()
        return bar

    def on_shape_edit_toggled(self, checked):
        self.canvas.set_edit_mode(checked)
        self.shape_hint_label.setVisible(checked)
        self._update_shape_buttons()

    def on_shape_edited(self):
        """La forma cambió con el lápiz: marcar cambios sin guardar."""
        self._set_unsaved(True)
        self._update_shape_buttons()
        self.horizonsChanged.emit(self.horizons)

    def _update_shape_buttons(self):
        has_horizons = bool(self.canvas.horizons)
        self.shape_edit_button.setEnabled(has_horizons)
        self.shape_undo_button.setEnabled(has_horizons and self.canvas.can_undo())
        self.shape_reset_button.setEnabled(has_horizons and self.canvas.has_shapes())
        if not has_horizons and self.shape_edit_button.isChecked():
            self.shape_edit_button.setChecked(False)

    def _set_unsaved(self, unsaved):
        """Marca (o limpia) los cambios sin guardar y actualiza botones y aviso."""
        self._dirty = bool(unsaved)
        if not unsaved:
            self._save_on_pick = False
        self._refresh_save_state()

    def set_feature(self, feature, layer):
        """
        Establece el feature actual y carga sus horizontes desde el disco.

        Args:
            feature: QgsFeature de QGIS
            layer: QgsVectorLayer donde está el feature
        """
        if feature and layer:
            # Asegurar que el objeto feature tenga acceso a todos los
            # campos actuales de la capa
            feature.setFields(layer.fields())

        self.current_layer = layer

        # Sincronizar el combo de capas si es necesario
        if layer and self.layer_combo.currentLayer() != layer:
            self.layer_combo.blockSignals(True)
            self.layer_combo.setLayer(layer)
            self.layer_combo.blockSignals(False)

        self._loading = True
        try:
            if feature and feature.isValid():
                # Re-cargar el feature FRESCO desde la capa para que los atributos
                # reflejen lo guardado (no la copia en memoria del evento)
                fresh_feature = layer.getFeature(feature.id())
                self.current_feature = (
                    fresh_feature if fresh_feature.isValid() else feature
                )
                profile_id, description, self.horizons = HorizonManager.get_profile_data(
                    self.current_feature, layer
                )
                self.profile_id_edit.setText(str(profile_id) if profile_id != -1 else "")
                self.profile_desc_edit.setPlainText(description)
            else:
                self.current_feature = None
                self.horizons = []
                self.profile_id_edit.setText("")
                self.profile_desc_edit.setPlainText("")
        finally:
            self._loading = False

        self._set_unsaved(False)
        self.update_ui()
        self.horizonsChanged.emit(self.horizons)

    def _on_text_edited(self, *args):
        """ID o descripción editados por el usuario (no al cargar un perfil)."""
        if not self._loading and not self._dirty:
            self._set_unsaved(True)

    def _changed(self):
        """Tras cualquier cambio en los horizontes: refrescar todo y avisar."""
        self._dirty = True
        self.update_ui()
        self.horizonsChanged.emit(self.horizons)

    def _refresh_save_state(self):
        """Botones Guardar / Descartar y aviso de estado según la situación."""
        if not hasattr(self, "save_profile_button"):
            return
        has_feature = self.current_feature is not None
        fid = self.current_feature.id() if has_feature else None
        dirty = self._dirty

        self.save_profile_button.setEnabled(dirty or self._save_on_pick)
        self.discard_button.setEnabled(dirty or self._save_on_pick)
        if dirty and not has_feature:
            self.save_profile_button.setText("💾 Guardar en una entidad…")
        else:
            self.save_profile_button.setText("💾 Guardar cambios")

        # (texto, fondo, borde, color de texto)
        info = ("#ecf0f1", "#bdc3c7", "#2c3e50")
        warn = ("#fff3cd", "#f0ad4e", "#7a4f01")
        ok = ("#e8f8f0", "#27ae60", "#1e6b40")
        action = ("#e3f2fd", "#1e88e5", "#0d47a1")
        if self._save_on_pick:
            text, style = (
                "👆 Haz clic en el mapa sobre la entidad donde guardar este perfil.",
                action,
            )
        elif self.current_layer is None:
            text, style = "Elige una capa de puntos o polígonos.", info
        elif not HorizonManager.is_supported_layer(self.current_layer):
            text, style = (
                "Esta capa no es un archivo (temporal, base de datos o web): "
                "expórtala a GeoPackage o Shapefile para guardar perfiles.",
                warn,
            )
        elif not has_feature and dirty:
            text, style = (
                "● Borrador sin entidad. Pulsa «Guardar» y elige la entidad en el mapa.",
                warn,
            )
        elif not has_feature:
            text, style = (
                "Selecciona una entidad en el mapa (botón azul) o en el Explorador.",
                info,
            )
        elif dirty:
            text, style = f"● Entidad {fid}: cambios sin guardar.", warn
        elif self.horizons:
            text, style = f"✓ Entidad {fid}: perfil guardado.", ok
        else:
            text, style = (
                f"Entidad {fid} sin perfil. Pulsa «＋ Añadir» para crear el primer "
                "horizonte.",
                info,
            )
        bg, border, fg = style
        self.status_banner.setText(text)
        self.status_banner.setStyleSheet(
            f"QLabel {{ background: {bg}; border: 1px solid {border}; color: {fg};"
            " border-radius: 4px; padding: 4px 6px; font-weight: bold; }"
        )

    def _notify(self, text, success=True):
        """Aviso breve en la barra de mensajes de QGIS (no bloquea)."""
        try:
            bar = iface.messageBar() if iface else None
            if bar is None:
                return
            if success:
                bar.pushSuccess("SoilTool", text)
            else:
                bar.pushWarning("SoilTool", text)
        except Exception:
            log_exception("profile_panel.ProfilePanel._notify")

    def _resolve_unsaved(self, feature=None, layer=None):
        """Pregunta qué hacer con los cambios sin guardar.

        Devuelve True si se puede continuar (cambios guardados o descartados) y
        False si el usuario canceló o si el caso ya quedó resuelto aquí.
        """
        if not self._dirty:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Cambios sin guardar")
        save_btn = None
        if self.current_feature is None:
            if feature is not None:
                box.setText("Tienes un perfil sin guardar que aún no pertenece a ninguna entidad.")
                box.setInformativeText("¿Quieres guardarlo en la entidad que acabas de elegir?")
                save_btn = box.addButton(
                    "Guardar en esta entidad", QMessageBox.ButtonRole.AcceptRole
                )
            else:
                box.setText("Tienes un perfil sin guardar.")
                box.setInformativeText("Si continúas, se perderá.")
        else:
            box.setText(
                f"El perfil de la entidad {self.current_feature.id()} tiene cambios "
                "sin guardar."
            )
            box.setInformativeText("¿Quieres guardarlos antes de continuar?")
            save_btn = box.addButton("Guardar", QMessageBox.ButtonRole.AcceptRole)
        discard_btn = box.addButton(
            "Descartar cambios", QMessageBox.ButtonRole.DestructiveRole
        )
        cancel_btn = box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save_btn or cancel_btn)
        box.exec()
        clicked = box.clickedButton()
        if save_btn is not None and clicked is save_btn:
            if self.current_feature is None:
                self._assign_draft_and_save(feature, layer)
                return False
            return self.save_current_profile()
        if clicked is discard_btn:
            self._set_unsaved(False)
            return True
        return False

    def request_feature(self, feature, layer):
        """Entidad elegida en el mapa o en el Explorador.

        Protege los cambios sin guardar y, si se pulsó «Guardar» sin entidad,
        guarda el borrador en la entidad elegida.
        """
        if feature is None or layer is None:
            return
        if self._save_on_pick:
            self._assign_draft_and_save(feature, layer)
            return
        same = (
            self.current_feature is not None
            and self.current_layer is layer
            and self.current_feature.id() == feature.id()
        )
        if same and self._dirty:
            return  # misma entidad: conservar lo que se está editando
        if not same and not self._resolve_unsaved(feature, layer):
            return
        self.set_feature(feature, layer)

    def _assign_draft_and_save(self, feature, layer):
        """Guarda el perfil en edición (sin entidad) en la entidad elegida."""
        self._save_on_pick = False
        feature.setFields(layer.fields())
        fresh = layer.getFeature(feature.id())
        target = fresh if fresh.isValid() else feature
        _, _, existing = HorizonManager.get_profile_data(target, layer)
        if existing:
            reply = QMessageBox.question(
                self,
                "Reemplazar perfil",
                f"La entidad {target.id()} ya tiene un perfil con {len(existing)} "
                "horizonte(s).\n¿Quieres reemplazarlo por el que estás editando?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self._refresh_save_state()
                return
        self.current_layer = layer
        self.current_feature = target
        if self.layer_combo.currentLayer() != layer:
            self.layer_combo.blockSignals(True)
            self.layer_combo.setLayer(layer)
            self.layer_combo.blockSignals(False)
        self.save_current_profile()

    def discard_changes(self):
        """Vuelve a la última versión guardada (o vacía el borrador)."""
        if self._save_on_pick and not self._dirty:
            self._set_unsaved(False)
            return
        if not self._dirty:
            return
        reply = QMessageBox.question(
            self,
            "Descartar cambios",
            "¿Descartar todos los cambios y volver a la última versión guardada?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if self.current_feature is not None and self.current_layer is not None:
            self.set_feature(self.current_feature, self.current_layer)
        else:
            self._loading = True
            try:
                self.horizons = []
                self.profile_id_edit.setText("")
                self.profile_desc_edit.setPlainText("")
            finally:
                self._loading = False
            self._set_unsaved(False)
            self.update_ui()
        self.horizonsChanged.emit(self.horizons)

    def on_show_fault_toggled(self, checked):
        """Maneja el cambio en el checkbox de visualización de falla."""
        self.canvas.show_fault_line = checked
        self.canvas.update()

    def on_canvas_visibility_changed(self, visible):
        """El Lienzo 2D se mostró u ocultó (desde su ícono o su pestaña)."""
        # Diferir la tabificación al siguiente ciclo del event loop para evitar
        # access violation al llamar tabifyDockWidget durante hideChildren de Qt
        QTimer.singleShot(0, self._refresh_tabified_docks)

    def on_explorer_visibility_changed(self, visible):
        """El Explorador se mostró u ocultó: refrescar su lista al mostrarse."""
        QTimer.singleShot(0, self._refresh_tabified_docks)
        if visible:
            self.schedule_explorer_refresh()

    def _refresh_tabified_docks(self):
        """Tabifica editor, canvas y explorador sólo cuando corresponde."""
        try:
            if not self.dock_editor:
                return

            # Buscar explícitamente una QMainWindow en la jerarquía de padres
            main_window = self.dock_editor.window()
            if not isinstance(main_window, QMainWindow):
                return

            visible_docks = []
            if self.dock_canvas and self.dock_canvas.isVisible():
                visible_docks.append(self.dock_canvas)
            if self.dock_explorer and self.dock_explorer.isVisible():
                visible_docks.append(self.dock_explorer)

            if len(visible_docks) >= 2:
                # Tabificar sólo los docks que aún no están en el grupo del editor.
                # tabifyDockWidget emite visibilityChanged, que vuelve a llamar a este
                # método: sin esta comprobación se produce un bucle infinito (Qt6).
                tabbed = main_window.tabifiedDockWidgets(self.dock_editor)
                for dock in visible_docks:
                    if dock not in tabbed:
                        main_window.tabifyDockWidget(self.dock_editor, dock)
        except Exception:
            # Captura defensiva: si Qt ya destruyó algún widget, no crashear
            log_exception("profile_panel.ProfilePanel._refresh_tabified_docks")

    def update_ui(self):
        """Actualiza toda la interfaz con los horizontes actuales."""
        # Actualizar canvas
        self.canvas.set_data(self.horizons)

        # Actualizar lista
        self.horizon_list.clear()
        for i, horizon in enumerate(self.horizons):
            item = HorizonListItem(horizon, i)
            self.horizon_list.addItem(item)

        # Actualizar profundidad total
        if self.horizons:
            max_depth = max(h.bottom for h in self.horizons)
            if max_depth >= 100:
                self.depth_label.setText(
                    f"Profundidad total: {max_depth / 100:.2f} m ({max_depth:g} cm)"
                )
            else:
                self.depth_label.setText(f"Profundidad total: {max_depth:.1f} cm")
        else:
            self.depth_label.setText("Profundidad total: 0 cm")

        # Actualizar estado de botones
        has_horizons = len(self.horizons) > 0
        self.add_button.setEnabled(True)  # también sin entidad (borrador)
        self.clear_button.setEnabled(has_horizons)
        self.edit_button.setEnabled(False)
        self.delete_button.setEnabled(False)
        self.up_button.setEnabled(False)
        self.down_button.setEnabled(False)
        self.save_template_action.setEnabled(
            has_horizons and self.layer_combo.currentLayer() is not None
        )
        self.apply_template_action.setEnabled(self.layer_combo.currentLayer() is not None)
        self.export_img_button.setEnabled(has_horizons)
        self.pdf_report_button.setEnabled(self.current_layer is not None)
        self._update_shape_buttons()
        self._refresh_save_state()

    def add_horizon(self):
        """Abre el diálogo para añadir un nuevo horizonte."""
        # Sugerir profundidad basada en el último horizonte
        default_top = 0
        default_bottom = 30
        if self.horizons:
            last_horizon = self.horizons[-1]
            default_top = last_horizon.bottom
            default_bottom = default_top + 30

        dialog = HorizonDialog(self)
        # Los valores están en cm; el diálogo puede estar abierto en metros
        dialog.set_depths_cm(default_top, default_bottom)

        if dialog.exec() == HorizonDialog.DialogCode.Accepted:
            new_horizon = dialog.get_horizon()

            # Si auto-encadenar está activo, ajustamos el nuevo horizonte
            if self.auto_chain_check.isChecked() and self.horizons:
                new_horizon.top = self.horizons[-1].bottom
                # Espesor en cm (no los valores en pantalla, que pueden estar en m)
                new_horizon.bottom = new_horizon.top + dialog.thickness_cm()

            is_valid, error_msg = HorizonManager.validate_horizons(
                self.horizons + [new_horizon]
            )
            if not is_valid and not self.auto_chain_check.isChecked():
                QMessageBox.warning(self, "Error de validación", error_msg)
                return

            self.horizons.append(new_horizon)
            if self.auto_chain_check.isChecked():
                self.horizons = HorizonManager.rechain_horizons(self.horizons)

            self._changed()
            self.horizon_list.setCurrentRow(len(self.horizons) - 1)

    def edit_selected_horizon(self):
        """Edita el horizonte seleccionado en la lista."""
        selected_items = self.horizon_list.selectedItems()
        if not selected_items:
            return

        index = selected_items[0].index
        dialog = HorizonDialog(self, self.horizons[index])

        if dialog.exec() == HorizonDialog.DialogCode.Accepted:
            new_horizon = dialog.get_horizon()
            new_horizon.copy_shape_from(self.horizons[index])
            self.horizons[index] = new_horizon

            if self.auto_chain_check.isChecked():
                self.horizons = HorizonManager.rechain_horizons(self.horizons)
            else:
                is_valid, error_msg = HorizonManager.validate_horizons(self.horizons)
                if not is_valid:
                    QMessageBox.warning(self, "Error de validación", error_msg)

            self._changed()
            self.horizon_list.setCurrentRow(index)

    def delete_selected_horizon(self):
        """Elimina el horizonte seleccionado."""
        selected_items = self.horizon_list.selectedItems()
        if not selected_items:
            return

        index = selected_items[0].index
        reply = QMessageBox.question(
            self,
            "Confirmar eliminación",
            f"¿Eliminar el horizonte '{self.horizons[index].name}'?\n"
            "(Puedes recuperarlo con «Descartar» mientras no guardes.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.horizons.pop(index)
            if self.auto_chain_check.isChecked():
                self.horizons = HorizonManager.rechain_horizons(self.horizons)
            self._changed()

    def clear_all_horizons(self):
        """Elimina todos los horizontes del perfil en edición."""
        if not self.horizons:
            return

        reply = QMessageBox.question(
            self,
            "Confirmar eliminación",
            "¿Quitar TODOS los horizontes del perfil?\n"
            "(Puedes recuperarlos con «Descartar» mientras no guardes.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.horizons = []
            self._changed()

    def move_selected_up(self):
        """Mueve el horizonte seleccionado una posición hacia arriba."""
        index = self.horizon_list.currentRow()
        if index > 0:
            self.horizons[index], self.horizons[index - 1] = (
                self.horizons[index - 1],
                self.horizons[index],
            )
            if self.auto_chain_check.isChecked():
                self.horizons = HorizonManager.rechain_horizons(self.horizons)
            self._changed()
            self.horizon_list.setCurrentRow(index - 1)

    def move_selected_down(self):
        """Mueve el horizonte seleccionado una posición hacia abajo."""
        index = self.horizon_list.currentRow()
        if 0 <= index < len(self.horizons) - 1:
            self.horizons[index], self.horizons[index + 1] = (
                self.horizons[index + 1],
                self.horizons[index],
            )
            if self.auto_chain_check.isChecked():
                self.horizons = HorizonManager.rechain_horizons(self.horizons)
            self._changed()
            self.horizon_list.setCurrentRow(index + 1)

    def save_layer_template(self):
        """Guarda los horizontes actuales como plantilla de la capa."""
        layer = self.layer_combo.currentLayer()
        if not layer:
            QMessageBox.warning(self, "Plantilla", "Debe seleccionar una capa.")
            return
        HorizonManager.save_layer_profile(layer, self.horizons)
        self._notify(
            f"Plantilla de {len(self.horizons)} horizonte(s) guardada para la capa "
            f"«{layer.name()}»."
        )

    def apply_layer_template(self):
        """Carga la plantilla de la capa en el perfil en edición (sin guardar)."""
        layer = self.current_layer or self.layer_combo.currentLayer()
        template_horizons = HorizonManager.get_layer_profile(layer)
        if not template_horizons:
            QMessageBox.information(
                self,
                "Sin plantilla",
                "Esta capa aún no tiene plantilla. Crea los horizontes y usa "
                "«Plantilla ▾ → Guardar estos horizontes como plantilla».",
            )
            return
        if self.horizons:
            reply = QMessageBox.question(
                self,
                "Cargar plantilla",
                "La plantilla reemplazará los horizontes que ves ahora. ¿Continuar?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self.horizons = template_horizons
        self._changed()

    def save_current_profile(self):
        """Guarda el perfil en la entidad seleccionada.

        Sin entidad seleccionada, activa la selección en el mapa y guarda en la
        entidad en la que se haga clic. Devuelve True si quedó guardado.
        """
        if not self._dirty and not self._save_on_pick:
            return True
        if not self.current_feature or not self.current_layer:
            if self._save_on_pick:
                return False
            self._save_on_pick = True
            self._refresh_save_state()
            if self.plugin_instance:
                self.plugin_instance.activate_map_tool()
            return False

        if not HorizonManager.is_supported_layer(self.current_layer):
            QMessageBox.warning(
                self,
                "Capa no compatible",
                f"La capa «{self.current_layer.name()}» no es un archivo en disco "
                "(capa temporal, base de datos o servicio web).\n\n"
                "SoilTool guarda los perfiles junto al archivo de la capa: "
                "expórtala a GeoPackage o Shapefile (clic derecho → Exportar) y "
                "trabaja sobre esa copia.",
            )
            return False

        if self.current_feature.id() < 0:
            QMessageBox.warning(
                self,
                "Entidad sin guardar",
                "Esta entidad es nueva y aún no se ha guardado en la capa.\n"
                "Guarda la edición de la capa (lápiz amarillo de QGIS) y vuelve "
                "a pulsar «Guardar cambios».",
            )
            return False

        profile_id = self.profile_id_edit.text().strip()
        description = self.profile_desc_edit.toPlainText().strip()

        try:
            success = HorizonManager.save_profile_data(
                self.current_feature,
                self.current_layer,
                profile_id,
                description,
                self.horizons,
            )
        except ProfileStorageError:
            backup = HorizonManager.backup_damaged_file(self.current_layer)
            QMessageBox.critical(
                self,
                "Archivo de perfiles dañado",
                "El archivo de perfiles de esta capa no se puede leer (puede estar "
                "dañado o abierto por otro programa), así que NO se guardó nada "
                "para no perder los demás perfiles.\n\n"
                f"Archivo: {HorizonManager.get_storage_path(self.current_layer)}\n"
                + (f"Copia de respaldo: {backup}\n" if backup else "")
                + "\nTus cambios siguen en el editor: no cierres QGIS sin "
                "revisar el archivo.",
            )
            return False

        if not success:
            QMessageBox.critical(
                self,
                "Error",
                "No se pudo guardar el perfil. Verifique que la carpeta de la capa "
                "permita escritura y que el archivo de la capa no esté abierto en "
                "otro programa. (Detalle en el registro de mensajes, pestaña "
                "SoilTool.)",
            )
            return False

        # Re-cargar el feature fresco para sincronizar el estado interno
        fresh = self.current_layer.getFeature(self.current_feature.id())
        if fresh.isValid():
            self.current_feature = fresh

        self._set_unsaved(False)
        self.update_ui()
        self.schedule_explorer_refresh()
        self.horizonsChanged.emit(self.horizons)
        self.profileSaved.emit(self.current_layer)
        self._notify(f"Perfil guardado en la entidad {self.current_feature.id()}.")
        return True

    def on_layer_combo_changed(self, layer):
        """Maneja el cambio de capa en el combo box."""
        if layer is self.current_layer:
            return
        if self.current_feature is not None and not self._resolve_unsaved():
            # Cancelado: volver a la capa anterior
            self.layer_combo.blockSignals(True)
            self.layer_combo.setLayer(self.current_layer)
            self.layer_combo.blockSignals(False)
            return

        self.current_layer = layer
        if self.current_feature is not None:
            # Sin entidad seleccionada en la nueva capa: interfaz vacía
            self.current_feature = None
            self._loading = True
            try:
                self.horizons = []
                self.profile_id_edit.setText("")
                self.profile_desc_edit.setPlainText("")
            finally:
                self._loading = False
            self._set_unsaved(False)
        # (Un borrador sin entidad se conserva al cambiar de capa)
        self.update_ui()
        self.horizonsChanged.emit(self.horizons)
        # (El campo edafo_id se crea recién al guardar el primer perfil: elegir
        # una capa no modifica su archivo)
        self.schedule_explorer_refresh()

    def schedule_explorer_refresh(self):
        """Agrupa en una sola recarga los avisos de mostrar / guardar / cambiar."""
        if not hasattr(self, "_explorer_timer"):
            self._explorer_timer = QTimer(self)
            self._explorer_timer.setSingleShot(True)
            self._explorer_timer.setInterval(0)
            self._explorer_timer.timeout.connect(self._refresh_explorer_if_visible)
        self._explorer_timer.start()

    def _refresh_explorer_if_visible(self):
        if self.dock_explorer is not None and self.dock_explorer.isHidden():
            return  # se recargará al mostrarse
        self.load_explorer_features()

    def load_explorer_features(self):
        """Carga todas las entidades de la capa en el explorador."""
        self.explorer_list.clear()
        if not self.current_layer:
            return

        # El archivo de perfiles se lee una sola vez para toda la lista
        with_profile = HorizonManager.ids_with_profile(self.current_layer)
        id_idx = self.current_layer.fields().indexOf(ID_FIELD_NAME)
        features = self.current_layer.getFeatures()

        for feature in features:
            fid = feature.id()
            e_id = feature.attribute(id_idx) if id_idx != -1 else None
            has_profile = bool(e_id) and str(e_id).strip() in with_profile

            # Crear item de lista
            # Intentar buscar un nombre descriptivo en los atributos
            display_name = f"FID: {fid}"
            for attr in ["name", "nombre", "id", "label"]:
                idx = feature.fields().indexOf(attr)
                if idx != -1:
                    val = feature.attribute(idx)
                    if val:
                        display_name = f"{val} ({fid})"
                        break

            item = QListWidgetItem(display_name)
            item.setData(Qt.ItemDataRole.UserRole, fid)

            if has_profile:
                item.setIcon(QIcon())  # Podríamos añadir un icono de perfil
                item.setBackground(QColor("#e8f8f5"))
                item.setToolTip("Esta entidad tiene un perfil guardado.")

            self.explorer_list.addItem(item)

        self.filter_explorer()

    def filter_explorer(self):
        """Filtra la lista del explorador basada en la búsqueda y el checkbox."""
        search_text = self.search_edit.text().lower()
        only_with_profile = self.profile_only_check.isChecked()

        for i in range(self.explorer_list.count()):
            item = self.explorer_list.item(i)
            text = item.text().lower()
            has_profile = item.background().color().name() == "#e8f8f5"

            # Condición de visibilidad
            visible = True
            if search_text and search_text not in text:
                visible = False
            if only_with_profile and not has_profile:
                visible = False

            item.setHidden(not visible)

    def on_explorer_item_double_clicked(self, item):
        """Carga la entidad seleccionada desde el explorador."""
        fid = item.data(Qt.ItemDataRole.UserRole)
        if not self.current_layer:
            return

        feature = self.current_layer.getFeature(fid)
        if feature.isValid():
            if self.dock_editor:
                self.dock_editor.raise_()
            self.request_feature(feature, self.current_layer)
            if iface:
                iface.mapCanvas().flashFeatureIds(self.current_layer, [feature.id()])
                    # Opcional: centrar mapa
                    # iface.mapCanvas().setExtent(feature.geometry().boundingBox())
                    # iface.mapCanvas().refresh()

    def refresh(self):
        """Recarga el perfil desde el disco (tras cambios externos)."""
        if self.current_feature and self.current_layer and not self._dirty:
            self.set_feature(self.current_feature, self.current_layer)

    def export_profile_image(self):
        """Exporta el perfil actual como una imagen."""
        if not self.horizons:
            QMessageBox.warning(self, "Sin datos", "No hay horizontes para exportar.")
            return

        name = self.profile_id_edit.text().strip()
        if not name and self.current_feature is not None:
            name = str(self.current_feature.id())
        default_name = f"perfil_{name or 'borrador'}.png"
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar Perfil como Imagen",
            default_name,
            "Imágenes (*.png *.jpg *.jpeg)",
        )

        if file_path:
            success = self.canvas.save_image(file_path)
            if success:
                QMessageBox.information(
                    self, "Éxito", f"Imagen guardada en: {file_path}"
                )
            else:
                QMessageBox.critical(self, "Error", "No se pudo guardar la imagen.")

    def generate_layer_pdf_report(self):
        """Genera un informe PDF nativo con todos los perfiles de la capa."""
        if not self.current_layer:
            QMessageBox.warning(self, "Error", "Debe seleccionar una capa.")
            return

        default_name = f"informe_perfiles_{self.current_layer.name()}.pdf"
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Guardar Informe PDF", default_name, "Documento PDF (*.pdf)"
        )

        if file_path:
            # El perfil abierto en el editor se exporta tal como se ve (incluye
            # formas editadas con el lápiz aunque aún no se hayan guardado)
            overrides = {}
            if self.current_feature is not None and self.horizons:
                overrides[self.current_feature.id()] = (
                    self.profile_id_edit.text().strip() or -1,
                    self.profile_desc_edit.toPlainText().strip(),
                    list(self.horizons),
                )
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                success, message = ReportGenerator.generate_pdf_report(
                    self.current_layer, self.canvas, file_path, overrides=overrides
                )
            finally:
                QApplication.restoreOverrideCursor()

            # Restaurar el Lienzo con el perfil en edición (sin perder cambios
            # que aún no se hayan guardado)
            self.update_ui()

            if success:
                QMessageBox.information(self, "Informe PDF Generado", message)
            else:
                QMessageBox.critical(self, "Error", message)
