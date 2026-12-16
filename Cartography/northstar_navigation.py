import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from array import array
from pathlib import Path


_NAVMESH_SET_MAGIC = 0x4D534554
_NAVMESH_SET_VERSION = 5
_NAVMESH_TILE_MAGIC = 0x444E4156
_NAVMESH_SET_HEADER_SIZE = 52
_NAVMESH_TILE_HEADER_SIZE = 8
_NAVMESH_TILE_HEADER_SIZE_DATA = 104
_NAVMESH_POLY_SIZE = 48
_NAVMESH_LINK_SIZE = 16
_NAVMESH_DETAIL_MESH_SIZE = 12
_NAVMESH_BV_NODE_SIZE = 16
_NAVMESH_OFF_MESH_CONNECTION_SIZE = 52
NAVMESH_HULLS = ("small", "med_short", "medium", "large")

_BOX_TRIANGLES = (
    (0, 3, 2), (0, 2, 1),
    (4, 5, 6), (4, 6, 7),
    (0, 1, 5), (0, 5, 4),
    (3, 7, 6), (3, 6, 2),
    (0, 4, 7), (0, 7, 3),
    (1, 2, 6), (1, 6, 5),
)


def export_recast_geometry(geometry_path, ply_path):
    geometry = json.loads(Path(geometry_path).read_text(encoding="utf-8"))
    if not isinstance(geometry, list):
        raise ValueError("The generated map geometry record must be a list.")

    vertices = array("f")
    vertex_ids = {}
    faces = bytearray()

    def vertex_id(point):
        x, y, z = point
        native_point = (float(x), float(y), float(z))
        existing = vertex_ids.get(native_point)
        if existing is not None:
            return existing
        index = len(vertices) // 3
        if index >= 2**31:
            raise ValueError("The map is too large to export for Recast.")
        vertex_ids[native_point] = index
        vertices.extend(native_point)
        return index

    for index, box in enumerate(geometry):
        if not isinstance(box, list) or len(box) < 2:
            raise ValueError(f"Map geometry box {index} is invalid.")
        low, high = box[:2]
        if (
            not isinstance(low, list)
            or not isinstance(high, list)
            or len(low) != 3
            or len(high) != 3
        ):
            raise ValueError(f"Map geometry box {index} has invalid bounds.")
        low = tuple(float(value) for value in low)
        high = tuple(float(value) for value in high)
        if any(upper <= lower for lower, upper in zip(low, high)):
            continue

        x0, y0, z0 = low
        x1, y1, z1 = high
        corners = (
            (x0, y0, z0), (x1, y0, z0),
            (x1, y1, z0), (x0, y1, z0),
            (x0, y0, z1), (x1, y0, z1),
            (x1, y1, z1), (x0, y1, z1),
        )
        ids = [vertex_id(point) for point in corners]
        for a, b, c in _BOX_TRIANGLES:
            # R2Recast flips PLY triangle winding when it loads the mesh.
            faces.extend(struct.pack("<BIII", 3, ids[a], ids[c], ids[b]))

    vertex_count = len(vertices) // 3
    face_count = len(faces) // 13
    if not vertex_count or not face_count:
        raise ValueError("The generated map has no usable geometry for Recast.")

    output = Path(ply_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "ply\n"
        "format binary_little_endian 1.0\n"
        f"element vertex {vertex_count}\n"
        "property float x\n"
        "property float y\n"
        "property float z\n"
        f"element face {face_count}\n"
        "property list uchar int vertex_index\n"
        "end_header\n"
    ).encode("ascii")
    with output.open("wb") as file:
        file.write(header)
        if sys.byteorder != "little":
            vertices.byteswap()
        file.write(vertices.tobytes())
        file.write(faces)
    return vertex_count, face_count


