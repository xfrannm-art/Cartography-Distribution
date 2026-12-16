"""Shared Squirrel support for generated Minecraft-to-Northstar maps."""
import json
import re
from pathlib import Path


_LTS_MARKER = "// MC2NS LTS drop intro and side switching v5"
_LTS_LEGACY_MARKERS = (
    "// MC2NS LTS drop intro and side switching v1",
    "// MC2NS LTS drop intro and side switching v2",
    "// MC2NS LTS drop intro and side switching v3",
    "// MC2NS LTS drop intro and side switching v4",
)
_CTF_MARKER = "// MC2NS CTF side-switch player cleanup v1"
_EVAC_MARKER = "// MC2NS evacuation node registration v1"
_SKYSHOW_MARKER = "// MC2NS native skyshow v1"
_AIN_AUTOBUILD_MARKER = "// MC2NS first-launch native AI graph build v2"
_AIN_AUTOBUILD_LEGACY_MARKERS = (
    "// MC2NS first-launch native AI graph build v1",
)
_CTF_FUNCTIONS = f"""{_CTF_MARKER}
void function MC2NS_CTFPrepareSideSwitch()
{{
 SetPlayerDeathsHidden( true )
 foreach ( entity player in GetPlayerArray() )
 {{
  if ( IsValid( player ) && IsAlive( player ) )
   player.Die( svGlobal.worldspawn, svGlobal.worldspawn, {{ damageSourceId = eDamageSourceId.round_end }} )
 }}
}}

"""
_LTS_FUNCTIONS = f"""{_LTS_MARKER}
const float MC2NS_LTS_INTRO_LENGTH = 0.0

void function MC2NS_LTSIntroSetup()
{{
 AddCallback_GameStateEnter( eGameState.Prematch, MC2NS_LTSIntroStart )
 AddCallback_OnClientConnected( MC2NS_LTSIntroShowIntermissionCam )
}}

void function MC2NS_LTSIntroStart()
{{
 thread MC2NS_LTSIntroStartThreaded()
}}

void function MC2NS_LTSIntroStartThreaded()
{{
 ClassicMP_OnIntroStarted()
 foreach ( entity player in GetPlayerArray() )
  MC2NS_LTSIntroShowIntermissionCam( player )
 wait MC2NS_LTS_INTRO_LENGTH
 ClassicMP_OnIntroFinished()
}}

void function MC2NS_LTSIntroShowIntermissionCam( entity player )
{{
 if ( !IsValid( player ) || GetGameState() != eGameState.Prematch )
  return
 if ( IsPrivateMatchSpectator( player ) )
 {{
  RespawnPrivateMatchSpectator( player )
  return
 }}
 thread MC2NS_LTSIntroPlayerSequence( player )
}}

void function MC2NS_LTSIntroPlayerSequence( entity player )
{{
 player.EndSignal( "OnDestroy" )
 if ( IsAlive( player ) )
  player.Die()
 vector cameraOrigin = player.GetOrigin() + < 0, 0, 1024 >
 vector cameraAngles = < 60, player.GetAngles().y, 0 >
 array<entity> cameras = GetEntArrayByClass_Expensive( "info_intermission" )
 if ( cameras.len() )
 {{
  cameraOrigin = cameras[ 0 ].GetOrigin()
  cameraAngles = cameras[ 0 ].GetAngles()
 }}
 else
 {{
  array<entity> titanStarts = GetEntArrayByClass_Expensive( "info_spawnpoint_titan_start" )
  if ( titanStarts.len() )
  {{
   cameraOrigin = titanStarts[ 0 ].GetOrigin() + < 0, 0, 1024 >
   cameraAngles = < 60, titanStarts[ 0 ].GetAngles().y, 0 >
  }}
 }}
 player.SetObserverModeStaticPosition( cameraOrigin )
 player.SetObserverModeStaticAngles( cameraAngles )
 player.StartObserverMode( OBS_MODE_STATIC_LOCKED )
 ScreenFadeFromBlack( player )
 wait MC2NS_LTS_INTRO_LENGTH
 RespawnAsTitan( player, false )
 TryGameModeAnnouncement( player )
}}

void function MC2NS_SwapLtsSpawnSides()
{{
 if ( !IsFirstRoundAfterSwitchingSides() )
  return

 foreach ( string classname in [ "info_spawnpoint_titan", "info_spawnpoint_titan_start" ] )
 {{
  foreach ( entity spawn in GetEntArrayByClass_Expensive( classname ) )
  {{
   int team = spawn.GetTeam()
   if ( team == TEAM_IMC || team == TEAM_MILITIA )
    SetTeam( spawn, GetOtherTeam( team ) )
  }}
 }}
}}
"""
_EVAC_FUNCTIONS = f"""{_EVAC_MARKER}
void function MC2NS_AddEvacNodes()
{{
 foreach ( entity node in GetEntArrayByScriptName( "mrvn_evac_node" ) )
  if ( IsValid( node ) )
   AddEvacNode( node )
}}

"""
_SKYSHOW_FUNCTIONS = f"""{_SKYSHOW_MARKER}
void function MC2NS_StartNativeSkyshow()
{{
 if ( GameRules_GetGameMode() == "aitdm" )
  return

 thread StratonHornetDogfightsIntense()
}}

"""
_AIN_AUTOBUILD_FUNCTIONS = f"""{_AIN_AUTOBUILD_MARKER}
void function MC2NS_AutoBuildNativeAINGraph()
{{
 string gameMode = GameRules_GetGameMode()
 if ( gameMode != "aitdm" && gameMode != "at"
  && gameMode != "fd_easy" && gameMode != "fd_normal"
  && gameMode != "fd_hard" && gameMode != "fd_master"
  && gameMode != "fd_insane" )
  return
 if ( GetAINScriptVersion() == AIN_REV && GetNodeCount() > 0 && AINFileIsUpToDate_Wrapper() )
  return

 ServerCommand( "buildainfile", 0.1 )
}}

"""

