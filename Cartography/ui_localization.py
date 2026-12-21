import re
import sys
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QTranslator
from PySide6.QtWidgets import (
    QCheckBox as _QCheckBox,
    QColorDialog as _QColorDialog,
    QComboBox as _QComboBox,
    QDialog as _QDialog,
    QDialogButtonBox as _QDialogButtonBox,
    QFileDialog as _QFileDialog,
    QFormLayout as _QFormLayout,
    QGroupBox as _QGroupBox,
    QLabel as _QLabel,
    QLineEdit as _QLineEdit,
    QMainWindow as _QMainWindow,
    QProgressBar as _QProgressBar,
    QPushButton as _QPushButton,
    QRadioButton as _QRadioButton,
    QSpinBox as _QSpinBox,
    QDoubleSpinBox as _QDoubleSpinBox,
    QTabWidget as _QTabWidget,
    QTableWidget as _QTableWidget,
    QTableWidgetItem as _QTableWidgetItem,
    QTextEdit as _QTextEdit,
    QTimeEdit as _QTimeEdit,
    QInputDialog as _QInputDialog,
)


def install_qt_spanish_translations(application):
    if getattr(application, "_cartography_spanish_translator", None):
        return
    translations_directory = (
        Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        if getattr(sys, "frozen", False)
        else Path(
            QLibraryInfo.path(
                QLibraryInfo.LibraryPath.TranslationsPath
            )
        )
    )
    catalog = translations_directory / "qtbase_es.qm"
    translator = QTranslator(application)
    if not translator.load(str(catalog)):
        raise RuntimeError(
            f"No se pudo cargar el catálogo de traducción de Qt: {catalog}"
        )
    application.installTranslator(translator)
    application._cartography_spanish_translator = translator


