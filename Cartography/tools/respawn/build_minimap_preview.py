#!/usr/bin/env python3
"""Generate a diagnostic minimap image from a Minecraft world archive."""
import argparse
import tempfile
from pathlib import Path

from build_minecraft_ports_optimized import (
    build_minimap_overview,
    select_world,
)


def generate_minimap_preview(world_archive, output_path):
    world_archive = Path(world_archive)
    output_path = Path(output_path)
    if not world_archive.is_file():
        raise FileNotFoundError(
            f"The prepared Minecraft world archive is missing: {world_archive}"
        )

    blocks = select_world(world_archive, None)
    with tempfile.TemporaryDirectory(prefix="mc2ns_minimap_") as temporary:
        build_minimap_overview(
            blocks,
            None,
            "mp_minimap_preview",
            (0, 0, 0),
            output_path,
            Path(temporary) / "overview.txt",
        )
    return output_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    image_path = generate_minimap_preview(args.world, args.output)
    print(f"Minimap preview saved to {image_path}")


if __name__ == "__main__":
    main()
