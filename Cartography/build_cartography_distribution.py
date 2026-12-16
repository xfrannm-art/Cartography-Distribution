import argparse
from pathlib import Path
import re
import shutil
import tempfile
import zipfile


PROJECT_DIR = Path(__file__).resolve().parent
PACKAGE_ITEMS = (
    ("assets", "resources/assets"),
    ("material-templates", "resources/material-templates"),
    ("Cartography.ico", "resources/Cartography.ico"),
    ("decode-v7", "runtime/decode-v7"),
    ("install", "runtime/install"),
    ("python", "runtime/python"),
    ("tools", "runtime/tools"),
    ("DroidSans.ttf", "runtime/DroidSans.ttf"),
    ("RecastDemo.exe", "runtime/RecastDemo.exe"),
    ("SDL2.dll", "runtime/SDL2.dll"),
    ("README.md", "README.md"),
)
VERSION_PATTERN = re.compile(r"^[0-9]+(?:\.[0-9]+)*$")


def _ignore_runtime_files(_directory, names):
    ignored = []
    for name in names:
        lowered = name.casefold()
        path = Path(_directory) / name
        stem = path.stem.casefold()
        if lowered in {
            "__pycache__",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
        }:
            ignored.append(name)
        elif path.is_dir() and lowered in {"test", "tests", "testing"}:
            ignored.append(name)
        elif path.is_file() and (
            lowered.endswith((".pyc", ".pyo", ".jar"))
            or lowered == "conftest.py"
            or stem == "test"
            or stem.startswith("test_")
            or stem.endswith("_test")
        ):
            ignored.append(name)
    return ignored


def _copy_runtime_item(source, destination):
    if not source.exists():
        raise FileNotFoundError(f"Required distribution item is missing: {source}")
    if source.is_dir():
        shutil.copytree(
            source,
            destination,
            ignore=_ignore_runtime_files,
        )
    else:
        shutil.copy2(source, destination)


def _app_executable_for_version(project_dir, version):
    version = str(version)
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError("The Cartography version must be numeric, such as 0.1.")
    executable = Path(project_dir) / f"Cartography v{version}.exe"
    if not executable.is_file():
        raise FileNotFoundError(
            f"Build Cartography v{version}.exe before creating the archive."
        )
    return executable


def create_distribution_archive(project_dir, output_path, version):
    project_dir = Path(project_dir).resolve()
    output_path = Path(output_path).resolve()
    executable = _app_executable_for_version(project_dir, version)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix="cartography-package-",
        dir=output_path.parent,
    ) as temporary:
        staging = Path(temporary) / "Cartography"
        staging.mkdir()
        shutil.copy2(executable, staging / executable.name)
        for source_name, package_name in PACKAGE_ITEMS:
            source = project_dir / source_name
            _copy_runtime_item(source, staging / package_name)

        for required in (
            "resources/Cartography.ico",
            "resources/assets/northstar_fd_runtime.zip",
            "resources/material-templates/opaque_wld.json",
            "resources/material-templates/translucent_wld.json",
            "runtime/DroidSans.ttf",
            "runtime/RecastDemo.exe",
            "runtime/SDL2.dll",
            "runtime/decode-v7/decode_v7.exe",
            "runtime/install/Release/remap.exe",
            "runtime/python/python.exe",
            "runtime/tools/repak/repak.exe",
            "runtime/tools/respawn/build_minecraft_ports_optimized.py",
        ):
            if not (staging / required).is_file():
                raise FileNotFoundError(
                    f"Required distribution file is missing: {required}"
                )

        included_jars = [
            path for path in staging.rglob("*")
            if path.is_file() and path.suffix.casefold() == ".jar"
        ]
        if included_jars:
            raise RuntimeError(
                "The Cartography package must not include Minecraft JAR files: "
                + ", ".join(str(path.relative_to(staging)) for path in included_jars)
            )

        with zipfile.ZipFile(
            output_path,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=1,
        ) as archive:
            for path in staging.rglob("*"):
                if path.is_file():
                    archive.write(path, path.relative_to(staging).as_posix())
    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="Build a redistributable Cartography runtime archive."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_DIR / "Cartography-distribution.zip",
    )
    parser.add_argument(
        "--version",
        required=True,
        help="Numeric dotted version to package, for example 0.1.",
    )
    arguments = parser.parse_args()
    archive_path = create_distribution_archive(
        PROJECT_DIR,
        arguments.output,
        arguments.version,
    )
    print(f"Created {archive_path} ({archive_path.stat().st_size:,} bytes).")


if __name__ == "__main__":
    main()