_TRANSLATIONS = {
    "New update": "Nueva actualización",
    "There is a new update for Cartography! Please download the latest version to continue using the app": (
        "Hay una nueva actualización de Cartography. Descarga la última "
        "versión para seguir usando la aplicación."
    ),
    "Cartography - Titanfall 2 + Northstar hub for Minecraft maps": (
        "Cartography: centro de mapas de Minecraft para Titanfall 2 y Northstar"
    ),
    "Titanfall 2 + Northstar hub for Minecraft maps": (
        "Centro de mapas de Minecraft para Titanfall 2 y Northstar"
    ),
    "Download and install the latest Cartography release.": (
        "Descarga e instala la última versión de Cartography."
    ),
    "Download and Install": "Descargar e instalar",
    "Launch Cartography": "Iniciar Cartography",
    "Confirm": "Confirmar",
    "Back": "Volver",
    "Cancel Build": "Cancelar construcción",
    "In order to create NPCs, start a match on this custom map, open the console and paste the following command": (
        "Para crear NPC, inicia una partida en este mapa personalizado, abre "
        "la consola y pega el siguiente comando."
    ),
    "Map name": "Nombre del mapa",
    "Last Modified (newest first)": "Última modificación (más recientes primero)",
    "Actions": "Acciones",
    "Last Modified": "Última modificación",
    "Search by map name...": "Buscar por nombre del mapa...",
    "Previous gallery image": "Imagen anterior de la galería",
    "Next gallery image": "Siguiente imagen de la galería",
    "Select a local resource-pack ZIP or .mcpack": (
        "Selecciona un ZIP o .mcpack local de paquete de recursos"
    ),
    "Direct HTTPS URL to a resource-pack .zip or .mcpack": (
        "URL HTTPS directa de un .zip o .mcpack de paquete de recursos"
    ),
    "Some community packages could not be loaded:\n": (
        "No se pudieron cargar algunos paquetes de Community:\n"
    ),
    "All game modes": "Todos los modos de juego",
    "Author: ": "Autor: ",
    "Author: {...}": "Autor: {...}",
    "Created: ": "Creado: ",
    "Created: {...}": "Creado: {...}",
    "Date unavailable": "Fecha no disponible",
    "Game modes: None specified": "Modos de juego: sin especificar",
    "Game modes: ": "Modos de juego: ",
    "{...} of {...}": "{...} de {...}",
    "Community Gallery Image": "Imagen de la galería de Community",
    "Environment": "Entorno",
    "Map display name": "Nombre visible del mapa",
    "Shown in Cartography only. The Northstar map ID and generated map code remain unchanged.": (
        "Solo se muestra en Cartography. El ID del mapa de Northstar y el "
        "código generado no cambian."
    ),
    "Edit map name": "Editar el nombre del mapa",
    "Default loading screen image (1920 � 1080)": (
        "Imagen predeterminada de pantalla de carga (1920 × 1080)"
    ),
    "Use only after changing the Minecraft world. Cartography settings changes require Save Changes, not a rebuild.": (
        "Úsalo solo después de cambiar el mundo de Minecraft. Los cambios "
        "hechos en Cartography se aplican con Guardar cambios, no reconstruyendo."
    ),
    "Regenerates AI drop-pod locations when saving. Use Rebuild from Minecraft to regenerate navigation meshes.": (
        "Regenera las ubicaciones de las cápsulas de despliegue de la IA al "
        "guardar. Usa Reconstruir desde Minecraft para regenerar las mallas "
        "de navegación."
    ),
    "Rebuild the Harvester site, dispersed enemy spawn sites, and wave schedule. Targets are 80 m for infantry and 140 m for Titans; smaller maps use farther connected sites and show a warning.": (
        "Reconstruye el sitio del Harvester, los puntos dispersos de aparición "
        "enemiga y el calendario de oleadas. Los objetivos están a 80 m para "
        "la infantería y a 140 m para los Titanes; en mapas pequeños se usan "
        "puntos conectados más lejanos y se muestra una advertencia."
    ),
    "Choose the number of LTS battery locations to prepare.": (
        "Elige cuántas ubicaciones de baterías de LTS preparar."
    ),
    "Rebuild Map": "Reconstruir mapa",
    "100% is the recommended scale (1 Minecraft block = 1 meter). Rebuild to apply a different scale.": (
        "La escala recomendada es 100 % (1 bloque de Minecraft = 1 metro). "
        "Reconstruye el mapa para aplicar otra escala."
    ),
    "Minecraft ports found.": "mapas de Minecraft encontrados.",
    "Showing 0-0 of 0 maps": "Mostrando 0-0 de 0 mapas",
    "Page ": "Página ",
    "Editing ": "Editando ",
    "ID": "ID",
    "id": "id",
    "SORT BY": "ORDENAR POR",
    "Create Map": "Crear mapa",
    "Minecraft Ports": "Mapas de Minecraft",
    "World capabilities": "Capacidades del mundo",
    "General settings": "Ajustes generales",
    "Gamemodes": "Modos de juego",
    "In-game settings": "Ajustes dentro del juego",
    "Previous": "Anterior",
    "Next": "Siguiente",
    "My Maps": "Mis mapas",
    "Configuration": "Configuración",
    "Community": "Community",
    "Report bug": "Reportar un error",
    "Report error": "Reportar error",
    "Unsaved Changes": "Cambios sin guardar",
    "You have unsaved changes. Are you sure you want to lose them?": (
        "Hay cambios sin guardar. ¿Seguro que quieres descartarlos?"
    ),
    "Confirm Discard": "Confirmar descarte",
    "Please confirm again: discard all changes made to this map?": (
        "Confirma de nuevo: ¿quieres descartar todos los cambios de este mapa?"
    ),
    "Duplicate Community Map": "Duplicar mapa de Community",
    "This is a community map, you cannot edit it. If you want to edit a community map, you need to duplicate it first": (
        "Este es un mapa de Community y no se puede editar. Si quieres "
        "modificarlo, primero tienes que duplicarlo."
    ),
    "Community Map Duplicated": "Mapa de Community duplicado",
    "The map was duplicated as ": "El mapa se duplicó como ",
    " and is now editable in My Maps.": " y ahora se puede editar en Mis mapas.",
    "Confirm Permanent Deletion": "Confirmar eliminación permanente",
    "This will permanently delete ": "Se eliminará permanentemente ",
    ". This action cannot be undone. Continue?": (
        ". Esta acción no se puede deshacer. ¿Quieres continuar?"
    ),
    "Map Deleted": "Mapa eliminado",
    "The installed mod and its map record were deleted.": (
        "Se eliminaron el mod instalado y el registro del mapa."
    ),
    "Choose Minecraft Source World": "Seleccionar mundo de origen de Minecraft",
    "Choose Loading-Screen Image": "Seleccionar imagen para la pantalla de carga",
    "Images (*.png *.jpg *.jpeg *.webp *.bmp)": (
        "Imágenes (*.png *.jpg *.jpeg *.webp *.bmp)"
    ),
    "Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)": (
        "Imágenes (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)"
    ),
    "Minecraft Resource Packs (*.zip *.mcpack);;All files (*)": (
        "Paquetes de recursos de Minecraft (*.zip *.mcpack);;Todos los archivos (*)"
    ),
    "Choose Northstar Mods Folder": "Seleccionar carpeta de mods de Northstar",
    "Choose Minecraft Java Resource Pack": (
        "Seleccionar paquete de recursos de Minecraft Java"
    ),
    "Downloading and validating resource pack...": (
        "Descargando y validando el paquete de recursos..."
    ),
    "Downloaded and validated ": "Se descargaron y validaron ",
    " block textures.": " texturas de bloques.",
    "Texture-pack download failed.": (
        "No se pudo descargar el paquete de recursos."
    ),
    "Could Not Download Texture Pack": (
        "No se pudo descargar el paquete de recursos"
    ),
    "Map Conversion Failed": "Falló la conversión del mapa",
    "The map build was cancelled. The installed map was not changed.": (
        "Se canceló la creación del mapa. El mapa instalado no sufrió cambios."
    ),
    "Enable NPC Grunts, Spectres and Reapers": (
        "Activar NPC: soldados, Spectres y Reapers"
    ),
    "Create Minecraft Map": "Crear mapa de Minecraft",
    "100% is the recommended scale (1 Minecraft block = 1 meter). Choose 25% to 200%.": (
        "La escala recomendada es 100 % (1 bloque de Minecraft = 1 metro). "
        "Elige entre 25 % y 200 %."
    ),
    "Minecraft version:": "Versión de Minecraft:",
    "Import dimensions (W � L � H):": "Dimensiones de importación (ancho × largo × alto):",
    "Blocks to import:": "Bloques para importar:",
    "Version compatibility:": "Compatibilidad de versión:",
    "Map complexity:": "Complejidad del mapa:",
    "Defaults to the selected Minecraft world name": (
        "De forma predeterminada, usa el nombre del mundo de Minecraft seleccionado"
    ),
    "Choose Minecraft World": "Seleccionar mundo de Minecraft",
    "World selected. Run analysis before creating the map.": (
        "Mundo seleccionado. Analiza el mundo antes de crear el mapa."
    ),
    "Import scope changed. Continue to analyze the world again.": (
        "Cambió el alcance de importación. Continúa para volver a analizar el mundo."
    ),
    "Import range changed. Analyze the world again before creating the map.": (
        "Cambió el rango de importación. Vuelve a analizar el mundo antes de crear el mapa."
    ),
    "Analysis completed, but background map preparation failed.": (
        "El análisis terminó, pero falló la preparación del mapa en segundo plano."
    ),
    "Building and Installing Map": "Creando e instalando el mapa",
    "Analyzing dimensions and blocks. Large worlds may take a while...": (
        "Analizando dimensiones y bloques. Los mundos grandes pueden tardar..."
    ),
    "Upgrade Legacy Minecraft Chunks": (
        "Actualizar fragmentos antiguos de Minecraft"
    ),
    "Analysis failed.": "Falló el análisis.",
    "Analysis complete.": "Análisis completado.",
    "Analysis complete for the selected import range.": (
        "Análisis completado para el rango de importación seleccionado."
    ),
    "Analysis cancelled.": "Se canceló el análisis.",
    "Map Build Cancelled": "Creación del mapa cancelada",
    "World Analysis Failed": "Falló el análisis del mundo",
    "Analysis cancelled.": "Se canceló el análisis.",
    "Choose Loading Screen Image": "Seleccionar imagen para la pantalla de carga",
    "View gallery image ": "Ver imagen de la galería ",
    "Northstar Mods Folder Required": (
        "Se necesita la carpeta de mods de Northstar"
    ),
    "Choose a valid Northstar mods folder in Configuration first.": (
        "Primero selecciona una carpeta válida de mods de Northstar en Configuración."
    ),
    "Map Already Installed": "El mapa ya está instalado",
    "This Community map is already available in My Maps.": (
        "Este mapa de Community ya está disponible en Mis mapas."
    ),
    "Community Map Downloaded": "Mapa de Community descargado",
    'The Community map has been downloaded correctly and has been added to "My Maps".': (
        "El mapa de Community se descargó correctamente y se agregó a «Mis mapas»."
    ),
    "Use Rebuild Map to prepare battery locations.": (
        "Usa Reconstruir mapa para preparar las ubicaciones de las baterías."
    ),
    "Texture Pack Download in Progress": (
        "Descarga del paquete de recursos en curso"
    ),
    "Wait for the resource-pack download to finish before closing Cartography.": (
        "Espera a que termine la descarga del paquete de recursos antes de cerrar Cartography."
    ),
    "Custom loading screen selected; a copy will be saved in this mod.": (
        "Se seleccionó una pantalla de carga personalizada; se guardará una copia en este mod."
    ),
    "Select a Game Mode": "Selecciona un modo de juego",
    "Select at least one game mode.": "Selecciona al menos un modo de juego.",
    "Cartography.Utils Required": (
        "Se necesita Cartography.Utils"
    ),
    "Enable Cartography.Utils in the configured Northstar mods folder before enabling Frontier Defense.": (
        "Activa Cartography.Utils en la carpeta de mods configurada antes de "
        "activar Frontier Defense."
    ),
    "Recast Navigation Required": "Se necesita navegación Recast",
    "Rebuild this map with the Northstar-compatible Recast generator before enabling Attrition, Bounty Hunt, or Frontier Defense.": (
        "Reconstruye este mapa con el generador Recast compatible con Northstar "
        "antes de activar Attrition, Bounty Hunt o Frontier Defense."
    ),
    "Output Folder Unavailable": "La carpeta de salida no está disponible",
    "Set a valid mods folder in Configuration.": (
        "Configura una carpeta de mods válida en Configuración."
    ),
    "Set a valid mods folder in Configuration before rebuilding.": (
        "Configura una carpeta de mods válida en Configuración antes de reconstruir."
    ),
    "Minecraft Source Required": "Se necesita el mundo de Minecraft",
    "Choose a valid Minecraft world before rebuilding the map.": (
        "Selecciona un mundo válido de Minecraft antes de reconstruir el mapa."
    ),
    "Welcome to Cartography": "Te damos la bienvenida a Cartography",
    "Choose your Northstar mods folder to get started. This is the only required path. Keep Cartography's distribution folder together for its bundled tools. Texture packs are optional, and Java is only needed to upgrade legacy worlds.": (
        "Para empezar, selecciona la carpeta de mods de Northstar. Es la única "
        "ruta obligatoria. Mantén junta la carpeta de distribución de Cartography "
        "para conservar sus herramientas. Los paquetes de recursos son opcionales; "
        "Java solo se necesita para actualizar mundos antiguos."
    ),
    "Continue": "Continuar",
    "Manage map output and texture-pack options.": (
        "Administra la carpeta de salida de mapas y las opciones de paquetes de recursos."
    ),
    "Save": "Guardar",
    "Texture Pack URL Required": (
        "Se necesita la URL del paquete de recursos"
    ),
    "Enter a direct HTTPS URL to a Minecraft Java resource pack.": (
        "Escribe una URL HTTPS directa a un paquete de recursos de Minecraft Java."
    ),
    "Select the Mods Folder": "Seleccionar carpeta de mods",
    "Choose the folder named R2Northstar\\mods inside your Titanfall 2 installation.": (
        "Selecciona la carpeta R2Northstar\\mods dentro de la instalación de Titanfall 2."
    ),
    "Restart Titanfall 2": "Reiniciar Titanfall 2",
    "Titanfall 2 is still open. Close it completely and reopen it before playing this map so the updated mod files load correctly.": (
        "Titanfall 2 sigue abierto. Ciérralo por completo y vuelve a abrirlo "
        "antes de jugar este mapa para que se carguen los archivos actualizados."
    ),
    "Frontier Defense Warning": "Advertencia de Frontier Defense",
    "Rebuild Map ID": "Reconstruir ID del mapa",
    "Map IDs must use the mp_ prefix and be at most 15 characters. Use Rebuild from Minecraft to shorten this map's ID.": (
        "Los ID de mapa deben comenzar con «mp_» y tener como máximo 15 caracteres. "
        "Usa Reconstruir desde Minecraft para acortar el ID."
    ),
    "Could Not Activate AI Modes": "No se pudieron activar los modos de IA",
    "The installed map record could not be found.": (
        "No se encontró el registro del mapa instalado."
    ),
    "AI Requirements Not Ready": "Faltan requisitos para la IA",
    "The map still needs all Recast navmeshes and its native .ain graph before these modes can be enabled.": (
        "El mapa todavía necesita todas las mallas de navegación Recast y su "
        "grafo .ain nativo antes de activar estos modos."
    ),
    "Invalid Minecraft World": "El mundo de Minecraft no es válido",
    "The selected folder does not contain level.dat.": (
        "La carpeta seleccionada no contiene level.dat."
    ),
    "Choose a map name and output folder to preview the map ID and mod name.": (
        "Elige un nombre para el mapa y una carpeta de salida para ver una "
        "vista previa del ID y del nombre del mod."
    ),
    "Cancel Map Build": "Cancelar creación del mapa",
    "Are you sure you want to cancel this map build?": (
        "¿Seguro que quieres cancelar la creación de este mapa?"
    ),
    "Are you sure you want to cancel this map build? The currently installed map will be left unchanged.": (
        "¿Seguro que quieres cancelar la creación de este mapa? El mapa instalado no sufrirá cambios."
    ),
    "Choose a Minecraft world folder first.": (
        "Primero selecciona la carpeta de un mundo de Minecraft."
    ),
    "The world or import range changed. Analyze again before creating the map.": (
        "Cambió el mundo o el rango de importación. Vuelve a analizarlo antes de crear el mapa."
    ),
    "Analysis Required": "Se necesita analizar el mundo",
    "Analyze the Minecraft world before conversion.": (
        "Analiza el mundo de Minecraft antes de convertirlo."
    ),
    "Invalid Map Name": "El nombre del mapa no es válido",
    "Choose a valid map and mod name.": (
        "Elige un nombre válido para el mapa y el mod."
    ),
    "Background Preparation Failed": "Falló la preparación en segundo plano",
    "Background preparation failed:\n\n": "Falló la preparación en segundo plano:\n\n",
    "Select a battery game mode to configure this value.": (
        "Selecciona un modo de juego con baterías para configurar este valor."
    ),
    "Could Not Start Update": "No se pudo iniciar la actualización",
    "Community Preview Unavailable": "La vista previa de Community no está disponible",
    "Community Map Download Failed": "Falló la descarga del mapa de Community",
    "Invalid Map Display Name": "El nombre visible del mapa no es válido",
    "0 Minecraft ports found.": "No se encontraron mapas de Minecraft.",
    "Could not scan the configured mods folder: ": (
        "No se pudo revisar la carpeta de mods configurada: "
    ),
    "Duplicate community map": "Duplicar mapa de Community",
    "Duplicate community map to edit": "Duplicar el mapa de Community para editarlo",
    "Delete downloaded Community map": "Eliminar mapa descargado de Community",
    "Edit map settings": "Editar ajustes del mapa",
    "Delete map mod": "Eliminar mod del mapa",
    "Could Not Save Sorting Preference": (
        "No se pudo guardar el orden de los mapas"
    ),
    "Invalid Advanced Settings Coordinates": (
        "Las coordenadas de los ajustes avanzados no son válidas"
    ),
    "Community Map Duplication Failed": "Falló la duplicación del mapa de Community",
    "Could Not Delete Map": "No se pudo eliminar el mapa",
    "RecastDemo.exe Not Found": "No se encontró RecastDemo.exe",
    "Attrition, Bounty Hunt, and Frontier Defense require the Northstar-compatible RecastDemo.exe. Place it beside Cartography or deselect those modes.": (
        "Attrition, Bounty Hunt y Frontier Defense necesitan RecastDemo.exe "
        "compatible con Northstar. Colócalo junto a Cartography o desmarca esos modos."
    ),
    "Could Not Choose Map ID": "No se pudo elegir el ID del mapa",
    "Could Not Save Configuration": "No se pudo guardar la configuración",
    "Cancelling...": "Cancelando...",
    "Could Not Check Titanfall 2": "No se pudo comprobar el estado de Titanfall 2",
    "AI Graph Source Unavailable": "El origen del grafo de IA no está disponible",
    "Waiting for buildainfile to create the AI graph.": (
        "Esperando a que buildainfile cree el grafo de IA."
    ),
    "Waiting for buildainfile to create a new AI graph.": (
        "Esperando a que buildainfile cree un grafo de IA nuevo."
    ),
    "Graph detected; waiting for the file write to finish...": (
        "Se detectó el grafo; esperando a que termine de escribirse..."
    ),
    "Graph created. Click Enable NPCs.": (
        "Se creó el grafo. Pulsa Activar NPC."
    ),
    "Analyzing...": "Analizando...",
    "Retry Analysis": "Reintentar análisis",
    "Invalid Import Range": "El rango de importación no es válido",
    "Diagnostic Log Unavailable": "El registro de diagnóstico no está disponible",
    "The background build did not produce a prepared map.": (
        "La creación en segundo plano no generó un mapa preparado."
    ),
    "Could Not Install Prepared Map": "No se pudo instalar el mapa preparado",
    "This map has fewer than two valid connected sites.": (
        "Este mapa tiene menos de dos ubicaciones conectadas válidas."
    ),
    "Invalid Loading Screen Image": "La imagen de pantalla de carga no es válida",
    "Invalid Minecraft Resource Pack": (
        "El paquete de recursos de Minecraft no es válido"
    ),
    "Could Not Cancel Build": "No se pudo cancelar la creación",
    "Could Not Install AI Graph": "No se pudo instalar el grafo de IA",
    "Could Not Cancel Background Preparation": (
        "No se pudo cancelar la preparación en segundo plano"
    ),
    "Could Not Remove Temporary Map Data": (
        "No se pudieron eliminar los datos temporales del mapa"
    ),
    "Could Not Remove Upgraded World Copy": (
        "No se pudo eliminar la copia actualizada del mundo"
    ),
    "Could Not Cancel World Analysis": "No se pudo cancelar el análisis del mundo",
    "Create and Install Map": "Crear e instalar mapa",
    "Editing": "Editando",
    "Custom loading screen installed in this mod.": (
        "Se instaló una pantalla de carga personalizada en este mod."
    ),
    "Choose a world and continue to start analysis.": (
        "Elige un mundo y continúa para iniciar el análisis."
    ),
    "Choose a world to preview the mod name, map ID and console commands.": (
        "Elige un mundo para ver una vista previa del nombre del mod, el ID del mapa y los comandos de consola."
    ),
    "Copy the launch command and start Titanfall 2 to play this map.": (
        "Copia el comando de inicio y abre Titanfall 2 para jugar este mapa."
    ),
    "The image is center-cropped and resized to 1920 × 1080 (16:9).": (
        "La imagen se recorta desde el centro y se redimensiona a 1920 × 1080 (16:9)."
    ),
    "Use Rebuild Map only if you changed your Minecraft world. For Cartography settings changes, use Save Changes; the map does not need to be rebuilt. Map IDs longer than 15 characters will be shortened during this rebuild.\n\nContinue?": (
        "Utiliza la función Reconstruir mapa únicamente si realizaste cambios "
        "en tu mundo de Minecraft. Para cambios de configuración en "
        "Cartography, usa Guardar cambios; no hace falta reconstruir el mapa. "
        "Los ID de más de 15 caracteres se acortarán durante esta "
        "reconstrucción.\n\n¿Quieres continuar?"
    ),
    "Some chunks still use pre-1.13 numeric block IDs, even though the world metadata reports Minecraft 1.20.6. Cartography can create a temporary copy of the selected range and upgrade it with the official Minecraft 1.20.6 server. This may download the server JAR and take several minutes; the original save will not be modified. Continuing confirms acceptance of the Minecraft EULA. Continue?": (
        "Algunos fragmentos todavía usan ID numéricos de bloques anteriores "
        "a Minecraft 1.13, aunque los metadatos indiquen la versión 1.20.6. "
        "Cartography puede crear una copia temporal del rango seleccionado y "
        "actualizarla con el servidor oficial de Minecraft 1.20.6. Esto puede "
        "descargar el archivo JAR del servidor y tardar varios minutos; la "
        "partida original no se modificará. Al continuar, aceptas el EULA de "
        "Minecraft. ¿Quieres continuar?"
    ),
    "Import dimensions (W × L × H):": "Dimensiones de importación (ancho × largo × alto):",
    "Choose a Java world to analyze and convert. Import the whole map by default, or turn that option off to enter an inclusive block range.": (
        "Elige un mundo de Java para analizar y convertir. De forma "
        "predeterminada se importa el mapa completo; desactiva esa opción "
        "para indicar un rango de bloques."
    ),
    "The selected folder does not contain level.dat.": (
        "La carpeta seleccionada no contiene level.dat."
    ),
    "Desktop Shortcut": "Acceso directo del escritorio",
    "Installation folder": "Carpeta de instalación",
    "Preparing the update...": "Preparando la actualización...",
    "Checking the latest Cartography release...": (
        "Buscando la última versión de Cartography..."
    ),
    "Download the latest release...": "Descargando la última versión...",
    "Select an installation folder": "Selecciona una carpeta de instalación",
    "Map Saved": "Mapa guardado",
    "Map saved successfully.": "El mapa se guardó correctamente.",
    "Copy": "Copiar",
    "Duplicate": "Duplicar",
    "Community": "Community",
    "Report bug": "Reportar un error",
    "Share map": "Compartir mapa",
    "Share this map with friends or submit it to Community": (
        "Compartir este mapa con amistades o enviarlo a Community"
    ),
    "You have unsaved changes. Are you sure you want to lose them?": (
        "Hay cambios sin guardar. ¿Seguro que quieres descartarlos?"
    ),
    "Analysis completed, but background map preparation failed.": (
        "El análisis terminó, pero falló la preparación del mapa en segundo plano."
    ),
    "Choose your Northstar mods folder to get started. This is the only required path. Keep Cartography's distribution folder together for its bundled tools. Texture packs are optional, and Java is only needed to upgrade legacy worlds.": (
        "Para empezar, selecciona la carpeta de mods de Northstar. Es la única "
        "ruta obligatoria. Mantén junta la carpeta de distribución de Cartography "
        "para conservar sus herramientas. Los paquetes de recursos son opcionales; "
        "Java solo se necesita para actualizar mundos antiguos."
    ),
    "Recommended scale: 100% (1 Minecraft block = 1 meter).\nStanding Pilot: under 2 blocks; crouching Pilot: under 1.5 blocks.\nStanding Titan: 7 blocks; crouching Titan: 4 blocks.": (
        "Escala recomendada: 100 % (1 bloque de Minecraft = 1 metro).\n"
        "Piloto de pie: menos de 2 bloques; agachado: menos de 1,5 bloques.\n"
        "Titán de pie: 7 bloques; agachado: 4 bloques."
    ),
    "Once created, click Enable NPCs.": "Cuando se cree, pulsa Activar NPC.",
    "The update could not be completed.": "No se pudo completar la actualización.",
    "Installation folder required": "Se necesita una carpeta de instalación",
    "Create a Minecraft Map": "Crear mapa de Minecraft",
    "Copy the map launch command": "Copiar el comando de inicio del mapa",
    "Could Not Cancel Build": "No se pudo cancelar la creación",
    "Cancel Map Build": "Cancelar creación del mapa",
    "No valid community map packages could be displayed.": (
        "No se pudieron mostrar paquetes de mapas válidos."
    ),
    "This Community map is already available in My Maps.": (
        "Este mapa de Community ya está disponible en Mis mapas."
    ),
    "No community maps match the selected filters.": (
        "Ningún mapa de Community coincide con los filtros seleccionados."
    ),
    "No community map packages are currently available.": (
        "En este momento no hay paquetes de mapas disponibles."
    ),
    "No community map packages were found in the Community folder.": (
        "No se encontraron paquetes de mapas en la carpeta de Community."
    ),
    "Map conversion completed successfully.": (
        "La conversión del mapa se completó correctamente."
    ),
    "Your map was submitted for review. Thank you for your submission.": (
        "Tu mapa fue enviado para revisión. Gracias por tu postulación."
    ),
    "Report received. Reference ID: ": "Reporte recibido. ID de referencia: ",
    "The secure reporting service has not been configured.": (
        "El servicio seguro de reportes no está configurado."
    ),
    "Choose no more than ": "Selecciona como máximo ",
    " attachments.": " archivos adjuntos.",
    "Could not add ": "No se pudo agregar ",
    ": ": ": ",
    "Dynamic cycles are not implemented in-game.": (
        "Los ciclos dinámicos todavía no están implementados en el juego."
    ),
    "Weather effects are not implemented in-game.": (
        "Los efectos climáticos todavía no están implementados en el juego."
    ),
    "Rain": "Lluvia",
    "Snow": "Nieve",
    "Storm": "Tormenta",
    "Unknown": "Desconocido",
    "Share with friends": "Compartir con amistades",
    "Compartir mapa": "Compartir mapa",
    "Send to Community": "Enviar a Community",
    "Community submission": "Envío a Community",
    "New update": "Nueva actualización",
    "Update App": "Actualizar aplicación",
    "Create a desktop shortcut": "Crear acceso directo en el escritorio",
    "Cancel Update": "Cancelar actualización",
    "Canceling the update...": "Cancelando la actualización...",
    "Update cancelled.": "Actualización cancelada.",
    "No se pudo crear el ZIP": "No se pudo crear el ZIP",
    "No se pudo abrir Descargas": "No se pudo abrir Descargas",
    "Publicar": "Publicar",
    "Tamaño": "Tamaño",
    "Choose a World": "Selecciona un mundo",
    "Custom loading screen selected; a copy will be saved in the mod.": (
        "Se seleccionó una pantalla de carga personalizada; se guardará una copia en el mod."
    ),
    "Cartography will continue the analysis, but could not create its diagnostic log:\n": (
        "Cartography continuará el análisis, pero no pudo crear el registro de diagnóstico:\n"
    ),
    "\n\nRetry as a full conversion? This may repeat the same failure.": (
        "\n\n¿Quieres reintentar la conversión completa? Es posible que vuelva a ocurrir el mismo error."
    ),
    "No community map packages were found in the Community folder.": (
        "No se encontraron paquetes de mapas en la carpeta de Community."
    ),
    "Map scale": "Escala del mapa",
    "Map and Mod Name": "Nombre del mapa y del mod",
    "Duplicate": "Duplicar",
    "Delete downloaded Community map": "Eliminar mapa descargado de Community",
    "Share map": "Compartir mapa",
    "Report this error": "Reportar este error",
    "El ZIP se creó en ": "El ZIP se creó en ",
    "Open in Explorer": "Abrir en el Explorador",
    "The selected preset controls the map's baked day/night lighting. Use Rebuild Map with Selected Environment to compile it into the map. Save Changes alone stores presets and updates environment entities, but cannot rebake an existing BSP's lightmaps. The sky remains the map's fixed skybox; no night sky asset is currently provided. Weather and dynamic cycles are not implemented in-game.": (
        "El preajuste seleccionado controla la iluminación de día y noche "
        "incorporada al mapa. Usa Reconstruir mapa con el entorno seleccionado "
        "para aplicarlo. Guardar cambios almacena los preajustes y actualiza "
        "las entidades del entorno, pero no puede volver a generar los mapas "
        "de luz de un BSP existente. El cielo permanece fijo; no hay una imagen "
        "nocturna disponible. El clima y los ciclos dinámicos todavía no están "
        "implementados en el juego."
    ),
    "Environment Presets": "Preajustes de entorno",
    "Rebuild Map with Selected Environment": (
        "Reconstruir mapa con el entorno seleccionado"
    ),
    "New": "Nuevo",
    "Rename": "Renombrar",
    "Illustrative preview only; it is not a render of the selected map.": (
        "Vista previa ilustrativa; no es una representación del mapa seleccionado."
    ),
    "Time and Lighting": "Hora e iluminación",
    "Enable shadows": "Activar sombras",
    "Fog and Weather": "Niebla y clima",
    "Enable fog": "Activar niebla",
    "Enable day/night cycle": "Activar ciclo de día y noche",
    "Enable dynamic weather": "Activar clima dinámico",
    "Choose…": "Elegir…",
    "Choose color": "Elegir color",
    "Dynamic Cycles": "Ciclos dinámicos",
    "Downloading Cartography...": "Descargando Cartography...",
    "Installing Cartography files...": "Instalando los archivos de Cartography...",
    "Verifying and unpacking Cartography...": (
        "Verificando y extrayendo Cartography..."
    ),
    "Preparing installation...": "Preparando la instalación...",
    "Preparing the update...": "Preparando la actualización...",
    "The Cartography download is not publicly available yet. The distribution repository may still be private, or it does not have a published release.": (
        "La descarga de Cartography todavía no está disponible públicamente. "
        "Es posible que el repositorio de distribución siga siendo privado o "
        "que todavía no tenga una versión publicada."
    ),
    "GitHub could not provide release information.": (
        "GitHub no pudo proporcionar información de la versión."
    ),
    "GitHub returned invalid release information.": (
        "GitHub devolvió información de versión no válida."
    ),
    "The downloaded Cartography package is not a valid ZIP file.": (
        "El paquete descargado de Cartography no es un archivo ZIP válido."
    ),
    "The package contains an unsupported symbolic link.": (
        "El paquete contiene un enlace simbólico no admitido."
    ),
    "The package does not contain a Cartography executable.": (
        "El paquete no contiene un ejecutable de Cartography."
    ),
    "The package is missing required application files: ": (
        "Al paquete le faltan archivos necesarios de la aplicación: "
    ),
    "Could not load the loading-screen image: ": (
        "No se pudo cargar la imagen de la pantalla de carga: "
    ),
    "Could not load map action icon: ": "No se pudo cargar el icono de acción: ",
    "Unknown": "Desconocido",
    "Updating Cartography": "Actualizando Cartography",
    "Cartography was updated and is starting.": (
        "Cartography se actualizó y se está iniciando."
    ),
    "The update could not be completed.": (
        "No se pudo completar la actualización."
    ),
    "Cartography Update Failed": "Falló la actualización de Cartography",
    "Desktop Shortcut": "Acceso directo del escritorio",
    "Cartography Setup": "Instalación de Cartography",
    "Choose an installation folder": "Seleccionar carpeta de instalación",
    "Northstar mods folder (R2Northstar\\mods)": (
        "Carpeta de mods de Northstar (R2Northstar\\mods)"
    ),
    "Choose the Northstar mods folder": (
        "Seleccionar la carpeta de mods de Northstar"
    ),
    "Northstar folder required": "Se necesita la carpeta de Northstar",
    "Choose an existing Northstar R2Northstar\\mods folder.": (
        "Selecciona una carpeta R2Northstar\\mods de Northstar existente."
    ),
    "Northstar folder was not saved": (
        "No se guardó la carpeta de Northstar"
    ),
    "Could not save the Northstar mods folder: ": (
        "No se pudo guardar la carpeta de mods de Northstar: "
    ),
    "Preparing installation...": "Preparando la instalación...",
    "Cartography was installed successfully.": (
        "Cartography se instaló correctamente."
    ),
    "Installation failed.": "Falló la instalación.",
    "Installation folder required": "Se necesita una carpeta de instalación",
    "Choose where Cartography should be installed.": (
        "Selecciona dónde quieres instalar Cartography."
    ),
    "Cartography was installed, but Windows could not start it.": (
        "Cartography se instaló, pero Windows no pudo iniciarlo."
    ),
    "Rebuild from the Minecraft world so the selected time and sunlight are baked into the map.": (
        "Reconstruye el mundo de Minecraft para incorporar al mapa la hora y la luz solar seleccionadas."
    ),
    "Time of day": "Hora del día",
    "The maximum elevation at midday; the actual sun angle follows the selected time of day.": (
        "La elevación máxima al mediodía; el ángulo real del sol depende de la hora seleccionada."
    ),
    "When unchecked, directional sunlight is replaced with ambient light to remove its baked shadows. Lighting will be flatter, and individual point lights may still cast shadows. Rebuild the map.": (
        "Si se desmarca, la luz solar direccional se reemplaza por luz ambiental "
        "para quitar las sombras incorporadas. La iluminación será más plana y "
        "algunas luces puntuales aún podrán proyectar sombras. Reconstruye el mapa."
    ),
    "Sun azimuth": "Azimut solar",
    "Peak sun elevation": "Elevación solar máxima",
    "Light color": "Color de la luz",
    "Light intensity": "Intensidad de la luz",
    "Distance from the camera where fog begins, in Titanfall world units. Fog reaches its configured density at Visibility distance. At 100% map scale, one Minecraft block is 37.92 units.": (
        "Distancia desde la cámara a la que comienza la niebla, en unidades de "
        "Titanfall. La niebla alcanza su densidad configurada en Distancia de "
        "visibilidad. Al 100 % de escala, un bloque de Minecraft equivale a 37,92 unidades."
    ),
    "Distance where fog reaches its maximum density, in Titanfall world units. Must be greater than Fog starts at.": (
        "Distancia a la que la niebla alcanza su densidad máxima, en unidades "
        "de Titanfall. Debe ser mayor que el inicio de la niebla."
    ),
    "Weather effects are not implemented in-game yet.": (
        "Los efectos climáticos todavía no están implementados en el juego."
    ),
    "Fog color": "Color de la niebla",
    "Fog starts at (TF2 units)": "La niebla comienza a (unidades de TF2)",
    "Visibility distance (units)": "Distancia de visibilidad (unidades)",
    "Fog density": "Densidad de la niebla",
    "Weather": "Clima",
    "Weather intensity": "Intensidad del clima",
    "Dynamic day/night cycles are not implemented in-game yet.": (
        "Los ciclos dinámicos de día y noche todavía no están implementados en el juego."
    ),
    "Dynamic weather is not implemented in-game yet.": (
        "El clima dinámico todavía no está implementado en el juego."
    ),
    "Cycle duration (minutes)": "Duración del ciclo (minutos)",
    "Weather interval (minutes)": "Intervalo del clima (minutos)",
    "Rename Preset": "Cambiar nombre del preajuste",
    "Preset name:": "Nombre del preajuste:",
    "Preset Limit": "Límite de preajustes",
    "Invalid Preset Name": "El nombre del preajuste no es válido",
    "Enter a preset name containing 1 to 48 characters.": (
        "Escribe un nombre de preajuste de entre 1 y 48 caracteres."
    ),
    "Duplicate Preset Name": "El nombre del preajuste está duplicado",
    "Each environment preset must have a unique name.": (
        "Cada preajuste de entorno debe tener un nombre único."
    ),
    "Keep One Preset": "Conservar un preajuste",
    "A map must keep at least one environment preset.": (
        "El mapa debe conservar al menos un preajuste de entorno."
    ),
    "Report this error": "Reportar este error",
    "Short summary of the problem": "Resumen breve del problema",
    "Error title": "Título del error",
    "What were you doing, and what did you expect to happen?": (
        "¿Qué estabas haciendo y qué esperabas que ocurriera?"
    ),
    "Description": "Descripción",
    "Mod folder name, if applicable": "Nombre de la carpeta del mod, si corresponde",
    "Affected mod (recommended)": "Mod afectado (recomendado)",
    "No affected mod selected": "Sin un mod asociado",
    "Add bug report attachments": "Agregar archivos adjuntos al reporte",
    "Bug report attachments (*.txt *.log *.json *.png *.jpg *.jpeg *.zip *.dmp);;All files (*)": (
        "Archivos adjuntos del reporte (*.txt *.log *.json *.png *.jpg *.jpeg *.zip *.dmp);;Todos los archivos (*)"
    ),
    "Submitting report...": "Enviando el reporte...",
    "The secure reporting service has not been deployed yet. The report form is unavailable until it is configured.": (
        "El servicio seguro de reportes todavía no está publicado. El formulario "
        "no estará disponible hasta que se configure."
    ),
    "Enter an error title with at least 3 characters.": (
        "Escribe un título de error de al menos 3 caracteres."
    ),
    "Describe what happened in at least 5 characters.": (
        "Describe lo ocurrido con al menos 5 caracteres."
    ),
    "The description must be no longer than 20000 characters.": (
        "La descripción no puede superar los 20 000 caracteres."
    ),
    "The secure reporting service has not been configured.": (
        "El servicio seguro de reportes no está configurado."
    ),
    "Cancel": "Cancelar",
    "Submit report": "Enviar reporte",
    "Add attachments": "Agregar archivos adjuntos",
    "Remove selected": "Quitar selección",
    "Recommended: attach the affected mod or relevant logs. Up to 5 files, 5 MB each (15 MB total).": (
        "Recomendación: adjunta el mod afectado o los registros pertinentes. "
        "Hasta 5 archivos, de 5 MB cada uno (15 MB en total)."
    ),
    "Describe what happened. Reports are sent to Cartography's private bug tracker only after you submit them; there is no report history in the app.": (
        "Describe lo ocurrido. Los reportes se envían al registro privado de "
        "errores de Cartography solo cuando los envías; la aplicación no guarda "
        "un historial de reportes."
    ),
    "OK": "Aceptar",
    "Yes": "Sí",
    "No": "No",
    "Discard": "Descartar",
    "Close": "Cerrar",
    "Apply": "Aplicar",
    "Open": "Abrir",
    "Select": "Seleccionar",
    "All files (*)": "Todos los archivos (*)",
    "PREPARING YOUR MAP WORKSPACE": "PREPARANDO TU ESPACIO DE TRABAJO",
    "NAVIGATION": "NAVEGACIÓN",
    "Select All": "Seleccionar todo",
    "Unselect All": "Deseleccionar todo",
    "Community Maps": "Mapas de Community",
    "Browse and download Community maps from GitHub. Hover over a map to preview its gallery.": (
        "Explora y descarga mapas de Community desde GitHub. Pasa el cursor "
        "sobre un mapa para ver su galería."
    ),
    "No community map packages were found in the Community folder.": (
        "No se encontraron paquetes de mapas en la carpeta de Community."
    ),
    "No valid community map packages could be displayed.": (
        "No se pudieron mostrar paquetes de mapas válidos."
    ),
    "No community map packages are currently available.": (
        "En este momento no hay paquetes de mapas disponibles."
    ),
    "No community maps match the selected filters.": (
        "Ningún mapa de Community coincide con los filtros seleccionados."
    ),
    "← Community": "← Community",
    "Download Map": "Descargar mapa",
    "Gallery": "Galería",
    "Northstar Map Output": "Carpeta de mapas de Northstar",
    "Browse...": "Examinar...",
    "Choose the mods folder itself, usually Titanfall2\\R2Northstar\\mods.": (
        "Selecciona la carpeta de mods, que normalmente es "
        "Titanfall2\\R2Northstar\\mods."
    ),
    "Minecraft Texture Packs": "Paquetes de recursos de Minecraft",
    "Clear": "Limpiar",
    "Clear texture pack": "Limpiar",
    "OR": "O",
    "Download Pack": "Descargar paquete",
    "Texture packs are applied when you create a new map or rebuild an existing map. They do not affect maps that have already been ported.": (
        "Los paquetes de recursos se aplican al crear un mapa o reconstruir "
        "uno existente. No afectan a los mapas que ya se convirtieron."
    ),
    "Press Enter to save": "Pulsa Intro para guardar",
    "Loading Screen": "Pantalla de carga",
    "The image is center-cropped and resized to 1920 × 1080 (16:9).": (
        "La imagen se recorta desde el centro y se redimensiona a 1920 × 1080 (16:9)."
    ),
    "Default loading screen image (1920 × 1080)": (
        "Imagen predeterminada de pantalla de carga (1920 × 1080)"
    ),
    "Choose Loading Screen…": "Elegir pantalla de carga…",
    "Delete": "Eliminar",
    "Map Actions": "Acciones del mapa",
    "Delete Mod": "Eliminar mod",
    "Interactive Blocks": "Bloques interactivos",
    "Enable interactive Minecraft blocks (press E)": (
        "Activar bloques interactivos de Minecraft (pulsa E)"
    ),
    "Settings Mode": "Modo de ajustes",
    "Easy Mode": "Modo sencillo",
    "Advanced Mode": "Modo avanzado",
    "Easy Mode shows Regenerate controls. Advanced Mode shows Player Spawning, Object Spawning, and Desired Batteries.": (
        "El modo sencillo muestra los controles de regeneración. El modo "
        "avanzado muestra la aparición de jugadores y objetos, y las baterías deseadas."
    ),
    "Regenerate": "Regenerar",
    "Selected locations are regenerated when saving. Navmeshes are rebuilt only with Rebuild from Minecraft.": (
        "Las ubicaciones seleccionadas se regeneran al guardar. Las mallas de "
        "navegación solo se reconstruyen con Reconstruir desde Minecraft."
    ),
    "Regenerate Pilot Spawns": "Regenerar puntos de aparición de pilotos",
    "Regenerate Titan Spawns": "Regenerar puntos de aparición de Titanes",
    "Regenerate Flag Locations": "Regenerar ubicaciones de banderas",
    "Regenerate Amped Hardpoint Locations": (
        "Regenerar ubicaciones de puntos estratégicos amplificados"
    ),
    "Regenerate Bounty Hunt Deposit Banks": (
        "Regenerar bancos de depósito de Caza de recompensas"
    ),
    "Regenerate Drop Pods": "Regenerar cápsulas de despliegue",
    "Regenerate Battery Locations": "Regenerar ubicaciones de baterías",
    "Regenerate Frontier Defense": "Regenerar Frontier Defense",
    "Desired Batteries": "Baterías deseadas",
    "Game Modes to Include": "Modos de juego que se incluirán",
    "Select the gamemodes you want to make compatible with the mod.": (
        "Selecciona los modos de juego que quieres habilitar para este mod."
    ),
    "Player Spawning": "Aparición de jugadores",
    "First Spawn Sets": "Conjuntos iniciales de aparición",
    "First Spawn Set Team A": "Conjunto inicial de aparición del equipo A",
    "First Spawn Set Team B": "Conjunto inicial de aparición del equipo B",
    "Pilot Respawn Zones": "Zonas de reaparición de pilotos",
    "Titan Respawn Zones": "Zonas de reaparición de Titanes",
    "Object Spawning": "Aparición de objetos",
    "CTF Flag Locations": "Ubicaciones de banderas de CTF",
    "Flag Team A": "Bandera del equipo A",
    "Flag Team B": "Bandera del equipo B",
    "LTS Battery Locations": "Ubicaciones de baterías de LTS",
    "Battery 1": "Batería 1",
    "Battery 2": "Batería 2",
    "Battery 3": "Batería 3",
    "Live Fire flag location": "Ubicación de la bandera de Fuego real",
    "Flag location": "Ubicación de la bandera",
    "Hardpoint locations": "Ubicaciones de puntos estratégicos",
    "Hardpoint A": "Punto estratégico A",
    "Hardpoint B": "Punto estratégico B",
    "Hardpoint C": "Punto estratégico C",
    "Bounty Hunt bank locations": "Ubicaciones de bancos de Caza de recompensas",
    "Bank 1": "Banco 1",
    "Bank 2": "Banco 2",
    "Frontier Defense locations": "Ubicaciones de Defensa Fronteriza",
    "Harvester location (FD)": "Ubicación del Harvester (FD)",
    "Bank location (FD)": "Ubicación del banco (FD)",
    "Enter coordinates as three space-separated values (x y z).": (
        "Introduce las coordenadas como tres valores separados por espacios "
        "(x y z)."
    ),
    "Back to Maps": "Volver a mis mapas",
    "Save Changes": "Guardar cambios",
    "Add any number of preferred respawn areas. Safe spawns are selected within 15 m of each coordinate.": (
        "Agrega las zonas de reaparición que quieras. Los puntos seguros se "
        "eligen a menos de 15 m de cada coordenada."
    ),
    "+ Add Zone": "+ Agregar zona",
    "Remove": "Quitar",
    "Saved Minecraft world folder": "Carpeta del mundo de Minecraft guardado",
    "Change Map Folder": "Cambiar carpeta del mapa",
    "Map scale": "Escala del mapa",
    "Cancel": "Cancelar",
    "Create a Northstar Map": "Crear un mapa de Northstar",
    "Choose a Java world to analyze and convert. Import the whole map by default, or turn that option off to enter an inclusive block range.": (
        "Elige un mundo de Java para analizar y convertir. De forma "
        "predeterminada se importa el mapa completo; desactiva esa opción "
        "para indicar un rango de bloques."
    ),
    "Choose World…": "Elegir mundo…",
    "Import the whole map": "Importar el mapa completo",
    "Map Scale": "Escala del mapa",
    "Import Range (Optional)": "Rango de importación (opcional)",
    "With whole-map import off, enter From and To coordinates in Minecraft block units, in either order.": (
        "Si desactivas la importación completa, indica las coordenadas Desde "
        "y Hasta en bloques de Minecraft, en cualquier orden."
    ),
    "From": "Desde",
    "To": "Hasta",
    "Choose a world and continue to start analysis.": (
        "Elige un mundo y continúa para iniciar el análisis."
    ),
    "Analyzing world...": "Analizando el mundo...",
    "World Analysis": "Análisis del mundo",
    "Map and Mod Name": "Nombre del mapa y del mod",
    "This name is used for the Minecraft map display name, Northstar mod, map ID and launch commands. It defaults to the in-game world name.": (
        "Este nombre se usa para el nombre visible del mapa de Minecraft, el "
        "mod de Northstar, el ID del mapa y los comandos de inicio. De forma "
        "predeterminada se usa el nombre del mundo."
    ),
    "Defaults to the selected Minecraft world name": (
        "De forma predeterminada, usa el nombre del mundo de Minecraft seleccionado"
    ),
    "Choose a world to preview the mod name, map ID and console commands.": (
        "Elige un mundo para ver una vista previa del nombre del mod, el ID del mapa y los comandos de consola."
    ),
    "Loading Screen (Optional)": "Pantalla de carga (opcional)",
    "Custom loading screens are center-cropped and resized to 1920 × 1080 (16:9).": (
        "Las pantallas de carga personalizadas se recortan desde el centro y "
        "se redimensionan a 1920 × 1080 (16:9)."
    ),
    "Misc": "Varios",
    "Desired batteries": "Baterías deseadas",
    "Enable all gamemodes": "Activar todos los modos de juego",
    "Select the gamemodes you want to make compatible with the mod.": (
        "Selecciona los modos de juego que quieres habilitar para este mod."
    ),
    "Once created, click Enable NPCs.": "Cuando se cree, pulsa Activar NPC.",
    "Enable NPCs": "Activar NPC",
    "Copy": "Copiar",
    "Create a Northstar Map": "Crear un mapa de Northstar",
    "Map selection": "Selección del mapa",
    "World analysis": "Análisis del mundo",
    "Mod name and view": "Nombre del mod y pantalla",
    "Choose a world and continue to start analysis.": (
        "Elige un mundo y continúa para iniciar el análisis."
    ),
    "Select a map name and output folder to preview the map ID and mod name.": (
        "Elige un nombre para el mapa y una carpeta de salida para ver una vista previa del ID y del nombre del mod."
    ),
    "A relatively compact map for Titanfall 2.": (
        "Un mapa relativamente compacto para Titanfall 2."
    ),
    "A larger map; conversion may take longer or need tuning.": (
        "Un mapa más grande; la conversión puede tardar más o requerir ajustes."
    ),
    "A very large map; conversion limits or performance may be a concern.": (
        "Un mapa muy grande; puede haber límites de conversión o problemas de rendimiento."
    ),
    "A matching Minecraft release name is needed for conversion.": (
        "Se necesita el nombre de una versión de Minecraft correspondiente para convertir el mundo."
    ),
    "The converter will use data from the matching Minecraft release.": (
        "El convertidor usará los datos de la versión de Minecraft correspondiente."
    ),
    "Close to the converter's Minecraft 1.20.6 baseline.": (
        "Cercana a la versión base 1.20.6 de Minecraft del convertidor."
    ),
    "A different Minecraft era; some blocks may need attention.": (
        "Corresponde a otra etapa de Minecraft; puede que algunos bloques requieran atención."
    ),
    "Far from the supported baseline; compatibility may be limited.": (
        "Está lejos de la versión base admitida; la compatibilidad podría ser limitada."
    ),
    "NON-AI Vanilla": "Vanilla sin IA",
    "AI Vanilla": "Vanilla con IA",
    "Northstar game modes": "Modos de juego de Northstar",
    "Amped Hardpoint (Attrition spawns)": (
        "Punto estratégico amplificado (apariciones de Desgaste)"
    ),
    "Frontier Defense": "Defensa Fronteriza",
    "Frontier Defense - Easy": "Defensa Fronteriza - Fácil",
    "Frontier Defense - Normal": "Defensa Fronteriza - Normal",
    "Frontier Defense - Hard": "Defensa Fronteriza - Difícil",
    "Frontier Defense - Master": "Defensa Fronteriza - Maestro",
    "Frontier Defense - Insane": "Defensa Fronteriza - Demencial",
    "Skirmish": "Escaramuza",
    "Pilots vs. Pilots": "Pilotos contra pilotos",
    "Live Fire": "Fuego real",
    "Marked for Death": "Marcado para morir",
    "Free-for-All": "Todos contra todos",
    "Last Titan Standing": "Último Titán en pie",
    "Titan Brawl": "Pelea de Titanes",
    "Capture the Flag": "Capturar la bandera",
    "Amped Hardpoint": "Punto estratégico amplificado",
    "Attrition": "Desgaste",
    "Bounty Hunt": "Caza de recompensas",
    "Gun Game": "Juego de armas",
    "One in the Chamber": "Una bala en la recámara",
    "Sticks and Stones": "Palos y piedras",
    "Titan Tag": "Etiqueta de Titán",
    "Infection": "Infección",
    "Amped Killrace": "Carrera de bajas amplificada",
    "Competitive CTF": "Capturar la bandera competitivo",
    "Free Agents": "Agentes libres",
    "Aegis Titan Brawl": "Pelea de Titanes Aegis",
    "Turbo Titan Brawl": "Pelea de Titanes turbo",
    "Rocket Arena Live Fire": "Arena de cohetes (Fuego real)",
    "Holopilot Live Fire": "Holopiloto (Fuego real)",
    "Titan Free-for-All": "Titanes todos contra todos",
    "Aegis LTS": "Último Titán en pie Aegis",
    "Turbo Last Titan Standing": "Último Titán en pie turbo",
    "Coliseum": "Coliseo",
    "Hide and Seek": "Escondidas",
    "Sandbox": "Sandbox",
    "The Hidden": "El oculto",
    "Daylight": "Luz del día",
    "clear": "Despejado",
    "rain": "Lluvia",
    "snow": "Nieve",
    "storm": "Tormenta",
    "Share map": "Compartir mapa",
    "Share this map with friends or submit it to Community": (
        "Compartir este mapa con amistades o enviarlo a Community"
    ),
    "Share with friends": "Compartir con amistades",
    "Share map with friends": "Compartir mapa con amistades",
    "Share this map with friends": "Compartir este mapa con amistades",
    "Report bug": "Reportar un error",
    "Copy": "Copiar",
    "Download Pack": "Descargar paquete",
    "All game modes": "Todos los modos de juego",
    "Could not load settings: ": "No se pudo cargar la configuración: ",
    "Could not load settings": "No se pudo cargar la configuración",
    "Settings saved successfully.": "La configuración se guardó correctamente.",
    "Map Saved": "Mapa guardado",
    "Map saved successfully.": "El mapa se guardó correctamente.",
    "Map conversion completed successfully.": (
        "La conversión del mapa se completó correctamente."
    ),
    "Copy the launch command and start Titanfall 2 to play this map.": (
        "Copia el comando de inicio y abre Titanfall 2 para jugar este mapa."
    ),
    "Create and Install Map": "Crear e instalar mapa",
    "Map selection": "Selección del mapa",
    "Choose Minecraft World": "Seleccionar mundo de Minecraft",
    "Map display name": "Nombre visible del mapa",
    "Share with friends": "Compartir con amistades",
    "Enviar a Community": "Enviar a Community",
    "Compartir con amistades": "Compartir con amistades",
    "Elegir pantalla de carga": "Elegir pantalla de carga",
    "Agregar capturas (máximo 4)": "Agregar capturas (máximo 4)",
    "Quitar seleccionada": "Quitar seleccionada",
    "Nombre que se mostrará como autor": "Nombre que se mostrará como autor",
    "Describe el mapa, sus características y cualquier detalle útil.": (
        "Describe el mapa, sus características y cualquier detalle útil."
    ),
    "Publicar mapa en Community": "Publicar mapa en Community",
    "Completa la información del mapa. La publicación se enviará de forma privada para revisión antes de aparecer en Community.": (
        "Completa la información del mapa. La publicación se enviará de forma privada para revisión antes de aparecer en Community."
    ),
    "No se seleccionó una imagen": "No se seleccionó una imagen",
    "No se pudo cargar la imagen seleccionada": (
        "No se pudo cargar la imagen seleccionada"
    ),
    "No se pudo abrir la imagen seleccionada.": (
        "No se pudo abrir la imagen seleccionada."
    ),
    "Límite de capturas": "Límite de capturas",
    "Puedes agregar hasta 4 capturas adicionales.": (
        "Puedes agregar hasta 4 capturas adicionales."
    ),
    "Se agregaron las primeras capturas seleccionadas. Puedes incluir hasta 4 imágenes.": (
        "Se agregaron las primeras capturas seleccionadas. Puedes incluir hasta 4 imágenes."
    ),
    "Mapa no disponible": "Mapa no disponible",
    "No se pudo encontrar este mapa en Mis mapas.": (
        "No se pudo encontrar este mapa en Mis mapas."
    ),
    "Publicación no disponible": "Publicación no disponible",
    "El servicio seguro de publicación aún no está configurado.": (
        "El servicio seguro de publicación aún no está configurado."
    ),
    "Hay que guardar los ajustes del mapa": (
        "Hay que guardar los ajustes del mapa"
    ),
    "Este mapa antiguo todavía no tiene sus ajustes guardados. Guárdalos desde los ajustes del mapa antes de publicarlo.": (
        "Este mapa antiguo todavía no tiene sus ajustes guardados. Guárdalos desde los ajustes del mapa antes de publicarlo."
    ),
    "¿Seguro que quieres publicar este mapa en Community? Se enviará con los modos y reglas que tiene configurados ahora y no podrás editarlo después de su publicación.": (
        "¿Seguro que quieres publicar este mapa en Community? Se enviará con los modos y reglas que tiene configurados ahora y no podrás editarlo después de su publicación."
    ),
    "Ir a los ajustes del mapa": "Ir a los ajustes del mapa",
    "Continuar": "Continuar",
    "Enviando el mapa para revisión privada...": (
        "Enviando el mapa para revisión privada..."
    ),
    "Envío recibido": "Envío recibido",
    "No se pudo preparar el mapa": "No se pudo preparar el mapa",
    "No se pudo enviar el mapa": "No se pudo enviar el mapa",
    "No se pudo crear el ZIP": "No se pudo crear el ZIP",
    "No se pudo abrir Descargas": "No se pudo abrir Descargas",
    "Mapa listo para compartir": "Mapa listo para compartir",
    "El ZIP del mapa se creó en Descargas y se abrió seleccionado para que puedas enviarlo a tus amistades.": (
        "El ZIP del mapa se creó en Descargas y se abrió seleccionado para que puedas enviarlo a tus amistades."
    ),
    "Seleccionar pantalla de carga": "Seleccionar pantalla de carga",
    "Seleccionar capturas del mapa": "Seleccionar capturas del mapa",
    "Confirmar publicación": "Confirmar publicación",
    "Capturas adicionales (opcional)": "Capturas adicionales (opcional)",
    "Nombre del mapa": "Nombre del mapa",
    "Descripción": "Descripción",
    "Autor": "Autor",
    "Cancelar": "Cancelar",
    "Publicar": "Publicar",
}

