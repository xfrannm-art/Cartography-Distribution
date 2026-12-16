from html import escape

from PySide6.QtWidgets import (
    QFrame,
    QMessageBox,
    QTextBrowser,
    QVBoxLayout,
)

from app_updates import UpdateCheckError, installed_app_version
from core import save_settings
from ui_localization import (
    LocalizedDialog,
    LocalizedPushButton,
)


PATCH_NOTES_INTRO = (
    "¡La nueva versión de Cartography ya está aquí!"
)
PATCH_NOTE_SECTIONS = (
    (
        "Beta de Defensa Fronteriza",
        "La beta está disponible como complemento opcional. Para jugar "
        "Defensa Fronteriza, instala Cartography.Utils por separado.",
    ),
    (
        "Spawns de Free-for-All",
        "Corregimos el spawn inicial que hacía que todos los pilotos "
        "aparecieran juntos al comenzar una partida.",
    ),
    (
        "Spawns automáticos",
        "Corregimos la creación de spawns automáticos: ahora se generan "
        "varios puntos de aparición.",
    ),
    (
        "Cristales e iluminación",
        "Mejoramos el procesamiento de los bloques de cristal y la forma en "
        "que reflejan la iluminación.",
    ),
    (
        "Daño residual de lava",
        "La lava sigue causando daño durante unos segundos después de salir "
        "de ella, como en Minecraft.",
    ),
    (
        "Nuevos bloques",
        "Slime, telarañas, hielo y sus variantes ya están disponibles en la "
        "conversión.",
    ),
    (
        "Copia de coordenadas con F3",
        "La copia de coordenadas con F3 está deshabilitada temporalmente por "
        "un error. Estamos trabajando para resolverlo.",
    ),
    (
        "Obituarios",
        "Las muertes por lava aparecen como «Lava» y las muertes en cuerpos "
        "de agua como «Ahogado».",
    ),
    (
        "Distribución modular",
        "La app ya no incluye el complemento Cartography.Utils. El resto de "
        "Cartography funciona con normalidad; Defensa Fronteriza requiere "
        "instalar el mod por separado.",
    ),
)
LAST_SEEN_VERSION_SETTING = "last_seen_patch_notes_version"


def _patch_notes_html():
    sections = "".join(
        f"<h3>{escape(heading)}</h3><p>{escape(description)}</p>"
        for heading, description in PATCH_NOTE_SECTIONS
    )
    return f"""
    <html>
      <head>
        <style>
          body {{
            color: #e8edf5;
            font-family: "Segoe UI";
            font-size: 11pt;
          }}
          h2 {{
            color: #ffffff;
            font-size: 16pt;
            font-weight: 700;
            margin: 0 0 12px;
          }}
          h3 {{
            color: #69c5ff;
            font-size: 12pt;
            font-weight: 700;
            margin: 14px 0 4px;
          }}
          p {{
            margin: 0 0 8px;
          }}
        </style>
      </head>
      <body>
        <h2>{escape(PATCH_NOTES_INTRO)}</h2>
        {sections}
      </body>
    </html>
    """


class PatchNotesDialog(LocalizedDialog):
    def __init__(self, version_label, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Notas del parche - {version_label}")
        self.setModal(True)
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        self.content_browser = QTextBrowser()
        self.content_browser.setObjectName("patchNotesContent")
        self.content_browser.setFrameShape(QFrame.Shape.NoFrame)
        self.content_browser.setReadOnly(True)
        self.content_browser.setOpenExternalLinks(False)
        self.content_browser.setMinimumHeight(280)
        self.content_browser.setMaximumHeight(360)
        self.content_browser.setStyleSheet(
            "QTextBrowser { background: transparent; border: none; }"
        )
        self.content_browser.setHtml(_patch_notes_html())
        layout.addWidget(self.content_browser)

        layout.addSpacing(4)
        self.confirm_button = LocalizedPushButton("¡A disfrutar!")
        self.confirm_button.clicked.connect(self.accept)
        layout.addWidget(self.confirm_button)


def show_patch_notes_if_needed(window):
    try:
        version = installed_app_version()
    except UpdateCheckError as error:
        QMessageBox.warning(
            window,
            "No se pudo identificar la versión",
            str(error),
        )
        return

    if not version:
        return

    version_label = "v" + ".".join(str(component) for component in version)
    if window.settings.get(LAST_SEEN_VERSION_SETTING) == version_label:
        return

    PatchNotesDialog(version_label, window).exec()
    updated_settings = {
        **window.settings,
        LAST_SEEN_VERSION_SETTING: version_label,
    }
    try:
        save_settings(updated_settings)
    except OSError as error:
        QMessageBox.warning(
            window,
            "No se pudo guardar esta preferencia",
            "Las notas volverán a mostrarse la próxima vez que abras "
            f"Cartography.\n\n{error}",
        )
        return
    window.settings = updated_settings
