import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from CartographyInstaller import (
    _configured_northstar_mods_dir,
    _save_northstar_mods_dir,
)
from northstar_paths import find_northstar_mods_dir, is_northstar_mods_dir


class NorthstarPathTests(unittest.TestCase):
    def test_finds_game_in_a_custom_steam_library(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            steam = root / "Steam"
            library = root / "CustomLibrary"
            (steam / "steamapps").mkdir(parents=True)
            mods = (
                library / "steamapps" / "common" / "Titanfall2"
                / "R2Northstar" / "mods"
            )
            mods.mkdir(parents=True)
            escaped_library = str(library).replace("\\", "\\\\")
            (steam / "steamapps" / "libraryfolders.vdf").write_text(
                '"libraryfolders"\n{\n'
                '  "0" {\n'
                f'    "path" "{escaped_library}"\n'
                "  }\n}\n",
                encoding="utf-8",
            )

            self.assertEqual(find_northstar_mods_dir([steam], []), mods)

    def test_finds_game_in_a_registered_non_steam_install_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            game_root = Path(temporary) / "Games" / "Titanfall2"
            mods = game_root / "R2Northstar" / "mods"
            mods.mkdir(parents=True)

            self.assertEqual(
                find_northstar_mods_dir([], [game_root]),
                mods,
            )

    def test_rejects_mods_folder_without_r2northstar_parent(self):
        with tempfile.TemporaryDirectory() as temporary:
            mods = Path(temporary) / "mods"
            mods.mkdir()

            self.assertFalse(is_northstar_mods_dir(mods))

    def test_installer_discovers_folder_when_settings_have_no_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            local_app_data = Path(temporary) / "Local"
            mods = (
                Path(temporary) / "Titanfall2" / "R2Northstar" / "mods"
            )
            mods.mkdir(parents=True)
            with patch.dict(
                os.environ,
                {"LOCALAPPDATA": str(local_app_data)},
            ), patch(
                "CartographyInstaller.find_northstar_mods_dir",
                return_value=mods,
            ):
                self.assertEqual(
                    _configured_northstar_mods_dir(),
                    str(mods),
                )

    def test_saving_installer_path_preserves_existing_settings(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            local_app_data = root / "Local"
            mods = root / "Titanfall2" / "R2Northstar" / "mods"
            mods.mkdir(parents=True)
            settings_path = (
                local_app_data / "Cartography" / "settings.json"
            )
            settings_path.parent.mkdir(parents=True)
            settings_path.write_text(
                json.dumps({"texture_pack_path": "my-pack"}),
                encoding="utf-8",
            )
            with patch.dict(
                os.environ,
                {"LOCALAPPDATA": str(local_app_data)},
            ):
                _save_northstar_mods_dir(mods)

            settings = json.loads(settings_path.read_text(encoding="utf-8"))
            self.assertEqual(settings["texture_pack_path"], "my-pack")
            self.assertEqual(settings["mods_dir"], str(mods.resolve()))


if __name__ == "__main__":
    unittest.main()