_LTS_INTRO_PATTERN = re.compile(
    r"(?m)^(?P<indent>[ \t]*)if \( GAMETYPE == LAST_TITAN_STANDING \)[ \t]*\r?\n"
    r"(?P<body>[ \t]*)ClassicMP_SetCustomIntro\( "
    r"ClassicMP_DefaultNoIntro_Setup, ClassicMP_DefaultNoIntro_GetLength\(\) \)[ \t]*$"
)
_MAP_INIT_PATTERN = re.compile(
    r"(?m)^(?P<indent>[ \t]*)void function CodeCallback_MapInit\(\)[ \t]*\r?\n"
    r"(?P=indent)\{[ \t]*\r?\n"
)
_FD_SUPPORT_MARKER = "// Cartography FD generated support v1"
_FD_SUPPORT_END_MARKER = "// Cartography FD generated support end"
_FD_LEGACY_SUPPORT_MARKER = (
    "// MC2NS Frontier Defense generated support v1"
)
_FD_LEGACY_SUPPORT_END_MARKER = (
    "// MC2NS Frontier Defense generated support end"
)
_FD_DECLARATIONS_MARKER = (
    "// MC2NS Frontier Defense generated declarations v1"
)
_FD_DECLARATIONS_END_MARKER = (
    "// MC2NS Frontier Defense generated declarations end"
)
_FD_SUPPORT_PATTERN = re.compile(
    rf"(?ms)^{re.escape(_FD_SUPPORT_MARKER)}[ \t]*\r?\n"
    rf".*?^{re.escape(_FD_SUPPORT_END_MARKER)}[ \t]*\r?\n?"
)
_FD_LEGACY_SUPPORT_PATTERN = re.compile(
    rf"(?ms)^{re.escape(_FD_LEGACY_SUPPORT_MARKER)}[ \t]*\r?\n"
    rf".*?^{re.escape(_FD_LEGACY_SUPPORT_END_MARKER)}[ \t]*\r?\n?"
)
_FD_DECLARATIONS_PATTERN = re.compile(
    rf"(?ms)^{re.escape(_FD_DECLARATIONS_MARKER)}[ \t]*\r?\n"
    rf".*?^{re.escape(_FD_DECLARATIONS_END_MARKER)}[ \t]*\r?\n?"
)
_FD_INIT_CALL_MARKER = (
    "// MC2NS Frontier Defense initialization guard v1"
)
_FD_INIT_CALL_PATTERN = re.compile(
    rf"(?ms)^[ \t]*{re.escape(_FD_INIT_CALL_MARKER)}[ \t]*\r?\n"
    r".*?^[ \t]*initFrontierDefenseData\(\)[ \t]*\r?\n"
)
_FD_LEGACY_INIT_CALL_PATTERN = re.compile(
    r"(?m)^(?:"
    r"[ \t]*if \( GameRules_GetGameMode\(\) == FD \)[ \t]*\r?\n"
    r"|[ \t]*if \( GameRules_GetGameMode\(\) == \"fd_easy\""
    r" \|\| GameRules_GetGameMode\(\) == \"fd_normal\""
    r" \|\| GameRules_GetGameMode\(\) == \"fd_hard\""
    r" \|\| GameRules_GetGameMode\(\) == \"fd_master\""
    r" \|\| GameRules_GetGameMode\(\) == \"fd_insane\" \)[ \t]*\r?\n"
    r")[ \t]*initFrontierDefenseData\(\)[ \t]*\r?\n"
)


