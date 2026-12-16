#!/usr/bin/env python3
"""Upgrade an old Minecraft Java world ZIP to the current format for the converter.

Worlds saved before Minecraft 1.13 store numeric block IDs (no block-state palette),
which build_minecraft_ports.py cannot read. This runs Mojang's own upgrader once:
the official dedicated server for the converter's Minecraft version, started with
--forceUpgrade on a copy of the world, then stopped. The upgraded world is zipped
next to the output path. The original ZIP is never modified.

Running the server requires accepting the Minecraft EULA
(https://aka.ms/MinecraftEULA); pass --accept-eula to do so.

  python tools/respawn/upgrade_minecraft_world.py --world old.zip --output new.zip \\
      --java java --accept-eula

Copyright (C) 2026 MRVN-Radiant contributors. GPL-2.0-or-later.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import struct
import subprocess
import tempfile
import time
import urllib.request
import zipfile
import zlib

from minecraft_world import read_nbt

VERSION = '1.20.6'  # the block and model data the converter reads (its client JAR)
LEGACY_NUMERIC_DATA_VERSION = 1343
MANIFEST = 'https://piston-meta.mojang.com/mc/game/version_manifest_v2.json'


def fetch_json(url):
    with urllib.request.urlopen(url, timeout=60) as reply:
        return json.loads(reply.read())


def server_jar(cache):
    """The official dedicated server JAR for VERSION, downloaded once and checked by SHA-1."""
    jar = cache/f'minecraft_server.{VERSION}.jar'
    if jar.exists(): return jar
    entry = next(v for v in fetch_json(MANIFEST)['versions'] if v['id'] == VERSION)
    download = fetch_json(entry['url'])['downloads']['server']
    with urllib.request.urlopen(download['url'], timeout=300) as reply:
        data = reply.read()
    if hashlib.sha1(data).hexdigest() != download['sha1']: raise ValueError('server JAR checksum mismatch')
    cache.mkdir(parents=True, exist_ok=True); jar.write_bytes(data)
    return jar


def world_root(names):
    """The folder inside the ZIP that holds level.dat (shortest path wins)."""
    roots = sorted((PurePosixPath(n).parent for n in names if PurePosixPath(n).name == 'level.dat'), key=lambda p: len(p.parts))
    if not roots: raise ValueError('no level.dat in the world ZIP')
    return roots[0]


def _read_nbt_string(data, offset):
    if offset + 2 > len(data):
        raise ValueError('truncated NBT string')
    length = struct.unpack_from('>H', data, offset)[0]
    start = offset + 2
    end = start + length
    if end > len(data):
        raise ValueError('truncated NBT string')
    return bytes(data[start:end]).decode('utf-8', errors='replace'), end


def _skip_nbt_payload(data, offset, tag_type, depth=0):
    if depth > 512:
        raise ValueError('NBT nesting is too deep')
    fixed_sizes = {1: 1, 2: 2, 3: 4, 4: 8, 5: 4, 6: 8}
    if tag_type in fixed_sizes:
        end = offset + fixed_sizes[tag_type]
    elif tag_type in (7, 11, 12):
        if offset + 4 > len(data):
            raise ValueError('truncated NBT array')
        length = struct.unpack_from('>i', data, offset)[0]
        element_size = {7: 1, 11: 4, 12: 8}[tag_type]
        if length < 0:
            raise ValueError('negative NBT array length')
        end = offset + 4 + length * element_size
    elif tag_type == 8:
        _, end = _read_nbt_string(data, offset)
    elif tag_type == 9:
        if offset + 5 > len(data):
            raise ValueError('truncated NBT list')
        element_type = data[offset]
        length = struct.unpack_from('>i', data, offset + 1)[0]
        if length < 0 or (element_type == 0 and length):
            raise ValueError('invalid NBT list')
        end = offset + 5
        for _ in range(length):
            end = _skip_nbt_payload(data, end, element_type, depth + 1)
    elif tag_type == 10:
        end = offset
        while True:
            if end >= len(data):
                raise ValueError('truncated NBT compound')
            child_type = data[end]
            end += 1
            if child_type == 0:
                break
            _, end = _read_nbt_string(data, end)
            end = _skip_nbt_payload(data, end, child_type, depth + 1)
    else:
        raise ValueError(f'unsupported NBT tag type {tag_type}')
    if end > len(data):
        raise ValueError('truncated NBT payload')
    return end


def _mark_legacy_chunk_version(nbt_data):
    root = read_nbt(nbt_data)
    chunk = root.get('Level', root)
    sections = chunk.get('sections', chunk.get('Sections', []))
    has_numeric_sections = False
    for section in sections:
        if not isinstance(section, dict):
            continue
        block_states = section.get('block_states', {})
        palette = (
            block_states.get('palette', [])
            if isinstance(block_states, dict) else []
        )
        if not palette:
            palette = section.get('Palette', [])
        if 'Blocks' in section and not palette:
            has_numeric_sections = True
            break
    if not has_numeric_sections:
        return None
    if int(root.get('DataVersion', 0)) <= LEGACY_NUMERIC_DATA_VERSION:
        return None

    data = bytearray(nbt_data)
    if not data or data[0] != 10:
        raise ValueError('Minecraft chunk root is not an NBT compound')
    _, offset = _read_nbt_string(data, 1)
    while offset < len(data):
        tag_type = data[offset]
        offset += 1
        if tag_type == 0:
            break
        name, offset = _read_nbt_string(data, offset)
        if tag_type == 3 and name == 'DataVersion':
            struct.pack_into('>i', data, offset, LEGACY_NUMERIC_DATA_VERSION)
            return bytes(data)
        offset = _skip_nbt_payload(data, offset, tag_type)
    raise ValueError('Legacy chunk has no root DataVersion tag to normalize')


def _decompress_chunk(payload, compression):
    if compression == 1:
        return gzip.decompress(payload)
    if compression == 2:
        return zlib.decompress(payload)
    if compression == 3:
        return payload
    raise ValueError(f'unsupported chunk compression type {compression}')


def _compress_chunk(payload, compression):
    if compression == 1:
        return gzip.compress(payload)
    if compression == 2:
        return zlib.compress(payload)
    if compression == 3:
        return payload
    raise ValueError(f'unsupported chunk compression type {compression}')


def prepare_legacy_chunks(world):
    """Make stale numeric chunks eligible for Mojang's pre-1.13 data fixer."""
    changed = 0
    overworld_region = Path(world) / 'region'
    if not overworld_region.is_dir():
        return changed
    for region_path in overworld_region.glob('r.*.*.mca'):
        parts = region_path.stem.split('.')
        try:
            region_x, region_z = (int(value) for value in parts[1:])
        except (IndexError, ValueError):
            continue
        data = region_path.read_bytes()
        if len(data) < 8192:
            location_table = data[:4096]
            if not any(location_table):
                region_path.unlink()
                continue
            raise ValueError(f'truncated Minecraft region file: {region_path.name}')
        output = bytearray(data[:8192])
        output[:4096] = bytes(4096)
        records = []
        region_changes = 0
        external_changes = []

        for index in range(1024):
            entry = data[index * 4:index * 4 + 4]
            sector_offset = int.from_bytes(entry[:3], 'big')
            if not sector_offset:
                continue
            chunk_offset = sector_offset * 4096
            if chunk_offset < 8192 or chunk_offset + 5 > len(data):
                raise ValueError(
                    f'invalid chunk offset in region file {region_path.name}'
                )
            chunk_length = int.from_bytes(
                data[chunk_offset:chunk_offset + 4], 'big'
            )
            chunk_end = chunk_offset + 4 + chunk_length
            if chunk_length < 1 or chunk_end > len(data):
                raise ValueError(
                    f'invalid chunk length in region file {region_path.name}'
                )
            record = data[chunk_offset:chunk_end]
            compression = record[4]
            external = bool(compression & 0x80)
            compression &= 0x7F
            chunk_x = region_x * 32 + index % 32
            chunk_z = region_z * 32 + index // 32

            if external:
                external_path = (
                    region_path.parent / f'c.{chunk_x}.{chunk_z}.mcc'
                )
                if external_path.is_file():
                    payload = _decompress_chunk(
                        external_path.read_bytes(), compression
                    )
                    rewritten = _mark_legacy_chunk_version(payload)
                    if rewritten is not None:
                        external_changes.append((
                            external_path,
                            _compress_chunk(rewritten, compression),
                        ))
            else:
                payload = _decompress_chunk(record[5:], compression)
                rewritten = _mark_legacy_chunk_version(payload)
                if rewritten is not None:
                    packed = _compress_chunk(rewritten, compression)
                    record = (
                        struct.pack('>I', len(packed) + 1)
                        + bytes((compression,))
                        + packed
                    )
                    region_changes += 1
            records.append((index, record))

        if not region_changes and not external_changes:
            continue
        for external_path, payload in external_changes:
            external_path.write_bytes(payload)
            changed += 1
        next_sector = 2
        for index, record in records:
            sector_count = (len(record) + 4095) // 4096
            if sector_count > 255 or next_sector > 0xFFFFFF:
                raise ValueError(
                    f'legacy chunk data exceeds region limits in {region_path.name}'
                )
            output.extend(record)
            output.extend(b'\x00' * (sector_count * 4096 - len(record)))
            output[index * 4:index * 4 + 4] = (
                next_sector.to_bytes(3, 'big') + bytes((sector_count,))
            )
            next_sector += sector_count
        region_path.write_bytes(output)
        changed += region_changes
    return changed


