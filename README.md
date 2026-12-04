# SoilTool - QGIS Plugin for Soil Profile Visualization

**English Description:**
SoilTool is a scientific QGIS plugin designed for the interactive visualization and management of soil profiles directly within vector layers. It allows users to define, edit, and visualize soil horizons with detailed properties including depth, texture, color, and boundary types. Data is stored efficiently using a sidecar JSON system, ensuring portability and performance.

---

# EdafoInteract v2 - Plugin de QGIS para Visualización de Perfiles de Suelo

Plugin para QGIS que permite la visualización interactiva de perfiles de suelo con gestión completa de horizontes y estratos.

## Características Principales

### 🎯 Funcionalidades Principales

1. **Selección de Features**: Haz clic en cualquier punto o polígono de tus capas vectoriales para visualizar su perfil de suelo asociado.

2. **Gestión Completa de Horizontes**:
   - Añadir nuevos horizontes con profundidades personalizadas
   - Editar horizontes existentes
   - Eliminar horizontes individuales o todos
   - Los datos se guardan automáticamente en los atributos del feature

3. **Tipos de Material Predefinidos**:
   - Arcilla
   - Arena
   - Limo
   - Franco
   - Franco-arcilloso
   - Franco-arenoso
   - Arcilla arenosa
   - Limo arcilloso
   - Grava
   - Roca
   - Materia orgánica
   - Turba

4. **Materiales Personalizados**: Puedes escribir cualquier tipo de material si no está en la lista predefinida.

5. **Visualización Avanzada**:
   - Límites orgánicos entre horizontes
   - Texturas específicas para cada tipo de material
   - Gradientes de color para mayor realismo
   - Tipos de límite: abrupto, claro, gradual, difuso

## 📋 Requisitos

- QGIS 4.4 o superior
- NumPy y Matplotlib: vienen incluidas con QGIS en Windows y macOS. En Linux,
  si faltan, instala `python3-numpy` y `python3-matplotlib`.
  Matplotlib solo se necesita para el perfil topográfico dinámico.

## 🚀 Instalación

### Método 1: Instalación Manual (Recomendado para desarrollo)

Sigue estos pasos cuidadosamente:

#### Paso 1: Ubicar el directorio de plugins de QGIS

El directorio de plugins varía según tu sistema operativo:

| Sistema Operativo | Ruta del Directorio |
|-------------------|---------------------|
| **Windows** | `C:\Users\[TuUsuario]\AppData\Roaming\QGIS\QGIS4\profiles\default\python\plugins\` |
| **Linux** | `~/.local/share/QGIS/QGIS4/profiles/default/python/plugins/` |
| **macOS** | `~/Library/Application Support/QGIS/QGIS4/profiles/default/python/plugins/` |

> **Nota para Windows**: La carpeta `AppData` está oculta por defecto. Para acceder:
> 1. Abre el Explorador de Archivos
> 2. En la barra de direcciones, pega: `%APPDATA%\QGIS\QGIS4\profiles\default\python\plugins\`
> 3. Presiona Enter

#### Paso 2: Copiar el Plugin

1. Copia la carpeta completa `edafo_interact_v2` (con todos sus archivos y subcarpetas)
2. Pega la carpeta en el directorio de plugins identificado en el Paso 1

#### Paso 3: Activar el Plugin en QGIS

1. **Abre QGIS** (o reinícialo si ya estaba abierto)
2. En el menú superior, haz clic en: **`Complementos`** → **`Gestionar e instalar complementos...`**
3. En la ventana que se abre, selecciona la pestaña **`Instalados`** (lado izquierdo)
4. Busca en la lista: **`Edafo Interact V2`**
5. **Marca la casilla** ✓ al lado del nombre para activarlo
6. Haz clic en **`Aceptar`**

✅ **¡Listo! El plugin está instalado y activo.**

---

### Método 2: Instalación desde ZIP (Si está disponible en el repositorio oficial)

1. En QGIS, ve a: **`Complementos`** → **`Gestionar e instalar complementos...`**
2. Selecciona la pestaña **`Todos`**
3. En la barra de búsqueda, escribe: `Edafo Interact`
4. Selecciona **`Edafo Interact V2`** de la lista
5. Haz clic en el botón **`Instalar complemento`**
6. Espera a que complete la instalación
7. Haz clic en **`Cerrar`**

## 📖 Uso

### Paso 1: Activar la Herramienta

Una vez instalado el plugin, verás un nuevo icono en la barra de herramientas de QGIS:

**Opción A - Desde la barra de herramientas:**
1. Busca el icono 🔍 **"Inspeccionar Perfil"** en la barra de herramientas
2. Haz **clic izquierdo** sobre el icono para activarlo

**Opción B - Desde el menú:**
1. En el menú superior, haz clic en **`Vectorial`**
2. En el menú desplegable, selecciona **`SoilTool`**
3. Haz clic en **`Seleccionar perfil en el mapa`**

✅ **Verificación:** El icono quedará presionado/resaltado indicando que la herramienta está activa.

---

### Paso 2: Seleccionar una Capa y Feature

1. **Selecciona la capa** en el Panel de Capas (izquierda):
   - Debe ser una capa de **puntos** o **polígonos**
   - Haz clic sobre el nombre de la capa para seleccionarla

2. **Haz clic en un feature del mapa:**
   - Con la herramienta activa, el cursor cambiará a una mira/cruz
   - Haz **clic izquierdo** sobre cualquier punto o polígono en el mapa
   - Verás un **flash/destello** confirmando la selección

3. **Se abrirá automáticamente el panel "EdafoInteract Pro":**
   - Aparecerá en el lado **derecho** de la ventana de QGIS
   - Si no lo ves, ve a: `Vistas` → `Paneles` → `EdafoInteract Pro`

---

### Paso 3: Interfaz del Panel

El panel tiene **dos pestañas principales**:

#### 📝 Pestaña "Editor" (Predeterminada)

Esta pestaña se divide en dos áreas:

**Área Superior - Visualización Gráfica:**
- Muestra el perfil de suelo como un diagrama vertical
- Cada horizonte se representa con su color y textura únicos
- Puedes hacer scroll si el perfil es muy largo

**Área Inferior - Controles:**

1. **Selector de Capa:**
   - `Capa:` - Menú desplegable para seleccionar la capa de trabajo

2. **Información de Entidad:**
   - Muestra: `Entidad seleccionada ID: [número]`
   - O: `Ninguna entidad seleccionada`

3. **Lista de Horizontes:**
   - Muestra todos los horizontes del perfil actual
   - Formato: `Nombre | Profundidad (espesor) | Textura`
   - Cada item tiene el color de fondo del horizonte
   - **Doble clic** en un horizonte para editarlo

4. **Botones de Acción:**

   | Botón | Función |
   |-------|---------|
   | `↑` | Mueve el horizonte seleccionado hacia arriba |
   | `↓` | Mueve el horizonte seleccionado hacia abajo |
   | `Añadir Horizonte` | Crea un nuevo horizonte |
   | `Editar` | Modifica el horizonte seleccionado |
   | `Eliminar` | Borra el horizonte seleccionado |
   | `Limpiar Todo` | Elimina todos los horizontes del perfil |
   | `💾 Guardar cambios` | Guarda el perfil en la entidad (Ctrl+S). Sin entidad seleccionada, pide hacer clic en ella en el mapa |
   | `↶ Descartar` | Deshace todos los cambios y vuelve a lo último guardado |
   | `Plantilla ▾` | Guarda los horizontes como plantilla de la capa o la carga en el perfil |

   Un aviso de color en la parte superior indica siempre la entidad activa y si hay
   cambios sin guardar. Si cambias de entidad o de capa con cambios pendientes, SoilTool
   pregunta si guardarlos o descartarlos.

   Los paneles (Editor, Lienzo 2D, Explorador y Perfil topográfico) se abren y cierran
   con sus íconos en la barra de herramientas **SoilTool**.

#### 🔍 Pestaña "Explorador"

- Lista todas las entidades de la capa seleccionada
- **Barra de búsqueda:** Filtra por ID o atributos
- **Checkbox "Solo con perfil":** Muestra solo entidades que ya tienen perfil guardado
- **Doble clic** en una entidad para cargarla en el Editor
- **Botón "Actualizar Lista":** Refresca la lista de entidades

---

### Paso 4: Añadir un Horizonte

1. Haz clic en el botón **`Añadir Horizonte`**

2. Se abrirá una ventana de diálogo. Completa los campos:

   | Campo | Descripción | Ejemplo |
   |-------|-------------|---------|
   | **Nombre** | Identificador del horizonte | `A`, `Bt`, `C` |
   | **Profundidad superior (cm)** | Dónde comienza el horizonte | `0` |
   | **Profundidad inferior (cm)** | Dónde termina el horizonte | `30` |
   | **Tipo de material** | Selecciona de la lista o escribe uno | `Arcilla` |
   | **Color** | Haz clic para elegir un color | Marrón |
   | **Tipo de límite** | Transición al siguiente horizonte | `abrupt` |

3. Haz clic en **`Aceptar`** para guardar

✅ El nuevo horizonte aparecerá en la lista y en la visualización gráfica.

---

### Paso 5: Editar un Horizonte Existente

**Método 1 - Doble clic:**
1. En la lista de horizontes, haz **doble clic** sobre el horizonte a editar
2. Se abrirá el diálogo de edición
3. Modifica los campos necesarios
4. Haz clic en **`Aceptar`**

**Método 2 - Botón Editar:**
1. Haz **clic izquierdo** para seleccionar el horizonte en la lista
2. Haz clic en el botón **`Editar`**
3. Modifica los campos necesarios
4. Haz clic en **`Aceptar`**

---

### Paso 6: Eliminar Horizontes

**Eliminar un horizonte:**
1. Selecciona el horizonte en la lista (clic izquierdo)
2. Haz clic en el botón **`Eliminar`**
3. Confirma en la ventana de diálogo: **`Sí`**

**Eliminar todos los horizontes:**
1. Haz clic en el botón **`Limpiar Todo`**
2. Confirma en la ventana de diálogo: **`Sí`**

---

### Paso 7: Guardar los Cambios

1. Después de añadir/editar horizontes (el aviso se pone amarillo: «cambios sin guardar»), haz clic en **`💾 Guardar cambios`** o pulsa **Ctrl+S**
2. El aviso se pone verde y QGIS muestra «Perfil guardado» en la barra de mensajes
3. Si aún no habías elegido entidad, el botón dice **`Guardar en una entidad…`**: púlsalo y haz clic en la entidad del mapa
4. ¿Te equivocaste? **`↶ Descartar`** vuelve a la última versión guardada

---

### Paso 8: Usar Plantillas de Capa

**Guardar una plantilla:**
1. Crea un perfil de ejemplo con los horizontes deseados
2. Abre **`Plantilla ▾`** → **Guardar estos horizontes como plantilla de la capa**
3. El perfil se guarda como plantilla para esa capa específica

**Aplicar una plantilla a una entidad:**
1. Selecciona una entidad en el mapa (Paso 2)
2. Abre **`Plantilla ▾`** → **Cargar la plantilla de la capa en este perfil**
3. Haz clic en **`💾 Guardar cambios`** para confirmar

---

### Paso 9: Desactivar la Herramienta

Para desactivar la herramienta de inspección:
1. Haz clic nuevamente en el icono **`Inspeccionar Perfil`** en la barra de herramientas
2. O ve al menú: `Vectorial` → `SoilTool` → `Seleccionar perfil en el mapa`

El panel se ocultará automáticamente.

## 💾 Almacenamiento de Datos

Los horizontes se almacenan en un campo JSON llamado `edafo_horizons` en la tabla de atributos del feature. Este campo se crea automáticamente la primera vez que añades un horizonte.

### Estructura del JSON:
```json
[
  {
    "name": "A",
    "top": 0,
    "bottom": 30,
    "color": "#8B4513",
    "texture": "Arcilla",
    "boundary_type": "abrupt"
  },
  {
    "name": "Bt",
    "top": 30,
    "bottom": 80,
    "color": "#A0522D",
    "texture": "Franco-arcilloso",
    "boundary_type": "clear"
  }
]
```

## 🎨 Tipos de Límite

- **Abrupto**: Transición < 2.5 cm (línea casi recta)
- **Claro**: Transición 2.5-7.5 cm (ligera ondulación)
- **Gradual**: Transición 7.5-12.5 cm (ondulación media)
- **Difuso**: Transición > 12.5 cm (ondulación pronunciada)

## 🖼️ Texturas de Materiales

Cada tipo de material tiene una textura única:
- **Arena**: Puntos dispersos
- **Arcilla**: Líneas diagonales
- **Limo**: Puntos en patrón regular
- **Franco**: Patrón de cruz
- **Grava**: Círculos pequeños
- **Roca**: Patrón de bloques
- **Materia orgánica/Turba**: Patrón denso de puntos

## 🔧 Configuración Técnica

### Estructura del Plugin
```
SoilTool/
├── __init__.py                  # Punto de entrada (classFactory)
├── edafo_interact.py            # Clase principal: barra de herramientas y paneles
├── metadata.txt                 # Metadatos del plugin
├── core/
│   ├── horizon_manager.py       # Guardado de perfiles (archivo <capa>_profiles.json)
│   ├── profile_engine.py        # Horizontes y geometría de los límites
│   ├── map_tool.py              # Selección de entidades y miniperfil
│   ├── profile_map_tool.py      # Trazado de la línea del perfil topográfico
│   ├── dynamic_profile_engine.py # Muestreo del DEM y unidades de suelo
│   ├── earthworks.py            # Pendientes, rasante y movimiento de tierra
│   ├── soil_symbology.py        # Simbología de materiales
│   ├── report_generator.py      # Informe PDF de perfiles
│   ├── topo_report.py           # Informe PDF del perfil topográfico
│   ├── materials.py             # Materiales predefinidos
│   ├── stable_rng.py            # Generador determinista de patrones
│   └── log_utils.py             # Registro en el panel de mensajes de QGIS
├── ui/
│   ├── profile_panel.py         # Editor de perfil y Explorador
│   ├── profile_canvas.py        # Lienzo 2D
│   ├── horizon_dialog.py        # Diálogo de horizonte
│   ├── dynamic_profile_dock.py  # Panel del perfil topográfico
│   └── terrain_analysis_panel.py # Panel de análisis (tramos, rasante, volúmenes)
└── resources/                   # Íconos
```

## 🤝 Contribuciones

Las contribuciones son bienvenidas. Por favor:
1. Fork el repositorio
2. Crea una rama para tu feature
3. Commit tus cambios
4. Push a la rama
5. Crea un Pull Request

## 📝 Licencia

Este proyecto está bajo la licencia GPL v2.

## 👥 Autores

- **Felipe Flores** - Desarrollador principal

## 🐛 Reporte de Errores

Por favor reporta errores en: https://github.com/Felipe-Flores-creator/SoilTool_Qgis/issues

## 📧 Contacto

- Email: felipe.ignacio.geo@gmail.com
- Repositorio: https://github.com/Felipe-Flores-creator/SoilTool_Qgis

## 🔄 Historial de Versiones

### v1.3.1 (Actual)
- ✅ Requiere QGIS 4.4 o superior (versión probada)
- ✅ Guardado seguro: escritura atómica del archivo de perfiles; si está dañado no se sobrescribe y se respalda
- ✅ Elegir una capa ya no modifica su archivo (el campo `edafo_id` se crea al guardar)
- ✅ El enlace entidad-perfil se conserva aunque se descarte la edición de la capa
- ✅ Aviso claro con capas que no son archivos (temporales, bases de datos, servicios web)
- ✅ Explorador más rápido en capas grandes; validación de espesor en el diálogo de horizonte
- ✅ Perfil topográfico: trazar no se bloquea si la línea sale del DEM o cruza zonas sin dato
- ✅ Limpieza de código antiguo sin uso

### v1.3.0
- ✅ Barra de herramientas SoilTool: un ícono por panel (Editor, Lienzo 2D, Explorador, Perfil topográfico)
- ✅ Guardado simplificado: un solo «Guardar cambios» (Ctrl+S) y «Descartar», con aviso de estado
- ✅ Horizontes creados sin entidad: al guardar se elige la entidad en el mapa
- ✅ Aviso al cambiar de entidad o capa con cambios sin guardar (antes se perdían)
- ✅ Perfil topográfico: actualización en vivo al editar; columnas sin deformarse con el zoom; el zoom se conserva al redimensionar
- ✅ Perfil topográfico: barra ◀ ▶ (y rueda del mouse) para recorrer el perfil con zoom
- ✅ Ícono PNG para que se vea en el gestor de complementos de QGIS

### v1.2.0
- ✅ Perfil topográfico → «Análisis»: pendientes clasificadas por tramo (0–5, 5–15, 15–30, > 30 %)
- ✅ Rasante de diseño por vértices con corte/terraplén, volúmenes por sección tipo
  (plataforma + taludes), estaciones y diagrama de masas
- ✅ Exportación a CSV e informe PDF del perfil topográfico (diseño vial y línea de base ambiental)

### v1.1.1
- ✅ Corregido: al añadir un horizonte en metros con auto-encadenar, el espesor se guardaba en cm
- ✅ El diálogo de horizonte recuerda la unidad elegida (cm o m) y la lista la usa
- ✅ Los errores no críticos se registran en el panel de mensajes de QGIS (pestaña SoilTool)
- ✅ Simbología con un generador de patrones determinista propio (análisis de seguridad sin avisos)

### v1.1.0
- ✅ Lápiz en el Lienzo 2D para editar a mano la forma de los límites entre horizontes
- ✅ Vista previa del cursor como miniperfil rectangular con colores y patrones
- ✅ Informe PDF profesional: mapa de ubicación de perfiles, ficha por perfil con
  columna, localización, tabla de horizontes y simbología edafológica/estratigráfica
- ✅ Perfil topográfico renovado: el perfil edafológico se ve bajo el terreno donde la
  línea cruza cada unidad, con su columna a escala real, pendientes y estadísticas

### v1.0.5
- ✅ Compatible con QGIS 4 (Qt6) y QGIS 3
- ✅ Corregido congelamiento al agrupar paneles en pestañas
- ✅ Corregido muestreo del DEM en el perfil topográfico

### v1.0.4
- ✅ Gestión completa de horizontes con botones
- ✅ Materiales predefinidos y personalizados
- ✅ Almacenamiento en atributos del feature
- ✅ Texturas mejoradas para cada material
- ✅ Validación de solapamientos
- ✅ Interfaz mejorada con splitter

### v1.0.1
- Visualización básica de perfiles
- Herramienta de selección de features

### v1.0.0
- Versión inicial

## ❓ Preguntas Frecuentes y Solución de Problemas

### El plugin no aparece en QGIS después de instalarlo

**Solución:**
1. Verifica que la carpeta `edafo_interact_v2` esté en el directorio correcto de plugins
2. Reinicia QGIS completamente
3. Ve a `Complementos` → `Gestionar e instalar complementos` → pestaña `Instalados`
4. Busca "Edafo Interact V2" y asegúrate de que la casilla esté marcada ✓

### No puedo ver el panel "EdafoInteract Pro"

**Solución:**
1. Asegúrate de que la herramienta esté activada (icono presionado)
2. Selecciona una capa de puntos o polígonos
3. Haz clic en un feature del mapa
4. Si aún no aparece, ve a: `Vistas` → `Paneles` → `EdafoInteract Pro`

### El botón "Guardar en Entidad" está desactivado

**Causa:** No hay una entidad seleccionada en el mapa.

**Solución:**
1. Activa la herramienta "Inspeccionar Perfil"
2. Haz clic en un feature del mapa para seleccionarlo
3. Ahora el botón debería estar habilitado

### Los horizontes no se guardan correctamente

**Solución:**
1. Después de crear/editar horizontes, siempre haz clic en **`Guardar en Entidad`**
2. Verifica que el mensaje de confirmación aparezca
3. Abre la tabla de atributos de la capa y verifica que el campo `edafo_horizons` exista

### Error al validar horizontes (solapamiento)

**Causa:** Los horizontes no pueden superponerse en profundidad.

**Solución:**
1. Revisa que la profundidad inferior de un horizonte no sea mayor que la profundidad superior del siguiente
2. Ejemplo válido: Horizonte A (0-30 cm), Horizonte B (30-60 cm)
3. Ejemplo inválido: Horizonte A (0-30 cm), Horizonte B (25-55 cm) ← ¡Se solapan!

### No puedo seleccionar features en el mapa

**Solución:**
1. Verifica que la herramienta "Inspeccionar Perfil" esté activada
2. Asegúrate de que la capa esté seleccionada en el Panel de Capas
3. La capa debe ser de tipo **puntos** o **polígonos** (no funciona con líneas)

### El campo `edafo_horizons` no aparece en la tabla de atributos

**Solución:**
1. El campo se crea automáticamente al guardar el primer horizonte
2. Añade al menos un horizonte y haz clic en `Guardar en Entidad`
3. Abre la tabla de atributos: clic derecho en la capa → `Abrir tabla de atributos`
4. Si aún no aparece, guarda los cambios de la capa (Ctrl+S)

---

## 🙏 Agradecimientos

- A la comunidad de QGIS por su excelente trabajo
- A los usuarios que han probado y sugerido mejoras

---
Para alertar de posibles problemas comunicarse con Felipe.ignacio.geo@gmail.com
**¡Disfruta visualizando tus perfiles de suelo!** 🌱