def set_frontier_defense_map_script(script, generated_support):
    script = _FD_SUPPORT_PATTERN.sub("", script)
    script = _FD_LEGACY_SUPPORT_PATTERN.sub("", script)
    script = _FD_DECLARATIONS_PATTERN.sub("", script)
    script = _FD_INIT_CALL_PATTERN.sub("", script)
    script = _FD_LEGACY_INIT_CALL_PATTERN.sub("", script)
    if generated_support is None:
        return script
    if (
        _FD_SUPPORT_MARKER not in generated_support
        or _FD_SUPPORT_END_MARKER not in generated_support
        or "global function initFrontierDefenseData" not in generated_support
        or "void function initFrontierDefenseData()" not in generated_support
    ):
        raise ValueError("The generated Frontier Defense script is incomplete.")
    map_init = _MAP_INIT_PATTERN.search(script)
    if not map_init:
        raise ValueError(
            "The map level script has no supported Frontier Defense insertion point."
        )
    indent = map_init.group("indent")
    registration = (
        f"{indent}{_FD_INIT_CALL_MARKER}\n"
        f'{indent}if ( GameRules_GetGameMode() == "fd"\n'
        f'{indent} || GameRules_GetGameMode() == "fd_easy"\n'
        f'{indent} || GameRules_GetGameMode() == "fd_normal"\n'
        f'{indent} || GameRules_GetGameMode() == "fd_hard"\n'
        f'{indent} || GameRules_GetGameMode() == "fd_master"\n'
        f'{indent} || GameRules_GetGameMode() == "fd_insane" )\n'
        f"{indent} initFrontierDefenseData()\n"
    )
    script = _MAP_INIT_PATTERN.sub(
        lambda match: match.group(0) + registration,
        script,
        count=1,
    )
    return script.rstrip() + "\n"


def write_frontier_defense_localization(mod_path, map_name, wave_names):
    if not re.fullmatch(r"mp_[a-z0-9_]+", str(map_name)):
        raise ValueError("Invalid map identifier for Frontier Defense localization.")
    wave_names = tuple(wave_names)
    if not 4 <= len(wave_names) <= 5 or any(
        not isinstance(name, str)
        or not name.strip()
        or '"' in name
        or "\n" in name
        or "\r" in name
        for name in wave_names
    ):
        raise ValueError("Invalid Frontier Defense wave names.")

    resource_dir = Path(mod_path) / "mod" / "resource"
    resource_dir.mkdir(parents=True, exist_ok=True)
    display_name = map_name.removeprefix("mp_").replace("_", " ").title()
    english_path = resource_dir / f"{map_name}_english.txt"

    for language in ("english", "spanish"):
        localization_path = resource_dir / f"{map_name}_{language}.txt"
        if localization_path.is_file():
            raw = localization_path.read_bytes()
            if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                text = raw.decode("utf-16")
            else:
                text = raw.decode("utf-8-sig")
        else:
            text = (
                '"lang"\n{\n'
                f'\t"Language" "{language}"\n'
                '\t"Tokens"\n\t{\n'
                f'\t\t"{map_name}" "{display_name}"\n'
                "\t}\n}\n"
            )

        tokens_match = re.search(
            r'(?m)^(?P<indent>[ \t]*)"Tokens"[ \t]*\r?\n[ \t]*\{',
            text,
        )
        if not tokens_match:
            raise ValueError(
                f"The map's {language} localization has no Tokens block."
            )
        opening_brace = text.find("{", tokens_match.start())
        depth = 0
        in_string = False
        escaped = False
        closing_brace = None
        for index in range(opening_brace, len(text)):
            char = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
            elif char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    closing_brace = index
                    break
        if closing_brace is None:
            raise ValueError(
                f"The map's {language} localization has an incomplete "
                "Tokens block."
            )

        newline = "\r\n" if "\r\n" in text else "\n"
        block = text[opening_brace + 1:closing_brace]
        map_name_match = re.search(
            rf'(?m)^[ \t]*"{re.escape(map_name)}"[ \t]+"([^"\r\n]*)"',
            block,
        )
        if language == "english" and map_name_match:
            display_name = map_name_match.group(1)
        block = re.sub(
            rf'(?m)^[ \t]*"{re.escape(map_name)}_FD_WAVE_\d+"'
            rf'[ \t]+"[^"\r\n]*"[ \t]*\r?\n?',
            "",
            block,
        )
        wave_tokens = {
            f"{map_name}_FD_WAVE_{index}": name
            for index, name in enumerate(wave_names, start=1)
        }
        block_content = block.rstrip(" \t\r\n")
        entries = "".join(
            f'\t\t"{token}" "{name}"{newline}'
            for token, name in wave_tokens.items()
        )
        closing_indent = tokens_match.group("indent")
        updated_block = (
            (block_content + newline if block_content else newline)
            + entries
            + closing_indent
        )
        text = (
            text[:opening_brace + 1]
            + updated_block
            + text[closing_brace:]
        )
        localization_path.write_bytes(
            b"\xff\xfe" + text.encode("utf-16-le")
        )

    return english_path