_EXTRA_TRANSLATIONS = {
    "The Cartography update was cancelled.": (
        "Se canceló la actualización de Cartography."
    ),
    "GitHub's release information is invalid.": (
        "La información de la versión de GitHub no es válida."
    ),
    "The release asset's download information or SHA-256 digest is invalid.": (
        "La información de descarga o el resumen SHA-256 del archivo de la "
        "versión no son válidos."
    ),
    "GitHub redirected the download to an untrusted host.": (
        "GitHub redirigió la descarga a un servidor que no es de confianza."
    ),
    "The downloaded package exceeded its published size.": (
        "El paquete descargado supera el tamaño publicado."
    ),
    "The downloaded package size does not match GitHub's release.": (
        "El tamaño del paquete descargado no coincide con el de la versión "
        "publicada en GitHub."
    ),
    "The downloaded package failed its SHA-256 integrity check.": (
        "El paquete descargado no superó la comprobación de integridad SHA-256."
    ),
    "The package contains an unsafe file path.": (
        "El paquete contiene una ruta de archivo no segura."
    ),
    "Choose a folder below a drive or filesystem root.": (
        "Selecciona una carpeta dentro de una unidad o raíz del sistema."
    ),
    "The installation path is not a folder.": (
        "La ruta de instalación no corresponde a una carpeta."
    ),
    "The installation folder must be empty. Choose a new folder.": (
        "La carpeta de instalación debe estar vacía. Selecciona otra carpeta."
    ),
    "The Cartography package has an invalid number of files.": (
        "El paquete de Cartography contiene una cantidad de archivos no válida."
    ),
    "The Cartography package is too large to install.": (
        "El paquete de Cartography es demasiado grande para instalarlo."
    ),
    "The package contains duplicate file paths.": (
        "El paquete contiene rutas de archivo duplicadas."
    ),
    "The latest version is already installed.": (
        "Ya está instalada la última versión."
    ),
    "The embedded executable version does not match the latest GitHub release.": (
        "La versión integrada en el ejecutable no coincide con la última "
        "versión de GitHub."
    ),
    "PowerShell was not found, so the previous Cartography executable could not be removed.": (
        "No se encontró PowerShell, por lo que no se pudo eliminar el "
        "ejecutable anterior de Cartography."
    ),
    "The automatic updater can only run from the Cartography executable.": (
        "El actualizador automático solo puede ejecutarse desde el ejecutable "
        "de Cartography."
    ),
    "The updater received invalid arguments.": (
        "El actualizador recibió parámetros no válidos."
    ),
    "The updater received an invalid Cartography version.": (
        "El actualizador recibió una versión no válida de Cartography."
    ),
    "The secure bug-report endpoint is not configured.": (
        "El servicio seguro para reportar errores no está configurado."
    ),
    "The bug-report service returned an oversized response.": (
        "El servicio de reportes de errores devolvió una respuesta demasiado "
        "grande."
    ),
    "The bug-report service returned an invalid reference ID.": (
        "El servicio de reportes de errores devolvió un ID de referencia no "
        "válido."
    ),
    "The configured folder must be the Titanfall 2 R2Northstar\\mods folder.": (
        "La carpeta configurada debe ser R2Northstar\\mods de Titanfall 2."
    ),
    "The map identifier is not valid for AI graph generation.": (
        "El ID del mapa no es válido para generar el grafo de IA."
    ),
    "Titanfall 2 did not produce a native .ain graph.": (
        "Titanfall 2 no generó un grafo .ain nativo."
    ),
    "The map record does not match the generated AI graph.": (
        "El registro del mapa no coincide con el grafo de IA generado."
    ),
    "The selected map record does not match the map identifier.": (
        "El registro del mapa seleccionado no coincide con su ID."
    ),
    "The selected mod does not contain its compiled map.": (
        "El mod seleccionado no contiene el mapa compilado."
    ),
    "Loading the map in Northstar": "Cargando el mapa en Northstar",
    "Titanfall 2 closed, but Northstar did not exit after the AI graph command.": (
        "Titanfall 2 se cerró, pero Northstar no salió después del comando "
        "para generar el grafo de IA."
    ),
    "The native graph was not updated. Confirm that Northstar loaded the map and executed buildainfile.": (
        "El grafo nativo no se actualizó. Confirma que Northstar cargó el mapa "
        "y ejecutó buildainfile."
    ),
    "Copying the generated .ain graph into the map mod...": (
        "Copiando el grafo .ain generado al mod del mapa..."
    ),
    "Northstar exited without starting Titanfall 2. Check the EA App and Northstar installation.": (
        "Northstar se cerró sin iniciar Titanfall 2. Comprueba EA App y la "
        "instalación de Northstar."
    ),
    "Enter six integer coordinates for the import range.": (
        "Escribe seis coordenadas enteras para el rango de importación."
    ),
    "Fill all six coordinates, or leave all six blank to import the full map.": (
        "Completa las seis coordenadas o déjalas vacías para importar el mapa "
        "completo."
    ),
    "Import range coordinates must be whole numbers.": (
        "Las coordenadas del rango de importación deben ser números enteros."
    ),
    "A Minecraft region file has a truncated header.": (
        "El encabezado de un archivo de región de Minecraft está incompleto."
    ),
    "The world archive does not contain level.dat.": (
        "El archivo del mundo no contiene level.dat."
    ),
    "Community downloads must use an approved HTTPS URL.": (
        "Las descargas de Comunidad deben usar una URL HTTPS aprobada."
    ),
    "The community download redirected to an untrusted host.": (
        "La descarga de Comunidad se redirigió a un servidor que no es de "
        "confianza."
    ),
    "A community download exceeds the permitted size.": (
        "Una descarga de Comunidad supera el tamaño permitido."
    ),
    "The community download was empty.": (
        "La descarga de Comunidad estaba vacía."
    ),
    "The GitHub community catalog has an unsupported format.": (
        "El catálogo de Comunidad de GitHub tiene un formato no compatible."
    ),
    "The GitHub community catalog has an invalid release tag.": (
        "El catálogo de Comunidad de GitHub contiene una etiqueta de versión "
        "no válida."
    ),
    "The GitHub community catalog has an invalid gallery asset.": (
        "El catálogo de Comunidad de GitHub contiene un recurso de galería "
        "no válido."
    ),
    "The GitHub community catalog must contain a map list.": (
        "El catálogo de Comunidad de GitHub debe incluir una lista de mapas."
    ),
    "The GitHub community catalog contains an invalid map.": (
        "El catálogo de Comunidad de GitHub contiene un mapa no válido."
    ),
    "The GitHub community catalog contains an invalid map identity.": (
        "El catálogo de Comunidad de GitHub contiene una identidad de mapa "
        "no válida."
    ),
    "The community gallery is too large to extract.": (
        "La galería de Comunidad es demasiado grande para extraerla."
    ),
    "Choose a valid Northstar mods folder in Configuration.": (
        "Selecciona una carpeta válida de mods de Northstar en Configuración."
    ),
    "The community map path failed validation.": (
        "La ruta del mapa de Comunidad no superó la validación."
    ),
    "The selected map is not a valid installed Community map.": (
        "El mapa seleccionado no es un mapa de Comunidad instalado válido."
    ),
    "The installed Community map record is invalid.": (
        "El registro del mapa de Comunidad instalado no es válido."
    ),
    "Could not derive a unique map identifier.": (
        "No se pudo generar un ID de mapa único."
    ),
    "The Community map's mod.json is invalid.": (
        "El archivo mod.json del mapa de Comunidad no es válido."
    ),
    "Symbolic links are not allowed.": "No se permiten enlaces simbólicos.",
    "The community map metadata is invalid.": (
        "Los metadatos del mapa de Comunidad no son válidos."
    ),
    "The community gallery images are invalid.": (
        "Las imágenes de la galería de Comunidad no son válidas."
    ),
    "The community map identity is invalid.": (
        "La identidad del mapa de Comunidad no es válida."
    ),
    "The community map game-mode settings are invalid.": (
        "Los ajustes de modos de juego del mapa de Comunidad no son válidos."
    ),
    "The community catalog has an invalid map archive.": (
        "El catálogo de Comunidad contiene un archivo de mapa no válido."
    ),
    "The downloaded map does not match the GitHub catalog.": (
        "El mapa descargado no coincide con el catálogo de GitHub."
    ),
    "The startup splash artwork is missing.": (
        "Falta la imagen de la pantalla de inicio."
    ),
    "The world analysis was cancelled.": "Se canceló el análisis del mundo.",
    "Legacy numeric block IDs found. Confirm the temporary upgrade...": (
        "Se encontraron ID numéricos de bloques antiguos. Confirma la "
        "actualización temporal..."
    ),
    "The legacy chunk upgrade was declined; the original world was not changed.": (
        "Se rechazó la actualización de los fragmentos antiguos; el mundo "
        "original no se modificó."
    ),
    "Upgrading a temporary copy with the official Minecraft 1.20.6 server...": (
        "Actualizando una copia temporal con el servidor oficial de Minecraft "
        "1.20.6..."
    ),
    "The Cartography update was cancelled.": (
        "Se canceló la actualización de Cartography."
    ),
    "GitHub's release tag is not a supported Cartography version.": (
        "La etiqueta de versión de GitHub no corresponde a una versión "
        "compatible de Cartography."
    ),
    "The secure bug-report endpoint is not configured.": (
        "El servicio seguro para reportar errores no está configurado."
    ),
    "Choose no more than  attachments.": (
        "Selecciona como máximo la cantidad permitida de archivos adjuntos."
    ),
    "Attachment is no longer available: ": (
        "El archivo adjunto ya no está disponible: "
    ),
    " VALUE  is not a regular file.": " VALUE  no es un archivo normal.",
    "The home-screen font has no family: ": (
        "La fuente de la pantalla de inicio no tiene una familia definida: "
    ),
    "The community catalog is too large to extract.": (
        "El catálogo de Comunidad es demasiado grande para extraerlo."
    ),
    "The community gallery is incomplete: ": (
        "La galería de Comunidad está incompleta: "
    ),
    "The community image  must be 16:9.": (
        "La imagen de Comunidad debe tener una proporción de 16:9."
    ),
    "The community archive is missing .": (
        "Falta un archivo necesario en el paquete de Comunidad."
    ),
    "A map must have at least one environment preset.": (
        "El mapa debe tener al menos un preajuste de entorno."
    ),
    "Environment preset IDs must be unique valid strings.": (
        "Los ID de los preajustes de entorno deben ser textos válidos y únicos."
    ),
    "Environment preset names must be unique.": (
        "Los nombres de los preajustes de entorno deben ser únicos."
    ),
    "The active environment preset does not exist.": (
        "El preajuste de entorno activo no existe."
    ),
    "This map has no light_environment entity to apply the selected preset.": (
        "Este mapa no contiene una entidad light_environment a la que aplicar "
        "el preajuste seleccionado."
    ),
    "The generated map geometry record must be a list.": (
        "El registro de geometría generado para el mapa debe ser una lista."
    ),
    "The map is too large to export for Recast.": (
        "El mapa es demasiado grande para exportarlo a Recast."
    ),
    "The generated map has no usable geometry for Recast.": (
        "El mapa generado no tiene geometría utilizable por Recast."
    ),
    "The Recast navmesh file is truncated.": (
        "El archivo de malla de navegación de Recast está incompleto."
    ),
    "The Recast output is not a supported Titanfall navmesh set.": (
        "La salida de Recast no es un conjunto de mallas de navegación "
        "compatible con Titanfall."
    ),
    "The Recast navmesh contains no tiles.": (
        "La malla de navegación de Recast no contiene mosaicos."
    ),
    "The Recast navmesh has a truncated tile header.": (
        "El encabezado de un mosaico de la malla de navegación de Recast está "
        "incompleto."
    ),
    "The map identifier is not valid for navmesh generation.": (
        "El ID del mapa no es válido para generar la malla de navegación."
    ),
    "The Recast runtime font was not found: ": (
        "No se encontró la fuente de ejecución de Recast: "
    ),
    "GitHub's latest Cartography release response was too large.": (
        "La respuesta de la última versión de Cartography en GitHub es "
        "demasiado grande."
    ),
    "GitHub's latest Cartography release has invalid version or URL data.": (
        "La última versión de Cartography en GitHub contiene una versión o "
        "URL no válida."
    ),
    "Python 3.10 or later is required to run the converter. Install Python or set CARTOGRAPHY_PYTHON to its executable.": (
        "El convertidor requiere Python 3.10 o posterior. Instálalo o configura "
        "CARTOGRAPHY_PYTHON con la ruta de su ejecutable."
    ),
    "A legacy artwork texture has no header.": (
        "A una textura gráfica antigua le falta el encabezado."
    ),
    "The local Coliseum loadscreen pak does not contain its widescreen material.": (
        "El paquete local de pantalla de carga Coliseum no contiene el material "
        "panorámico."
    ),
    "The Minecraft archive does not contain level.dat.": (
        "El archivo de Minecraft no contiene level.dat."
    ),
    "The background build did not produce the expected map.": (
        "La preparación en segundo plano no generó el mapa esperado."
    ),
    "The EA App must be running in the background.": (
        "EA App debe estar ejecutándose en segundo plano."
    ),
    "Northstar is not installed (NorthstarLauncher.exe or Northstar.Client is missing).": (
        "Northstar no está instalado (falta NorthstarLauncher.exe o "
        "Northstar.Client)."
    ),
    "Close Titanfall 2 before generating the graph.": (
        "Cierra Titanfall 2 antes de generar el grafo."
    ),
    "The map identifier is not valid for AI graph generation.": (
        "El ID del mapa no es válido para generar el grafo de IA."
    ),
    "Titanfall 2 did not produce a native .ain graph.": (
        "Titanfall 2 no generó un grafo .ain nativo."
    ),
    "The map record does not match the generated AI graph.": (
        "El registro del mapa no coincide con el grafo de IA generado."
    ),
    "The selected map folder is outside the Northstar mods folder.": (
        "La carpeta del mapa seleccionado está fuera de la carpeta de mods "
        "de Northstar."
    ),
    "The selected map record does not match the map identifier.": (
        "El registro del mapa seleccionado no coincide con su ID."
    ),
    "The selected mod does not contain its compiled map.": (
        "El mod seleccionado no contiene el mapa compilado."
    ),
    "Northstar exited without starting Titanfall 2. Check the EA App and Northstar installation.": (
        "Northstar se cerró sin iniciar Titanfall 2. Comprueba EA App y la "
        "instalación de Northstar."
    ),
    "Titanfall 2 did not create the expected graph.": (
        "Titanfall 2 no creó el grafo esperado."
    ),
    "The native graph was not updated. Confirm that Northstar loaded the map and executed buildainfile.": (
        "El grafo nativo no se actualizó. Confirma que Northstar cargó el mapa "
        "y ejecutó buildainfile."
    ),
    "The map identifier is not valid.": "El ID del mapa no es válido.",
    "The map identifier is not valid for navmesh generation.": (
        "El ID del mapa no es válido para generar la malla de navegación."
    ),
    "The map identifier is not valid for AI graph generation.": (
        "El ID del mapa no es válido para generar el grafo de IA."
    ),
    "The configured folder must be the Titanfall 2 R2Northstar\\mods folder.": (
        "La carpeta configurada debe ser R2Northstar\\mods de Titanfall 2."
    ),
    "Titanfall 2 could not be found in the configured game folder.": (
        "No se encontró Titanfall 2 en la carpeta de juego configurada."
    ),
    "The map record does not match the generated AI graph.": (
        "El registro del mapa no coincide con el grafo de IA generado."
    ),
    "The community map path failed validation.": (
        "La ruta del mapa de Comunidad no superó la validación."
    ),
    "The selected map is not a valid installed Community map.": (
        "El mapa seleccionado no es un mapa de Comunidad instalado válido."
    ),
    "The installed Community map record is invalid.": (
        "El registro del mapa de Comunidad instalado no es válido."
    ),
    "The community archive has an invalid mod folder name.": (
        "El paquete de Comunidad contiene un nombre de carpeta de mod no válido."
    ),
    "The community map identity is invalid.": (
        "La identidad del mapa de Comunidad no es válida."
    ),
    "The community map game-mode settings are invalid.": (
        "Los ajustes de modos de juego del mapa de Comunidad no son válidos."
    ),
    "The community gallery images are invalid.": (
        "Las imágenes de la galería de Comunidad no son válidas."
    ),
    "The community map metadata is invalid.": (
        "Los metadatos del mapa de Comunidad no son válidos."
    ),
    "The community archive has an invalid map folder.": (
        "El paquete de Comunidad contiene una carpeta de mapa no válida."
    ),
    "The community catalog has an invalid map archive.": (
        "El catálogo de Comunidad contiene un archivo de mapa no válido."
    ),
    "The downloaded map does not match the GitHub catalog.": (
        "El mapa descargado no coincide con el catálogo de GitHub."
    ),
    "Each community archive must contain exactly one map folder.": (
        "Cada paquete de Comunidad debe contener exactamente una carpeta "
        "de mapa."
    ),
    "The GitHub community catalog has an unsupported format.": (
        "El catálogo de Comunidad de GitHub tiene un formato no compatible."
    ),
    "The GitHub community catalog has an invalid release tag.": (
        "El catálogo de Comunidad de GitHub contiene una etiqueta de versión "
        "no válida."
    ),
    "The GitHub community catalog has an invalid gallery asset.": (
        "El catálogo de Comunidad de GitHub contiene un recurso de galería "
        "no válido."
    ),
    "The GitHub community catalog must contain a map list.": (
        "El catálogo de Comunidad de GitHub debe incluir una lista de mapas."
    ),
    "The GitHub community catalog contains an invalid map.": (
        "El catálogo de Comunidad de GitHub contiene un mapa no válido."
    ),
    "The GitHub community catalog contains an invalid map identity.": (
        "El catálogo de Comunidad de GitHub contiene una identidad de mapa "
        "no válida."
    ),
    "The community download was empty.": (
        "La descarga de Comunidad estaba vacía."
    ),
    "The community gallery is too large to extract.": (
        "La galería de Comunidad es demasiado grande para extraerla."
    ),
    "The startup splash artwork is missing.": (
        "Falta la imagen de la pantalla de inicio."
    ),
    "The world analysis was cancelled.": (
        "Se canceló el análisis del mundo."
    ),
    "The legacy chunk upgrade was declined; the original world was not changed.": (
        "Se rechazó la actualización de los fragmentos antiguos; el mundo "
        "original no se modificó."
    ),
    "The application settings file must contain an object.": (
        "El archivo de configuración de la aplicación debe contener un objeto."
    ),
    "The map ID registry is invalid.": (
        "El registro de ID de mapas no es válido."
    ),
    "Map names must contain between 1 and 64 characters.": (
        "Los nombres de mapa deben tener entre 1 y 64 caracteres."
    ),
    "Map names cannot contain Windows path or control characters.": (
        "Los nombres de mapa no pueden incluir caracteres de ruta de Windows "
        "ni caracteres de control."
    ),
    "The selected mod path failed validation; nothing was deleted.": (
        "La ruta del mod seleccionado no superó la validación; no se eliminó "
        "nada."
    ),
    "Environment preset IDs must be unique valid strings.": (
        "Los ID de los preajustes de entorno deben ser textos válidos y únicos."
    ),
    "Environment preset names must contain 1 to 48 characters.": (
        "Los nombres de preajustes de entorno deben tener entre 1 y 48 "
        "caracteres."
    ),
    "Environment preset names must be unique.": (
        "Los nombres de los preajustes de entorno deben ser únicos."
    ),
    "Environment preset weather is not supported.": (
        "El clima del preajuste de entorno no es compatible."
    ),
    "A map must have at least one environment preset.": (
        "El mapa debe tener al menos un preajuste de entorno."
    ),
    "Each environment preset must be an object.": (
        "Cada preajuste de entorno debe ser un objeto."
    ),
    "Fog visibility distance must be greater than its start distance.": (
        "La distancia de visibilidad de la niebla debe ser mayor que la "
        "distancia a la que comienza."
    ),
    "The active environment preset does not exist.": (
        "El preajuste de entorno activo no existe."
    ),
    "Minecraft world time must be an integer tick count.": (
        "La hora del mundo de Minecraft debe ser una cantidad entera de ticks."
    ),
    "The map environment entity payload has an invalid header.": (
        "Los datos de la entidad de entorno del mapa tienen un encabezado "
        "no válido."
    ),
    "This map has no light_environment entity to apply the selected preset.": (
        "Este mapa no contiene una entidad light_environment a la que aplicar "
        "el preajuste seleccionado."
    ),
    "The generated map geometry record must be a list.": (
        "El registro de geometría generado para el mapa debe ser una lista."
    ),
    "The map is too large to export for Recast.": (
        "El mapa es demasiado grande para exportarlo a Recast."
    ),
    "The generated map has no usable geometry for Recast.": (
        "El mapa generado no tiene geometría utilizable por Recast."
    ),
    "The Recast navmesh file is truncated.": (
        "El archivo de malla de navegación de Recast está incompleto."
    ),
    "The Recast output is not a supported Titanfall navmesh set.": (
        "La salida de Recast no es un conjunto de mallas de navegación "
        "compatible con Titanfall."
    ),
    "The Recast navmesh contains no tiles.": (
        "La malla de navegación de Recast no contiene mosaicos."
    ),
    "The Recast navmesh has a truncated tile header.": (
        "El encabezado de un mosaico de la malla de navegación de Recast está "
        "incompleto."
    ),
    "The map preview test method must be between 1 and 5.": (
        "El método de prueba de vista previa del mapa debe estar entre 1 y 5."
    ),
    "Analyze the selected import range before conversion.": (
        "Analiza el rango de importación seleccionado antes de convertirlo."
    ),
    "The analyzed import range has invalid map spawn coordinates.": (
        "El rango de importación analizado contiene coordenadas de aparición "
        "no válidas."
    ),
    "The analyzed import range has invalid glass roof rules.": (
        "El rango de importación analizado contiene reglas no válidas para "
        "los techos de cristal."
    ),
    "The conversion finished, but required mod files are missing.": (
        "La conversión terminó, pero faltan archivos necesarios del mod."
    ),
    "The conversion did not create its safe spawn cache.": (
        "La conversión no generó la caché de puntos de aparición seguros."
    ),
    "Another map claimed this name during conversion. Nothing was overwritten; create the map again to use a numbered name.": (
        "Otro mapa ocupó este nombre durante la conversión. No se sobrescribió "
        "nada; vuelve a crear el mapa para usar un nombre numerado."
    ),
    "Another map claimed the shortened map ID during conversion. Nothing was overwritten; retry the rebuild to choose a unique ID.": (
        "Otro mapa ocupó el ID abreviado durante la conversión. No se "
        "sobrescribió nada; vuelve a reconstruirlo para elegir un ID único."
    ),
    "The minimap generator did not create its output image.": (
        "El generador del minimapa no creó la imagen de salida."
    ),
    "A valid numeric map ID is required for installation.": (
        "Se necesita un ID numérico de mapa válido para instalarlo."
    ),
    "Only AI modes may be marked as pending.": (
        "Solo los modos de IA pueden marcarse como pendientes."
    ),
    "The prepared map record changed unexpectedly.": (
        "El registro del mapa preparado cambió de forma inesperada."
    ),
    "The map's RPAK configuration must be an object.": (
        "La configuración RPAK del mapa debe ser un objeto."
    ),
    "The map's RPAK aliases entry must be an object.": (
        "La entrada de alias RPAK del mapa debe ser un objeto."
    ),
    "The map's RPAK postload entry must be an object.": (
        "La entrada postload RPAK del mapa debe ser un objeto."
    ),
    "The RePak executable could not be found.": (
        "No se encontró el ejecutable RePak."
    ),
    "The artwork builder did not create both RPAK outputs.": (
        "El generador de imágenes no creó los dos archivos RPAK de salida."
    ),
    "The world archive does not contain level.dat.": (
        "El archivo del mundo no contiene level.dat."
    ),
    "Minecraft world_clocks.dat has no clock data compound.": (
        "world_clocks.dat de Minecraft no contiene un bloque de datos de reloj."
    ),
    "Minecraft overworld clock data is invalid.": (
        "Los datos del reloj del mundo normal de Minecraft no son válidos."
    ),
    "Minecraft overworld clock ticks are invalid.": (
        "Los ticks del reloj del mundo normal de Minecraft no son válidos."
    ),
    "The Minecraft release name is missing or invalid. Cartography cannot safely select official conversion data.": (
        "El nombre de la versión de Minecraft falta o no es válido. Cartography "
        "no puede seleccionar de forma segura los datos oficiales de conversión."
    ),
    "Mojang's Minecraft version manifest is invalid.": (
        "El manifiesto de versiones de Minecraft de Mojang no es válido."
    ),
    "The old world could not be upgraded:\n\n": (
        "No se pudo actualizar el mundo antiguo:\n\n"
    ),
    "The upgrader did not create its output archive.": (
        "La herramienta de actualización no creó el archivo de salida."
    ),
    "The map build was cancelled.": (
        "Se canceló la creación del mapa."
    ),
    "Frontier Defense requires the Cartography.Utils support mod to be enabled in the configured Northstar mods folder.": (
        "Defensa Fronteriza requiere que el mod Cartography.Utils esté activado "
        "en la carpeta de mods de Northstar configurada."
    ),
    "The Cartography.Utils support mod is disabled in the configured Northstar mods folder.": (
        "El mod de soporte Cartography.Utils está desactivado en la carpeta de "
        "mods de Northstar configurada."
    ),
    "A folder named Cartography.Utils is not managed by Cartography.": (
        "Ya existe una carpeta llamada Cartography.Utils que no está administrada "
        "por Cartography."
    ),
    "A folder named Cartography.FD is not managed by Cartography.": (
        "La carpeta Cartography.FD existente no está administrada por "
        "Cartography y no se modificó."
    ),
    "Both Cartography.FD and Cartography.Utils folders exist; refusing to merge them automatically.": (
        "Existen las carpetas Cartography.FD y Cartography.Utils; no se "
        "combinarán automáticamente."
    ),
    "The selected source folder does not contain level.dat.": (
        "La carpeta de origen seleccionada no contiene level.dat."
    ),
    "The configured Northstar mods folder does not exist.": (
        "La carpeta de mods de Northstar configurada no existe."
    ),
    "The existing map identifier is not valid.": (
        "El ID del mapa existente no es válido."
    ),
    "The map scale must be a whole percentage between the allowed limits.": (
        "La escala del mapa debe ser un porcentaje entero dentro de los "
        "límites permitidos."
    ),
    "The existing mod folder could not be found.": (
        "No se encontró la carpeta del mod existente."
    ),
    "The prepared Minecraft archive is missing.": (
        "Falta el archivo de Minecraft preparado."
    ),
    "The converter failed:\n\n": "Falló el convertidor:\n\n",
    "Attrition, Bounty Hunt, and Frontier Defense require a Northstar-compatible R2Recast batch executable. Set it in Configuration first.": (
        "Desgaste, Caza de recompensas y Defensa Fronteriza requieren un "
        "ejecutable por lotes R2Recast compatible con Northstar. Configúralo "
        "primero en Configuración."
    ),
    "Required conversion tools are missing:\n": (
        "Faltan herramientas necesarias para la conversión:\n"
    ),
    "Map IDs must use the mp_ prefix and be at most 15 characters. Rebuild the map to shorten its ID.": (
        "Los ID de mapa deben comenzar con «mp_» y tener como máximo 15 "
        "caracteres. Reconstruye el mapa para acortar su ID."
    ),
    "The existing map identifier is not valid.": (
        "El ID del mapa existente no es válido."
    ),
    "The map identifier is not valid.": "El ID del mapa no es válido.",
    "This name is already in use; using the suggested alternative instead.": (
        "Este nombre ya está en uso; se utilizará la alternativa sugerida."
    ),
    "The existing mod folder could not be found.": (
        "No se encontró la carpeta del mod existente."
    ),
    "Newer Minecraft release detected; matching client data will be used for conversion.": (
        "Se detectó una versión más reciente de Minecraft; se usarán los datos "
        "de cliente correspondientes para la conversión."
    ),
    "Reading the Minecraft world...": "Leyendo el mundo de Minecraft...",
    "Compiling the map and preparing Northstar assets...": (
        "Compilando el mapa y preparando los recursos de Northstar..."
    ),
    "Installing map in Northstar": "Instalando el mapa en Northstar",
    "Upgrading a working copy of this old Minecraft world...": (
        "Actualizando una copia de trabajo de este mundo antiguo de Minecraft..."
    ),
    "Reading the selected Minecraft world...": (
        "Leyendo el mundo de Minecraft seleccionado..."
    ),
    "Installing the prepared map": "Instalando el mapa preparado",
    "Building loading screen and thumbnail": (
        "Generando la pantalla de carga y la miniatura"
    ),
    "Could not recover this older map's artwork. Select the loading screen and thumbnail again, or rebuild the map.": (
        "No se pudieron recuperar las imágenes de este mapa antiguo. Vuelve a "
        "seleccionar la pantalla de carga y la miniatura, o reconstruye el mapa."
    ),
    "This older map has no recoverable loading screen. Select the loading screen again or rebuild the map.": (
        "No se pudo recuperar la pantalla de carga de este mapa antiguo. "
        "Vuelve a seleccionarla o reconstruye el mapa."
    ),
    "Could not build the map loading screen:\n": (
        "No se pudo generar la pantalla de carga del mapa:\n"
    ),
    "The map is too large to export for Recast.": (
        "El mapa es demasiado grande para exportarlo a Recast."
    ),
    "The Recast generator did not produce the expected navmesh.": (
        "El generador Recast no produjo la malla de navegación esperada."
    ),
    "Los mapas de Community no se pueden volver a compartir.": (
        "Los mapas de Comunidad no se pueden volver a compartir."
    ),
    "Using the analyzed, upgraded Minecraft copy...": (
        "Usando la copia de Minecraft analizada y actualizada..."
    ),
    "Installing the mod...": "Instalando el mod...",
    "Generating native Attrition, Bounty Hunt, and Frontier Defense navigation...": (
        "Generando la navegación nativa de Desgaste, Caza de recompensas y "
        "Defensa Fronteriza..."
    ),
    "Background map preparation was cancelled.": (
        "Se canceló la preparación del mapa en segundo plano."
    ),
}

