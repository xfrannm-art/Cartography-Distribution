#!/usr/bin/env python3
"""Build a map loading-screen pak without rebuilding map geometry."""
import argparse
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

from build_minecraft_ports_optimized import build_loadscreen, build_lobby_thumbnail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--level", required=True)
    parser.add_argument("--loadscreen", required=True, type=Path)
    parser.add_argument("--thumbnail", type=Path)
    parser.add_argument("--template", required=True, type=Path)
    parser.add_argument("--repak", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--thumbnail-output", type=Path)
    parser.add_argument(
        "--thumbnail-method", type=int, choices=(1, 2, 3), default=1
    )
    args = parser.parse_args()

    builder_args = SimpleNamespace(
        loadscreen=args.loadscreen,
        thumbnail=args.thumbnail,
        loadscreen_template=args.template,
        repak=args.repak,
        thumbnail_method=args.thumbnail_method,
    )
    with tempfile.TemporaryDirectory(prefix="mc2ns-artwork-") as temporary:
        pak = build_loadscreen(Path(temporary), builder_args, args.level)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pak, args.output)
        thumbnail_pak = build_lobby_thumbnail(Path(temporary), builder_args, args.level)
        thumbnail_output = args.thumbnail_output or args.output.with_name(args.level + "_lobby.rpak")
        thumbnail_output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(thumbnail_pak, thumbnail_output)


if __name__ == "__main__":
    main()
