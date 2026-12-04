# -*- coding: utf-8 -*-
import os
from functools import partial

from qgis.PyQt.QtWidgets import QAction, QDockWidget
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtGui import QIcon
from .core.log_utils import log_exception

RES_DIR = os.path.join(os.path.dirname(__file__), "resources")
MENU = "&SoilTool"


def _icon(name):
    return QIcon(os.path.join(RES_DIR, name))


# Paneles con su ícono en la barra de herramientas SoilTool:
# (clave, texto, ícono, ayuda)
PANELS = (
    (
        "editor",
        "Editor de perfil",
        "tb_editor.svg",
        "Editor de perfil: horizontes, ID, descripción, guardar y exportar",
    ),
    (
        "canvas",
        "Lienzo 2D",
        "tb_canvas.svg",
        "Lienzo 2D: dibujo del perfil y edición de la forma con el lápiz",
    ),
    (
        "explorer",
        "Explorador de entidades",
        "tb_explorer.svg",
        "Explorador: lista de entidades de la capa y cuáles tienen perfil",
    ),
    (
        "topo",
        "Perfil topográfico",
        "tb_topo.svg",
        "Perfil topográfico (longitudinal) con la estratigrafía del suelo",
    ),
)


class SoilTool:
    def __init__(self, iface):
        self.iface = iface
        self.docks = []
        self.panel = None
        self.canvas = None
        self.action = None
        self.map_tool = None
        self.toolbar = None
        self.panel_actions = {}
        self._dock_by_key = {}

        # Herramienta de perfil dinámico con Matplotlib
        self.dynamic_profile_dock = None

    # ------------------------------------------------------------------
    # Ciclo de vida del plugin
    # ------------------------------------------------------------------
    def initGui(self):
        main_window = self.iface.mainWindow()

        # Barra de herramientas propia: un ícono por herramienta / panel
        self.toolbar = self.iface.addToolBar("SoilTool")
        self.toolbar.setObjectName("SoilToolToolbar")
        self.toolbar.setToolTip("Barra de herramientas SoilTool")

        self.action = QAction(
            _icon("tb_select.svg"), "Seleccionar perfil en el mapa", main_window
        )
        self.action.setToolTip(
            "Seleccionar perfil en el mapa\n"
            "Haz clic sobre una entidad (punto o polígono) para abrir su perfil"
        )
        self.action.setCheckable(True)
        self.action.triggered.connect(self.toggle_map_tool)
        self.toolbar.addAction(self.action)
        self.iface.addPluginToVectorMenu(MENU, self.action)
        self.toolbar.addSeparator()

        for key, text, icon_name, tip in PANELS:
            act = QAction(_icon(icon_name), text, main_window)
            act.setCheckable(True)
            act.setToolTip(f"{tip}\nClic: mostrar / ocultar el panel")
            act.triggered.connect(partial(self.on_panel_action, key))
            self.toolbar.addAction(act)
            self.iface.addPluginToVectorMenu(MENU, act)
            self.panel_actions[key] = act

        # Mantener el botón de selección sincronizado si el usuario cambia
        # a otra herramienta de mapa (zoom, desplazar, etc.)
        self.iface.mapCanvas().mapToolSet.connect(self._on_map_tool_set)

        # Primer arranque: abrir los paneles y dejar activa la selección
        QTimer.singleShot(0, lambda: self.toggle_map_tool(True))

    def unload(self):
        try:
            self.iface.mapCanvas().mapToolSet.disconnect(self._on_map_tool_set)
        except (TypeError, RuntimeError):
            pass

        # Limpiar la herramienta de mapa
        if self.map_tool:
            self.iface.mapCanvas().unsetMapTool(self.map_tool)
            self.map_tool = None

        # Limpiar los docks
        for dock in self.docks:
            if dock:
                dock.close()
                self.iface.removeDockWidget(dock)
                dock.deleteLater()
        self.docks = []
        self._dock_by_key = {}

        for act in [self.action] + list(self.panel_actions.values()):
            self.iface.removePluginVectorMenu(MENU, act)
        self.panel_actions = {}
        if self.toolbar:
            self.iface.mainWindow().removeToolBar(self.toolbar)
            self.toolbar.deleteLater()
            self.toolbar = None

    # ------------------------------------------------------------------
    # Íconos de los paneles
    # ------------------------------------------------------------------
    def on_panel_action(self, key, checked=False):
        """Muestra / oculta un panel desde su ícono.

        Si el panel está abierto pero tapado por otra pestaña, el clic lo trae
        al frente en lugar de cerrarlo.
        """
        self.ensure_panels()
        dock = self._dock_by_key.get(key)
        if dock is None:
            return
        if checked:
            dock.show()
            dock.raise_()
            return
        hidden_behind_tab = (
            not dock.isHidden()
            and not dock.isFloating()
            and dock.visibleRegion().isEmpty()
        )
        if hidden_behind_tab:
            self.panel_actions[key].setChecked(True)
            dock.raise_()
        else:
            dock.hide()

    def _register_dock(self, key, dock):
        """Enlaza el dock con su ícono (estado marcado = panel abierto)."""
        self._dock_by_key[key] = dock
        act = self.panel_actions.get(key)
        if act is None:
            return
        dock.setWindowIcon(act.icon())
        # toggleViewAction refleja si el dock está abierto (no si su pestaña
        # está al frente), que es justo lo que debe mostrar el ícono
        dock.toggleViewAction().toggled.connect(act.setChecked)
        act.setChecked(not dock.isHidden())

    # ------------------------------------------------------------------
    # Herramienta de selección en el mapa
    # ------------------------------------------------------------------
    def _ensure_map_tool(self):
        from .core.map_tool import SoilMapTool

        if not self.map_tool:
            self.map_tool = SoilMapTool(self.iface.mapCanvas())
            self.map_tool.featureSelected.connect(self.process_selected_feature)

    def _sync_select_buttons(self, active):
        if self.action and self.action.isChecked() != active:
            self.action.setChecked(active)
        if self.panel and hasattr(self.panel, "select_map_button"):
            self.panel.select_map_button.blockSignals(True)
            self.panel.select_map_button.setChecked(active)
            self.panel.select_map_button.blockSignals(False)

    def _on_map_tool_set(self, new_tool, old_tool=None):
        try:
            self._sync_select_buttons(
                new_tool is not None and new_tool is self.map_tool
            )
        except RuntimeError:
            pass

    def toggle_map_tool(self, checked):
        if checked:
            self.activate_map_tool()
        else:
            self.deactivate_map_tool()

    def activate_map_tool(self):
        """Activa la selección de entidades y asegura que el editor esté a la vista."""
        self._ensure_map_tool()
        self.show_profile_panels()
        if self.panel:
            self.map_tool.set_target_layer(self.panel.layer_combo.currentLayer())
        self.iface.mapCanvas().setMapTool(self.map_tool)
        self._sync_select_buttons(True)

    def deactivate_map_tool(self):
        """Desactiva la selección (los paneles quedan abiertos)."""
        if self.map_tool and self.iface.mapCanvas().mapTool() == self.map_tool:
            self.iface.mapCanvas().unsetMapTool(self.map_tool)
        self._sync_select_buttons(False)

    def is_map_tool_active(self):
        if self.map_tool:
            return self.iface.mapCanvas().mapTool() == self.map_tool
        return False

    # ------------------------------------------------------------------
    # Paneles
    # ------------------------------------------------------------------
    def show_profile_panels(self):
        """Crea los paneles la primera vez y deja el editor a la vista."""
        first_time = not self.docks
        self.ensure_panels()
        dock_editor = self._dock_by_key.get("editor")
        if dock_editor is not None and (first_time or dock_editor.isHidden()):
            dock_editor.show()
            if not first_time:
                dock_editor.raise_()

    def ensure_panels(self):
        """Crea todos los docks (sólo la primera vez)."""
        if self.docks:
            return
        from .ui.profile_panel import ProfilePanel, ExplorerDockEventFilter

        main_window = self.iface.mainWindow()
        self.panel = ProfilePanel()
        # Referencia al plugin para que el botón del panel active la herramienta
        self.panel.plugin_instance = self
        self.panel.horizonsChanged.connect(self.on_horizons_changed)
        self.panel.profileSaved.connect(self.on_profile_saved)
        self.panel.layer_combo.layerChanged.connect(self.on_layer_changed)

        def make_dock(title, object_name, widget):
            dock = QDockWidget(title, main_window)
            dock.setObjectName(object_name)
            dock.setWidget(widget)
            dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
            self.docks.append(dock)
            return dock

        # 1. Editor (controles principales)
        dock_editor = make_dock(
            "SoilTool - Editor de Perfil", "SoilToolEditorDock", self.panel
        )
        self.panel.dock_editor = dock_editor
        self._register_dock("editor", dock_editor)

        # 2. Lienzo 2D
        dock_canvas = make_dock(
            "SoilTool - Lienzo 2D", "SoilToolCanvasDock", self.panel.canvas_widget
        )
        self.panel.dock_canvas = dock_canvas
        dock_canvas.visibilityChanged.connect(self.panel.on_canvas_visibility_changed)
        self._register_dock("canvas", dock_canvas)

        # 3. Explorador
        dock_explorer = make_dock(
            "SoilTool - Explorador",
            "SoilToolExplorerDock",
            self.panel.explorer_widget,
        )
        self.panel.dock_explorer = dock_explorer
        dock_explorer.installEventFilter(ExplorerDockEventFilter(self.panel))
        dock_explorer.visibilityChanged.connect(
            self.panel.on_explorer_visibility_changed
        )
        self._register_dock("explorer", dock_explorer)

        # Apilar los docks en pestañas para no saturar la pantalla
        self._schedule_profile_dock_tabify(dock_editor, dock_canvas, dock_explorer)
        dock_editor.raise_()

        # 4. Perfil topográfico (abajo)
        self.create_dynamic_profile_dock()
        self.panel.dock_dem_profile = self.dynamic_profile_dock
        self._register_dock("topo", self.dynamic_profile_dock)

        if self.map_tool:
            self.map_tool.set_target_layer(self.panel.layer_combo.currentLayer())

    def create_dynamic_profile_dock(self):
        """Crea el dock del perfil dinámico con Matplotlib en la parte inferior."""
        if self.dynamic_profile_dock:
            return

        from .ui.dynamic_profile_dock import DynamicProfileDock

        self.dynamic_profile_dock = DynamicProfileDock(
            self.iface.mainWindow(), self.iface
        )
        self.iface.addDockWidget(
            Qt.DockWidgetArea.BottomDockWidgetArea, self.dynamic_profile_dock
        )
        self.docks.append(self.dynamic_profile_dock)
        # Alto inicial moderado: el panel se acopla abajo sin quitarle
        # demasiado espacio al mapa (el usuario puede ajustarlo después)
        main_window = self.iface.mainWindow()
        if hasattr(main_window, "resizeDocks"):
            height = max(240, min(380, int(main_window.height() * 0.40)))
            QTimer.singleShot(
                0,
                lambda: main_window.resizeDocks(
                    [self.dynamic_profile_dock], [height], Qt.Orientation.Vertical
                ),
            )

    # ------------------------------------------------------------------
    # Señales del editor
    # ------------------------------------------------------------------
    def on_layer_changed(self, layer):
        if self.map_tool:
            # El panel puede revertir el cambio si el usuario cancela (cambios
            # sin guardar): usar siempre la capa que quedó en el combo
            current = self.panel.layer_combo.currentLayer() if self.panel else layer
            self.map_tool.set_target_layer(current)

    def process_selected_feature(self, data):
        if self.panel:
            # El panel pregunta si hay cambios sin guardar antes de cambiar
            self.panel.request_feature(data["feature"], data["layer"])

    def on_horizons_changed(self, horizons):
        """Vista previa en vivo en el perfil topográfico (sin esperar a guardar)."""
        if self.dynamic_profile_dock and self.panel:
            feature = self.panel.current_feature
            self.dynamic_profile_dock.set_live_profile(
                self.panel.current_layer,
                feature.id() if feature is not None else None,
                horizons,
            )

    def on_profile_saved(self, layer):
        """Tras guardar, el perfil topográfico relee los datos del disco."""
        if self.dynamic_profile_dock:
            self.dynamic_profile_dock.refresh_soils(layer)

    def _schedule_profile_dock_tabify(self, dock_editor, dock_canvas, dock_explorer):
        """
        Tabifica los docks del panel con addTabifiedDockWidget en pasos diferidos
        para evitar el Access Violation de Qt 5.15 en Windows con
        tabifyDockWidget llamado durante la creación.
        """
        main_window = self.iface.mainWindow()
        if not main_window:
            return

        def step1_tabify_canvas():
            try:
                main_window.addTabifiedDockWidget(dock_editor, dock_canvas)
            except Exception:
                log_exception("edafo_interact.SoilTool._schedule_profile_dock_tabify.step1")
            QTimer.singleShot(0, step2_tabify_explorer)

        def step2_tabify_explorer():
            try:
                main_window.addTabifiedDockWidget(dock_canvas, dock_explorer)
            except Exception:
                log_exception("edafo_interact.SoilTool._schedule_profile_dock_tabify.step2")
            QTimer.singleShot(0, step3_raise_editor)

        def step3_raise_editor():
            try:
                dock_editor.raise_()
            except Exception:
                log_exception("edafo_interact.SoilTool._schedule_profile_dock_tabify.step3")

        QTimer.singleShot(0, step1_tabify_canvas)