_VARIABLE_TRANSLATION_TEMPLATES = (
    ("GitHub could not provide release information (HTTP {}).",
     "GitHub no pudo proporcionar información de la versión (HTTP {})."),
    ("The latest release does not contain {}.",
     "La última versión no contiene {}."),
    ("Could not inspect running applications:\n{}",
     "No se pudieron revisar las aplicaciones en ejecución:\n{}"),
    ("The selected map folder is outside the Northstar mods folder.",
     "La carpeta del mapa seleccionado está fuera de la carpeta de mods de Northstar."),
    ("Launching Northstar to generate the AI graph for {}...",
     "Iniciando Northstar para generar el grafo de IA de {}..."),
    ("The expected graph was not created at {}.",
     "No se generó el grafo esperado en {}."),
    ("Titanfall 2 did not finish generating the native AI graph within {} minutes.",
     "Titanfall 2 no terminó de generar el grafo de IA nativo en {} minutos."),
    ("Chunk ({}, {}) has an invalid region offset.",
     "El fragmento ({}, {}) tiene un desplazamiento de región no válido."),
    ("Chunk ({}, {}) has an invalid region length.",
     "El fragmento ({}, {}) tiene una longitud de región no válida."),
    ("The prepared Minecraft archive is missing: {}",
     "Falta el archivo de Minecraft preparado: {}"),
    ("The home-screen font is missing: {}",
     "Falta la fuente de la pantalla de inicio: {}"),
    ("Could not load the home-screen font: {}",
     "No se pudo cargar la fuente de la pantalla de inicio: {}"),
    ("The GitHub community catalog has invalid assets or modes for {}.",
     "El catálogo de Comunidad de GitHub contiene recursos o modos no válidos para {}."),
    ("GitHub could not refresh the Community catalog; showing cached maps instead. {}",
     "No se pudo actualizar el catálogo de Comunidad de GitHub; se muestran los mapas guardados. {}"),
    ("Unsafe community image: {}",
     "La imagen de Comunidad no es segura: {}"),
    ("Duplicate community image: {}",
     "Imagen duplicada de Comunidad: {}"),
    ("The community gallery is incomplete: {}",
     "La galería de Comunidad está incompleta: {}"),
    ("The community thumbnail is too large.",
     "La miniatura de Comunidad es demasiado grande."),
    ("The community map archive is unavailable.",
     "El archivo del mapa de Comunidad no está disponible."),
    ("Could not rename a duplicated map asset: {}",
     "No se pudo cambiar el nombre de un recurso duplicado del mapa: {}"),
    ("A mod named {} already exists.",
     "Ya existe un mod llamado {}."),
    ("Symbolic links are not allowed: {}",
     "No se permiten enlaces simbólicos: {}"),
    ("The community archive is missing {}.",
     "Falta {} en el paquete de Comunidad."),
    ("Could not decode the community image {}.",
     "No se pudo decodificar la imagen de Comunidad {}."),
    ("The community image {} must be 16:9.",
     "La imagen de Comunidad {} debe tener una proporción de 16:9."),
    ("A mod named {} already exists in the configured mods folder.",
     "Ya existe un mod llamado {} en la carpeta de mods configurada."),
    ("Cartography's embedded version could not be read: {}",
     "No se pudo leer la versión integrada de Cartography: {}"),
    ("GitHub's latest Cartography release could not be checked: {}",
     "No se pudo comprobar la última versión de Cartography en GitHub: {}"),
    ("Cartography updated, but its previous executable could not be scheduled for removal: {}",
     "Cartography se actualizó, pero no se pudo programar la eliminación del ejecutable anterior: {}"),
    ("Choose no more than {} attachments.",
     "Selecciona como máximo {} archivos adjuntos."),
    ("Attachment is no longer available: {}",
     "El archivo adjunto ya no está disponible: {}"),
    ("{} is not a regular file.",
     "{} no es un archivo normal."),
    ("GitHub could not provide release information (HTTP {})",
     "GitHub no pudo proporcionar información de la versión (HTTP {})"),
    ("Could not inspect the local package: {}",
     "No se pudo revisar el paquete local: {}"),
    ("The legacy {} texture has an unsupported format.",
     "La textura antigua {} tiene un formato no compatible."),
    ("The legacy {} texture data is incomplete.",
     "Los datos de la textura antigua {} están incompletos."),
    ("The local RPAK decompressor is missing: {}",
     "Falta el descompresor RPAK local: {}"),
    ("The Titanfall 2 Coliseum loadscreen pak was not found: {}",
     "No se encontró el paquete de pantalla de carga Coliseum de Titanfall 2: {}"),
    ("Could not read the local Coliseum loadscreen template:\n{}",
     "No se pudo leer la plantilla local de pantalla de carga Coliseum:\n{}"),
    ("Mojang's version manifest does not contain Minecraft {}; matching conversion data is unavailable.",
     "El manifiesto de versiones de Mojang no incluye Minecraft {}; no hay datos de conversión correspondientes."),
    ("Mojang's metadata URL for Minecraft {} is invalid.",
     "La URL de metadatos de Mojang para Minecraft {} no es válida."),
    ("Minecraft {} has no official client conversion data.",
     "Minecraft {} no tiene datos oficiales de conversión del cliente."),
    ("Mojang's client download information for Minecraft {} is invalid.",
     "La información de descarga del cliente de Minecraft {} de Mojang no es válida."),
    ("The Minecraft {} client download failed its SHA-1 integrity check.",
     "La descarga del cliente de Minecraft {} no superó la comprobación de integridad SHA-1."),
    ("The Minecraft {} client download is not a valid JAR archive.",
     "La descarga del cliente de Minecraft {} no es un archivo JAR válido."),
    ("The mod folder {} appeared during conversion; nothing was overwritten. Create the map again to use a numbered name.",
     "La carpeta del mod {} apareció durante la conversión; no se sobrescribió nada. Vuelve a crear el mapa para usar un nombre numerado."),
    ("Map scale must be a whole percentage between {} and {}.",
     "La escala del mapa debe ser un porcentaje entero entre {} y {}."),
    ("The selected Minecraft texture pack does not exist: {}",
     "El paquete de recursos de Minecraft seleccionado no existe: {}"),
    ("Could not inspect the existing map manifest: {}",
     "No se pudo revisar el manifiesto del mapa existente: {}"),
    ("The existing map manifest must be an object: {}",
     "El manifiesto del mapa existente debe ser un objeto: {}"),
    ("The existing map manifest Scripts entry must be an array: {}",
     "La entrada Scripts del manifiesto del mapa existente debe ser una lista: {}"),
    ("The configured Recast generator does not exist: {}",
     "El generador Recast configurado no existe: {}"),
    ("The existing mod folder could not be found: {}",
     "No se encontró la carpeta del mod existente: {}"),
    ("The prepared Minecraft archive is missing: {}",
     "Falta el archivo de Minecraft preparado: {}"),
    ("The configured folder must be the Titanfall 2 R2Northstar\\mods folder: {}",
     "La carpeta configurada debe ser R2Northstar\\mods de Titanfall 2: {}"),
    ("Could not derive a unique {}-character map identifier.",
     "No se pudo generar un ID de mapa único de {} caracteres."),
    ("Could not check the existing map record {}: {}",
     "No se pudo comprobar el registro de mapa existente {}: {}"),
    ("Environment preset {} must be a number.",
     "El preajuste de entorno {} debe ser un número."),
    ("Environment preset {} must be between {} and {}.",
     "El preajuste de entorno {} debe estar entre {} y {}."),
    ("Environment preset {} must be a whole number.",
     "El preajuste de entorno {} debe ser un número entero."),
    ("Environment preset {} must be true or false.",
     "El preajuste de entorno {} debe ser verdadero o falso."),
    ("Environment preset {} must be a #RRGGBB color.",
     "El preajuste de entorno {} debe usar un color #RRGGBB."),
    ("A map can have at most {} environment presets.",
     "Un mapa puede tener como máximo {} preajustes de entorno."),
    ("Map geometry box {} is invalid.",
     "La caja de geometría {} del mapa no es válida."),
    ("Map geometry box {} has invalid bounds.",
     "La caja de geometría {} del mapa tiene límites no válidos."),
    ("The Recast navmesh tile {} is invalid.",
     "El mosaico {} de la malla de navegación de Recast no es válido."),
    ("The Recast navmesh tile {} is truncated.",
     "El mosaico {} de la malla de navegación de Recast está incompleto."),
    ("The Recast navmesh tile {} has an invalid header.",
     "El mosaico {} de la malla de navegación de Recast tiene un encabezado no válido."),
    ("The Recast navmesh tile {} has invalid counts.",
     "El mosaico {} de la malla de navegación de Recast tiene cantidades no válidas."),
    ("The Recast navmesh tile {} has inconsistent data.",
     "El mosaico {} de la malla de navegación de Recast contiene datos incoherentes."),
    ("The Recast generator is not a file: {}",
     "El generador Recast no es un archivo: {}"),
    ("The Recast runtime font was not found: {}",
     "No se encontró la fuente de ejecución de Recast: {}"),
    ("Titanfall 2 did not create the expected graph at {}.",
     "Titanfall 2 no creó el grafo esperado en {}."),
    ("The home-screen font has no family: {}",
     "La fuente de la pantalla de inicio no tiene una familia definida: {}"),
    ("Waiting for Titanfall 2 to load the map and build its AI graph...",
     "Esperando a que Titanfall 2 cargue el mapa y genere su grafo de IA..."),
    ("This name is already in use; using '{}' instead.",
     "Este nombre ya está en uso; se utilizará '{}' en su lugar."),
    ("Battery count limited to {}; this map supports up to {} valid sites.",
     "La cantidad de baterías se limitó a {}; este mapa admite hasta {} "
     "ubicaciones válidas."),
    ("Preparing mod files in {}...",
     "Preparando los archivos del mod en {}..."),
    ("Installed {}.",
     "Se instaló {}."),
    ("Creating a backup at {}...",
     "Creando una copia de seguridad en {}..."),
    ("Updated {}.", "Se actualizó {}."),
    ("Could not remove temporary backup at {}: {}",
     "No se pudo eliminar la copia temporal en {}: {}"),
    ("Could not migrate existing application data: {}",
     "No se pudieron migrar los datos existentes de la aplicación: {}"),
    ("Detected Minecraft {} (DataVersion {}).",
     "Minecraft detectado: {} (versión de datos {})."),
    ("Starting background map preparation in {}.",
     "Iniciando la preparación del mapa en segundo plano en {}."),
    ("Background map preparation completed: {}",
     "Terminó la preparación del mapa en segundo plano: {}"),
    ("Background map preparation failed: {}",
     "Falló la preparación del mapa en segundo plano: {}"),
    ("The minimap image was saved to:\n{}",
     "La imagen del minimapa se guardó en:\n{}"),
)
_VARIABLE_TRANSLATIONS = tuple(
    (
        re.compile(
            "^"
            + "(.*?)".join(
                re.escape(part) for part in template.split("{}")
            )
            + "$",
            re.DOTALL,
        ),
        translation,
    )
    for template, translation in _VARIABLE_TRANSLATION_TEMPLATES
)