def write_minimap_debug_support(mod_path, map_name):
    """Add an M-key view of a generated overview to maps that have one."""
    if not re.fullmatch(r"mp_[a-z0-9_]+", str(map_name)):
        raise ValueError("Invalid map identifier for minimap support.")
    mod_path = Path(mod_path)
    if not (mod_path / "mod" / "resource" / "overviews" / f"{map_name}.txt").is_file():
        return
    script_file_name = f"cl_mc2ns_minimap_{map_name}.nut"
    script_name = f"mp/levels/{script_file_name}"
    script_path = mod_path / "mod" / "scripts" / "vscripts" / "mp" / "levels" / script_file_name
    script_path.parent.mkdir(parents=True, exist_ok=True)
    function_name = f"MC2NS_MinimapInit_{map_name}"
    script = f'''global function {function_name}
struct
{{
 var image
 var topology
}} file

void function {function_name}()
{{
 RegisterButtonPressedCallback( KEY_M, MC2NS_ToggleOverview )
}}

void function MC2NS_ToggleOverview( var button )
{{
 if ( file.image != null )
 {{
  RuiDestroy( file.image )
  RuiTopology_Destroy( file.topology )
  file.image = null
  file.topology = null
  return
 }}
 float[2] screenSize = GetScreenSize()
 float size = min( screenSize[0], screenSize[1] ) * 0.8
 file.topology = RuiTopology_CreatePlane(
  < (screenSize[0] - size) * 0.5, (screenSize[1] - size) * 0.5, 0 >,
  < size, 0, 0 >, < 0, size, 0 >, false )
 file.image = RuiCreate( $"ui/basic_image.rpak", file.topology, RUI_DRAW_HUD, RUI_SORT_SCREENFADE + 1 )
 RuiSetImage( file.image, "basicImage", Minimap_GetAssetForKey( "minimap" ) )
}}
'''
    script_path.write_text(script, encoding="utf-8")
    mod_json = mod_path / "mod.json"
    metadata = json.loads(mod_json.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict):
        raise ValueError("The map's mod.json must be an object.")
    scripts = metadata.setdefault("Scripts", [])
    if not isinstance(scripts, list):
        raise ValueError("The map's mod.json Scripts entry must be an array.")
    scripts[:] = [
        script for script in scripts
        if not isinstance(script, dict) or script.get("Path") != script_name
    ]
    scripts.append({
        "Path": script_name,
        "RunOn": f"CLIENT && MP && MAP_{map_name}",
        "ClientCallback": {"After": function_name},
    })
    mod_json.write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def remove_unsupported_position_clipboard_support(mod_path):
    """Remove generated clipboard scripts that call an unavailable Northstar API."""
    mod_path = Path(mod_path)
    scripts_root = mod_path / "mod" / "scripts" / "vscripts"
    ui_scripts = scripts_root / "ui"
    if not ui_scripts.is_dir():
        return False

    unsupported_scripts = []
    for ui_script_path in ui_scripts.glob(
        "mc2ns_position_clipboard_mp_*.nut"
    ):
        if ui_script_path.is_symlink():
            continue
        map_name = ui_script_path.stem.removeprefix(
            "mc2ns_position_clipboard_"
        )
        if not re.fullmatch(r"mp_[a-z0-9_]+", map_name):
            continue
        ui_source = ui_script_path.read_text(encoding="utf-8")
        if "NSCopyToClipboard" not in ui_source:
            continue
        unsupported_scripts.append((
            map_name,
            ui_script_path,
            f"ui/{ui_script_path.name}",
        ))

    if not unsupported_scripts:
        return False

    mod_json = mod_path / "mod.json"
    metadata = json.loads(mod_json.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict):
        raise ValueError("The map's mod.json must be an object.")
    scripts = metadata.setdefault("Scripts", [])
    if not isinstance(scripts, list):
        raise ValueError("The map's mod.json Scripts entry must be an array.")

    removed_paths = set()
    for map_name, ui_script_path, ui_script_key in unsupported_scripts:
        client_script_name = f"cl_mc2ns_position_clipboard_{map_name}.nut"
        client_script_key = f"mp/levels/{client_script_name}"
        client_script_path = (
            scripts_root / "mp" / "levels" / client_script_name
        )
        if client_script_path.is_file() or client_script_path.is_symlink():
            client_script_path.unlink()
        removed_paths.add(client_script_key)
        ui_script_path.unlink()
        removed_paths.add(ui_script_key)

    previous_scripts = list(scripts)
    scripts[:] = [
        script for script in scripts
        if not isinstance(script, dict)
        or script.get("Path") not in removed_paths
    ]
    if scripts != previous_scripts:
        mod_json.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return True


