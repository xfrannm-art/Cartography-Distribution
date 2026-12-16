import copy
import uuid

from PySide6.QtCore import QTime, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)
from bug_reports import ReportableMessageBox as QMessageBox
from ui_localization import (
    LocalizedCheckBox as QCheckBox,
    LocalizedColorDialog as QColorDialog,
    LocalizedComboBox as QComboBox,
    LocalizedDoubleSpinBox as QDoubleSpinBox,
    LocalizedFormLayout as QFormLayout,
    LocalizedGroupBox as QGroupBox,
    LocalizedInputDialog as QInputDialog,
    LocalizedLabel as QLabel,
    LocalizedPushButton as QPushButton,
    LocalizedSpinBox as QSpinBox,
    LocalizedTimeEdit as QTimeEdit,
)

from environment_presets import (
    MAX_ENVIRONMENT_PRESETS,
    WEATHER_OPTIONS,
    default_environment_presets,
    duplicate_environment_preset,
    environment_lighting_values,
    normalize_environment_presets,
)


class EnvironmentPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(190)
        self.setObjectName("environmentPreview")
        self.preset = default_environment_presets()[0]

    def sizeHint(self):
        return QSize(640, 190)

    def set_preset(self, preset):
        self.preset = copy.deepcopy(preset)
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.width()
        height = self.height()
        lighting = environment_lighting_values(self.preset)
        daylight = lighting["daylight"]
        top = QColor(
            round(10 + 64 * daylight),
            round(20 + 104 * daylight),
            round(45 + 145 * daylight),
        )
        horizon = QColor(
            round(24 + 135 * daylight),
            round(35 + 145 * daylight),
            round(62 + 135 * daylight),
        )
        if self.preset["weather"] in {"rain", "storm"}:
            horizon = horizon.darker(125)
        gradient = QLinearGradient(0, 0, 0, height)
        gradient.setColorAt(0, top)
        gradient.setColorAt(0.68, horizon)
        gradient.setColorAt(1, QColor(35, 54, 45))
        painter.fillRect(self.rect(), gradient)

        azimuth = self.preset["sun_azimuth"] / 360
        elevation = (lighting["elevation"] + 15) / 105
        sun_x = int(width * (0.12 + azimuth * 0.76))
        sun_y = int(height * (0.82 - elevation * 0.52))
        sun_color = QColor(self.preset["light_color"])
        sun_color.setAlpha(round(255 * (0.2 + daylight * 0.8)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(sun_color)
        painter.drawEllipse(sun_x - 17, sun_y - 17, 34, 34)

        ground_y = int(height * 0.73)
        painter.setPen(QPen(QColor(48, 73, 59), 2))
        painter.setBrush(QColor(37, 61, 48))
        painter.drawRect(0, ground_y, width, height - ground_y)
        block_colors = (QColor(47, 74, 56), QColor(56, 83, 61))
        block_width = max(24, width // 16)
        for index, x in enumerate(range(0, width, block_width)):
            block_height = 8 + (index * 17 % 24)
            painter.fillRect(
                x,
                ground_y - block_height,
                block_width,
                block_height,
                block_colors[index % len(block_colors)],
            )

        if self.preset["fog_enabled"]:
            fog = QColor(self.preset["fog_color"])
            fog.setAlpha(round(180 * self.preset["fog_density"]))
            painter.fillRect(0, int(height * 0.4), width, int(height * 0.6), fog)
        weather = self.preset["weather"]
        intensity = self.preset["weather_intensity"]
        if weather in {"rain", "storm"}:
            painter.setPen(QPen(QColor(190, 218, 237, round(165 * intensity)), 1))
            count = int(width * height / 1500 * intensity)
            for index in range(count):
                x = (index * 47 + 13) % max(width, 1)
                y = (index * 71 + 29) % max(height, 1)
                painter.drawLine(x, y, x - 5, y + 12)
        elif weather == "snow":
            painter.setPen(QPen(QColor(245, 249, 255, round(210 * intensity)), 3))
            count = int(width * height / 2200 * intensity)
            for index in range(count):
                x = (index * 47 + 13) % max(width, 1)
                y = (index * 71 + 29) % max(height, 1)
                painter.drawPoint(x, y)


class EnvironmentPresetEditor(QWidget):
    environment_rebuild_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._presets = default_environment_presets()
        self._active_preset_id = self._presets[0]["id"]
        self._loading = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        intro = QLabel(
            "The selected preset controls the map's baked day/night lighting. "
            "Use Rebuild Map with Selected Environment to compile it into the "
            "map. Save Changes alone stores presets and updates environment "
            "entities, but cannot rebake an existing BSP's lightmaps. The sky "
            "remains the map's fixed skybox; no night sky asset is currently "
            "provided. Weather and dynamic cycles are not implemented in-game."
        )
        intro.setObjectName("environmentCapabilityNotice")
        intro.setWordWrap(True)
        intro.setStyleSheet(
            "background: #253444; border: 1px solid #53677d; "
            "border-radius: 6px; padding: 9px; color: #d7e3ef;"
        )
        outer.addWidget(intro)

        preset_group = QGroupBox("Environment Presets")
        preset_layout = QVBoxLayout(preset_group)
        selector_row = QHBoxLayout()
        self.preset_selector = QComboBox()
        self.preset_selector.setProperty("preserveItemText", True)
        self.preset_selector.setObjectName("environmentPresetSelector")
        self.preset_selector.currentIndexChanged.connect(self._select_preset)
        selector_row.addWidget(self.preset_selector)
        preset_layout.addLayout(selector_row)
        rebuild_button = QPushButton("Rebuild Map with Selected Environment")
        rebuild_button.setObjectName("environmentRebuildButton")
        rebuild_button.setToolTip(
            "Rebuild from the Minecraft world so the selected time and "
            "sunlight are baked into the map."
        )
        rebuild_button.clicked.connect(
            self.environment_rebuild_requested.emit
        )
        preset_layout.addWidget(rebuild_button)

        preset_actions = QHBoxLayout()
        preset_actions.addStretch(1)
        for text, callback in (
            ("New", self.new_preset),
            ("Duplicate", self.duplicate_preset),
            ("Rename", self.rename_preset),
            ("Delete", self.delete_preset),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            preset_actions.addWidget(button)
        preset_layout.addLayout(preset_actions)
        outer.addWidget(preset_group)

        self.preview = EnvironmentPreview()
        self.preview.setMaximumWidth(640)
        self.preview.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        preview_row = QHBoxLayout()
        preview_row.addStretch(1)
        preview_row.addWidget(self.preview)
        preview_row.addStretch(1)
        outer.addLayout(preview_row)
        preview_note = QLabel(
            "Illustrative preview only; it is not a render of the selected map."
        )
        preview_note.setStyleSheet("color: #aab6c5; font-size: 11px;")
        outer.addWidget(preview_note, alignment=Qt.AlignmentFlag.AlignHCenter)

        forms = QVBoxLayout()
        forms.setObjectName("environmentSettingsLayout")
        outer.addLayout(forms)
        lighting_group = QGroupBox("Time and Lighting")
        lighting_form = QFormLayout(lighting_group)
        self.time = QTimeEdit()
        self.time.setDisplayFormat("HH:mm")
        self.time.timeChanged.connect(self._changed)
        lighting_form.addRow("Time of day", self.time)
        self.sun_azimuth = self._double_spin(0, 360, 1)
        self.sun_elevation = self._double_spin(-15, 90, 1)
        self.sun_elevation.setToolTip(
            "The maximum elevation at midday; the actual sun angle follows "
            "the selected time of day."
        )
        self.light_intensity = self._double_spin(0, 2, 2)
        self.light_color = self._color_row("light_color")
        self.shadows = QCheckBox("Enable shadows")
        self.shadows.setToolTip(
            "When unchecked, directional sunlight is replaced with ambient "
            "light to remove its baked shadows. Lighting will be flatter, and "
            "individual point lights may still cast shadows. Rebuild the map."
        )
        self.shadows.stateChanged.connect(self._changed)
        lighting_form.addRow("Sun azimuth", self.sun_azimuth)
        lighting_form.addRow("Peak sun elevation", self.sun_elevation)
        lighting_form.addRow("Light color", self.light_color)
        lighting_form.addRow("Light intensity", self.light_intensity)
        lighting_form.addRow("", self.shadows)
        forms.addWidget(lighting_group, 1)

        fog_group = QGroupBox("Fog and Weather")
        fog_form = QFormLayout(fog_group)
        self.fog_enabled = QCheckBox("Enable fog")
        self.fog_enabled.stateChanged.connect(self._changed)
        self.fog_color = self._color_row("fog_color")
        self.fog_start = self._spin(0, 15999)
        self.fog_start.setToolTip(
            "Distance from the camera where fog begins, in Titanfall world "
            "units. Fog reaches its configured density at Visibility distance. "
            "At 100% map scale, one Minecraft block is 37.92 units."
        )
        self.visibility_distance = self._spin(1, 16000)
        self.visibility_distance.setToolTip(
            "Distance where fog reaches its maximum density, in Titanfall "
            "world units. Must be greater than Fog starts at."
        )
        self.fog_density = self._double_spin(0, 1, 2)
        self.weather = QComboBox()
        self.weather.addItems(WEATHER_OPTIONS)
        self.weather.setEnabled(False)
        self.weather.setToolTip("Weather effects are not implemented in-game yet.")
        self.weather.currentIndexChanged.connect(self._changed)
        self.weather_intensity = self._double_spin(0, 1, 2)
        self.weather_intensity.setEnabled(False)
        self.weather_intensity.setToolTip(
            "Weather effects are not implemented in-game yet."
        )
        fog_form.addRow("", self.fog_enabled)
        fog_form.addRow("Fog color", self.fog_color)
        fog_form.addRow("Fog starts at (TF2 units)", self.fog_start)
        fog_form.addRow("Visibility distance (units)", self.visibility_distance)
        fog_form.addRow("Fog density", self.fog_density)
        fog_form.addRow(QLabel("Weather effects are not implemented in-game."))
        fog_form.addRow("Weather", self.weather)
        fog_form.addRow("Weather intensity", self.weather_intensity)
        forms.addWidget(fog_group, 1)

        cycles_group = QGroupBox("Dynamic Cycles")
        cycles_form = QFormLayout(cycles_group)
        self.day_night_cycle = QCheckBox("Enable day/night cycle")
        self.day_night_cycle.setEnabled(False)
        self.day_night_cycle.setToolTip(
            "Dynamic day/night cycles are not implemented in-game yet."
        )
        self.day_night_cycle.stateChanged.connect(self._changed)
        self.day_night_duration = self._spin(1, 1440)
        self.day_night_duration.setEnabled(False)
        self.day_night_duration.setToolTip(
            "Dynamic day/night cycles are not implemented in-game yet."
        )
        self.dynamic_weather = QCheckBox("Enable dynamic weather")
        self.dynamic_weather.setEnabled(False)
        self.dynamic_weather.setToolTip(
            "Dynamic weather is not implemented in-game yet."
        )
        self.dynamic_weather.stateChanged.connect(self._changed)
        self.weather_interval = self._spin(1, 1440)
        self.weather_interval.setEnabled(False)
        self.weather_interval.setToolTip(
            "Dynamic weather is not implemented in-game yet."
        )
        cycles_form.addRow(QLabel("Dynamic cycles are not implemented in-game."))
        cycles_form.addRow("", self.day_night_cycle)
        cycles_form.addRow("Cycle duration (minutes)", self.day_night_duration)
        cycles_form.addRow("", self.dynamic_weather)
        cycles_form.addRow("Weather interval (minutes)", self.weather_interval)
        forms.addWidget(cycles_group, 1)
        outer.addStretch(1)

    def _spin(self, minimum, maximum):
        control = QSpinBox()
        control.setRange(minimum, maximum)
        control.valueChanged.connect(self._changed)
        return control

    def _double_spin(self, minimum, maximum, decimals):
        control = QDoubleSpinBox()
        control.setRange(minimum, maximum)
        control.setDecimals(decimals)
        control.valueChanged.connect(self._changed)
        return control

    def _color_row(self, field):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        value = QLabel()
        value.setMinimumWidth(76)
        value.setObjectName(f"{field}Value")
        button = QPushButton("Choose…")
        button.clicked.connect(lambda _checked=False: self._choose_color(field))
        layout.addWidget(value, 1)
        layout.addWidget(button)
        setattr(self, f"{field}_value", value)
        return row

    def _choose_color(self, field):
        current = getattr(self, f"_{field}")
        color = QColorDialog.getColor(QColor(current), self, "Choose color")
        if color.isValid():
            setattr(self, f"_{field}", color.name())
            getattr(self, f"{field}_value").setText(color.name())
            getattr(self, f"{field}_value").setStyleSheet(
                f"background: {color.name()}; color: "
                f"{'#000000' if color.lightness() > 145 else '#ffffff'}; "
                "padding: 4px;"
            )
            self._changed()

    def set_presets(self, presets=None, active_preset_id=None):
        self._presets, self._active_preset_id = normalize_environment_presets(
            presets, active_preset_id
        )
        self._refresh_selector()
        self._load_current()

    def get_presets(self):
        self._capture_current()
        return copy.deepcopy(self._presets), self._active_preset_id

    def _refresh_selector(self):
        self.preset_selector.blockSignals(True)
        self.preset_selector.clear()
        for preset in self._presets:
            self.preset_selector.addItem(preset["name"], preset["id"])
        selected = self.preset_selector.findData(self._active_preset_id)
        self.preset_selector.setCurrentIndex(max(0, selected))
        self.preset_selector.blockSignals(False)

    def _select_preset(self, index):
        if self._loading:
            return
        self._capture_current()
        preset_id = self.preset_selector.itemData(index)
        if preset_id:
            self._active_preset_id = preset_id
            self._load_current()

    def _current_preset(self):
        return next(
            preset for preset in self._presets
            if preset["id"] == self._active_preset_id
        )

    def _capture_current(self):
        if self._loading or not self._presets:
            return
        preset = self._current_preset()
        time = self.time.time()
        preset.update({
            "hour": time.hour(),
            "minute": time.minute(),
            "sun_azimuth": self.sun_azimuth.value(),
            "sun_elevation": self.sun_elevation.value(),
            "light_color": self._light_color,
            "light_intensity": self.light_intensity.value(),
            "shadows": self.shadows.isChecked(),
            "fog_enabled": self.fog_enabled.isChecked(),
            "fog_color": self._fog_color,
            "fog_start": self.fog_start.value(),
            "visibility_distance": self.visibility_distance.value(),
            "fog_density": self.fog_density.value(),
            "weather": self.weather.currentText(),
            "weather_intensity": self.weather_intensity.value(),
            "day_night_cycle_enabled": self.day_night_cycle.isChecked(),
            "day_night_cycle_minutes": self.day_night_duration.value(),
            "dynamic_weather_enabled": self.dynamic_weather.isChecked(),
            "weather_change_interval_minutes": self.weather_interval.value(),
        })
        self.preview.set_preset(preset)

    def _load_current(self):
        preset = self._current_preset()
        self._loading = True
        self.time.setTime(QTime(preset["hour"], preset["minute"]))
        self.sun_azimuth.setValue(preset["sun_azimuth"])
        self.sun_elevation.setValue(preset["sun_elevation"])
        self._light_color = preset["light_color"]
        self.light_color_value.setText(self._light_color)
        self.light_intensity.setValue(preset["light_intensity"])
        self.shadows.setChecked(preset["shadows"])
        self.fog_enabled.setChecked(preset["fog_enabled"])
        self._fog_color = preset["fog_color"]
        self.fog_color_value.setText(self._fog_color)
        self.fog_start.setValue(preset["fog_start"])
        self.visibility_distance.setValue(preset["visibility_distance"])
        self.fog_density.setValue(preset["fog_density"])
        self.weather.setCurrentText(preset["weather"])
        self.weather_intensity.setValue(preset["weather_intensity"])
        self.day_night_cycle.setChecked(preset["day_night_cycle_enabled"])
        self.day_night_duration.setValue(preset["day_night_cycle_minutes"])
        self.dynamic_weather.setChecked(preset["dynamic_weather_enabled"])
        self.weather_interval.setValue(preset["weather_change_interval_minutes"])
        self._loading = False
        self._update_color_styles()
        self._capture_current()

    def _update_color_styles(self):
        for field in ("light_color", "fog_color"):
            color_value = getattr(self, f"_{field}")
            color = QColor(color_value)
            label = getattr(self, f"{field}_value")
            label.setStyleSheet(
                f"background: {color_value}; color: "
                f"{'#000000' if color.lightness() > 145 else '#ffffff'}; "
                "padding: 4px;"
            )

    def _changed(self, *_args):
        if self._loading:
            return
        self._capture_current()

    def _name_in_use(self, name, excluded_id=None):
        return any(
            preset["id"] != excluded_id
            and preset["name"].casefold() == name.strip().casefold()
            for preset in self._presets
        )

    def new_preset(self):
        if len(self._presets) >= MAX_ENVIRONMENT_PRESETS:
            QMessageBox.information(
                self, "Preset Limit", "This map already has the maximum of "
                f"{MAX_ENVIRONMENT_PRESETS} environment presets."
            )
            return
        self._capture_current()
        base = "Custom"
        suffix = 1
        while self._name_in_use(f"{base} {suffix}"):
            suffix += 1
        preset = copy.deepcopy(default_environment_presets()[0])
        preset["id"] = uuid.uuid4().hex
        preset["name"] = f"{base} {suffix}"
        self._presets.append(preset)
        self._active_preset_id = preset["id"]
        self._refresh_selector()
        self._load_current()

    def duplicate_preset(self):
        if len(self._presets) >= MAX_ENVIRONMENT_PRESETS:
            QMessageBox.information(
                self, "Preset Limit", "This map already has the maximum of "
                f"{MAX_ENVIRONMENT_PRESETS} environment presets."
            )
            return
        self._capture_current()
        source = self._current_preset()
        suffix_text = " Copy"
        name = f"{source['name'][:48 - len(suffix_text)].rstrip()}{suffix_text}"
        suffix = 2
        while self._name_in_use(name):
            suffix_text = f" Copy {suffix}"
            name = (
                f"{source['name'][:48 - len(suffix_text)].rstrip()}"
                f"{suffix_text}"
            )
            suffix += 1
        preset = duplicate_environment_preset(source, name)
        self._presets.append(preset)
        self._active_preset_id = preset["id"]
        self._refresh_selector()
        self._load_current()

    def rename_preset(self):
        preset = self._current_preset()
        name, accepted = QInputDialog.getText(
            self, "Rename Preset", "Preset name:", text=preset["name"]
        )
        if not accepted:
            return
        name = name.strip()
        if not name or len(name) > 48:
            QMessageBox.warning(
                self, "Invalid Preset Name",
                "Enter a preset name containing 1 to 48 characters.",
            )
            return
        if self._name_in_use(name, preset["id"]):
            QMessageBox.warning(
                self, "Duplicate Preset Name",
                "Each environment preset must have a unique name.",
            )
            return
        preset["name"] = name
        self._refresh_selector()

    def delete_preset(self):
        if len(self._presets) <= 1:
            QMessageBox.information(
                self, "Keep One Preset",
                "A map must keep at least one environment preset.",
            )
            return
        self._presets = [
            preset for preset in self._presets
            if preset["id"] != self._active_preset_id
        ]
        self._active_preset_id = self._presets[0]["id"]
        self._refresh_selector()
        self._load_current()