_PATTERN_TRANSLATIONS = (
    (re.compile(r"^Editing (.+)$"), r"Editando \1"),
    (
        re.compile(r"^(\d+) Minecraft ports found\.$"),
        r"Se encontraron \1 mapas de Minecraft.",
    ),
    (
        re.compile(r"^Showing (\d+)-(\d+) of (\d+) maps$"),
        r"Mostrando \1-\2 de \3 mapas",
    ),
    (
        re.compile(r"^Page (\d+) of (\d+)$"),
        r"Página \1 de \2",
    ),
    (
        re.compile(r"^(\d+) of (\d+)$"),
        r"\1 de \2",
    ),
    (
        re.compile(r"^Downloaded and validated (\d+) block textures\.$"),
        r"Se descargaron y validaron \1 texturas de bloques.",
    ),
    (
        re.compile(
            r"^The map was duplicated as (.+) and is now editable in My Maps\.$"
        ),
        r"El mapa se duplicó como \1 y ahora se puede editar en Mis mapas.",
    ),
    (
        re.compile(
            r"^This will permanently delete (.+)\. This action cannot be undone\. Continue\?$"
        ),
        r"Se eliminará permanentemente \1. Esta acción no se puede deshacer. ¿Quieres continuar?",
    ),
    (
        re.compile(r"^Author: (.+)$"),
        r"Autor: \1",
    ),
    (
        re.compile(r"^Created: (.+)$"),
        r"Creado: \1",
    ),
    (
        re.compile(r"^Game modes: (.+)$"),
        r"Modos de juego: \1",
    ),
    (
        re.compile(
            r"^Could not scan the configured mods folder: (.+)$"
        ),
        r"No se pudo revisar la carpeta de mods configurada: \1",
    ),
    (
        re.compile(
            r"^Could not load this community map's images:\s*(.*)$",
            re.DOTALL,
        ),
        r"No se pudieron cargar las imágenes de este mapa de Community:\n\1",
    ),
    (
        re.compile(r"^Could not submit report: (.*)$"),
        r"No se pudo enviar el reporte: \1",
    ),
    (
        re.compile(r"^Could not add (.+): (.+)$"),
        r"No se pudo agregar \1: \2",
    ),
    (
        re.compile(r"^Choose no more than (\d+) attachments\.$"),
        r"Selecciona como máximo \1 archivos adjuntos.",
    ),
    (
        re.compile(r"^Report received\. Reference ID: (.+)\.$"),
        r"Reporte recibido. ID de referencia: \1.",
    ),
    (
        re.compile(
            r"^Report received\. Reference ID: (.+)\. These attachments could not be uploaded: (.+)$"
        ),
        r"Reporte recibido. ID de referencia: \1. No se pudieron subir estos archivos: \2",
    ),
    (
        re.compile(r"^This map already has the maximum of (\d+) environment presets\.$"),
        r"Este mapa ya tiene el máximo de \1 preajustes de entorno.",
    ),
    (
        re.compile(
            r"^This map already has the maximum of (\d+) environment presets\.$"
        ),
        r"Este mapa ya tiene el máximo de \1 preajustes de entorno.",
    ),
    (
        re.compile(r"^GitHub could not provide release information \(HTTP (\d+)\)\.$"),
        r"GitHub no pudo proporcionar información de la versión (HTTP \1).",
    ),
    (
        re.compile(r"^GitHub's release information is too large\.$"),
        "La información de la versión de GitHub es demasiado grande.",
    ),
    (
        re.compile(r"^Could not load the loading-screen image: (.+)$"),
        r"No se pudo cargar la imagen de la pantalla de carga: \1",
    ),
    (
        re.compile(r"^Could not load map action icon: (.+)$"),
        r"No se pudo cargar el icono de acción: \1",
    ),
    (
        re.compile(r"^The package is missing required application files: (.+)$"),
        r"Al paquete le faltan archivos necesarios de la aplicación: \1",
    ),
    (
        re.compile(
            r"^Cartography could not check whether Titanfall 2 is open\."
            r" If it is running, close it completely and reopen it before"
            r" playing this map\.\n\nDetails: (.+)$"
        ),
        r"Cartography no pudo comprobar si Titanfall 2 está abierto. Si está "
        r"ejecutándose, ciérralo por completo y vuelve a abrirlo antes de jugar "
        r"este mapa.\n\nDetalles: \1",
    ),
    (
        re.compile(r"^Could not inspect cached Titan walkable sites: (.+)$"),
        r"No se pudieron revisar las ubicaciones transitables de Titanes en caché: \1",
    ),
    (
        re.compile(r"^Could not add (.+): (.+)$"),
        r"No se pudo agregar \1: \2",
    ),
    (
        re.compile(r"^Could not start update: (.+)$", re.IGNORECASE),
        r"No se pudo iniciar la actualización: \1",
    ),
    (
        re.compile(r"^(.+) \(DataVersion (\d+)\)$"),
        r"\1 (versión de datos \2)",
    ),
    (
        re.compile(r"^([\d,]+) × ([\d,]+) × ([\d,]+) blocks$"),
        r"\1 × \2 × \3 bloques",
    ),
    (
        re.compile(
            r"^Northstar mod: (.+)\nMap ID: (.+)\n"
            r"Launch command format: mp_gamemode <mode>; map (.+)$"
        ),
        r"Mod de Northstar: \1\nID del mapa: \2\n"
        r"Formato del comando de inicio: mp_gamemode <mode>; map \3",
    ),
    (
        re.compile(r"^View gallery image (\d+)$"),
        r"Ver imagen de la galería \1",
    ),
    (
        re.compile(r"^Could not submit report: (.*)$"),
        r"No se pudo enviar el reporte: \1",
    ),
    (
        re.compile(
            r"^(.+) \| Elapsed: (.+) \| ETA: (.+)$"
        ),
        r"\1 | Transcurrido: \2 | Tiempo restante: \3",
    ),
    (
        re.compile(
            r"^Cartography will continue the analysis, but could not create "
            r"its diagnostic log:\n(.*)$",
            re.DOTALL,
        ),
        r"Cartography continuará el análisis, pero no pudo crear el registro "
        r"de diagnóstico:\n\1",
    ),
    (
        re.compile(r"^This map already has the maximum of (\d+) environment presets\.$"),
        r"Este mapa ya tiene el máximo de \1 preajustes de entorno.",
    ),
    (
        re.compile(
            r"^Choose no more than (\d+) attachments\.$"
        ),
        r"Selecciona como máximo \1 archivos adjuntos.",
    ),
    (
        re.compile(
            r"^ID(.+?)\s+[·•]\s+Launch ID: (.+?)\s+[·•]\s+Mod: (.+)$"
        ),
        r"ID\1  ·  ID de inicio: \2  ·  Mod: \3",
    ),
)