def validate_navmesh(navmesh_data):
    data = bytes(navmesh_data)
    if len(data) < _NAVMESH_SET_HEADER_SIZE:
        raise ValueError("The Recast navmesh file is truncated.")
    magic, version, tile_count = struct.unpack_from("<3i", data)
    if magic != _NAVMESH_SET_MAGIC or version != _NAVMESH_SET_VERSION:
        raise ValueError(
            "The Recast output is not a supported Titanfall navmesh set."
        )
    if tile_count <= 0:
        raise ValueError("The Recast navmesh contains no tiles.")

    offset = _NAVMESH_SET_HEADER_SIZE
    for tile_index in range(tile_count):
        if offset + _NAVMESH_TILE_HEADER_SIZE > len(data):
            raise ValueError("The Recast navmesh has a truncated tile header.")
        tile_ref, tile_size = struct.unpack_from("<II", data, offset)
        offset += _NAVMESH_TILE_HEADER_SIZE
        tile_start = offset
        tile_end = tile_start + tile_size
        if not tile_ref or tile_size < _NAVMESH_TILE_HEADER_SIZE_DATA:
            raise ValueError(
                f"The Recast navmesh tile {tile_index} is invalid."
            )
        if tile_end > len(data):
            raise ValueError(
                f"The Recast navmesh tile {tile_index} is truncated."
            )

        header = struct.unpack_from("<16i", data, tile_start)
        if header[0] != _NAVMESH_TILE_MAGIC:
            raise ValueError(
                f"The Recast navmesh tile {tile_index} has an invalid header."
            )
        poly_count = header[6]
        vertex_count = header[8]
        link_count = header[9]
        detail_mesh_count = header[10]
        detail_vertex_count = header[11]
        detail_triangle_count = header[12]
        bv_node_count = header[13]
        off_mesh_count = header[14]
        counts = (
            poly_count,
            vertex_count,
            link_count,
            detail_mesh_count,
            detail_vertex_count,
            detail_triangle_count,
            bv_node_count,
            off_mesh_count,
        )
        if any(count < 0 for count in counts):
            raise ValueError(
                f"The Recast navmesh tile {tile_index} has invalid counts."
            )

        required_size = (
            _NAVMESH_TILE_HEADER_SIZE_DATA
            + poly_count * _NAVMESH_POLY_SIZE
            + vertex_count * 12
            + link_count * _NAVMESH_LINK_SIZE
            + detail_mesh_count * _NAVMESH_DETAIL_MESH_SIZE
            + detail_vertex_count * 12
            + detail_triangle_count * 4
            + bv_node_count * _NAVMESH_BV_NODE_SIZE
            + off_mesh_count * _NAVMESH_OFF_MESH_CONNECTION_SIZE
        )
        if required_size > tile_size:
            raise ValueError(
                f"The Recast navmesh tile {tile_index} has inconsistent data."
            )

        offset = tile_end

    return data


def build_navigation_meshes(
    executable,
    geometry_path,
    map_name,
    mod_path,
    progress=None,
    process_started=None,
    check_cancelled=None,
):
    if not re.fullmatch(r"mp_[a-z0-9_]+", map_name):
        raise ValueError("The map identifier is not valid for navmesh generation.")
    generator = Path(executable).expanduser().resolve(strict=True)
    if not generator.is_file():
        raise FileNotFoundError(f"The Recast generator is not a file: {generator}")

    output_map = Path(mod_path) / "mod" / "maps"
    output_navmesh = output_map / "navmesh"
    with tempfile.TemporaryDirectory(prefix="mc2ns_recast_") as temporary:
        work_dir = Path(temporary)
        runtime_font = generator.parent / "DroidSans.ttf"
        if not runtime_font.is_file():
            raise FileNotFoundError(
                f"The Recast runtime font was not found: {runtime_font}"
            )
        shutil.copyfile(runtime_font, work_dir / "DroidSans.ttf")
        ply_path = work_dir / f"{map_name}.ply"
        vertex_count, triangle_count = export_recast_geometry(
            geometry_path, ply_path
        )
        if check_cancelled:
            check_cancelled()
        if progress:
            progress(
                f"Exported {vertex_count:,} vertices and "
                f"{triangle_count:,} triangles for Recast."
            )
        if check_cancelled:
            check_cancelled()
        console_options = (
            {"creationflags": subprocess.CREATE_NO_WINDOW}
            if os.name == "nt"
            else {}
        )
        process = subprocess.Popen(
            [str(generator), str(ply_path), "batch"],
            cwd=work_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            **console_options,
        )
        if process_started:
            process_started(process)
        output_lines = []
        try:
            for line in process.stdout:
                if check_cancelled:
                    check_cancelled()
                message = line.rstrip()
                if message:
                    output_lines.append(message)
            return_code = process.wait()
            if check_cancelled:
                check_cancelled()
        finally:
            if process.poll() is None:
                process.wait()
            if process_started:
                process_started(None)
        if return_code:
            details = output_lines
            raise RuntimeError(
                "The Recast generator failed:\n"
                + "\n".join(details[-40:])
            )

        for hull in NAVMESH_HULLS:
            generated = work_dir / f"{map_name}_{hull}.nm"
            if not generated.is_file() or generated.stat().st_size == 0:
                details = output_lines
                suffix = (
                    "\n\nGenerator output:\n" + "\n".join(details[-20:])
                    if details else ""
                )
                raise RuntimeError(
                    "The Recast generator did not produce "
                    f"{map_name}_{hull}.nm. Configure the Northstar-compatible "
                    "R2Recast batch executable."
                    + suffix
                )
            generated.write_bytes(validate_navmesh(generated.read_bytes()))
        output_navmesh.mkdir(parents=True, exist_ok=True)
        installed = []
        for hull in NAVMESH_HULLS:
            destination = output_navmesh / f"{map_name}_{hull}.nm"
            shutil.copyfile(work_dir / f"{map_name}_{hull}.nm", destination)
            installed.append(destination)
    return installed