def add_lts_map_script_support(script, auto_build_ain=False):
    """Restore the generated-map Titan hotdrop intro and gameplay hooks."""
    script = re.sub(
        r"(?m)^[ \t]*ClassicMP_SetLevelIntro\( "
        r"ClassicMP_DefaultNoIntro_Setup, "
        r"ClassicMP_DefaultNoIntro_GetLength\(\) \)[ \t]*\r?\n",
        "",
        script,
    )
    script = re.sub(
        r"(?m)^[ \t]*ClassicMP_ForceDisableEpilogue\( true \)[ \t]*\r?\n",
        "",
        script,
    )

    if _LTS_MARKER not in script:
        legacy_marker = next(
            (marker for marker in _LTS_LEGACY_MARKERS if marker in script),
            None,
        )
        if legacy_marker is not None:
            legacy_functions = re.compile(
                r"(?s)// MC2NS LTS drop intro and side switching v[1234]"
                r".*?(?=// MC2NS [^\n]*\n|void function KillFallenPilots\(\))"
            )
            script, replacements = legacy_functions.subn(
                _LTS_FUNCTIONS, script, count=1
            )
            if replacements != 1:
                raise ValueError(
                    "The existing LTS support marker has an unsupported format."
                )
            script, intro_replacements = re.subn(
                r"ClassicMP_SetCustomIntro\(\s*(?:MC2NS_LTSIntroSetup\s*,\s*"
                r"MC2NS_LTS_INTRO_LENGTH|ClassicMP_DefaultNoIntro_Setup\s*,\s*"
                r"ClassicMP_DefaultNoIntro_GetLength\(\))\s*\)",
                "ClassicMP_SetCustomIntro( MC2NS_LTSIntroSetup, MC2NS_LTS_INTRO_LENGTH )",
                script, count=1,
            )
            if intro_replacements != 1:
                raise ValueError("The existing LTS intro hook has an unsupported format.")
        else:
            match = _LTS_INTRO_PATTERN.search(script)
            if not match:
                raise ValueError(
                    "The map level script has no supported LTS intro hook. "
                    "Rebuild the map once to update its LTS behavior."
                )
            if script.count("void function KillFallenPilots()") != 1:
                raise ValueError(
                    "The map level script has no unique insertion point for LTS support."
                )

            indent = match.group("indent")
            body = match.group("body")
            replacement = (
                f"{indent}if ( GAMETYPE == LAST_TITAN_STANDING )\n"
                f"{indent}{{\n"
                f"{body}ClassicMP_SetCustomIntro( MC2NS_LTSIntroSetup, MC2NS_LTS_INTRO_LENGTH )\n"
                f"{body}AddCallback_GameStateEnter( eGameState.PickLoadout, MC2NS_SwapLtsSpawnSides )\n"
                f"{indent}}}"
            )
            script = _LTS_INTRO_PATTERN.sub(lambda _: replacement, script, count=1)
            script = script.replace(
                "void function KillFallenPilots()",
                _LTS_FUNCTIONS + "void function KillFallenPilots()",
                1,
            )

    if _CTF_MARKER not in script:
        map_init = _MAP_INIT_PATTERN.search(script)
        if not map_init or script.count("void function KillFallenPilots()") != 1:
            raise ValueError(
                "The map level script has no unique insertion point for CTF side switching."
            )
        indent = map_init.group("indent")
        registration = (
            f"{indent}if ( GAMETYPE == CAPTURE_THE_FLAG )\n"
            f"{indent} AddCallback_GameStateEnter( eGameState.SwitchingSides, MC2NS_CTFPrepareSideSwitch )\n"
        )
        script = _MAP_INIT_PATTERN.sub(
            lambda match: match.group(0) + registration, script, count=1
        )
        script = script.replace(
            "void function KillFallenPilots()",
            _CTF_FUNCTIONS + "void function KillFallenPilots()",
            1,
        )

    if _EVAC_MARKER not in script:
        map_init = _MAP_INIT_PATTERN.search(script)
        if not map_init or script.count("void function KillFallenPilots()") != 1:
            raise ValueError(
                "The map level script has no unique insertion point for evacuation support."
            )
        indent = map_init.group("indent")
        registration = (
            f"{indent}AddCallback_EntitiesDidLoad( MC2NS_AddEvacNodes )\n"
        )
        script = _MAP_INIT_PATTERN.sub(
            lambda match: match.group(0) + registration, script, count=1
        )
        script = script.replace(
            "void function KillFallenPilots()",
            _EVAC_FUNCTIONS + "void function KillFallenPilots()",
            1,
        )

    if _SKYSHOW_MARKER not in script:
        map_init = _MAP_INIT_PATTERN.search(script)
        if not map_init or script.count("void function KillFallenPilots()") != 1:
            raise ValueError(
                "The map level script has no unique insertion point for skyshow support."
            )
        indent = map_init.group("indent")
        registration = (
            f"{indent}AddCallback_GameStateEnter( eGameState.Prematch, "
            "MC2NS_StartNativeSkyshow )\n"
        )
        script = _MAP_INIT_PATTERN.sub(
            lambda match: match.group(0) + registration, script, count=1
        )
        script = script.replace(
            "void function KillFallenPilots()",
            _SKYSHOW_FUNCTIONS + "void function KillFallenPilots()",
            1,
        )

    if auto_build_ain:
        existing_marker = next(
            (
                marker for marker in (
                    _AIN_AUTOBUILD_MARKER,
                    *_AIN_AUTOBUILD_LEGACY_MARKERS,
                )
                if marker in script
            ),
            None,
        )
        if existing_marker is not None:
            marker_pattern = re.compile(
                rf"(?ms)^{re.escape(existing_marker)}[ \t]*\r?\n"
                r"void function MC2NS_AutoBuildNativeAINGraph\(\)"
                r"[ \t]*\r?\n\{.*?^\}[ \t]*(?:\r?\n)+"
            )
            script, replacements = marker_pattern.subn(
                _AIN_AUTOBUILD_FUNCTIONS,
                script,
                count=1,
            )
            if replacements != 1:
                raise ValueError(
                    "The existing automatic AI graph hook has an unsupported format."
                )
        else:
            map_init = _MAP_INIT_PATTERN.search(script)
            if not map_init or script.count("void function KillFallenPilots()") != 1:
                raise ValueError(
                    "The map level script has no unique insertion point for "
                    "automatic AI graph generation."
                )
            indent = map_init.group("indent")
            registration = (
                f"{indent}AddCallback_EntitiesDidLoad( "
                "MC2NS_AutoBuildNativeAINGraph )\n"
            )
            script = _MAP_INIT_PATTERN.sub(
                lambda match: match.group(0) + registration, script, count=1
            )
            script = script.replace(
                "void function KillFallenPilots()",
                _AIN_AUTOBUILD_FUNCTIONS + "void function KillFallenPilots()",
                1,
            )

    return script