def translate_ui_text(text):
    if not isinstance(text, str) or not text:
        return text
    status_prefix = re.match(r"^([🟢🟡🔴]\s+)(.+)$", text)
    if status_prefix:
        translated_status = translate_ui_text(status_prefix.group(2))
        if translated_status != status_prefix.group(2):
            return status_prefix.group(1) + translated_status
    translation = _TRANSLATIONS.get(text)
    if translation is None:
        translation = _EXTRA_TRANSLATIONS.get(text)
    if translation is not None:
        return translation.replace("Community", "Comunidad")
    if ";;" in text:
        return ";;".join(
            translate_ui_text(part) for part in text.split(";;")
        )
    for pattern, replacement in _VARIABLE_TRANSLATIONS:
        match = pattern.fullmatch(text)
        if match:
            return replacement.format(*match.groups()).replace(
                "Community", "Comunidad"
            )
    for pattern, replacement in _PATTERN_TRANSLATIONS:
        if pattern.search(text):
            return pattern.sub(replacement, text).replace(
                "Community", "Comunidad"
            )
    return text


def _translated_text_args(args, text_indexes):
    translated = list(args)
    for index in text_indexes:
        if index < len(translated) and isinstance(translated[index], str):
            translated[index] = translate_ui_text(translated[index])
    return translated