def upgrade(world_zip, output, java, cache):
    with tempfile.TemporaryDirectory() as temp:
        server = Path(temp)
        world = server/'world'
        with zipfile.ZipFile(world_zip) as z:
            root = world_root(z.namelist())
            for info in z.infolist():
                path = PurePosixPath(info.filename)
                if info.is_dir() or root not in (path, *path.parents) or '..' in path.parts: continue
                rel = path.relative_to(root)
                target = world/Path(*rel.parts); target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(info))
        normalized_chunks = prepare_legacy_chunks(world)
        if normalized_chunks:
            print(
                f'Prepared {normalized_chunks} numeric legacy chunk(s) '
                'for Minecraft data fixing.',
                flush=True,
            )
        (server/'eula.txt').write_text('eula=true\n')
        (server/'server.properties').write_text('level-name=world\nonline-mode=false\nserver-port=0\nenable-query=false\n'
                                                'spawn-protection=0\nmax-players=1\n')
        jar = server_jar(Path(cache).resolve())
        process = subprocess.Popen([str(java), '-Xmx4G', '-jar', str(jar), '--forceUpgrade', '--nogui'], cwd=server,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        done = False
        for line in process.stdout:
            print(line.rstrip(), flush=True)
            if 'Done (' in line and not done:
                done = True  # the upgrade runs before the server finishes starting
                process.stdin.write('stop\n'); process.stdin.flush()
        process.wait(timeout=120)
        if not done: raise RuntimeError('the server did not finish starting; see the log above')
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as z:
            for path in sorted(world.rglob('*')):
                if path.is_file() and path.suffix != '.lock':
                    z.write(path, PurePosixPath('world', *path.relative_to(world).parts).as_posix())
    return output


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--world', type=Path, required=True, help='Original world ZIP')
    p.add_argument('--output', type=Path, required=True, help='Upgraded world ZIP to write')
    p.add_argument('--java', type=Path, default=Path('java'), help='Java 21 or later')
    p.add_argument('--cache', type=Path, default=Path('.local/minecraft-server'), help='Where the server JAR is kept')
    p.add_argument('--accept-eula', action='store_true', help='Accept the Minecraft EULA (https://aka.ms/MinecraftEULA)')
    args = p.parse_args(argv)
    if not args.accept_eula: p.error('running the Minecraft server requires --accept-eula')
    if args.output.resolve() == args.world.resolve(): p.error('--output must differ from --world')
    started = time.time()
    upgrade(args.world, args.output, args.java, args.cache)
    print(f'upgraded world written to {args.output} in {time.time()-started:.0f} s')


if __name__ == '__main__':
    main()
