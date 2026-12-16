import copy
import math
import re
import uuid


DEFAULT_ENVIRONMENT_PRESETS = [{
    "id": "daylight",
    "name": "Daylight",
    "hour": 12,
    "minute": 0,
    "sun_azimuth": 135.0,
    "sun_elevation": 45.0,
    "light_color": "#fff4e4",
    "light_intensity": 1.0,
    "shadows": True,
    "fog_enabled": False,
    "fog_color": "#1b4b52",
    "fog_start": 0,
    "visibility_distance": 2048,
    "fog_density": 0.7,
    "weather": "clear",
    "weather_intensity": 0.0,
    "day_night_cycle_enabled": False,
    "day_night_cycle_minutes": 60,
    "dynamic_weather_enabled": False,
    "weather_change_interval_minutes": 10,
}]

WEATHER_OPTIONS = ("clear", "rain", "snow", "storm")
MAX_ENVIRONMENT_PRESETS = 20
_PRESET_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,48}$")
_COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")


def _bounded_number(value, name, minimum, maximum, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Environment preset {name} must be a number.")
    if not minimum <= value <= maximum:
        raise ValueError(
            f"Environment preset {name} must be between {minimum} and {maximum}."
        )
    if integer and type(value) is not int:
        raise ValueError(f"Environment preset {name} must be a whole number.")
    return int(value) if integer else float(value)


def _boolean(value, name):
    if type(value) is not bool:
        raise ValueError(f"Environment preset {name} must be true or false.")
    return value


def _color(value, name):
    if not isinstance(value, str) or not _COLOR_PATTERN.fullmatch(value):
        raise ValueError(f"Environment preset {name} must be a #RRGGBB color.")
    return value.lower()


def default_environment_presets():
    return copy.deepcopy(DEFAULT_ENVIRONMENT_PRESETS)


def normalize_environment_presets(presets, active_preset_id=None):
    if presets is None:
        presets = default_environment_presets()
    if not isinstance(presets, list) or not presets:
        raise ValueError("A map must have at least one environment preset.")
    if len(presets) > MAX_ENVIRONMENT_PRESETS:
        raise ValueError(
            f"A map can have at most {MAX_ENVIRONMENT_PRESETS} environment presets."
        )

    normalized = []
    seen_ids = set()
    seen_names = set()
    for preset in presets:
        if not isinstance(preset, dict):
            raise ValueError("Each environment preset must be an object.")
        preset_id = preset.get("id")
        name = preset.get("name")
        if (
            not isinstance(preset_id, str)
            or not _PRESET_ID_PATTERN.fullmatch(preset_id)
            or preset_id in seen_ids
        ):
            raise ValueError("Environment preset IDs must be unique valid strings.")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 48:
            raise ValueError("Environment preset names must contain 1 to 48 characters.")
        name = name.strip()
        if name.casefold() in seen_names:
            raise ValueError("Environment preset names must be unique.")
        weather = preset.get("weather", "clear")
        if weather not in WEATHER_OPTIONS:
            raise ValueError("Environment preset weather is not supported.")

        normalized.append({
            "id": preset_id,
            "name": name,
            "hour": _bounded_number(preset.get("hour"), "hour", 0, 23, True),
            "minute": _bounded_number(preset.get("minute"), "minute", 0, 59, True),
            "sun_azimuth": _bounded_number(
                preset.get("sun_azimuth"), "sun azimuth", 0, 360
            ),
            "sun_elevation": _bounded_number(
                preset.get("sun_elevation"), "sun elevation", -15, 90
            ),
            "light_color": _color(preset.get("light_color"), "light color"),
            "light_intensity": _bounded_number(
                preset.get("light_intensity"), "light intensity", 0, 2
            ),
            "shadows": _boolean(preset.get("shadows"), "shadows"),
            "fog_enabled": _boolean(preset.get("fog_enabled"), "fog enabled"),
            "fog_color": _color(preset.get("fog_color"), "fog color"),
            "fog_start": _bounded_number(
                preset.get("fog_start"), "fog start", 0, 16000, True
            ),
            "visibility_distance": _bounded_number(
                preset.get("visibility_distance"),
                "visibility distance",
                1,
                16000,
                True,
            ),
            "fog_density": _bounded_number(
                preset.get("fog_density"), "fog density", 0, 1
            ),
            "weather": weather,
            "weather_intensity": _bounded_number(
                preset.get("weather_intensity"), "weather intensity", 0, 1
            ),
            "day_night_cycle_enabled": _boolean(
                preset.get("day_night_cycle_enabled"),
                "day/night cycle enabled",
            ),
            "day_night_cycle_minutes": _bounded_number(
                preset.get("day_night_cycle_minutes"),
                "day/night cycle duration",
                1,
                1440,
                True,
            ),
            "dynamic_weather_enabled": _boolean(
                preset.get("dynamic_weather_enabled"),
                "dynamic weather enabled",
            ),
            "weather_change_interval_minutes": _bounded_number(
                preset.get("weather_change_interval_minutes"),
                "weather change interval",
                1,
                1440,
                True,
            ),
        })
        if (
            normalized[-1]["fog_enabled"]
            and normalized[-1]["visibility_distance"]
            <= normalized[-1]["fog_start"]
        ):
            raise ValueError(
                "Fog visibility distance must be greater than its start distance."
            )
        seen_ids.add(preset_id)
        seen_names.add(name.casefold())

    if active_preset_id is None:
        active_preset_id = normalized[0]["id"]
    if (
        not isinstance(active_preset_id, str)
        or active_preset_id not in seen_ids
    ):
        raise ValueError("The active environment preset does not exist.")
    return normalized, active_preset_id


def duplicate_environment_preset(preset, name):
    duplicate = copy.deepcopy(preset)
    duplicate["id"] = uuid.uuid4().hex
    duplicate["name"] = name
    return duplicate


def minecraft_time_from_ticks(ticks):
    if isinstance(ticks, bool) or not isinstance(ticks, int):
        raise ValueError("Minecraft world time must be an integer tick count.")
    minutes = ((ticks % 24000 + 6000) % 24000 * 60) // 1000
    return divmod(minutes, 60)


def environment_lighting_values(preset):
    time_of_day = preset["hour"] + preset["minute"] / 60
    solar_phase = math.pi * (time_of_day - 6) / 12
    solar_height = math.sin(solar_phase)
    daylight = max(0.0, solar_height)
    elevation = max(
        -15.0,
        min(90.0, max(0.0, preset["sun_elevation"]) * solar_height),
    )
    rgb = tuple(
        int(preset["light_color"][index:index + 2], 16)
        for index in (1, 3, 5)
    )
    ambient_day = (232, 247, 255)
    ambient_night = (62, 77, 122)
    ambient_rgb = tuple(
        round(night + (day - night) * daylight)
        for day, night in zip(ambient_day, ambient_night)
    )
    light_brightness = round(
        510 * preset["light_intensity"] * daylight
    )
    ambient_brightness = round(
        (20 + 150 * daylight) * preset["light_intensity"]
    )
    if not preset["shadows"] and light_brightness:
        combined_brightness = light_brightness + ambient_brightness
        ambient_rgb = tuple(
            round(
                (
                    direct * light_brightness
                    + ambient * ambient_brightness
                )
                / combined_brightness
            )
            for direct, ambient in zip(rgb, ambient_rgb)
        )
        ambient_brightness = combined_brightness
        light_brightness = 0
    return {
        "light": (*rgb, light_brightness),
        "ambient": (*ambient_rgb, ambient_brightness),
        "angles": f"0 {preset['sun_azimuth']:g} 0",
        "pitch": f"{-elevation:g}",
        "shadows": int(preset["shadows"]),
        "daylight": daylight,
        "elevation": elevation,
    }


def environment_entity_payload(payload, preset):
    if payload:
        text = payload.split(b"\0", 1)[0]
        if not text.startswith(b"ENTITIES01"):
            raise ValueError("The map environment entity payload has an invalid header.")
        entities = [
            match.group(0)
            for match in re.finditer(rb"\{[^{}]*\}", text, re.DOTALL)
        ]
    else:
        entities = []

    def field(entity, key, value):
        escaped = re.escape(key.encode("ascii"))
        expression = rb'("' + escaped + rb'"\s+")([^"]*)(")'
        replacement = rb"\g<1>" + str(value).encode("ascii") + rb"\g<3>"
        if re.search(expression, entity):
            return re.sub(expression, replacement, entity, count=1)
        return entity[:-1] + b'\n"' + key.encode("ascii") + b'" "' + (
            str(value).encode("ascii") + b'"\n}'
        )

    def classname(entity):
        match = re.search(rb'"classname"\s+"([^"]+)"', entity)
        return match.group(1).decode("ascii") if match else ""

    lighting = environment_lighting_values(preset)
    fog_rgb = " ".join(
        str(int(preset["fog_color"][index:index + 2], 16))
        for index in (1, 3, 5)
    )
    updated = []
    has_light = False
    has_fog = False
    for entity in entities:
        kind = classname(entity)
        if kind == "light_environment":
            has_light = True
            entity = field(entity, "angles", lighting["angles"])
            entity = field(entity, "pitch", lighting["pitch"])
            entity = field(entity, "_light", " ".join(map(str, lighting["light"])))
            entity = field(
                entity, "_ambient", " ".join(map(str, lighting["ambient"]))
            )
            entity = field(entity, "shadows", lighting["shadows"])
        elif kind == "env_fog_controller":
            has_fog = True
            entity = field(entity, "fogenable", int(preset["fog_enabled"]))
            entity = field(entity, "fogblend", 0)
            entity = field(entity, "fogcolor", fog_rgb)
            entity = field(entity, "fogcolor2", fog_rgb)
            entity = field(entity, "fogstart", preset["fog_start"])
            entity = field(
                entity, "fogend", preset["visibility_distance"]
            )
            entity = field(entity, "fogmaxdensity", preset["fog_density"])
        updated.append(entity)

    if not has_light:
        raise ValueError(
            "This map has no light_environment entity to apply the selected preset."
        )
    if not has_fog:
        updated.append(
            b'{\n"classname" "env_fog_controller"\n"fogenable" "0"\n}'
        )
        updated[-1] = field(
            updated[-1], "fogenable", int(preset["fog_enabled"])
        )
        updated[-1] = field(updated[-1], "fogblend", 0)
        updated[-1] = field(updated[-1], "fogcolor", fog_rgb)
        updated[-1] = field(updated[-1], "fogcolor2", fog_rgb)
        updated[-1] = field(updated[-1], "fogstart", preset["fog_start"])
        updated[-1] = field(
            updated[-1], "fogend", preset["visibility_distance"]
        )
        updated[-1] = field(
            updated[-1], "fogmaxdensity", preset["fog_density"]
        )
    return (
        b"ENTITIES01\n"
        + b"".join(entity + b"\n" for entity in updated)
        + b"\0"
    )