class _LocalizedTextMixin:
    def setText(self, text):
        value = text if self.property("preserveText") else translate_ui_text(text)
        return super().setText(value)

    def setToolTip(self, text):
        return super().setToolTip(translate_ui_text(text))

    def setAccessibleName(self, text):
        return super().setAccessibleName(translate_ui_text(text))

    def setStatusTip(self, text):
        return super().setStatusTip(translate_ui_text(text))

    def setWhatsThis(self, text):
        return super().setWhatsThis(translate_ui_text(text))

    def setWindowTitle(self, text):
        return super().setWindowTitle(translate_ui_text(text))

    def setTitle(self, text):
        return super().setTitle(translate_ui_text(text))

class LocalizedLabel(_LocalizedTextMixin, _QLabel):
    def __init__(self, *args, **kwargs):
        args = _translated_text_args(args, (0,))
        super().__init__(*args, **kwargs)


class LocalizedPushButton(_LocalizedTextMixin, _QPushButton):
    def __init__(self, *args, **kwargs):
        indexes = (0,) if args and isinstance(args[0], str) else (1,)
        args = _translated_text_args(args, indexes)
        super().__init__(*args, **kwargs)


class LocalizedCheckBox(_LocalizedTextMixin, _QCheckBox):
    def __init__(self, *args, **kwargs):
        indexes = (0,) if args and isinstance(args[0], str) else (1,)
        args = _translated_text_args(args, indexes)
        super().__init__(*args, **kwargs)


class LocalizedRadioButton(_LocalizedTextMixin, _QRadioButton):
    def __init__(self, *args, **kwargs):
        indexes = (0,) if args and isinstance(args[0], str) else (1,)
        args = _translated_text_args(args, indexes)
        super().__init__(*args, **kwargs)


class LocalizedGroupBox(_LocalizedTextMixin, _QGroupBox):
    def __init__(self, *args, **kwargs):
        indexes = (0,) if args and isinstance(args[0], str) else (1,)
        args = _translated_text_args(args, indexes)
        super().__init__(*args, **kwargs)


class LocalizedLineEdit(_LocalizedTextMixin, _QLineEdit):
    def setText(self, text):
        value = text if self.property("preserveText") else translate_ui_text(text)
        return _QLineEdit.setText(self, value)

    def setPlaceholderText(self, text):
        return super().setPlaceholderText(translate_ui_text(text))


class LocalizedTextEdit(_LocalizedTextMixin, _QTextEdit):
    def setText(self, text):
        return _QTextEdit.setText(self, text)

    def setPlaceholderText(self, text):
        return super().setPlaceholderText(translate_ui_text(text))


class LocalizedComboBox(_LocalizedTextMixin, _QComboBox):
    def addItem(self, *args, **kwargs):
        if self.property("preserveItemText"):
            return super().addItem(*args, **kwargs)
        indexes = (0,) if args and isinstance(args[0], str) else (1,)
        return super().addItem(
            *_translated_text_args(args, indexes),
            **kwargs,
        )

    def addItems(self, texts):
        if self.property("preserveItemText"):
            return super().addItems(texts)
        return super().addItems(
            [translate_ui_text(text) for text in texts]
        )

    def insertItem(self, *args, **kwargs):
        if self.property("preserveItemText"):
            return super().insertItem(*args, **kwargs)
        indexes = (1,) if len(args) > 1 and isinstance(args[1], str) else (2,)
        return super().insertItem(
            *_translated_text_args(args, indexes),
            **kwargs,
        )

    def setItemText(self, index, text):
        if self.property("preserveItemText"):
            return super().setItemText(index, text)
        return super().setItemText(index, translate_ui_text(text))


class LocalizedTableWidgetItem(_LocalizedTextMixin, _QTableWidgetItem):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


class LocalizedTableWidget(_LocalizedTextMixin, _QTableWidget):
    def setHorizontalHeaderLabels(self, labels):
        return super().setHorizontalHeaderLabels(
            [translate_ui_text(label) for label in labels]
        )


class LocalizedTabWidget(_LocalizedTextMixin, _QTabWidget):
    def addTab(self, *args, **kwargs):
        indexes = (1,) if len(args) > 1 and isinstance(args[1], str) else (2,)
        return super().addTab(
            *_translated_text_args(args, indexes),
            **kwargs,
        )

    def setTabText(self, index, text):
        return super().setTabText(index, translate_ui_text(text))


class LocalizedFormLayout(_QFormLayout):
    def addRow(self, *args, **kwargs):
        return super().addRow(
            *_translated_text_args(args, (0,)),
            **kwargs,
        )


class LocalizedDialog(_LocalizedTextMixin, _QDialog):
    pass


class LocalizedMainWindow(_LocalizedTextMixin, _QMainWindow):
    pass


class LocalizedProgressBar(_LocalizedTextMixin, _QProgressBar):
    def setFormat(self, text):
        return super().setFormat(translate_ui_text(text))


class LocalizedSpinBox(_LocalizedTextMixin, _QSpinBox):
    pass


class LocalizedDoubleSpinBox(_LocalizedTextMixin, _QDoubleSpinBox):
    pass


class LocalizedTimeEdit(_LocalizedTextMixin, _QTimeEdit):
    pass


class LocalizedDialogButtonBox(_LocalizedTextMixin, _QDialogButtonBox):
    def setStandardButtons(self, buttons):
        result = super().setStandardButtons(buttons)
        for button in self.buttons():
            button.setText(translate_ui_text(button.text()))
        return result


class LocalizedFileDialog(_QFileDialog):
    @staticmethod
    def getExistingDirectory(*args, **kwargs):
        return _QFileDialog.getExistingDirectory(
            *_translated_text_args(args, (1,)),
            **kwargs,
        )

    @staticmethod
    def getOpenFileName(*args, **kwargs):
        return _QFileDialog.getOpenFileName(
            *_translated_text_args(args, (1, 3)),
            **kwargs,
        )

    @staticmethod
    def getOpenFileNames(*args, **kwargs):
        return _QFileDialog.getOpenFileNames(
            *_translated_text_args(args, (1, 3)),
            **kwargs,
        )


class LocalizedInputDialog(_QInputDialog):
    @staticmethod
    def getText(*args, **kwargs):
        return _QInputDialog.getText(
            *_translated_text_args(args, (1, 2)),
            **kwargs,
        )


class LocalizedColorDialog(_QColorDialog):
    @staticmethod
    def getColor(*args, **kwargs):
        return _QColorDialog.getColor(
            *_translated_text_args(args, (2,)),
            **kwargs,
        )
