#!/usr/bin/env python3
"""Convert a Java Minecraft world to an editable TF2/Northstar map.

Pass --world and --name for any world: the build is found automatically, or set
--bounds, --anchor and --spawns yourself. See docs/respawn/RESPAWN_MINECRAFT_PORTS.md.

Copyright (C) 2026 MRVN-Radiant contributors. GPL-2.0-or-later.
Minecraft inputs/assets remain local, with their original ownership.
"""
import argparse
from collections import Counter
import copy
from functools import lru_cache
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import random
import re
import shutil
import struct
import subprocess
from typing import NamedTuple
import zipfile

from PIL import Image, ImageChops, ImageDraw
from build_northstar_test_mod import box_brush, enclosure
from build_quake_materials import mip_chain, write_dds, solid
from compiler_regression import entity
from pack_vpk import pack_files
from rpak import RPak
from validate_records import validate, load_records
from inspect_bsp import inspect
import numpy as np
import stbsp
from minecraft_world import level, sections
from minecraft_scenery import (
    map_boundary_desertion_trigger, menu_stage, sky_dome, sky_texture,
    sky_void_texture,
)
import minecraft_redstone
from minecraft_map_scripts import (
    add_lts_map_script_support,
    write_minimap_debug_support,
)
from minecraft_spawnpoints import (
    FFA_SPAWN_SITE_TARGET,
    PILOT_SPAWN_SITES_PER_TEAM,
    best_effort_distributed_spawn_sites,
    clear_sky_spawn_candidates,
    choose_pilot_spawn_sites,
    choose_team_spawn_sites,
    distributed_spawn_sites,
    filter_spawn_candidates_near_fluids,
    find_evacuation_candidates,
    find_pilot_spawn_candidates,
    lts_battery_candidates,
    pilot_cover_scores,
    roofed_spawn_candidates,
)
from texture_packs import MinecraftTexturePack


class WorldLightSource(NamedTuple):
    origin: tuple
    color: str
    zero_distance: int
    half_distance: int
    block_position: tuple
    surface_position: tuple
    surface_axis: int
    priority: int
    surface_normal: tuple = (0, 0, 0)


# The former 79% geometry is the recommended 100% reference.
SOURCE_UNITS_PER_BLOCK_AT_100_PERCENT = 48 * 79 / 100
SCALE = SOURCE_UNITS_PER_BLOCK_AT_100_PERCENT
MIN_MAP_SCALE_PERCENT = 25
MAX_MAP_SCALE_PERCENT = 200
DEFAULT_MAP_SCALE_PERCENT = 100
OVERVIEW_SIZE = 1024
VERSION = '0.5.3'
SUPPORTED_MODES = (
    'tdm', 'ps', 'speedball', 'mfd', 'ffa', 'lts', 'ttdm',
    'aitdm', 'at', 'ctf', 'cp',
    'gg', 'chamber', 'sns', 'tt', 'inf', 'kr', 'ctf_comp', 'fra',
    'attdm', 'turbo_ttdm', 'rocket_lf', 'holopilot_lf', 'tffa', 'alts',
    'turbo_lts',
    'arena', 'hidden', 'hs', 'sbox',
    'fd_easy', 'fd_normal', 'fd_hard', 'fd_master', 'fd_insane',
)
FFA_SPAWN_MODES = {
    'ffa', 'gg', 'chamber', 'sns', 'tt', 'inf', 'kr', 'fra', 'hs',
}
LIVE_FIRE_MODES = {'speedball', 'rocket_lf', 'holopilot_lf'}
CTF_MODES = {'ctf', 'ctf_comp'}
TITAN_BRAWL_MODES = {'ttdm', 'attdm', 'turbo_ttdm'}
LTS_MODES = {'lts', 'alts', 'turbo_lts'}
PILOT_MODES = {
    'tdm', 'ps', 'speedball', 'mfd', 'ffa', 'aitdm', 'at', 'ctf', 'cp',
    *FFA_SPAWN_MODES, 'ctf_comp', 'rocket_lf', 'holopilot_lf',
    'arena', 'hidden', 'sbox',
}
TITAN_MODES = {'tdm', *LTS_MODES, *TITAN_BRAWL_MODES, 'tffa'}
MODE_NAMES = {
    'tdm':'Team Deathmatch','ps':'Pilots vs. Pilots','speedball':'Live Fire',
    'mfd':'Marked for Death','ffa':'Free-for-All',
    'lts':'Last Titan Standing','ttdm':'Titan Brawl',
    'aitdm':'Attrition','at':'Bounty Hunt',
    'ctf':'Capture the Flag','cp':'Amped Hardpoint',
    'gg':'Gun Game','chamber':'One in the Chamber','sns':'Sticks and Stones',
    'tt':'Titan Tag','inf':'Infection','kr':'Amped Killrace',
    'ctf_comp':'Competitive CTF','fra':'Free Agents',
    'attdm':'Aegis Titan Brawl','turbo_ttdm':'Turbo Titan Brawl',
    'alts':'Aegis LTS',
    'rocket_lf':'Rocket Arena Live Fire','holopilot_lf':'Holopilot Live Fire',
    'tffa':'Titan Free-for-All','turbo_lts':'Turbo Last Titan Standing',
    'arena':'Coliseum','hidden':'The Hidden','hs':'Hide and Seek',
    'sbox':'Sandbox',
    'fd_easy':'Frontier Defense - Easy','fd_normal':'Frontier Defense - Normal',
    'fd_hard':'Frontier Defense - Hard','fd_master':'Frontier Defense - Master',
    'fd_insane':'Frontier Defense - Insane',
}
# Each map owns its asset names: every installed mod's pak loads with Coliseum,
# and a shared name would make one map draw the other map's copy of a texture.
ASSET_ROOT = 'world/minecraft_ports/'
# World units per mesh cluster, so distant parts of the build still frustum cull.
MESH_CLUSTER = 3072
# UMA lost whole sections at wide FOV with 3139 world meshes and none with 929.
VERIFIED_MESH_BUDGET = 1000
MAX_MESH_CLUSTER = 24576
LIGHTMAP_PAGE_SIZE = 2048
MAX_LIGHTMAP_PAGES = 6
MAX_LUXEL_SIZE = 128
# Leave room below Titanfall 2's 1024-model BSP limit for non-interaction models.
MAX_INTERACTION_BRUSH_MODELS = 1000
DESERTION_HEADROOM = 2880


def enforce_verified_world_mesh_budget(meshes, cluster):
    if meshes <= VERIFIED_MESH_BUDGET:
        return
    raise ValueError(
        f'{meshes} world meshes exceed the verified render limit of '
        f'{VERIFIED_MESH_BUDGET} after reaching mesh cluster size {cluster}. '
        'Refusing to package a map whose distant geometry may disappear; '
        'reduce the selected map area and rebuild.'
    )


def fit_interaction_model_budget(mechs, moving):
    essential_models = sum(
        len(circuit.get('moves', ()))
        + len(circuit.get('doors', ()))
        + len(circuit.get('tnt', ()))
        for circuit in mechs
    )
    cosmetic_models = sum(
        len(circuit.get('visual_inputs', ()))
        + bool(circuit.get('wire_cells'))
        for circuit in mechs
    )
    if essential_models + cosmetic_models <= MAX_INTERACTION_BRUSH_MODELS:
        return False
    if essential_models > MAX_INTERACTION_BRUSH_MODELS:
        raise ValueError(
            f'{essential_models} moving interaction models exceed the safe '
            f'BSP model budget of {MAX_INTERACTION_BRUSH_MODELS}; disable '
            'interactive blocks or simplify the map.'
        )

    essential_cells = {
        cell
        for circuit in mechs
        for move in circuit.get('moves', ())
        for cell in move.get('cells', ())
    }
    essential_cells.update(
        cell
        for circuit in mechs
        for door in circuit.get('doors', ())
        for cell in door.get('cells', ())
    )
    essential_cells.update(
        cell for circuit in mechs for cell in circuit.get('tnt', ())
    )
    cosmetic_cells = {
        position
        for circuit in mechs
        for _, position, _ in circuit.get('visual_inputs', ())
    }
    cosmetic_cells.update(
        cell for circuit in mechs for cell in circuit.get('wire_cells', ())
    )
    moving.difference_update(cosmetic_cells - essential_cells)
    return True
DESERTION_CLEARANCE = 64
TORCH_SPACING = 6  # blocks
MAX_TORCHES = 96
MAX_WORLD_LIGHTS = 14500  # Keep headroom under Titanfall 2's 16,352-light limit.
LIGHT_FACE_DIRECTIONS = (
    (0, 1, 0),
    (1, 0, 0),
    (-1, 0, 0),
    (0, 0, 1),
    (0, 0, -1),
    (0, -1, 0),
)
TORCH_DARK = .2  # fraction of sky rays that get out
SKY_RADIUS = 16000
# Above the gameplay dome's top, so the stage can't be seen from the arena.
MENU_Z = 18000
LOADSCREEN_SIZE = (1920, 1080)
SPAWN_SIGHT = 8  # blocks
# Same values as retail mp_glitch's four ziplines.
ROPE_KEYS = dict(Zipline='1',RopeMaterial='cable/zipline.vmt',ZiplineSagEnable='0',ZiplineSagHeight='50',
                 ZiplineMoveSpeedScale='1',ZiplineAutoDetachDistance='200',Width='2',Slack='25',Subdiv='2',MoveSpeed='64',TextureScale='1',
                 PositionInterpolator='2',spawnflags='1',Type='0',UseWind='0',Dangling='0',Collide='0',Breakable='0',
                 Barbed='0',disableX360='0',mingpulevel='0',mincpulevel='0',maxgpulevel='0',maxcpulevel='0')
FACES = ('down', 'up', 'south', 'east', 'north', 'west')
NORMALS = {'down':(0,-1,0),'up':(0,1,0),'south':(0,0,1),
           'north':(0,0,-1),'east':(1,0,0),'west':(-1,0,0)}
SKIP = {'air','cave_air','void_air','barrier','light','structure_void'}
NON_COLLIDING_BLOCKS = {
    'allium','azure_bluet','blue_orchid','brown_mushroom','bamboo','bush',
    'bamboo_sapling','cobweb','cornflower','crimson_fungus','crimson_roots','ladder',
    'cactus_flower','closed_eyeblossom','dandelion','dead_bush','fern',
    'firefly_bush','glow_lichen','grass','kelp','kelp_plant',
    'large_fern','lily_of_the_valley','lily_pad','nether_sprouts','orange_tulip',
    'lilac','open_eyeblossom','oxeye_daisy','peony','pink_petals',
    'pink_tulip','pitcher_plant','poppy','red_mushroom','red_tulip',
    'rose_bush','seagrass','short_grass','spore_blossom',
    'sugar_cane','sunflower','tall_grass','tall_seagrass','torchflower',
    'vine','warped_fungus','warped_roots','white_tulip','wildflowers',
    'wither_rose',
    'fire_coral_fan','tripwire','tripwire_hook','torch','wall_torch',
    'soul_torch','soul_wall_torch','redstone_torch','redstone_wall_torch',
}
TORCH_BLOCK_TEXTURES = {
    'torch': 'torch',
    'wall_torch': 'torch',
    'soul_torch': 'soul_torch',
    'soul_wall_torch': 'soul_torch',
    'redstone_torch': 'redstone_torch',
    'redstone_wall_torch': 'redstone_torch',
}
TORCH_SEGMENT_TEXTURES = {
    f'_minecraft_{texture}_{part}': (texture, part)
    for texture in (
        'torch',
        'soul_torch',
        'redstone_torch',
        'redstone_torch_off',
    )
    for part in ('flame', 'stick')
}


def default_blockstate_properties(name):
    defaults = {
        'age': '0',
        'axis': 'y',
        'attached': 'false',
        'distance': '7',
        'facing': 'north',
        'half': 'bottom',
        'hanging': 'false',
        'hinge': 'left',
        'instrument': 'harp',
        'in_wall': 'false',
        'lit': 'false',
        'locked': 'false',
        'note': '0',
        'open': 'false',
        'occupied': 'false',
        'part': 'foot',
        'phase': 'inactive',
        'persistent': 'false',
        'powered': 'false',
        'power': '0',
        'rotation': '0',
        'snowy': 'false',
        'stage': '0',
        'waterlogged': 'false',
    }
    if name.endswith('_bed'):
        defaults['occupied'] = 'false'
    if name == 'bell':
        defaults['attachment'] = 'floor'
    if name in {'redstone_torch', 'redstone_wall_torch', 'campfire', 'soul_campfire'}:
        defaults['lit'] = 'true'
    if name == 'comparator':
        defaults['mode'] = 'compare'
    if name == 'structure_block':
        defaults['mode'] = 'data'
    if name == 'repeater':
        defaults['delay'] = '1'
    if name in {'rail', 'powered_rail', 'activator_rail', 'detector_rail'}:
        defaults['shape'] = 'north_south'
    if name in {'piston', 'sticky_piston'}:
        defaults['extended'] = 'false'
    if name == 'farmland':
        defaults['moisture'] = '0'
    if name == 'snow':
        defaults['layers'] = '1'
    if name in {'water_cauldron', 'powder_snow_cauldron'}:
        defaults['level'] = '1'
    if name == 'leaf_litter':
        defaults['segment_amount'] = '1'
    if name == 'scaffolding':
        defaults['bottom'] = 'false'
    if name == 'pale_moss_carpet':
        defaults.update({
            'bottom': 'true',
            'east': 'none',
            'north': 'none',
            'south': 'none',
            'west': 'none',
        })
    if name == 'pointed_dripstone':
        defaults['thickness'] = 'tip'
        defaults['vertical_direction'] = 'up'
    if name == 'sculk_sensor':
        defaults['sculk_sensor_phase'] = 'inactive'
    if name == 'sculk_catalyst':
        defaults['bloom'] = 'false'
    if name == 'sculk_shrieker':
        defaults['can_summon'] = 'false'
    if name == 'sniffer_egg':
        defaults['hatch'] = '0'
    if name in {'suspicious_gravel', 'suspicious_sand'}:
        defaults['dusted'] = '0'
    if name == 'cake':
        defaults['bites'] = '0'
    if name in {'cauldron', 'composter'}:
        defaults['level'] = '0'
    if name in {'beehive', 'bee_nest'}:
        defaults['honey_level'] = '0'
    if name in {'lectern'}:
        defaults['has_book'] = 'false'
    if name == 'candle' or name.endswith('_candle'):
        defaults['candles'] = '1'
    if name.endswith('_candle'):
        defaults['lit'] = 'false'
    if name == 'sea_pickle':
        defaults['pickles'] = '1'
    if name == 'turtle_egg':
        defaults['eggs'] = '1'
        defaults['hatch'] = '0'
    if name == 'respawn_anchor':
        defaults['charges'] = '0'
    if name in {'cave_vines', 'cave_vines_plant'}:
        defaults['berries'] = 'false'
    if name == 'campfire' or name == 'soul_campfire':
        defaults['signal_fire'] = 'false'
    if name == 'daylight_detector':
        defaults['inverted'] = 'false'
    if name == 'big_dripleaf':
        defaults['tilt'] = 'none'
    if name.endswith(('_door', '_trapdoor')):
        defaults['half'] = 'lower' if name.endswith('_door') else 'bottom'
    if name.endswith(('_slab', '_stairs')):
        defaults['type'] = 'bottom'
    elif name in {'chest', 'trapped_chest', 'ender_chest'} or name.endswith('_chest'):
        defaults['type'] = 'single'
    if name.endswith('_stairs'):
        defaults['shape'] = 'straight'
    if name.endswith('_button') or name == 'lever':
        defaults['face'] = 'wall'
    if name == 'bell':
        defaults['attachment'] = 'floor'
    if name in {'redstone_torch', 'redstone_wall_torch', 'campfire', 'soul_campfire'}:
        defaults['lit'] = 'true'
    return defaults


def is_non_colliding_block(name):
    return (
        name in NON_COLLIDING_BLOCKS
        or name.endswith(('_sapling', '_sign', '_banner'))
        or name.endswith('_button')
        or name == 'lever'
    )


def is_wall_torch(name):
    return name == 'wall_torch' or name.endswith('_wall_torch')


def collision_brushes(cubes, small, non_colliding=()):
    non_colliding = set(non_colliding)
    return merge_cubes({
        point: ('_nodraw',) * 6 for point in cubes
    }) + [
        brush for brush in small
        if brush not in non_colliding and not brush[2][0].startswith('_torch')
    ]
# Terrain and command setups a world may have around its build, ignored when finding it.
NATURAL = {'air','cave_air','void_air','stone','granite','diorite','andesite','deepslate','tuff','dirt','grass_block',
           'coarse_dirt','podzol','sand','red_sand','sandstone','gravel','clay','water','lava','bubble_column','bedrock','snow','ice',
           'short_grass','grass','tall_grass','fern','large_fern','seagrass','kelp','kelp_plant','dandelion','poppy',
           'tall_seagrass','glow_lichen','cave_vines','cave_vines_plant','vine','moss_block','moss_carpet',
           'big_dripleaf','big_dripleaf_stem','bamboo','rooted_dirt','hanging_roots','spore_blossom',
           'azalea','flowering_azalea','oak_leaves','spruce_leaves','birch_leaves','jungle_leaves',
           'acacia_leaves','dark_oak_leaves','mangrove_leaves','cherry_leaves','azalea_leaves',
           'flowering_azalea_leaves','coal_ore','deepslate_coal_ore','copper_ore','deepslate_copper_ore',
           'diamond_ore','deepslate_diamond_ore','emerald_ore','deepslate_emerald_ore','gold_ore',
           'deepslate_gold_ore','iron_ore','deepslate_iron_ore','lapis_ore','deepslate_lapis_ore',
           'redstone_ore','deepslate_redstone_ore','amethyst_block','budding_amethyst','calcite',
           'smooth_basalt','dripstone_block','pointed_dripstone','magma_block',
           'command_block','chain_command_block','repeating_command_block','structure_block','redstone_wire','repeater','comparator'}
SUPERFLAT_NON_SURFACE = {'air','cave_air','void_air','water','lava','bubble_column','snow',
                        'short_grass','grass','tall_grass','fern','large_fern','seagrass','kelp','kelp_plant',
                        'dandelion','poppy','command_block','chain_command_block','repeating_command_block',
                        'structure_block','redstone_wire','repeater','comparator'}
SUPERFLAT_IGNORED = {'air','cave_air','void_air','command_block','chain_command_block',
                    'repeating_command_block','structure_block','redstone_wire','repeater','comparator'}
MAX_SUPERFLAT_DIMENSION = 320
MIN_SUPERFLAT_SURFACE_COVERAGE = 0.70
# Settings for the two worlds this importer was developed on. Bounds were chosen by
# inspecting them; UMA's glass is the author's roof, and Glitch's pit bottoms out seven
# blocks below its only other low floor, like retail's hole.
PRESETS = {
    'uma':dict(bounds=(-144,16,-64,32,75,56),anchor=(-48,33,0),spawns=((-100,0),(2,0)),display_name='UMA (Minecraft)',
               author='BirthdayTrain',source_url='https://www.planetminecraft.com/project/ru-titanfall-2-uma/',
               invisible_block=['white_stained_glass:50']),
    'glitch':dict(bounds=(-64,188,-68,180,225,48),anchor=(64,199,-8),spawns=((42,9),(143,-16)),display_name='Glitch (Minecraft)',
                  author='Oblivering',source_url='https://www.planetminecraft.com/project/glitch-titanfall-2/',
                  kill_z=-192,iron_bar_ziplines=True,spawn_open_sky=True,fill_floor_notches=True),
    # A natural island inside a 1000-block glass dome: too large for the +/-16384 world, so
    # this is the 321-block square around the cornucopia. Terrain mode keeps the buried
    # ground within the collision brush index, and coarser lightmaps within the mesh budget.
    'survival_games':dict(bounds=(-1737,36,-780,-1417,110,-460),anchor=(-1577,64,-620),spawns=((-1577,-740),(-1577,-500)),
                          display_name='Survival Games (Minecraft)',author='Vareide',
                          source_url='https://www.planetminecraft.com/project/the-original-survival-games-map/',
                          terrain=True,luxel_size=48,mesh_cluster=12288,redstone=True)}


def largest_group(cells, required_cells=None):
    """Largest group of touching chunks, weighted by the authored blocks in them."""
    remaining=set(cells);best=[]
    while remaining:
        pending=[remaining.pop()];group=[]
        while pending:
            cell=pending.pop();group.append(cell)
            for step in itertools.product((-1,0,1),repeat=2):
                near=(cell[0]+step[0],cell[1]+step[1])
                if near in remaining:remaining.remove(near);pending.append(near)
        if required_cells is not None and not any(
            cell in required_cells for cell in group
        ):
            continue
        if sum(cells[c] for c in group)>sum(cells[c] for c in best):best=group
    return best


def largest_band(layers,gap=8,sparse=8):
    """Heights of the fullest run of layers; worlds stack test copies above each other."""
    best=();run=[];empty=0
    for y in range(min(layers),max(layers)+gap+1):
        if layers.get(y,0)<sparse:
            empty+=1
            if empty>=gap and run:
                if sum(layers[v] for v in run)>sum(layers[v] for v in best):best=tuple(run)
                run=[]
        else:
            empty=0;run.append(y)
    return (best[0],best[-1])


def is_superflat_world(world):
    """Return whether level.dat explicitly identifies the overworld as flat."""
    try:
        data=level(world)
    except StopIteration:
        return False
    if data.get('generatorName')=='flat':
        return True
    settings=data.get('WorldGenSettings',{})
    dimensions=settings.get('dimensions',{}) if isinstance(settings,dict) else {}
    overworld=dimensions.get('minecraft:overworld',{}) if isinstance(dimensions,dict) else {}
    generator=overworld.get('generator',{}) if isinstance(overworld,dict) else {}
    return isinstance(generator,dict) and generator.get('type') in ('flat','minecraft:flat')


def superflat_scan_bounds(world, selection_bounds=None):
    if selection_bounds is not None:
        return selection_bounds
    world_path=Path(world)
    if not world_path.is_file():
        return None
    data=level(world_path)
    spawn_x=data.get('SpawnX')
    spawn_z=data.get('SpawnZ')
    if type(spawn_x) is not int or type(spawn_z) is not int:
        spawn=data.get('spawn')
        position=spawn.get('pos') if isinstance(spawn,dict) else None
        if isinstance(position,(list,tuple)) and len(position)>=3:
            spawn_x,spawn_z=position[0],position[2]
    if type(spawn_x) is not int or type(spawn_z) is not int:
        return None
    half=MAX_SUPERFLAT_DIMENSION//2
    return (
        spawn_x-half,-2048,spawn_z-half,
        spawn_x+half-1,2048,spawn_z+half-1,
    )


def detect_superflat(world, selection_bounds=None):
    """Infer map bounds from saved flat terrain and any authored blocks above it."""
    tops={};bottoms={};content_tops={};authored_heights={}
    for (sx,sy,sz),palette,values in sections(world,selection_bounds):
        names=[state['Name'].split(':')[-1] for state in palette]
        if len(names) == 1:
            name=names[0]
            if name in SUPERFLAT_IGNORED:
                continue
            x0,x1=sx,sx+15
            y0,y1=sy,sy+15
            z0,z1=sz,sz+15
            if selection_bounds:
                x0=max(x0,selection_bounds[0])
                y0=max(y0,selection_bounds[1])
                z0=max(z0,selection_bounds[2])
                x1=min(x1,selection_bounds[3])
                y1=min(y1,selection_bounds[4])
                z1=min(z1,selection_bounds[5])
            if x0>x1 or y0>y1 or z0>z1:
                continue
            if name not in NATURAL:
                for x in range(x0,x1+1):
                    for z in range(z0,z1+1):
                        column=(x,z)
                        low,high=authored_heights.get(column,(y0,y1))
                        authored_heights[column]=(
                            min(low,y0),max(high,y1)
                        )
                continue
            for x in range(x0,x1+1):
                for z in range(z0,z1+1):
                    column=(x,z)
                    bottoms[column]=min(bottoms.get(column,y0),y0)
                    content_tops[column]=max(
                        content_tops.get(column,y1),y1
                    )
                    if name not in SUPERFLAT_NON_SURFACE:
                        tops[column]=max(tops.get(column,y1),y1)
            continue
        for i,value in enumerate(values):
            name=names[value]
            x=sx+i%16;y=sy+i//256;z=sz+(i//16)%16
            if selection_bounds and not all(
                selection_bounds[axis] <= coordinate
                <= selection_bounds[axis + 3]
                for axis, coordinate in enumerate((x,y,z))
            ):
                continue
            if name not in NATURAL:
                column=(x,z)
                low,high=authored_heights.get(column,(y,y))
                authored_heights[column]=(min(low,y),max(high,y))
                continue
            if name in SUPERFLAT_IGNORED:continue
            column=(x,z)
            bottoms[column]=min(bottoms.get(column,y),y)
            content_tops[column]=max(content_tops.get(column,y),y)
            if name not in SUPERFLAT_NON_SURFACE:
                tops[column]=max(tops.get(column,y),y)
    if not tops:
        raise ValueError('no flat natural terrain found; add a level surface or pass --bounds, --anchor and --spawns')
    cell_columns=Counter((x//16,z//16) for x,z in tops)
    minimum_cell_columns=1 if selection_bounds else 128
    cells={
        cell:count for cell,count in cell_columns.items()
        if count>=minimum_cell_columns
    }
    if not cells:
        raise ValueError('not enough continuous flat terrain found; pass --bounds, --anchor and --spawns')
    group=set(largest_group(cells))
    tops={column:y for column,y in tops.items()
          if (column[0]//16,column[1]//16) in group}
    floor_y,count=Counter(tops.values()).most_common(1)[0]
    if count/len(tops)<0.95:
        raise ValueError('flat-world terrain is not level enough to auto-detect; pass --bounds, --anchor and --spawns')
    surface={column for column,y in tops.items() if y==floor_y}
    x0=min(x for x,z in surface);x1=max(x for x,z in surface)
    z0=min(z for x,z in surface);z1=max(z for x,z in surface)
    width=x1-x0+1;length=z1-z0+1
    if max(width,length)>MAX_SUPERFLAT_DIMENSION:
        raise ValueError(f'flat-world area is {width}x{length}; select a smaller area with --bounds')
    if len(surface)/(width*length)<MIN_SUPERFLAT_SURFACE_COVERAGE:
        raise ValueError('flat-world terrain has gaps; pass --bounds, --anchor and --spawns')
    min_y=min(bottoms[column] for column in surface)
    max_y=max(content_tops[column] for column in surface)
    authored_y=[
        heights for (x,z),heights in authored_heights.items()
        if x0<=x<=x1 and z0<=z<=z1
    ]
    if authored_y:
        min_y=min(min_y,min(heights[0] for heights in authored_y))
        max_y=max(max_y,max(heights[1] for heights in authored_y))
    cx,cz=(x0+x1)//2,(z0+z1)//2
    nearest=lambda target:min(surface,key=lambda p:((p[0]-target[0])**2+(p[1]-target[1])**2,p))
    anchor_x,anchor_z=nearest((cx,cz))
    if width>=length:
        inset=(x1-x0)*7//20
        spawn_targets=((cx-inset,cz),(cx+inset,cz))
    else:
        inset=(z1-z0)*7//20
        spawn_targets=((cx,cz-inset),(cx,cz+inset))
    spawns=tuple(nearest(target) for target in spawn_targets)
    return (x0,min_y,z0,x1,max_y,z1),(anchor_x,floor_y,anchor_z),spawns,[]


def detect_selection_geometry(world,selection_bounds):
    """Choose sensible spawn coordinates for an explicit range without a main build."""
    blocks=select_world(world,selection_bounds)
    if not blocks:
        raise ValueError('the selected import range contains no blocks')
    filled={(x,y,z) for x,y,z,state in blocks}
    floors=Counter(
        y for x,y,z,state in blocks
        if 'glass' not in state['Name']
        and state['Name']!='minecraft:barrier'
        and (x,y+1,z) not in filled
    )
    if not floors:
        raise ValueError('the selected import range has no solid spawn surface')
    floor_y=floors.most_common(1)[0][0]
    surface={
        (x,z) for x,y,z,state in blocks
        if y==floor_y
        and 'glass' not in state['Name']
        and state['Name']!='minecraft:barrier'
        and (x,y+1,z) not in filled
    }
    x0=min(x for x,y,z in filled);x1=max(x for x,y,z in filled)
    z0=min(z for x,y,z in filled);z1=max(z for x,y,z in filled)
    center_x,center_z=(x0+x1)//2,(z0+z1)//2
    nearest=lambda target:min(
        surface,
        key=lambda point:(
            (point[0]-target[0])**2+(point[1]-target[1])**2,
            point,
        ),
    )
    anchor_x,anchor_z=nearest((center_x,center_z))
    if x1-x0>=z1-z0:
        inset=(x1-x0)*7//20
        spawn_targets=((center_x-inset,center_z),(center_x+inset,center_z))
    else:
        inset=(z1-z0)*7//20
        spawn_targets=((center_x,center_z-inset),(center_x,center_z+inset))
    spawns=tuple(nearest(target) for target in spawn_targets)
    bounds=(x0,min(y for x,y,z in filled),z0,
            x1,max(y for x,y,z in filled),z1)
    return bounds,(anchor_x,floor_y,anchor_z),spawns,glass_roof_rules(blocks,bounds)


def detect_build(world, selection_bounds=None):
    """Find the main build in a world: (bounds, anchor, spawns), all in Minecraft coordinates."""
    flat_terrain_error = None
    if is_superflat_world(world):
        try:
            return detect_superflat(
                world,
                superflat_scan_bounds(world,selection_bounds),
            )
        except ValueError as error:
            fallback_errors = (
                'flat-world terrain has gaps',
                'flat-world terrain is not level enough',
            )
            if not any(reason in str(error) for reason in fallback_errors):
                raise
            flat_terrain_error = error
    cells=Counter();columns={};authored_count=0
    for (x,y,z),palette,values in sections(
        world,
        selection_bounds,
        palette_predicate=lambda palette: any(
            state['Name'].split(':')[-1] not in NATURAL
            for state in palette
        ),
    ):
        authored=[state['Name'].split(':')[-1] not in NATURAL for state in palette]
        if not any(authored):continue
        cell=(x//16,z//16);layers=columns.setdefault(cell,Counter())
        for i,v in enumerate(values):
            block=(x+i%16,y+i//256,z+(i//16)%16)
            if selection_bounds and not all(
                selection_bounds[axis] <= coordinate
                <= selection_bounds[axis + 3]
                for axis, coordinate in enumerate(block)
            ):
                continue
            if authored[v]:
                authored_count+=1;cells[cell]+=1;layers[y+i//256]+=1
    # Require a substantial authored area, but keep sparse cells connected to it.
    dense_cells = {cell for cell, count in cells.items() if count >= 32}
    if not dense_cells:
        cells.clear()
    if not cells:
        if selection_bounds:
            return detect_selection_geometry(world,selection_bounds)
        if flat_terrain_error is not None:
            raise flat_terrain_error
        try:
            return detect_superflat(
                world,superflat_scan_bounds(world,selection_bounds)
            )
        except ValueError:
            raise ValueError('no authored build found; pass --bounds, --anchor and --spawns')
    group=largest_group(cells,dense_cells)
    layers=Counter()
    for c in group:layers.update(columns[c])
    low,high=largest_band(layers)
    search_bounds=(min(c[0] for c in group)*16,low,min(c[1] for c in group)*16,
                   max(c[0] for c in group)*16+15,high,max(c[1] for c in group)*16+15)
    if selection_bounds:
        search_bounds=tuple(
            max(value,selection_bounds[index])
            if index < 3 else min(value,selection_bounds[index])
            for index,value in enumerate(search_bounds)
        )
    scan_bounds=(
        search_bounds[0],search_bounds[1]-16,search_bounds[2],
        search_bounds[3],search_bounds[4]+16,search_bounds[5],
    )
    if selection_bounds:
        scan_bounds=tuple(
            max(value,selection_bounds[index])
            if index < 3 else min(value,selection_bounds[index])
            for index,value in enumerate(scan_bounds)
        )
    scanned_blocks=select_world(world,scan_bounds)

    def inside(area,block):
        return all(
            area[axis] <= block[axis] <= area[axis+3]
            for axis in range(3)
        )

    authored={
        (x,y,z) for x,y,z,state in scanned_blocks
        if inside(search_bounds,(x,y,z))
        and state['Name'].split(':')[-1] not in NATURAL
    }
    bounds=(*(min(p[i] for p in authored) for i in range(3)),
            *(max(p[i] for p in authored) for i in range(3)))
    fluid_search_bounds=(search_bounds[0],bounds[1]-16,search_bounds[2],
                         search_bounds[3],bounds[4]+16,search_bounds[5])
    if selection_bounds:
        fluid_search_bounds=tuple(
            max(value,selection_bounds[index])
            if index < 3 else min(value,selection_bounds[index])
            for index,value in enumerate(fluid_search_bounds)
        )
    fluid_blocks=[
        block for block in scanned_blocks
        if inside(fluid_search_bounds,block[:3])
    ]
    fluids=nearby_fluid_components(fluid_blocks,authored,bounds)
    if fluids:
        bounds=(*(min(bounds[i],min(p[i] for p in fluids)) for i in range(3)),
                *(max(bounds[i+3],max(p[i] for p in fluids)) for i in range(3)))
    blocks=[
        block for block in scanned_blocks
        if inside(bounds,block[:3])
    ]
    # The main floor is the commonest walkable surface; glass roofs and barriers are not floors.
    filled={(x,y,z) for x,y,z,state in blocks}
    walkable={(x,y,z) for x,y,z,state in blocks if 'glass' not in state['Name'] and state['Name']!='minecraft:barrier'}
    floors=Counter(y for x,y,z in walkable if bounds[0]<=x<=bounds[3] and bounds[2]<=z<=bounds[5] and (x,y+1,z) not in filled)
    cx,cz=(bounds[0]+bounds[3])//2,(bounds[2]+bounds[5])//2
    anchor=(cx,floors.most_common(1)[0][0],cz)
    if bounds[3]-bounds[0]>=bounds[5]-bounds[2]:
        inset=(bounds[3]-bounds[0])*7//20;spawns=((cx-inset,cz),(cx+inset,cz))
    else:
        inset=(bounds[5]-bounds[2])*7//20;spawns=((cx,cz-inset),(cx,cz+inset))
    return bounds,anchor,spawns,glass_roof_rules(blocks,bounds)


def titan_spawn_candidates(candidates, occupied):
    footprint=tuple(itertools.product(range(-1,2),repeat=2))
    return [
        p for p in candidates
        if all((p[0]+dx,p[1]+height,p[2]+dz) not in occupied
               for dx,dz in footprint for height in (4,5))
    ]


def is_spawn_surface_material(material):
    return material not in {'_sky', '_nodraw'} and 'leaves' not in material


def game_mode_entity_plan(modes):
    modes=set(modes)
    if not modes or not modes.issubset(SUPPORTED_MODES):
        raise ValueError(f'unsupported or empty game mode selection: {sorted(modes)}')
    live_fire_enabled = bool(modes & LIVE_FIRE_MODES)
    return {
        'pilot_spawns': bool(modes & PILOT_MODES),
        'titan_spawns': bool(modes & TITAN_MODES),
        'ffa_spawns': bool(modes & FFA_SPAWN_MODES),
        'titan_ffa_spawns': 'tffa' in modes,
        'live_fire_objective': live_fire_enabled,
        'titan_brawl_intermission': bool(modes & TITAN_BRAWL_MODES),
        'ctf_objective': bool(modes & CTF_MODES),
        'hardpoint_objectives': 'cp' in modes,
    }


def nearby_fluid_components(blocks, authored, bounds):
    """Keep fluid near the detected build while avoiding unrelated distant oceans."""
    fluid_names={'water','lava','bubble_column'}
    fluid={(x,y,z):state['Name'].split(':')[-1] for x,y,z,state in blocks
           if state['Name'].split(':')[-1] in fluid_names}
    seeds=set()
    for p in fluid:
        x,y,z=p
        if (bounds[0]<=x<=bounds[3] and bounds[2]<=z<=bounds[5]
                and bounds[1]-2<=y<=bounds[4]+2):
            seeds.add(p)
        if any((x+dx,y+dy,z+dz) in authored for dx,dy,dz in
               ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1))):
            seeds.add(p)
    included=set()
    unseen=set(fluid)
    while unseen:
        start=next(iter(unseen))
        kind=fluid[start]
        component={start}
        pending=[start]
        unseen.remove(start)
        while pending:
            x,y,z=pending.pop()
            for dx,dy,dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)):
                neighbor=(x+dx,y+dy,z+dz)
                if neighbor in unseen and fluid[neighbor]==kind:
                    unseen.remove(neighbor)
                    component.add(neighbor)
                    pending.append(neighbor)
        if component & seeds:
            included.update(component)
    return included


def glass_roof_rules_from_layer_counts(layers,bounds):
    area=(bounds[3]-bounds[0]+1)*(bounds[5]-bounds[2]+1)
    roofs={}
    for (name,y),count in layers.items():
        if count>=area/4:roofs[name]=min(roofs.get(name,y),y-3)
    return [f'{name}:{y}' for name,y in sorted(roofs.items())]


def glass_roof_rules(blocks,bounds):
    """Invisible-block rules for glass layers that cover the build: an author's containment."""
    layers=Counter((state['Name'].split(':')[-1],y) for x,y,z,state in blocks if 'glass' in state['Name'])
    return glass_roof_rules_from_layer_counts(layers,bounds)


def resolve_settings(args):
    """Fill unset options from the world's preset, then from detecting the build."""
    for key,value in PRESETS.get(args.name,{}).items():
        if getattr(args,key) in (None,False,[]):setattr(args,key,value)
    args.luxel_size=args.luxel_size or 16;args.mesh_cluster=args.mesh_cluster or MESH_CLUSTER
    if not (args.bounds and args.anchor and args.spawns):
        if not args.world:raise ValueError('--blocks needs --bounds, --anchor and --spawns')
        bounds,anchor,spawns,roofs=detect_build(args.world)
        print(f'detected bounds {bounds}, anchor {anchor}, spawn areas {spawns}, invisible glass roofs {roofs}',flush=True)
        args.invisible_block=args.invisible_block or roofs
        args.bounds=args.bounds or bounds;args.anchor=args.anchor or anchor;args.spawns=args.spawns or spawns
    args.display_name=args.display_name or args.name.replace('_',' ').title()+' (Minecraft)'
    args.author=args.author or 'Unknown';args.source_url=args.source_url or ''
    args.map_id=args.map_id or _default_map_id(args.name)
    args.spawns=[tuple(s) for s in args.spawns]
    return args


def fill_floor_notches(blocks,floor_y):
    """Blocks completing the main floor's rectangle where empty columns reach its edge.

    Unfinished worlds can miss a corner of terrain. Enclosed holes such as pits stay open.
    """
    floor=[(x,z,state) for x,y,z,state in blocks if y==floor_y]
    if not floor:return []
    columns={(x,z) for x,y,z,_ in blocks}
    x0,x1=min(f[0] for f in floor),max(f[0] for f in floor)
    z0,z1=min(f[1] for f in floor),max(f[1] for f in floor)
    edge=[(x,z) for x in range(x0,x1+1) for z in (z0,z1)]+[(x,z) for x in (x0,x1) for z in range(z0,z1+1)]
    pending=[c for c in edge if c not in columns];empty=set(pending)
    while pending:
        x,z=pending.pop()
        for near in ((x+1,z),(x-1,z),(x,z+1),(x,z-1)):
            if near in empty or near in columns or not (x0<=near[0]<=x1 and z0<=near[1]<=z1):continue
            empty.add(near);pending.append(near)
    state=json.loads(Counter(json.dumps(f[2],sort_keys=True) for f in floor).most_common(1)[0][0])
    return [[x,floor_y,z,state] for x,z in sorted(empty)]


def select_world(world, bounds):
    blocks=[]
    for (x,y,z),palette,values in sections(world,bounds):
        for i,v in enumerate(values):
            p=(x+i%16,y+i//256,z+(i//16)%16);state=palette[v]
            if state['Name'] in ('minecraft:air','minecraft:cave_air','minecraft:void_air'):continue
            if bounds is None or all(bounds[j]<=p[j]<=bounds[j+3] for j in range(3)):
                blocks.append([*p,state])
    return blocks


def redstone_wire_shapes(props):
    """Draw a thin line in the directions connected in Minecraft's block state."""
    connected={direction for direction in ('north','east','south','west')
               if props.get(direction,'none')!='none'}
    if not connected:
        connected={'north','east','south','west'}
    material=('_nodraw','redstone_wire','_nodraw','_nodraw','_nodraw','_nodraw')
    shapes=[((7,0,7),(9,1,9),material)]
    if 'north' in connected: shapes.append(((7,0,0),(9,1,7),material))
    if 'south' in connected: shapes.append(((7,0,9),(9,1,16),material))
    if 'east' in connected: shapes.append(((9,0,7),(16,1,9),material))
    if 'west' in connected: shapes.append(((0,0,7),(7,1,9),material))
    return tuple(shapes)


class Models:
    def __init__(self, jar, texture_pack=None):
        self.jar = zipfile.ZipFile(jar)
        self.texture_pack = (
            MinecraftTexturePack(texture_pack) if texture_pack else None
        )
        self.omitted = Counter()
        self.approximated = Counter()
        self.thinned = Counter()
        self.defaulted_properties = Counter()

    def texture_bytes(self, path):
        prefix = "assets/minecraft/textures/block/"
        if self.texture_pack is not None and path.startswith(prefix):
            texture_name = path[len(prefix):]
            if texture_name.endswith(".png"):
                try:
                    return self.texture_pack.read_block_texture(
                        texture_name[:-4]
                    )
                except KeyError:
                    pass
        return self.jar.read(path)

    @lru_cache(None)
    def model(self, name):
        name = name.removeprefix('minecraft:')
        raw = json.loads(self.jar.read('assets/minecraft/models/'+name+'.json'))
        parent = copy.deepcopy(self.model(raw['parent'])) if 'parent' in raw else {}
        tex = {**parent.get('textures', {}), **raw.get('textures', {})}
        for key, value in tex.items():
            if isinstance(value, dict):
                value = value.get('sprite')
            if not isinstance(value, str):
                raise ValueError(
                    f'Unsupported Minecraft model texture reference '
                    f'{key!r} in {name!r}.'
                )
            tex[key] = value
        parent.update(raw); parent['textures'] = tex
        return parent

    @staticmethod
    def matches(condition, props):
        if 'OR' in condition: return any(Models.matches(c, props) for c in condition['OR'])
        if 'AND' in condition: return all(Models.matches(c, props) for c in condition['AND'])
        return all(str(props.get(k, '')) in str(v).split('|') for k,v in condition.items())

    @staticmethod
    def condition_keys(condition):
        if not isinstance(condition, dict):
            return set()
        if 'OR' in condition:
            return set().union(
                *(Models.condition_keys(item) for item in condition['OR'])
            )
        if 'AND' in condition:
            return set().union(
                *(Models.condition_keys(item) for item in condition['AND'])
            )
        return set(condition)

    @staticmethod
    def condition_values(condition):
        if not isinstance(condition, dict):
            return {}
        if 'OR' in condition:
            parts = [Models.condition_values(item) for item in condition['OR']]
        elif 'AND' in condition:
            parts = [Models.condition_values(item) for item in condition['AND']]
        else:
            return {
                key: set(str(value).split('|'))
                for key, value in condition.items()
            }
        values = {}
        for part in parts:
            for key, options in part.items():
                values.setdefault(key, set()).update(options)
        return values

    @staticmethod
    def rotate(p, rx, ry, center=8):
        x,y,z = [v-center for v in p]
        # Minecraft blockstate rotations are clockwise looking down each axis.
        for _ in range(rx//90 % 4): y,z = z,-y
        for _ in range(ry//90 % 4): x,z = -z,x
        return tuple(round(v+center,6) for v in (x,y,z))

    @lru_cache(None)
    def shapes(self, encoded):
        state = json.loads(encoded); name = state['Name'].split(':')[-1]
        if name in SKIP:
            self.omitted[name] += 1; return ()
        props = state.get('Properties', {})
        if name == 'chain':
            return chain_shapes(props.get('axis', 'y'))
        if name == 'redstone_wire':
            return redstone_wire_shapes(props)
        block_entity = block_entity_shapes(name, props)
        if block_entity is not None:
            return block_entity
        try: definition = json.loads(self.jar.read('assets/minecraft/blockstates/'+name+'.json'))
        except KeyError:
            self.omitted[name] += 1; return ()
        default_properties = default_blockstate_properties(name)
        property_keys = set()
        property_values = {}
        for variant in definition.get('variants', {}):
            for pair in variant.split(','):
                if not pair:
                    continue
                key, value = pair.split('=', 1)
                property_keys.add(key)
                property_values.setdefault(key, set()).update(value.split('|'))
        for part in definition.get('multipart', []):
            condition = part.get('when', {})
            property_keys.update(self.condition_keys(condition))
            for key, values in self.condition_values(condition).items():
                property_values.setdefault(key, set()).update(values)
        props = dict(props)
        for key in property_keys:
            if key not in props:
                default = default_properties.get(key)
                values = property_values.get(key, set())
                if key == 'half':
                    if 'lower' in values:
                        default = 'lower'
                    elif 'bottom' in values:
                        default = 'bottom'
                elif key in {'north', 'east', 'south', 'west', 'up', 'down'}:
                    if name.endswith('_wall') and key == 'up':
                        default = 'true'
                    elif name.endswith('_wall') and key in {'north', 'east', 'south', 'west'}:
                        default = 'none'
                    elif 'false' in values:
                        default = 'false'
                elif key == 'facing' and 'up' in values and 'north' not in values:
                    default = 'up'
                elif key in {'type', 'shape'}:
                    for candidate in ('bottom', 'straight', 'single'):
                        if candidate in values:
                            default = candidate
                            break
                if default is not None:
                    props[key] = default
            if key not in state.get('Properties', {}) and key in props:
                self.defaulted_properties[name] += 1
        applies = []
        for variant, spec in definition.get('variants', {}).items():
            condition = dict(pair.split('=') for pair in variant.split(',') if pair)
            if self.matches(condition, props): applies.append(spec); break
        for part in definition.get('multipart', []):
            if self.matches(part.get('when', {}), props): applies.append(part['apply'])
        if not applies:
            self.omitted[name] += 1
            return ()
        result = []; seen = {}
        for spec in applies:
            if isinstance(spec, list): spec = spec[0]
            model = self.model(spec['model']); tex = model.get('textures', {})
            for el in model.get('elements', []):
                if el.get('rotation', {}).get('angle', 0):
                    self.approximated[name] += 1
                if any(a==b for a,b in zip(el['from'],el['to'])):
                    self.thinned[name] += 1
                lo,hi = inflate_thin_model_box(el['from'],el['to'])
                points = [self.rotate(p,spec.get('x',0),spec.get('y',0))
                          for p in itertools.product(*zip(lo,hi))]
                a = tuple(min(p[j] for p in points) for j in range(3))
                b = tuple(max(p[j] for p in points) for j in range(3))
                mats = {}
                for face, data in el['faces'].items():
                    t = data['texture']; visited = set()
                    while t.startswith('#') or t in tex:
                        key=t[1:] if t.startswith('#') else t
                        if key in visited: raise ValueError('cyclic model texture')
                        visited.add(key); t=tex[key]
                    t = t.removeprefix('minecraft:').removeprefix('block/')
                    normal = self.rotate(NORMALS[face],spec.get('x',0),spec.get('y',0),0)
                    dest = next(k for k,v in NORMALS.items() if v==normal)
                    mats[dest] = t
                material = tuple(mats.get(f,'_nodraw') for f in FACES)
                if (a,b) in seen:
                    # A second element on the same box only adds faces the first lacks:
                    # a pane's no-side faces on its post, not grass's tinted overlay.
                    i = seen[a,b]; old = result[i][2]
                    result[i] = (a,b,tuple(o if o!='_nodraw' else n for o,n in zip(old,material)))
                    continue
                if not any(t!='_nodraw' for t in material): continue
                seen[a,b] = len(result); result.append((a,b,material))
        if name == 'bell':
            result.extend(bell_body_shapes(props))
        if not result:
            self.omitted[name] += 1
        return tuple(result)


def inflate_thin_model_box(lo, hi):
    """Keep zero-thickness model planes visible as a one-pixel-thick brush."""
    lo=list(lo);hi=list(hi)
    for axis,(low,high) in enumerate(zip(lo,hi)):
        if low==high:
            lo[axis]=low-.5
            hi[axis]=high+.5
    return tuple(lo),tuple(hi)


def chain_shapes(axis):
    """Use one continuous narrow beam for each axis instead of AABBs of rotated links."""
    if axis == 'x':
        lo,hi=(0,6,6),(16,10,10)
    elif axis == 'z':
        lo,hi=(6,6,0),(10,10,16)
    else:
        lo,hi=(6,0,6),(10,16,10)
    return ((lo,hi,('chain',)*6),)


def torch_block_shapes(name, props):
    texture = TORCH_BLOCK_TEXTURES.get(name)
    if texture is None:
        return None
    if name in {'redstone_torch', 'redstone_wall_torch'} and props.get('lit') == 'false':
        texture = 'redstone_torch_off'
    stick = f'_minecraft_{texture}_stick'
    flame = f'_minecraft_{texture}_flame'
    if not is_wall_torch(name):
        return (
            ((7, 0, 7), (9, 8, 9), (stick,) * 6),
            ((7, 8, 7), (9, 10, 9), (flame,) * 6),
        )

    facing = props.get('facing', 'north')
    yaw = {'east': 0, 'south': 90, 'west': 180, 'north': 270}.get(facing, 270)
    shapes = []
    for segment in range(5):
        low_y = 3.5 + 2 * segment
        high_y = low_y + 2
        center_x = ((low_y + high_y) / 2 - 3.5) * math.tan(math.radians(22.5))
        low = (center_x - 1, low_y, 7)
        high = (center_x + 1, high_y, 9)
        points = [
            Models.rotate(point, 0, yaw)
            for point in itertools.product(*zip(low, high))
        ]
        lo = tuple(min(point[axis] for point in points) for axis in range(3))
        hi = tuple(max(point[axis] for point in points) for axis in range(3))
        material = stick if segment < 4 else flame
        shapes.append((lo, hi, (material,) * 6))
    return tuple(shapes)


def bell_body_shapes(props):
    side = ('bell_side',) * 6
    shapes = (
        ((5, 8, 5), (11, 13, 11),
         ('_nodraw', 'bell_top', 'bell_side', 'bell_side', 'bell_side', 'bell_side')),
        ((4, 5, 4), (12, 8, 12),
         ('_nodraw', 'bell_side', 'bell_side', 'bell_side', 'bell_side', 'bell_side')),
        ((3, 3, 3), (13, 5, 13),
         ('bell_bottom', '_nodraw', *side[2:])),
    )
    yaw = {'north': 0, 'east': 90, 'south': 180, 'west': 270}.get(
        props.get('facing', 'north'), 0
    )
    flip = props.get('attachment') == 'ceiling'
    rotated = []
    for low, high, materials in shapes:
        points = []
        for point in itertools.product(*zip(low, high)):
            if flip:
                point = (point[0], 16 - point[1], point[2])
            points.append(Models.rotate(point, 0, yaw))
        lo = tuple(min(point[axis] for point in points) for axis in range(3))
        hi = tuple(max(point[axis] for point in points) for axis in range(3))
        if flip:
            materials = (materials[1], materials[0], *materials[2:])
        rotated.append((lo, hi, materials))
    return tuple(rotated)


def chest_block_shapes(name, props):
    if not (name.endswith('_chest') or name == 'chest'):
        return None
    color = name.removeprefix('waxed_').removesuffix('_chest')
    body_materials = {
        'copper': 'copper_block',
        'exposed_copper': 'exposed_copper',
        'weathered_copper': 'weathered_copper',
        'oxidized_copper': 'oxidized_copper',
    }
    base = body_materials.get(color, 'oak_planks')
    if name == 'ender_chest':
        base, latch = 'obsidian', 'gold_block'
    elif name == 'trapped_chest':
        latch = 'redstone_block'
    else:
        latch = 'gold_block'
    yaw = {'north': 0, 'east': 90, 'south': 180, 'west': 270}.get(
        props.get('facing', 'north'), 0
    )
    shapes = (
        ((1, 0, 1), (15, 10, 15), (base,) * 6),
        ((1, 10, 1), (15, 14, 15), (base,) * 6),
        ((7, 6, 0), (9, 10, 2), (latch,) * 6),
    )
    rotated = []
    for low, high, materials in shapes:
        points = [
            Models.rotate(point, 0, yaw)
            for point in itertools.product(*zip(low, high))
        ]
        lo = tuple(min(point[axis] for point in points) for axis in range(3))
        hi = tuple(max(point[axis] for point in points) for axis in range(3))
        rotated.append((lo, hi, materials))
    return tuple(rotated)


def end_rod_shapes(props):
    facing = props.get('facing', 'up')
    shapes = {
        'up': (
            ((6, 0, 6), (10, 1, 10), 1, 0),
            ((7, 1, 7), (9, 16, 9)),
        ),
        'down': (
            ((6, 15, 6), (10, 16, 10), 0, 1),
            ((7, 0, 7), (9, 15, 9)),
        ),
        'north': (
            ((6, 6, 15), (10, 10, 16), 4, 2),
            ((7, 7, 0), (9, 9, 15)),
        ),
        'south': (
            ((6, 6, 0), (10, 10, 1), 2, 4),
            ((7, 7, 1), (9, 9, 16)),
        ),
        'east': (
            ((0, 6, 6), (1, 10, 10), 3, 5),
            ((1, 7, 7), (16, 9, 9)),
        ),
        'west': (
            ((15, 6, 6), (16, 10, 10), 5, 3),
            ((0, 7, 7), (15, 9, 9)),
        ),
    }
    cap, shaft = shapes.get(facing, shapes['up'])
    cap_materials = ['end_rod'] * 6
    shaft_materials = ['end_rod'] * 6
    cap_materials[cap[2]] = '_nodraw'
    shaft_materials[cap[3]] = '_nodraw'
    return (
        (cap[0], cap[1], tuple(cap_materials)),
        (shaft[0], shaft[1], tuple(shaft_materials)),
    )


def standing_banner_shapes(material, rotation):
    pole = ('oak_planks',) * 6
    fabric = (material,) * 6
    if rotation % 4 == 0:
        corners = [
            Models.rotate(point, 0, (rotation // 4) * 90)
            for point in itertools.product((2, 14), (4, 16), (7.5, 8.5))
        ]
        lo = tuple(min(point[axis] for point in corners) for axis in range(3))
        hi = tuple(max(point[axis] for point in corners) for axis in range(3))
        cloth_shapes = [(lo, hi, fabric)]
    else:
        angle = rotation * math.pi / 8
        cosine, sine = math.cos(angle), math.sin(angle)
        cloth_shapes = []
        for segment in range(12):
            low_x, high_x = 2 + segment, 3 + segment
            corners = []
            for x, y, z in itertools.product(
                (low_x, high_x), (4, 16), (7.5, 8.5)
            ):
                relative_x, relative_z = x - 8, z - 8
                corners.append((
                    8 + relative_x * cosine - relative_z * sine,
                    y,
                    8 + relative_x * sine + relative_z * cosine,
                ))
            lo = tuple(min(point[axis] for point in corners) for axis in range(3))
            hi = tuple(max(point[axis] for point in corners) for axis in range(3))
            cloth_shapes.append((lo, hi, fabric))
    return (((7, 0, 7), (9, 16, 9), pole), *cloth_shapes)


def block_entity_shapes(name, props=None):
    """Coarse static geometry for Minecraft blocks rendered from block-entity data."""
    props=props or {}
    torch_shapes = torch_block_shapes(name, props)
    if torch_shapes is not None:
        return torch_shapes
    chest_shapes = chest_block_shapes(name, props)
    if chest_shapes is not None:
        return chest_shapes
    if name == 'end_rod':
        return end_rod_shapes(props)
    if name.endswith(('_banner','_wall_banner')):
        wall=name.endswith('_wall_banner')
        color=name[:-len('_wall_banner' if wall else '_banner')]
        if color not in BANNER_COLORS:
            color='white'
        fabric=f'_minecraft_banner_{color}'
        fabric_materials=(fabric,)*6
        pole=('oak_planks',)*6
        if wall:
            facing=props.get('facing','north')
            if facing in ('north','south'):
                depth=0 if facing=='north' else 15
                return (((2,13,depth),(14,14,depth+1),pole),
                        ((2,3,depth),(14,13,depth+1),fabric_materials))
            depth=15 if facing=='east' else 0
            return (((depth,13,2),(depth+1,14,14),pole),
                    ((depth,3,2),(depth+1,13,14),fabric_materials))
        rotation=int(props.get('rotation','0'))%16
        return standing_banner_shapes(fabric, rotation)
    return None


BANNER_COLORS = {
    'white','orange','magenta','light_blue','yellow','lime','pink','gray',
    'light_gray','cyan','purple','blue','brown','green','red','black',
}
BANNER_COLOR_RGB = {
    'white': (234,236,237,255),
    'orange': (241,118,20,255),
    'magenta': (189,68,179,255),
    'light_blue': (58,175,217,255),
    'yellow': (248,197,39,255),
    'lime': (112,185,25,255),
    'pink': (237,141,172,255),
    'gray': (62,68,71,255),
    'light_gray': (142,142,134,255),
    'cyan': (21,137,145,255),
    'purple': (121,42,172,255),
    'blue': (53,57,157,255),
    'brown': (114,71,40,255),
    'green': (84,109,27,255),
    'red': (161,39,34,255),
    'black': (20,21,25,255),
}
BANNER_TEXTURES = {
    f'_minecraft_banner_{color}': color for color in BANNER_COLORS
}


def merge_cubes(cubes):
    """Lossless greedy rectangular merging, keyed by all six face materials."""
    remaining = dict(cubes); boxes = []
    for pos in sorted(cubes):
        if pos not in remaining: continue
        mat = remaining[pos]; x,y,z = pos
        X=x+1
        while remaining.get((X,y,z))==mat: X+=1
        Z=z+1
        while all(remaining.get((a,y,Z))==mat for a in range(x,X)): Z+=1
        Y=y+1
        while all(remaining.get((a,Y,c))==mat for a in range(x,X) for c in range(z,Z)): Y+=1
        for a in range(x,X):
            for b in range(y,Y):
                for c in range(z,Z): del remaining[a,b,c]
        boxes.append(((x,y,z),(X,Y,Z),mat))
    return boxes


def join_panes(parts, cubes=()):
    """Join glass-pane and iron-bar parts (block units) into continuous sheets.

    Minecraft hides a pane's faces against a neighbouring pane, and its edge against a
    full block. Each part was cut at the block grid, so drawn as is, a pane wall shows an
    edge strip at every block. Coincident opposite faces become nodraw, as do faces on
    a block boundary against a full block in ``cubes``, and parts that share a whole face
    and agree on their other faces merge into one box."""
    parts=[(tuple(lo),tuple(hi),list(mat)) for lo,hi,mat in parts]
    # FACES order: down, up, south(+z), east(+x), north(-z), west(-x); per axis (low, high).
    SIDES=((5,3),(0,1),(4,2))
    faces={}
    for i,(lo,hi,mat) in enumerate(parts):
        for k in range(3):
            rest=tuple((lo[j],hi[j]) for j in range(3) if j!=k)
            for end,(plane,face) in enumerate(((lo[k],SIDES[k][0]),(hi[k],SIDES[k][1]))):
                faces.setdefault((k,plane,rest),[]).append((i,face,end))
    for (k,plane,rest),owners in faces.items():
        if {e for _,_,e in owners}=={0,1}:
            for i,face,_ in owners: parts[i][2][face]='_nodraw'
    for lo,hi,mat in parts:
        for k in range(3):
            for end,plane in enumerate((lo[k],hi[k])):
                if plane!=int(plane): continue
                cell=[int(math.floor(v)) for v in lo]
                cell[k]=int(plane) if end else int(plane)-1
                if tuple(cell) in cubes: mat[SIDES[k][end]]='_nodraw'
    merged=True
    while merged:
        merged=False
        for k in range(3):
            starts={}
            for i,(lo,hi,mat) in enumerate(parts):
                key=(lo[k],tuple((lo[j],hi[j]) for j in range(3) if j!=k))
                starts.setdefault(key,[]).append(i)
            gone=set()
            for i,(lo,hi,mat) in enumerate(parts):
                if i in gone: continue
                while True:
                    lo,hi,mat=parts[i]
                    rest=tuple((lo[j],hi[j]) for j in range(3) if j!=k)
                    keep=[f for f in range(6) if f not in SIDES[k]]
                    match=next((n for n in starts.get((hi[k],rest),()) if n not in gone and n!=i
                                and all(parts[n][2][f]==mat[f] for f in keep)),None)
                    if match is None: break
                    other=parts[match]; gone.add(match); merged=True
                    new=list(mat); new[SIDES[k][1]]=other[2][SIDES[k][1]]
                    parts[i]=(lo,tuple(other[1][j] if j==k else hi[j] for j in range(3)),new)
            parts=[p for i,p in enumerate(parts) if i not in gone]
    # Fully hidden parts stay: their brushes still collide.
    return [(lo,hi,tuple(mat)) for lo,hi,mat in parts]


def is_pane(name):
    return name.endswith('_pane') or name=='iron_bars'


HIDDEN = '_nodraw_ns'  # a face nothing can see, on a render-only brush: draws and blocks nothing
SEE_THROUGH = ('glass','leaves','ice','_pane','iron_bars')


def render_only_materials(materials):
    return tuple(HIDDEN if material == '_nodraw' else material for material in materials)


def see_through_kind(name, im, cutout_leaves=False):
    """'translucent' for glass and ice (alpha blended), 'cutout' for other textures
    with holes (alpha tested), else None (drawn opaque on a backing colour)."""
    if 'glass' in name or name=='ice': return 'translucent'
    alpha=np.asarray(im.getchannel('A'))
    if (alpha<128).mean()<=0.02 and (alpha>=250).all(): return None
    if name.endswith('_leaves') and not cutout_leaves: return None
    return 'cutout' if (alpha<128).mean()>0.02 else None


STEPS = {'down':(0,-1,0),'up':(0,1,0),'south':(0,0,1),'east':(1,0,0),'north':(0,0,-1),'west':(-1,0,0)}



def hide_internal_faces(cubes, clear):
    """Hide internal faces without filling caves or changing collision."""
    original = dict(cubes)
    hidden_faces = 0
    fully_hidden = 0

    for (x, y, z), materials in original.items():
        new = list(materials)

        for i, face in enumerate(FACES):
            dx, dy, dz = STEPS[face]
            neighbor = (x + dx, y + dy, z + dz)

            if neighbor not in original:
                continue

            if neighbor in clear or (x, y, z) in clear:
                continue

            if new[i] != HIDDEN:
                new[i] = HIDDEN
                hidden_faces += 1

        cubes[x, y, z] = tuple(new)

        if all(material == HIDDEN for material in new):
            fully_hidden += 1

    print(
        f'optimized render: {hidden_faces} internal faces hidden, '
        f'{fully_hidden} fully hidden cubes',
        flush=True
    )


def bury_terrain(cubes,see_through,bounds,clear=()):
    """Hide what a natural world keeps underground, so it merges into a few boxes.

    Sealed caves (air that can't reach the sky through anything but solid blocks)
    become solid, and every face against a full block, or below the bounds, becomes
    nodraw, unless that block is one of ``clear`` (drawn see-through) with other
    faces. Returns the filled cells."""
    lo=np.array(bounds[:3]);size=np.array(bounds[3:])-lo+1
    blocking=np.zeros(size,bool)
    for p in cubes:
        if p not in see_through:blocking[tuple(np.array(p)-lo)]=True
    reach=np.zeros(size,bool);reach[:,-1,:]=~blocking[:,-1,:]
    while True:
        grown=reach.copy()
        for axis in range(3):
            moved=np.zeros_like(reach)
            src=[slice(None)]*3;dst=[slice(None)]*3
            src[axis]=slice(0,-1);dst[axis]=slice(1,None);moved[tuple(dst)]|=reach[tuple(src)]
            src[axis]=slice(1,None);dst[axis]=slice(0,-1);moved[tuple(dst)]|=reach[tuple(src)]
            grown|=moved
        grown&=~blocking
        if (grown==reach).all():break
        reach=grown
    filled=[tuple(int(v) for v in np.array(p)+lo) for p in zip(*np.nonzero(~blocking&~reach))]
    for p in filled:cubes[p]=(HIDDEN,)*6
    original=dict(cubes)
    for (x,y,z),mat in original.items():
        new=list(mat)
        for i,face in enumerate(FACES):
            dx,dy,dz=STEPS[face];n=(x+dx,y+dy,z+dz)
            # Opaque-backed glass and leaves hide what they touch; see-through ones don't.
            if n[1]<bounds[1] or (n in original and not (n in clear and original[n]!=mat)):new[i]=HIDDEN
        cubes[x,y,z]=tuple(new)
    return filled


WATER = 'water_still'
LAVA = 'lava_still'
WATER_FILLED_BLOCKS = {
    'kelp',
    'kelp_plant',
    'seagrass',
    'tall_seagrass',
}
WATER_TOP = 8/9  # Minecraft source-fluid height within its block
SUBMERGED = 64  # world units below the surface at which a pilot is under, and dies
FLUID_PHYSICS = {
    'water': {
        'max_horizontal_speed': 0.40,
        'horizontal_acceleration': 0.50,
        'gravity': 0.20,
        'max_fall_speed': 0.20,
        'ascend_speed': 0.40,
        'directional_control': 0.70,
        'entry_momentum': 0.40,
        'drag': 4.0,
        'damage_per_second': 0.0,
    },
    'lava': {
        'max_horizontal_speed': 0.15,
        'horizontal_acceleration': 0.25,
        'gravity': 0.15,
        'max_fall_speed': 0.10,
        'ascend_speed': 0.20,
        'directional_control': 0.40,
        'entry_momentum': 0.15,
        'drag': 8.0,
        'damage_per_second': 20.0,
    },
}
LAVA_RESIDUAL_DAMAGE_SECONDS = 3.0
MC2NS_LAVA_DAMAGE_SOURCE_ID = 'mp_weapon_mc2ns_lava'
MC2NS_DROWNING_DAMAGE_SOURCE_ID = 'mp_weapon_mc2ns_drowning'
FLUID_MOVE_HEIGHT = 0.5
FLUID_NORMAL_JUMP_SPEED = 300.0
FLUID_NORMAL_MAX_FALL_SPEED = 1200.0
FLUID_ASCENT_RAMP_SECONDS = 0.5
FLUID_PHYSICS_RECOVERY_INTERVAL = 2.0
FLUID_SURFACE_SPEED_MULTIPLIER = 1.5
TITAN_WATER_BLOCK_THRESHOLD = 18
TITAN_WATER_MOVE_SLOW = 0.5
TITAN_WATER_DASH_SLOW = 0.5
UNDERWATER_VISION = {
    'fog_color': (27, 75, 82),
    'fog_start': 0.0,
    'fog_end_blocks': 7.0,
    'fog_max_density': 1.0,
    'color_correction_weight': 0.45,
}


def vectors(points):
    """Squirrel vector literals, comma separated."""
    return ', '.join('< '+', '.join(f'{v:.1f}' for v in p)+' >' for p in points)


def fluid_height(state):
    """Return Minecraft fluid height in block units from its level/falling state."""
    properties = state.get('Properties') or {}
    try:
        level = int(properties.get('level', 0))
    except (TypeError, ValueError):
        level = 0
    falling = properties.get('falling') is True or str(properties.get('falling', '')).lower() == 'true'
    if falling or level >= 8:
        return 1.0
    return max(1, 8 - min(max(level, 0), 7)) / 9


def _fluid_cells(blocks, liquid_names, include_waterlogged=False):
    return {
        (x, y, z): state
        for x, y, z, state in blocks
        if state['Name'].split(':')[-1] in liquid_names
        or (
            include_waterlogged
            and (
                state['Name'].split(':')[-1] in WATER_FILLED_BLOCKS
                or (state.get('Properties') or {}).get('waterlogged') == 'true'
            )
        )
    }


def _fluid_cell_heights(fluid):
    base = {p: fluid_height(state) for p, state in fluid.items()}
    return {
        p: 1.0 if (p[0], p[1] + 1, p[2]) in fluid else height
        for p, height in base.items()
    }


def fluid_volume_boxes(blocks, liquid_names, include_waterlogged=False, min_height=0.0):
    """Merge full fluid volumes while preserving each Minecraft level's height."""
    fluid = _fluid_cells(blocks, liquid_names, include_waterlogged)
    if not fluid:
        return []
    heights = _fluid_cell_heights(fluid)
    groups = {}
    for p, height in heights.items():
        if height + 1e-9 >= min_height:
            groups.setdefault(height, {})[p] = 0
    boxes = []
    for height, cells in sorted(groups.items()):
        for lo, hi, _ in merge_cubes(cells):
            boxes.append((lo, (hi[0], hi[1] - 1 + height, hi[2])))
    return boxes


CLIMBABLE_BLOCKS = {'ladder', 'vine', 'cave_vines', 'cave_vines_plant'}
ICE_BLOCKS = {'ice', 'packed_ice'}
MINECRAFT_PHYSICS_BLOCK_GROUPS = {
    'ice_10': ICE_BLOCKS,
    'ice_05': {'blue_ice'},
    'slime': {'slime_block'},
    'cobweb': {'cobweb'},
}


def minecraft_block_physics_boxes(blocks):
    """Return merged Minecraft-space volumes for blocks with custom physics."""
    cells = {group: {} for group in MINECRAFT_PHYSICS_BLOCK_GROUPS}
    cactus_boxes = []
    merge_material = (0, 0, 0, 0, 0, 0)
    for x, y, z, state in blocks:
        name = state['Name'].split(':')[-1]
        for group, block_names in MINECRAFT_PHYSICS_BLOCK_GROUPS.items():
            if name in block_names:
                cells[group][(x, y, z)] = merge_material
                break
        if name == 'cactus':
            cactus_boxes.append((
                (x + 1 / 16, y, z + 1 / 16),
                (x + 15 / 16, y + 15 / 16, z + 15 / 16),
            ))
    boxes = {
        group: [
            (lo, hi)
            for lo, hi, _ in merge_cubes(group_cells)
        ]
        for group, group_cells in cells.items()
    }
    boxes['cactus'] = cactus_boxes
    return boxes


def climbable_block_boxes(blocks):
    return [
        ((x, y, z), (x + 1, y + 1, z + 1))
        for x, y, z, state in blocks
        if state['Name'].split(':')[-1] in CLIMBABLE_BLOCKS
    ]


def climbing_physics_script(climb_boxes, climb_speed):
    if not climb_boxes:
        return ''
    return f'''array<vector> mc2nsClimbableMins = [ {vectors(box[0] for box in climb_boxes)} ]
array<vector> mc2nsClimbableMaxs = [ {vectors(box[1] for box in climb_boxes)} ]
array<entity> mc2nsClimbingPlayers = []
array<float> mc2nsOriginalClimbingGravity = []
float mc2nsClimbSpeed = {climb_speed:.1f}

int function MC2NS_FindClimbingPlayer( entity player )
{{
 for ( int i = 0; i < mc2nsClimbingPlayers.len(); i++ )
  if ( mc2nsClimbingPlayers[i] == player )
   return i
 return -1
}}

bool function MC2NS_PlayerTouchesClimbable( entity player )
{{
 vector origin = player.GetOrigin()
 vector playerMin = origin + player.GetBoundingMins()
 vector playerMax = origin + player.GetBoundingMaxs()
 for ( int i = 0; i < mc2nsClimbableMins.len(); i++ )
 {{
  vector climbMin = mc2nsClimbableMins[i]
  vector climbMax = mc2nsClimbableMaxs[i]
  if ( playerMin.x < climbMax.x && playerMax.x > climbMin.x
    && playerMin.y < climbMax.y && playerMax.y > climbMin.y
    && playerMin.z < climbMax.z && playerMax.z > climbMin.z )
   return true
 }}
 return false
}}

void function MC2NS_StopClimbing( int index, entity player )
{{
 if ( IsValid( player ) )
  player.kv.gravity = mc2nsOriginalClimbingGravity[index]
 mc2nsClimbingPlayers.remove( index )
 mc2nsOriginalClimbingGravity.remove( index )
}}

void function MC2NS_UpdateClimbingPhysics()
{{
 while ( true )
 {{
  wait 0.05
  foreach ( entity player in GetPlayerArray() )
  {{
   int index = MC2NS_FindClimbingPlayer( player )
   if ( !IsValid( player ) || !IsAlive( player ) || player.IsTitan() )
   {{
    if ( index >= 0 )
     MC2NS_StopClimbing( index, player )
    continue
   }}
   if ( !MC2NS_PlayerTouchesClimbable( player ) )
   {{
    if ( index >= 0 )
     MC2NS_StopClimbing( index, player )
    continue
   }}
   if ( index < 0 )
   {{
    mc2nsClimbingPlayers.append( player )
    mc2nsOriginalClimbingGravity.append(
     expect float( player.GetPlayerSettingsField( "gravityScale" ) )
    )
    index = mc2nsClimbingPlayers.len() - 1
   }}
   player.kv.gravity = 0.0
   vector velocity = player.GetVelocity()
   float forwardInput = player.GetInputAxisForward()
   if ( forwardInput > 0.1 || player.IsInputCommandHeld( IN_JUMP ) )
    velocity.z = mc2nsClimbSpeed
   else if ( forwardInput < -0.1 )
    velocity.z = -mc2nsClimbSpeed
   else
    velocity.z = 0.0
   player.SetVelocity( velocity )
  }}
 }}
}}
'''


def minecraft_block_physics_script(physics_boxes, liquid_boxes, climb_boxes, scale):
    if not any(physics_boxes.values()):
        return ''

    def vector_array(boxes, bound):
        return vectors(box[bound] for box in boxes)

    arrays = {
        'ICE_10_MINS': vector_array(physics_boxes['ice_10'], 0),
        'ICE_10_MAXS': vector_array(physics_boxes['ice_10'], 1),
        'ICE_05_MINS': vector_array(physics_boxes['ice_05'], 0),
        'ICE_05_MAXS': vector_array(physics_boxes['ice_05'], 1),
        'SLIME_MINS': vector_array(physics_boxes['slime'], 0),
        'SLIME_MAXS': vector_array(physics_boxes['slime'], 1),
        'COBWEB_MINS': vector_array(physics_boxes['cobweb'], 0),
        'COBWEB_MAXS': vector_array(physics_boxes['cobweb'], 1),
        'CACTUS_MINS': vector_array(physics_boxes['cactus'], 0),
        'CACTUS_MAXS': vector_array(physics_boxes['cactus'], 1),
        'LIQUID_MINS': vector_array(liquid_boxes, 0),
        'LIQUID_MAXS': vector_array(liquid_boxes, 1),
        'CLIMBABLE_MINS': vector_array(climb_boxes, 0),
        'CLIMBABLE_MAXS': vector_array(climb_boxes, 1),
    }
    script = '''array<vector> mc2nsIce10Mins = [ ICE_10_MINS ]
array<vector> mc2nsIce10Maxs = [ ICE_10_MAXS ]
array<vector> mc2nsIce05Mins = [ ICE_05_MINS ]
array<vector> mc2nsIce05Maxs = [ ICE_05_MAXS ]
array<vector> mc2nsSlimeMins = [ SLIME_MINS ]
array<vector> mc2nsSlimeMaxs = [ SLIME_MAXS ]
array<vector> mc2nsCobwebMins = [ COBWEB_MINS ]
array<vector> mc2nsCobwebMaxs = [ COBWEB_MAXS ]
array<vector> mc2nsCactusMins = [ CACTUS_MINS ]
array<vector> mc2nsCactusMaxs = [ CACTUS_MAXS ]
array<vector> mc2nsBlockLiquidMins = [ LIQUID_MINS ]
array<vector> mc2nsBlockLiquidMaxs = [ LIQUID_MAXS ]
array<vector> mc2nsBlockClimbableMins = [ CLIMBABLE_MINS ]
array<vector> mc2nsBlockClimbableMaxs = [ CLIMBABLE_MAXS ]

array<entity> mc2nsMinecraftBlockPlayers = []
array<vector> mc2nsMinecraftBlockPreviousVelocities = []
array<bool> mc2nsMinecraftBlockWasGrounded = []
array<float> mc2nsMinecraftBlockCactusElapsed = []

float mc2nsMinecraftBlockTouchTolerance = BLOCK_TOUCH_TOLERANCE
float mc2nsMinecraftBlockNormalMaxFallSpeed = NORMAL_MAX_FALL_SPEED
float mc2nsMinecraftBlockDamageInterval = 0.5
float mc2nsMinecraftBlockDamageFraction = 0.05

int function MC2NS_FindMinecraftBlockPlayer( entity player )
{
 for ( int i = 0; i < mc2nsMinecraftBlockPlayers.len(); i++ )
 {
  if ( mc2nsMinecraftBlockPlayers[i] == player )
   return i
 }
 return -1
}

bool function MC2NS_BlockPlayerIntersectsBoxes( entity player, array<vector> mins, array<vector> maxs )
{
 vector origin = player.GetOrigin()
 vector playerMin = origin + player.GetBoundingMins()
 vector playerMax = origin + player.GetBoundingMaxs()
 for ( int i = 0; i < mins.len(); i++ )
 {
  vector blockMin = mins[i]
  vector blockMax = maxs[i]
  if ( playerMin.x < blockMax.x && playerMax.x > blockMin.x
    && playerMin.y < blockMax.y && playerMax.y > blockMin.y
    && playerMin.z < blockMax.z && playerMax.z > blockMin.z )
   return true
 }
 return false
}

bool function MC2NS_BlockPlayerTouchesTop( entity player, array<vector> mins, array<vector> maxs )
{
 vector origin = player.GetOrigin()
 vector playerMin = origin + player.GetBoundingMins()
 vector playerMax = origin + player.GetBoundingMaxs()
 for ( int i = 0; i < mins.len(); i++ )
 {
  vector blockMin = mins[i]
  vector blockMax = maxs[i]
  if ( playerMin.x < blockMax.x && playerMax.x > blockMin.x
    && playerMin.y < blockMax.y && playerMax.y > blockMin.y
    && playerMin.z >= blockMax.z - mc2nsMinecraftBlockTouchTolerance
    && playerMin.z <= blockMax.z + mc2nsMinecraftBlockTouchTolerance )
   return true
 }
 return false
}

bool function MC2NS_BlockPlayerTouchesCactus( entity player )
{
 return MC2NS_BlockPlayerIntersectsBoxes( player, mc2nsCactusMins, mc2nsCactusMaxs )
   || MC2NS_BlockPlayerTouchesTop( player, mc2nsCactusMins, mc2nsCactusMaxs )
}

vector function MC2NS_LimitMinecraftBlockHorizontalSpeed( vector velocity, float speedLimit )
{
 float horizontalSpeed = sqrt( velocity.x * velocity.x + velocity.y * velocity.y )
 if ( horizontalSpeed > speedLimit && horizontalSpeed > 0.001 )
 {
  float speedScale = speedLimit / horizontalSpeed
  velocity.x *= speedScale
  velocity.y *= speedScale
 }
 return velocity
}

void function MC2NS_RemoveMinecraftBlockPlayer( int index )
{
 mc2nsMinecraftBlockPlayers.remove( index )
 mc2nsMinecraftBlockPreviousVelocities.remove( index )
 mc2nsMinecraftBlockWasGrounded.remove( index )
 mc2nsMinecraftBlockCactusElapsed.remove( index )
}

void function MC2NS_UpdateMinecraftBlockPhysics()
{
 float previousTime = Time()
 while ( true )
 {
  wait 0.05
  float currentTime = Time()
  float deltaTime = max( 0.0, currentTime - previousTime )
  previousTime = currentTime
  foreach ( entity player in GetPlayerArray() )
  {
   int index = MC2NS_FindMinecraftBlockPlayer( player )
   if ( !IsValid( player ) )
   {
    if ( index >= 0 )
    MC2NS_RemoveMinecraftBlockPlayer( index )
    continue
   }
   if ( !IsAlive( player ) || player.IsTitan() )
   {
    if ( index >= 0 )
     MC2NS_RemoveMinecraftBlockPlayer( index )
    continue
   }
   if ( index < 0 )
   {
    vector initialVelocity = player.GetVelocity()
    mc2nsMinecraftBlockPlayers.append( player )
    mc2nsMinecraftBlockPreviousVelocities.append( initialVelocity )
    mc2nsMinecraftBlockWasGrounded.append( player.IsOnGround() )
    mc2nsMinecraftBlockCactusElapsed.append( 0.0 )
    index = mc2nsMinecraftBlockPlayers.len() - 1
   }

   bool touchesCactus = MC2NS_BlockPlayerTouchesCactus( player )
   float cactusElapsed = touchesCactus
     ? mc2nsMinecraftBlockCactusElapsed[index] + deltaTime : 0.0
   if ( touchesCactus && cactusElapsed >= mc2nsMinecraftBlockDamageInterval )
   {
    int damage = int( player.GetMaxHealth() * mc2nsMinecraftBlockDamageFraction )
    if ( damage < 1 )
     damage = 1
    player.TakeDamage( damage, null, null, { damageSourceId = eDamageSourceId.mp_weapon_thermite_grenade } )
    cactusElapsed -= mc2nsMinecraftBlockDamageInterval
   }
   mc2nsMinecraftBlockCactusElapsed[index] = cactusElapsed

   bool inLiquid = MC2NS_BlockPlayerIntersectsBoxes(
     player, mc2nsBlockLiquidMins, mc2nsBlockLiquidMaxs
   )
   bool onClimbable = MC2NS_BlockPlayerIntersectsBoxes(
     player, mc2nsBlockClimbableMins, mc2nsBlockClimbableMaxs
   )
   if ( inLiquid || onClimbable )
   {
    mc2nsMinecraftBlockPreviousVelocities[index] = player.GetVelocity()
    mc2nsMinecraftBlockWasGrounded[index] = player.IsOnGround()
    continue
   }

   bool inCobweb = MC2NS_BlockPlayerIntersectsBoxes(
     player, mc2nsCobwebMins, mc2nsCobwebMaxs
   )
   bool onSlime = MC2NS_BlockPlayerTouchesTop(
     player, mc2nsSlimeMins, mc2nsSlimeMaxs
   )
   bool onIce10 = MC2NS_BlockPlayerTouchesTop(
     player, mc2nsIce10Mins, mc2nsIce10Maxs
   )
   bool onIce05 = MC2NS_BlockPlayerTouchesTop(
     player, mc2nsIce05Mins, mc2nsIce05Maxs
   )
   vector previousVelocity = mc2nsMinecraftBlockPreviousVelocities[index]
   vector velocity = player.GetVelocity()
   vector unmodifiedVelocity = velocity
   bool grounded = player.IsOnGround()
   onSlime = onSlime && grounded
   bool landedOnSlime = onSlime && grounded
     && !mc2nsMinecraftBlockWasGrounded[index] && previousVelocity.z < -1.0
   float normalAirSpeed = 0.0
   if ( inCobweb || touchesCactus || onSlime )
    normalAirSpeed = expect float( player.GetPlayerSettingsField( "airSpeed" ) )
   if ( inCobweb )
   {
    float maxWebSpeed = normalAirSpeed * 0.05
    velocity = MC2NS_LimitMinecraftBlockHorizontalSpeed( velocity, maxWebSpeed )
    float maxWebVerticalSpeed = mc2nsMinecraftBlockNormalMaxFallSpeed * 0.05
    velocity.z = velocity.z > 0.0
      ? 0.0 : max( -maxWebVerticalSpeed, velocity.z )
   }
   else if ( touchesCactus )
   {
    velocity = MC2NS_LimitMinecraftBlockHorizontalSpeed(
      velocity, normalAirSpeed * 0.10
    )
   }
   else if ( onSlime )
   {
    if ( landedOnSlime )
    {
     if ( !player.IsCrouched() )
     {
      velocity.x = previousVelocity.x * 0.80
      velocity.y = previousVelocity.y * 0.80
      velocity.z = -previousVelocity.z * 0.85
     }
    }
    else
    {
     velocity = MC2NS_LimitMinecraftBlockHorizontalSpeed(
       velocity, normalAirSpeed * 0.40
     )
    }
   }
   else if ( grounded && ( onIce05 || onIce10 ) )
   {
    float friction = onIce05 ? 0.05 : 0.10
    velocity.x = previousVelocity.x + ( velocity.x - previousVelocity.x ) * friction
    velocity.y = previousVelocity.y + ( velocity.y - previousVelocity.y ) * friction
   }
   if ( velocity.x != unmodifiedVelocity.x
     || velocity.y != unmodifiedVelocity.y
     || velocity.z != unmodifiedVelocity.z )
    player.SetVelocity( velocity )
   mc2nsMinecraftBlockPreviousVelocities[index] = velocity
   mc2nsMinecraftBlockWasGrounded[index] = grounded
  }
  for ( int i = mc2nsMinecraftBlockPlayers.len() - 1; i >= 0; i-- )
  {
   if ( !IsValid( mc2nsMinecraftBlockPlayers[i] ) )
    MC2NS_RemoveMinecraftBlockPlayer( i )
  }
 }
}
'''
    for name, value in arrays.items():
        script = script.replace(name, value)
    script = script.replace(
        'BLOCK_TOUCH_TOLERANCE',
        f'{max(2.0, scale * 0.15):.2f}',
    )
    script = script.replace(
        'NORMAL_MAX_FALL_SPEED',
        f'{FLUID_NORMAL_MAX_FALL_SPEED:.1f}',
    )
    return script


def fluid_bodies(blocks, liquid_names, texture, include_waterlogged=False, kill_depth=False):
    """Draw exposed fluid faces and optional deep-water kill volumes.

    Returns fluid volume brushes and kill boxes in Minecraft block units.
    A kill box covers columns deep enough to go under, from their deepest bed up to
    SUBMERGED units below the surface: pilots wade through shallow water and die
    where they would go under.

    A one-block-wide vertical run of water (no water beside it, water above or below:
    a waterfall, or a shaft such as a fountain) is not a pool: pilots can always jump
    out of it, so it never kills; a pool it pours into keeps its own kill box."""
    fluid = _fluid_cells(blocks, liquid_names, include_waterlogged)
    if not fluid:
        return [],[]
    heights = _fluid_cell_heights(fluid)
    fluid_positions = set(fluid)
    # Anything built hides a fluid face; air-like blocks (structure voids, light) don't.
    walls={(x,y,z) for x,y,z,s in blocks if s['Name'].split(':')[-1] not in SKIP}-fluid_positions
    falls={(x,y,z) for x,y,z in fluid_positions if not any((x+dx,y,z+dz) in fluid_positions for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)))
           and ((x,y+1,z) in fluid or (x,y-1,z) in fluid)}
    pool=fluid_positions-falls
    side_directions=((0,1,2),(1,0,3),(0,-1,4),(-1,0,5))
    body_groups={}
    side_panels=[]
    for (x,y,z), height in sorted(heights.items()):
        above=(x,y+1,z)
        below=(x,y-1,z)
        faces=[
            HIDDEN if below in fluid_positions or below in walls else texture,
            HIDDEN if above in fluid_positions or above in walls else texture,
            HIDDEN,HIDDEN,HIDDEN,HIDDEN,
        ]
        for dx,dz,face_index in side_directions:
            neighbor=(x+dx,y,z+dz)
            if neighbor in fluid_positions:
                neighbor_height=heights[neighbor]
                if neighbor_height < height - 1e-9:
                    low=y+neighbor_height
                    thickness=1/128
                    if face_index == 2:
                        lo=(x,low,z+1-thickness);hi=(x+1,y+height,z+1)
                    elif face_index == 3:
                        lo=(x+1-thickness,low,z);hi=(x+1,y+height,z+1)
                    elif face_index == 4:
                        lo=(x,low,z);hi=(x+1,y+height,z+thickness)
                    else:
                        lo=(x,low,z);hi=(x+thickness,y+height,z+1)
                    panel_faces=[HIDDEN]*6
                    panel_faces[face_index]=texture
                    side_panels.append((lo,hi,tuple(panel_faces)))
            elif neighbor not in walls:
                faces[face_index]=texture
        body_groups.setdefault(height, {})[(x,y,z)]=tuple(faces)
    slabs=[]
    for height, cells in sorted(body_groups.items()):
        if height == 1.0:
            slabs.extend(merge_cubes(cells))
            continue
        groups={}
        for p, material in cells.items():
            groups.setdefault(material, {})[p]=0
        for material, positions in groups.items():
            for lo,hi,_ in merge_cubes(positions):
                slabs.append((lo,(hi[0],hi[1]-1+height,hi[2]),material))
    slabs.extend(side_panels)
    columns={}
    if kill_depth:
        for x,y,z in pool:
            if (x,y+1,z) in pool:
                continue
            depth=1
            while (x,y-depth,z) in pool: depth+=1
            top=y+heights[x,y,z]-SUBMERGED/SCALE
            if top>y-depth+1: columns[x,y,z]=depth
    kills=[]
    surface_groups={}
    for p in columns:
        surface_groups.setdefault((p[1],heights[p]), {})[p]=0
    for (surface_y,height), positions in sorted(surface_groups.items()):
        for a,b,_ in merge_cubes(positions):
            bed=min(surface_y-columns[x,surface_y,z]+1
                    for x in range(a[0],b[0]) for z in range(a[2],b[2]))
            kills.append(((a[0],bed,a[2]),(b[0],surface_y+height-SUBMERGED/SCALE,b[2])))
    return slabs,kills


def fluid_physics_script(
    water_contact,
    water_move,
    lava_contact,
    lava_move,
    lava_burning_var='MC2NS_LavaBurning',
):
    if not (water_contact or water_move or lava_contact or lava_move):
        return ''

    def vector_array(boxes, bound):
        return vectors(box[bound] for box in boxes)

    values = {
        'WATER_MAX_SPEED': FLUID_PHYSICS['water']['max_horizontal_speed'],
        'WATER_ACCELERATION': FLUID_PHYSICS['water']['horizontal_acceleration'],
        'WATER_GRAVITY': FLUID_PHYSICS['water']['gravity'],
        'WATER_MAX_FALL': FLUID_PHYSICS['water']['max_fall_speed'],
        'WATER_ASCEND': FLUID_PHYSICS['water']['ascend_speed'],
        'WATER_CONTROL': FLUID_PHYSICS['water']['directional_control'],
        'WATER_MOMENTUM': FLUID_PHYSICS['water']['entry_momentum'],
        'WATER_DRAG': FLUID_PHYSICS['water']['drag'],
        'LAVA_MAX_SPEED': FLUID_PHYSICS['lava']['max_horizontal_speed'],
        'LAVA_ACCELERATION': FLUID_PHYSICS['lava']['horizontal_acceleration'],
        'LAVA_GRAVITY': FLUID_PHYSICS['lava']['gravity'],
        'LAVA_MAX_FALL': FLUID_PHYSICS['lava']['max_fall_speed'],
        'LAVA_ASCEND': FLUID_PHYSICS['lava']['ascend_speed'],
        'LAVA_CONTROL': FLUID_PHYSICS['lava']['directional_control'],
        'LAVA_MOMENTUM': FLUID_PHYSICS['lava']['entry_momentum'],
        'LAVA_DRAG': FLUID_PHYSICS['lava']['drag'],
        'LAVA_DAMAGE_PER_SECOND': FLUID_PHYSICS['lava']['damage_per_second'],
        'LAVA_RESIDUAL_DAMAGE_SECONDS': LAVA_RESIDUAL_DAMAGE_SECONDS,
        'DEFAULT_PHYSICS_RECOVERY_INTERVAL': FLUID_PHYSICS_RECOVERY_INTERVAL,
    }
    script = '''array<vector> mc2nsWaterContactMins = [ WATER_CONTACT_MINS ]
array<vector> mc2nsWaterContactMaxs = [ WATER_CONTACT_MAXS ]
array<vector> mc2nsWaterMoveMins = [ WATER_MOVE_MINS ]
array<vector> mc2nsWaterMoveMaxs = [ WATER_MOVE_MAXS ]
array<vector> mc2nsLavaContactMins = [ LAVA_CONTACT_MINS ]
array<vector> mc2nsLavaContactMaxs = [ LAVA_CONTACT_MAXS ]
array<vector> mc2nsLavaMoveMins = [ LAVA_MOVE_MINS ]
array<vector> mc2nsLavaMoveMaxs = [ LAVA_MOVE_MAXS ]

float mc2nsWaterMaxSpeed = WATER_MAX_SPEED
float mc2nsWaterAcceleration = WATER_ACCELERATION
float mc2nsWaterGravity = WATER_GRAVITY
float mc2nsWaterMaxFall = WATER_MAX_FALL
float mc2nsWaterAscend = WATER_ASCEND
float mc2nsWaterControl = WATER_CONTROL
float mc2nsWaterMomentum = WATER_MOMENTUM
float mc2nsWaterDrag = WATER_DRAG
float mc2nsLavaMaxSpeed = LAVA_MAX_SPEED
float mc2nsLavaAcceleration = LAVA_ACCELERATION
float mc2nsLavaGravity = LAVA_GRAVITY
float mc2nsLavaMaxFall = LAVA_MAX_FALL
float mc2nsLavaAscend = LAVA_ASCEND
float mc2nsLavaControl = LAVA_CONTROL
float mc2nsLavaMomentum = LAVA_MOMENTUM
float mc2nsLavaDrag = LAVA_DRAG
float mc2nsNormalJumpSpeed = NORMAL_JUMP_SPEED
float mc2nsNormalMaxFallSpeed = NORMAL_MAX_FALL_SPEED
float mc2nsAscentRampSeconds = ASCENT_RAMP_SECONDS
float mc2nsLavaDamagePerSecond = LAVA_DAMAGE_PER_SECOND
float mc2nsLavaResidualDamageSeconds = LAVA_RESIDUAL_DAMAGE_SECONDS
float mc2nsWaterSurfaceSpeedMultiplier = WATER_SURFACE_SPEED_MULTIPLIER
float mc2nsDefaultPhysicsRecoveryInterval = DEFAULT_PHYSICS_RECOVERY_INTERVAL

array<entity> mc2nsLiquidPlayers = []
array<int> mc2nsLiquidTypes = []
array<float> mc2nsOriginalAirSpeeds = []
array<float> mc2nsOriginalAirAccelerations = []
array<float> mc2nsOriginalGravityScales = []
array<float> mc2nsOriginalJumpHeights = []
array<vector> mc2nsPreviousLiquidVelocities = []
array<entity> mc2nsFluidPhysicsRecoveryPlayers = []
array<entity> mc2nsLavaPlayers = []
array<float> mc2nsLavaDamageFractions = []
array<float> mc2nsLavaBurnRemaining = []
array<entity> mc2nsTitanWaterSouls = []
array<int> mc2nsTitanWaterMoveSlowEffects = []
array<int> mc2nsTitanWaterDodgeSlowEffects = []

const int MC2NS_TITAN_WATER_BLOCK_THRESHOLD = __TITAN_WATER_THRESHOLD__
const float MC2NS_TITAN_WATER_MOVE_SLOW = __TITAN_WATER_MOVE_SLOW__
const float MC2NS_TITAN_WATER_DASH_SLOW = __TITAN_WATER_DASH_SLOW__
const float MC2NS_WATER_CELL_SIZE = __WATER_CELL_SIZE__

int function MC2NS_FindTitanWaterSoul( entity soul )
{
 for ( int i = 0; i < mc2nsTitanWaterSouls.len(); i++ )
 {
  if ( mc2nsTitanWaterSouls[i] == soul )
   return i
 }
 return -1
}

int function MC2NS_CountFluidCellsOnAxis( float boxMin, float boxMax, float hullMin, float hullMax )
{
 float overlapMin = max( boxMin, hullMin )
 float overlapMax = min( boxMax, hullMax )
 if ( overlapMax <= overlapMin )
  return 0
 float startPosition = ( overlapMin - boxMin ) / MC2NS_WATER_CELL_SIZE
 float endPosition = ( overlapMax - boxMin ) / MC2NS_WATER_CELL_SIZE
 int firstCell = floor( startPosition ).tointeger()
 int endCell = floor( endPosition ).tointeger()
 if ( endPosition > endCell.tofloat() )
  endCell++
 return endCell - firstCell
}

int function MC2NS_CountTitanWaterBlocks( entity titan )
{
 vector origin = titan.GetOrigin()
 vector titanMin = origin + titan.GetBoundingMins()
 vector titanMax = origin + titan.GetBoundingMaxs()
 int count = 0
 for ( int i = 0; i < mc2nsWaterContactMins.len(); i++ )
 {
  vector waterMin = mc2nsWaterContactMins[i]
  vector waterMax = mc2nsWaterContactMaxs[i]
  int xCells = MC2NS_CountFluidCellsOnAxis( waterMin.x, waterMax.x, titanMin.x, titanMax.x )
  if ( xCells == 0 )
   continue
  int yCells = MC2NS_CountFluidCellsOnAxis( waterMin.y, waterMax.y, titanMin.y, titanMax.y )
  if ( yCells == 0 )
   continue
  int zCells = MC2NS_CountFluidCellsOnAxis( waterMin.z, waterMax.z, titanMin.z, titanMax.z )
  count += xCells * yCells * zCells
  if ( count >= MC2NS_TITAN_WATER_BLOCK_THRESHOLD )
   return count
 }
 return count
}

void function MC2NS_SetTitanWaterSlow( entity soul, bool shouldSlow )
{
 int index = MC2NS_FindTitanWaterSoul( soul )
 if ( shouldSlow )
 {
  if ( index >= 0 || !IsValid( soul ) )
   return
  mc2nsTitanWaterSouls.append( soul )
  mc2nsTitanWaterMoveSlowEffects.append(
   StatusEffect_AddEndless( soul, eStatusEffect.move_slow, MC2NS_TITAN_WATER_MOVE_SLOW )
  )
  mc2nsTitanWaterDodgeSlowEffects.append(
   StatusEffect_AddEndless( soul, eStatusEffect.dodge_speed_slow, MC2NS_TITAN_WATER_DASH_SLOW )
  )
  return
 }
 if ( index < 0 )
  return
 if ( IsValid( soul ) )
 {
  StatusEffect_Stop( soul, mc2nsTitanWaterMoveSlowEffects[index] )
  StatusEffect_Stop( soul, mc2nsTitanWaterDodgeSlowEffects[index] )
 }
 mc2nsTitanWaterSouls.remove( index )
 mc2nsTitanWaterMoveSlowEffects.remove( index )
 mc2nsTitanWaterDodgeSlowEffects.remove( index )
}

void function MC2NS_CleanupTitanWaterEffects( array<entity> activeSouls )
{
 for ( int i = mc2nsTitanWaterSouls.len() - 1; i >= 0; i-- )
 {
  bool active = false
  foreach ( entity soul in activeSouls )
  {
   if ( soul == mc2nsTitanWaterSouls[i] )
   {
    active = true
    break
   }
  }
  if ( !active )
   MC2NS_SetTitanWaterSlow( mc2nsTitanWaterSouls[i], false )
 }
}

int function MC2NS_FindLiquidPlayer( entity player )
{
 for ( int i = 0; i < mc2nsLiquidPlayers.len(); i++ )
 {
  if ( mc2nsLiquidPlayers[i] == player )
   return i
 }
 return -1
}

int function MC2NS_FindFluidPhysicsRecoveryPlayer( entity player )
{
 for ( int i = 0; i < mc2nsFluidPhysicsRecoveryPlayers.len(); i++ )
 {
  if ( mc2nsFluidPhysicsRecoveryPlayers[i] == player )
   return i
 }
 return -1
}

int function MC2NS_FindLavaPlayer( entity player )
{
 for ( int i = 0; i < mc2nsLavaPlayers.len(); i++ )
 {
  if ( mc2nsLavaPlayers[i] == player )
   return i
 }
 return -1
}

bool function MC2NS_PlayerIntersectsFluid( entity player, array<vector> mins, array<vector> maxs )
{
 vector origin = player.GetOrigin()
 vector playerMin = origin + player.GetBoundingMins()
 vector playerMax = origin + player.GetBoundingMaxs()
 for ( int i = 0; i < mins.len(); i++ )
 {
  vector fluidMin = mins[i]
  vector fluidMax = maxs[i]
  if ( playerMin.x < fluidMax.x && playerMax.x > fluidMin.x
    && playerMin.y < fluidMax.y && playerMax.y > fluidMin.y
    && playerMin.z < fluidMax.z && playerMax.z > fluidMin.z )
   return true
 }
 return false
}

bool function MC2NS_PlayerAtWaterSurface( entity player )
{
 vector origin = player.GetOrigin()
 vector playerMin = origin + player.GetBoundingMins()
 vector playerMax = origin + player.GetBoundingMaxs()
 for ( int i = 0; i < mc2nsWaterMoveMins.len(); i++ )
 {
  vector fluidMin = mc2nsWaterMoveMins[i]
  vector fluidMax = mc2nsWaterMoveMaxs[i]
  if ( playerMin.x < fluidMax.x && playerMax.x > fluidMin.x
    && playerMin.y < fluidMax.y && playerMax.y > fluidMin.y
    && playerMin.z < fluidMax.z && playerMax.z >= fluidMax.z )
   return true
 }
 return false
}

void function MC2NS_RestoreDefaultLiquidPhysics( entity player )
{
 if ( !IsValid( player ) )
  return
 player.kv.airSpeed = player.GetPlayerSettingsField( "airSpeed" )
 player.kv.airAcceleration = player.GetPlayerSettingsField( "airAcceleration" )
 player.kv.gravity = player.GetPlayerSettingsField( "gravityScale" )
 player.kv.jumpHeight = player.GetPlayerSettingsField( "jumpheight" )
}

void function MC2NS_RemoveLiquidPlayer( int index, entity player )
{
 MC2NS_RestoreDefaultLiquidPhysics( player )
 mc2nsLiquidPlayers.remove( index )
 mc2nsLiquidTypes.remove( index )
 mc2nsOriginalAirSpeeds.remove( index )
 mc2nsOriginalAirAccelerations.remove( index )
 mc2nsOriginalGravityScales.remove( index )
 mc2nsOriginalJumpHeights.remove( index )
 mc2nsPreviousLiquidVelocities.remove( index )
}

void function MC2NS_BeginLiquidPlayer( entity player, int liquidType )
{
 float airSpeed = expect float( player.GetPlayerSettingsField( "airSpeed" ) )
 float airAcceleration = expect float( player.GetPlayerSettingsField( "airAcceleration" ) )
 float gravityScale = expect float( player.GetPlayerSettingsField( "gravityScale" ) )
 float jumpHeight = expect float( player.GetPlayerSettingsField( "jumpheight" ) )
 if ( MC2NS_FindFluidPhysicsRecoveryPlayer( player ) < 0 )
  mc2nsFluidPhysicsRecoveryPlayers.append( player )
 mc2nsLiquidPlayers.append( player )
 mc2nsLiquidTypes.append( liquidType )
 mc2nsOriginalAirSpeeds.append( airSpeed )
 mc2nsOriginalAirAccelerations.append( airAcceleration )
 mc2nsOriginalGravityScales.append( gravityScale )
 mc2nsOriginalJumpHeights.append( jumpHeight )
 float momentum = liquidType == 1 ? mc2nsWaterMomentum : mc2nsLavaMomentum
 vector velocity = player.GetVelocity()
 velocity.x *= momentum
 velocity.y *= momentum
 velocity.z *= momentum
 player.SetVelocity( velocity )
 mc2nsPreviousLiquidVelocities.append( velocity )
}

void function MC2NS_UpdateLavaDamage( entity player, bool inLava, float deltaTime, bool clear )
{
 int index = MC2NS_FindLavaPlayer( player )
 if ( clear )
 {
  if ( index >= 0 )
  {
   if ( IsValid( player ) )
    player.SetPlayerNetBool( "MC2NS_LAVA_BURNING_VAR", false )
   mc2nsLavaPlayers.remove( index )
   mc2nsLavaDamageFractions.remove( index )
   mc2nsLavaBurnRemaining.remove( index )
  }
  return
 }
 if ( index < 0 )
 {
  if ( !inLava )
   return
  mc2nsLavaPlayers.append( player )
  mc2nsLavaDamageFractions.append( 0.0 )
  mc2nsLavaBurnRemaining.append( mc2nsLavaResidualDamageSeconds )
  player.SetPlayerNetBool( "MC2NS_LAVA_BURNING_VAR", true )
  index = mc2nsLavaPlayers.len() - 1
 }
 float damageTime = deltaTime
 if ( inLava )
  mc2nsLavaBurnRemaining[index] = mc2nsLavaResidualDamageSeconds
 else
 {
  float remaining = mc2nsLavaBurnRemaining[index]
  damageTime = min( deltaTime, remaining )
  remaining = max( 0.0, remaining - deltaTime )
  mc2nsLavaBurnRemaining[index] = remaining
 }
 float accumulated = mc2nsLavaDamageFractions[index] + mc2nsLavaDamagePerSecond * damageTime
 int damage = int( accumulated )
 if ( damage > 0 )
 {
  player.TakeDamage( damage, null, null, { damageSourceId = eDamageSourceId.MC2NS_LAVA_DAMAGE_SOURCE_ID } )
  accumulated -= float( damage )
 }
 if ( !inLava && mc2nsLavaBurnRemaining[index] <= 0.0 )
 {
  player.SetPlayerNetBool( "MC2NS_LAVA_BURNING_VAR", false )
  mc2nsLavaPlayers.remove( index )
  mc2nsLavaDamageFractions.remove( index )
  mc2nsLavaBurnRemaining.remove( index )
  return
 }
 mc2nsLavaDamageFractions[index] = accumulated
}

void function MC2NS_PreventFallDamageInFluid( entity player, var damageInfo )
{
 if ( !IsValid( player ) || !player.IsPlayer() || player.IsTitan() )
  return
 if ( DamageInfo_GetDamageSourceIdentifier( damageInfo ) != eDamageSourceId.fall )
  return
 if ( MC2NS_PlayerIntersectsFluid( player, mc2nsWaterContactMins, mc2nsWaterContactMaxs )
   || MC2NS_PlayerIntersectsFluid( player, mc2nsLavaContactMins, mc2nsLavaContactMaxs ) )
  DamageInfo_SetDamage( damageInfo, 0.0 )
}

void function MC2NS_UpdateLiquidPhysics()
{
 float previousTime = Time()
 float nextDefaultPhysicsRecoveryTime = previousTime + mc2nsDefaultPhysicsRecoveryInterval
 array<entity> activeTitanWaterSouls = []
 while ( true )
 {
  wait 0.05
  activeTitanWaterSouls.clear()
  float currentTime = Time()
  float deltaTime = max( 0.0, currentTime - previousTime )
  previousTime = currentTime
  foreach ( entity player in GetPlayerArray() )
  {
   if ( !IsValid( player ) )
    continue
   int stateIndex = MC2NS_FindLiquidPlayer( player )
   if ( player.IsTitan() )
   {
    if ( stateIndex >= 0 )
     MC2NS_RemoveLiquidPlayer( stateIndex, player )
    entity soul = player.GetTitanSoul()
    if ( IsValid( soul ) )
    {
     activeTitanWaterSouls.append( soul )
     entity titan = soul.GetTitan()
     bool slowTitan = IsValid( titan )
       && IsAlive( titan )
       && MC2NS_CountTitanWaterBlocks( titan ) >= MC2NS_TITAN_WATER_BLOCK_THRESHOLD
     MC2NS_SetTitanWaterSlow( soul, slowTitan )
    }
    MC2NS_UpdateLavaDamage( player, false, deltaTime, true )
    continue
   }
   if ( !IsAlive( player ) )
   {
    if ( stateIndex >= 0 )
     MC2NS_RemoveLiquidPlayer( stateIndex, player )
    MC2NS_UpdateLavaDamage( player, false, deltaTime, true )
    continue
   }
   bool inLava = MC2NS_PlayerIntersectsFluid( player, mc2nsLavaContactMins, mc2nsLavaContactMaxs )
   MC2NS_UpdateLavaDamage( player, inLava, deltaTime, false )
   int liquidType = 0
   if ( MC2NS_PlayerIntersectsFluid( player, mc2nsLavaMoveMins, mc2nsLavaMoveMaxs ) )
    liquidType = 2
   else if ( MC2NS_PlayerIntersectsFluid( player, mc2nsWaterMoveMins, mc2nsWaterMoveMaxs ) )
    liquidType = 1
   if ( liquidType == 0 )
   {
    if ( stateIndex >= 0 )
     MC2NS_RemoveLiquidPlayer( stateIndex, player )
    continue
   }
   if ( stateIndex >= 0 && mc2nsLiquidTypes[stateIndex] != liquidType )
   {
    MC2NS_RemoveLiquidPlayer( stateIndex, player )
    stateIndex = -1
   }
   if ( stateIndex < 0 )
   {
    MC2NS_BeginLiquidPlayer( player, liquidType )
    stateIndex = mc2nsLiquidPlayers.len() - 1
   }
   float waterSurfaceScale = liquidType == 1 && MC2NS_PlayerAtWaterSurface( player )
     ? mc2nsWaterSurfaceSpeedMultiplier : 1.0
   float maxSpeedScale = liquidType == 1
     ? mc2nsWaterMaxSpeed * waterSurfaceScale : mc2nsLavaMaxSpeed
   float accelerationScale = liquidType == 1
     ? mc2nsWaterAcceleration * waterSurfaceScale : mc2nsLavaAcceleration
   float gravityScale = liquidType == 1 ? mc2nsWaterGravity : mc2nsLavaGravity
   float maxFallScale = liquidType == 1 ? mc2nsWaterMaxFall : mc2nsLavaMaxFall
   float ascendScale = liquidType == 1 ? mc2nsWaterAscend : mc2nsLavaAscend
   float controlScale = liquidType == 1 ? mc2nsWaterControl : mc2nsLavaControl
   float dragRate = liquidType == 1 ? mc2nsWaterDrag : mc2nsLavaDrag
   float originalAirSpeed = mc2nsOriginalAirSpeeds[stateIndex]
   float originalAirAcceleration = mc2nsOriginalAirAccelerations[stateIndex]
   float originalGravityScale = mc2nsOriginalGravityScales[stateIndex]
   player.kv.airSpeed = originalAirSpeed * maxSpeedScale
   player.kv.airAcceleration = originalAirAcceleration * accelerationScale
   player.kv.gravity = originalGravityScale * gravityScale
   player.kv.jumpHeight = 0.0
   vector previousVelocity = mc2nsPreviousLiquidVelocities[stateIndex]
   vector velocity = player.GetVelocity()
   float inputForward = player.GetInputAxisForward()
   float inputRight = player.GetInputAxisRight()
   if ( inputForward * inputForward + inputRight * inputRight > 0.0001 )
   {
    vector forwardSource = player.GetViewForward()
    vector rightSource = player.GetViewRight()
    vector forward = < forwardSource.x, forwardSource.y, 0.0 >
    vector right = < rightSource.x, rightSource.y, 0.0 >
    float forwardLength = sqrt( forward.x * forward.x + forward.y * forward.y )
    float rightLength = sqrt( right.x * right.x + right.y * right.y )
    if ( forwardLength > 0.001 && rightLength > 0.001 )
    {
     forward.x /= forwardLength
     forward.y /= forwardLength
     right.x /= rightLength
     right.y /= rightLength
     vector wish = < forward.x * inputForward + right.x * inputRight,
                     forward.y * inputForward + right.y * inputRight, 0.0 >
     float wishLength = sqrt( wish.x * wish.x + wish.y * wish.y )
     if ( wishLength > 0.001 )
     {
      wish.x /= wishLength
      wish.y /= wishLength
      float deltaX = velocity.x - previousVelocity.x
      float deltaY = velocity.y - previousVelocity.y
      float along = deltaX * wish.x + deltaY * wish.y
      float sideX = deltaX - along * wish.x
      float sideY = deltaY - along * wish.y
      float groundAccelerationScale = player.IsOnGround() ? accelerationScale : 1.0
      velocity.x = previousVelocity.x + along * wish.x * groundAccelerationScale + sideX * controlScale
      velocity.y = previousVelocity.y + along * wish.y * groundAccelerationScale + sideY * controlScale
     }
    }
   }
   bool wantsAscend = player.IsInputCommandHeld( IN_JUMP )
   if ( wantsAscend )
    velocity.z = previousVelocity.z
   float dragFactor = pow( 2.718281828, -dragRate * deltaTime )
   velocity.x *= dragFactor
   velocity.y *= dragFactor
   velocity.z *= dragFactor
   if ( wantsAscend )
   {
    float maxAscentSpeed = mc2nsNormalJumpSpeed * ascendScale
    float ascentAcceleration = maxAscentSpeed / mc2nsAscentRampSeconds + maxAscentSpeed * dragRate
    velocity.z = min( maxAscentSpeed, velocity.z + ascentAcceleration * deltaTime )
   }
   velocity.z = max( velocity.z, -mc2nsNormalMaxFallSpeed * maxFallScale )
   float horizontalSpeed = sqrt( velocity.x * velocity.x + velocity.y * velocity.y )
   float maxHorizontalSpeed = originalAirSpeed * maxSpeedScale
   if ( horizontalSpeed > maxHorizontalSpeed && horizontalSpeed > 0.001 )
   {
    float speedScale = maxHorizontalSpeed / horizontalSpeed
    velocity.x *= speedScale
    velocity.y *= speedScale
   }
   player.SetVelocity( velocity )
   mc2nsPreviousLiquidVelocities[stateIndex] = velocity
  }
  if ( currentTime >= nextDefaultPhysicsRecoveryTime )
  {
   nextDefaultPhysicsRecoveryTime = currentTime + mc2nsDefaultPhysicsRecoveryInterval
   for ( int i = mc2nsFluidPhysicsRecoveryPlayers.len() - 1; i >= 0; i-- )
   {
    entity player = mc2nsFluidPhysicsRecoveryPlayers[i]
    if ( !IsValid( player ) )
    {
     mc2nsFluidPhysicsRecoveryPlayers.remove( i )
     continue
    }
    bool stillInFluid = MC2NS_PlayerIntersectsFluid( player, mc2nsLavaContactMins, mc2nsLavaContactMaxs )
      || MC2NS_PlayerIntersectsFluid( player, mc2nsWaterMoveMins, mc2nsWaterMoveMaxs )
    if ( stillInFluid && IsAlive( player ) && !player.IsTitan() )
     continue
    MC2NS_RestoreDefaultLiquidPhysics( player )
    mc2nsFluidPhysicsRecoveryPlayers.remove( i )
   }
  }
  MC2NS_CleanupTitanWaterEffects( activeTitanWaterSouls )
  for ( int i = mc2nsLiquidPlayers.len() - 1; i >= 0; i-- )
  {
   if ( !IsValid( mc2nsLiquidPlayers[i] ) )
    MC2NS_RemoveLiquidPlayer( i, null )
  }
  for ( int i = mc2nsLavaPlayers.len() - 1; i >= 0; i-- )
  {
   if ( !IsValid( mc2nsLavaPlayers[i] ) )
   {
    mc2nsLavaPlayers.remove( i )
    mc2nsLavaDamageFractions.remove( i )
    mc2nsLavaBurnRemaining.remove( i )
   }
  }
 }
}
'''.replace('WATER_CONTACT_MINS', vector_array(water_contact, 0))
    script = script.replace('WATER_CONTACT_MAXS', vector_array(water_contact, 1))
    script = script.replace('WATER_MOVE_MINS', vector_array(water_move, 0))
    script = script.replace('WATER_MOVE_MAXS', vector_array(water_move, 1))
    script = script.replace('LAVA_CONTACT_MINS', vector_array(lava_contact, 0))
    script = script.replace('LAVA_CONTACT_MAXS', vector_array(lava_contact, 1))
    script = script.replace('LAVA_MOVE_MINS', vector_array(lava_move, 0))
    script = script.replace('LAVA_MOVE_MAXS', vector_array(lava_move, 1))
    for name, value in values.items():
        script = script.replace(name, f'{value:.3f}')
    script = script.replace('NORMAL_JUMP_SPEED', f'{FLUID_NORMAL_JUMP_SPEED:.1f}')
    script = script.replace('NORMAL_MAX_FALL_SPEED', f'{FLUID_NORMAL_MAX_FALL_SPEED:.1f}')
    script = script.replace('ASCENT_RAMP_SECONDS', f'{FLUID_ASCENT_RAMP_SECONDS:.2f}')
    script = script.replace('__TITAN_WATER_THRESHOLD__', str(TITAN_WATER_BLOCK_THRESHOLD))
    script = script.replace('__TITAN_WATER_MOVE_SLOW__', f'{TITAN_WATER_MOVE_SLOW:.2f}')
    script = script.replace('__TITAN_WATER_DASH_SLOW__', f'{TITAN_WATER_DASH_SLOW:.2f}')
    script = script.replace(
        'WATER_SURFACE_SPEED_MULTIPLIER',
        f'{FLUID_SURFACE_SPEED_MULTIPLIER:.2f}',
    )
    script = script.replace('__WATER_CELL_SIZE__', f'{SCALE:.1f}')
    script = script.replace('MC2NS_LAVA_BURNING_VAR', lava_burning_var)
    script = script.replace(
        'MC2NS_LAVA_DAMAGE_SOURCE_ID',
        MC2NS_LAVA_DAMAGE_SOURCE_ID,
    )
    return script


LAVA_FIRE_FRAME_WIDTH = 64
LAVA_FIRE_FRAME_HEIGHT = 64
LAVA_FIRE_FRAME_COUNT = 20
LAVA_FIRE_FRAME_RATE = 20
LAVA_FIRE_PADDED_FRAME_HEIGHT = 128


def lava_fire_netvar_name(level):
    return f'MC2NS_LavaBurning_{level}'


def lava_fire_network_script(level):
    variable = lava_fire_netvar_name(level)
    register = f'MC2NS_LavaFireRegisterNetworkVars_{level}'
    initialize = f'MC2NS_LavaFireSharedInit_{level}'
    return f'''global function {initialize}

void function {register}()
{{
 RegisterNetworkedVariable( "{variable}", SNDC_PLAYER_GLOBAL, SNVT_BOOL, false )
}}

void function {initialize}()
{{
 AddCallback_OnRegisteringCustomNetworkVars( {register} )
}}
'''


def lava_fire_client_script(level):
    variable = lava_fire_netvar_name(level)
    frames_name = f'mc2nsLavaFireFrames_{level}'
    players_name = f'mc2nsLavaFireTrackedPlayers_{level}'
    ruis_name = f'mc2nsLavaFireTrackedRuis_{level}'
    starts_name = f'mc2nsLavaFireStartTimes_{level}'
    find_function = f'MC2NS_LavaFireFindTrackedPlayer_{level}'
    remove_function = f'MC2NS_LavaFireRemoveTrackedPlayer_{level}'
    update_function = f'MC2NS_LavaFireUpdate_{level}'
    initialize_function = f'MC2NS_LavaFireClientInit_{level}'
    frame_assets = ',\n'.join(
        f' $"cartography/{level}_lava_fire_{frame:02d}"'
        for frame in range(LAVA_FIRE_FRAME_COUNT)
    )
    return f'''global function {initialize_function}

array<asset> {frames_name} = [
{frame_assets}
]
array<entity> {players_name} = []
array<var> {ruis_name} = []
array<float> {starts_name} = []

int function {find_function}( entity player )
{{
 for ( int i = 0; i < {players_name}.len(); i++ )
 {{
  if ( {players_name}[i] == player )
   return i
 }}
 return -1
}}

void function {remove_function}( int index )
{{
 RuiDestroy( {ruis_name}[index] )
 {players_name}.remove( index )
 {ruis_name}.remove( index )
 {starts_name}.remove( index )
}}

void function {update_function}()
{{
 while ( GetMapName() == "{level}" )
 {{
  array<entity> players = GetPlayerArray()
  for ( int i = {players_name}.len() - 1; i >= 0; i-- )
  {{
   entity player = {players_name}[i]
   if ( !IsValid( player ) || !IsAlive( player ) || player.IsTitan()
     || !player.GetPlayerNetBool( "{variable}" ) )
    {remove_function}( i )
  }}
  foreach ( entity player in players )
  {{
   if ( !IsValid( player ) || !IsAlive( player ) || player.IsTitan()
     || !player.GetPlayerNetBool( "{variable}" ) )
    continue
   int index = {find_function}( player )
   if ( index < 0 )
   {{
    var rui = CreateCockpitRui( $"ui/overhead_icon_generic.rpak", 0 )
    RuiSetBool( rui, "isVisible", true )
    RuiSetBool( rui, "showClampArrow", false )
    RuiSetBool( rui, "pinToEdge", false )
    RuiSetFloat2( rui, "iconSize", < 96, 192, 0 > )
    RuiTrackFloat3( rui, "pos", player, RUI_TRACK_ABSORIGIN_FOLLOW )
    {players_name}.append( player )
    {ruis_name}.append( rui )
    {starts_name}.append( Time() )
    index = {players_name}.len() - 1
   }}
   int frame = floor( ( Time() - {starts_name}[index] ) * {LAVA_FIRE_FRAME_RATE}.0 ).tointeger() % {frames_name}.len()
   RuiSetImage( {ruis_name}[index], "icon", {frames_name}[frame] )
  }}
  wait 0.05
 }}
 for ( int i = {players_name}.len() - 1; i >= 0; i-- )
  {remove_function}( i )
}}

void function {initialize_function}()
{{
 thread {update_function}()
}}
'''


def lava_fire_script_configs(level):
    shared_init = 'MC2NS_LavaFireSharedInit_' + level
    return [
        {
            'Path': 'mp/levels/sh_mc2ns_lava_fire_' + level + '.nut',
            'RunOn': '( SERVER || CLIENT ) && MP && MAP_' + level,
            'ServerCallback': {'Before': shared_init},
            'ClientCallback': {'Before': shared_init},
        },
        {
            'Path': 'mp/levels/cl_mc2ns_lava_fire_' + level + '.nut',
            'RunOn': 'CLIENT && MP && MAP_' + level,
            'ClientCallback': {
                'After': 'MC2NS_LavaFireClientInit_' + level,
            },
        },
    ]


def minecraft_death_source_scripts(level, has_lava, has_drowning):
    sources = []
    if has_lava:
        sources.append((MC2NS_LAVA_DAMAGE_SOURCE_ID, 'Lava'))
    if has_drowning:
        sources.append((MC2NS_DROWNING_DAMAGE_SOURCE_ID, 'Ahogado'))
    if not sources:
        return None

    callback = f'MC2NS_RegisterDamageSources_{level}'
    entries = ',\n'.join(
        f'  {source_id} = {json.dumps(name)}'
        for source_id, name in sources
    )
    script = f'''global function {callback}

void function {callback}()
{{
 RegisterWeaponDamageSources(
 {{
{entries}
 }}
 )
}}
'''
    return {
        'filename': f'sv_mc2ns_damage_sources_{level}.nut',
        'script': script,
        'config': {
            'Path': f'mp/levels/sv_mc2ns_damage_sources_{level}.nut',
            'RunOn': f'SERVER && MP && MAP_{level}',
            'ServerCallback': {'After': callback},
        },
    }


def water_drowning_death_script():
    return (
        '   if ( dead )\n'
        '    player.Die()\n'
        '   else if ( submerged )\n'
        '    player.Die( null, null, { damageSourceId = '
        f'eDamageSourceId.{MC2NS_DROWNING_DAMAGE_SOURCE_ID} }} )'
    )


def underwater_vision_script(water_boxes, level, map_fog_enabled=False):
    if not water_boxes:
        return ''

    def vector_array(boxes, bound):
        return vectors(box[bound] for box in boxes)

    callback = f'MC2NS_UnderwaterViewInit_{level}'
    script = '''global function UNDERWATER_INIT
bool mc2nsMapFogEnabled = MAP_FOG_ENABLED
array<vector> mc2nsUnderwaterMins = [ UNDERWATER_MINS ]
array<vector> mc2nsUnderwaterMaxs = [ UNDERWATER_MAXS ]
int mc2nsUnderwaterColorCorrection = -1

void function UNDERWATER_INIT()
{
 mc2nsUnderwaterColorCorrection = ColorCorrection_Register(
  "materials/correction/menu.raw"
 )
 ColorCorrection_SetWeight( mc2nsUnderwaterColorCorrection, 0.0 )
 SetMapSetting_FogEnabled( mc2nsMapFogEnabled )
 thread MC2NS_UpdateUnderwaterView()
}

void function MC2NS_UpdateUnderwaterView()
{
 bool lastUnderwater = false
 while ( true )
 {
  bool underwater = false
  entity viewPlayer = GetLocalViewPlayer()
  if ( IsValid( viewPlayer ) )
  {
   vector camera = viewPlayer.EyePosition()
   for ( int i = 0; i < mc2nsUnderwaterMins.len() && !underwater; i++ )
   {
    vector waterMin = mc2nsUnderwaterMins[i]
    vector waterMax = mc2nsUnderwaterMaxs[i]
    underwater = camera.x >= waterMin.x && camera.x < waterMax.x
      && camera.y >= waterMin.y && camera.y < waterMax.y
      && camera.z >= waterMin.z && camera.z < waterMax.z
   }
  }
  if ( underwater != lastUnderwater )
  {
   SetMapSetting_FogEnabled( underwater || mc2nsMapFogEnabled )
   ColorCorrection_SetWeight(
    mc2nsUnderwaterColorCorrection,
    underwater ? COLOR_CORRECTION_WEIGHT : 0.0
   )
   lastUnderwater = underwater
  }
  WaitFrame()
 }
}
'''.replace('UNDERWATER_INIT', callback)
    script = script.replace(
        'COLOR_CORRECTION_WEIGHT',
        f'{UNDERWATER_VISION["color_correction_weight"]:.2f}',
    )
    return (
        script.replace('UNDERWATER_MINS', vector_array(water_boxes, 0))
        .replace('UNDERWATER_MAXS', vector_array(water_boxes, 1))
            .replace(
                'MAP_FOG_ENABLED',
                'true' if map_fog_enabled else 'false',
            )
    )


def underwater_fog_controller():
    color = ' '.join(str(channel) for channel in UNDERWATER_VISION['fog_color'])
    return entity(
        classname='env_fog_controller',
        fogenable='1',
        fogblend='0',
        fogcolor=color,
        fogcolor2=color,
        fogstart=f'{UNDERWATER_VISION["fog_start"]:.1f}',
        fogend=f'{UNDERWATER_VISION["fog_end_blocks"] * SCALE:.1f}',
        fogmaxdensity=f'{UNDERWATER_VISION["fog_max_density"]:.2f}',
    )


def water_bodies(blocks):
    return fluid_bodies(
        blocks,('water','bubble_column'),WATER,
        include_waterlogged=True,kill_depth=True
    )


def zipline_routes(blocks):
    """Endpoints of Glitch's iron-bar lines: the block-built stand-ins for ziplines."""
    remaining={(x,y,z) for x,y,z,s in blocks if s['Name']=='minecraft:iron_bars'}
    routes=[]
    while remaining:
        pending=[remaining.pop()];line=[]
        while pending:
            p=pending.pop();line.append(p)
            for step in itertools.product((-1,0,1),repeat=3):
                q=tuple(a+b for a,b in zip(p,step))
                if q in remaining:remaining.remove(q);pending.append(q)
        axis=max((0,2),key=lambda a:max(p[a] for p in line)-min(p[a] for p in line))
        ends=[[p for p in line if p[axis]==edge] for edge in (min(p[axis] for p in line),max(p[axis] for p in line))]
        routes.append([tuple(sum(p[i] for p in end)/len(end)+.5 for i in range(3)) for end in ends])
    return sorted(routes)


def torch_sites(cubes,occupied,starts):
    """Wall spots in dark areas pilots can reach: [(x,y,z,dx,dz)] with (dx,dz) toward the wall."""
    lo=[min(p[i] for p in occupied)-1 for i in range(3)];hi=[max(p[i] for p in occupied)+1 for i in range(3)]
    air=set();pending=[s for s in starts if s not in occupied]
    air.update(pending)
    while pending:
        x,y,z=pending.pop()
        for near in ((x+1,y,z),(x-1,y,z),(x,y+1,z),(x,y-1,z),(x,y,z+1),(x,y,z-1)):
            if near in air or near in occupied or not all(lo[i]<=near[i]<=hi[i] for i in range(3)):continue
            air.add(near);pending.append(near)
    rays=[(math.cos(e)*math.cos(a),math.sin(e),math.cos(e)*math.sin(a)) for e in (.35,.8,1.25) for a in (i*math.tau/6 for i in range(6))]
    def openness(p):
        escaped=0
        for ray in rays:
            for step in range(1,48):
                q=tuple(round(p[i]+ray[i]*step) for i in range(3))
                if q in cubes:break
                if q[1]>hi[1]:escaped+=1;break
            else:escaped+=1
        return escaped/len(rays)
    found=[]
    for x,y,z in sorted(air):
        # A checkerboard is plenty at this spacing, and reaches walls on any row or column.
        if (x+z)%2 or (x,y-1,z) not in air or (x,y-2,z) not in cubes:continue
        wall=next(((dx,dz) for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)) if (x+dx,y,z+dz) in cubes),None)
        if wall is None:continue
        amount=openness((x,y,z))
        if amount<TORCH_DARK:found.append((amount,x,y,z,*wall))
    chosen=[]
    for _,x,y,z,dx,dz in sorted(found):
        if all(math.dist((x,y,z),q[:3])>=TORCH_SPACING for q in chosen):chosen.append((x,y,z,dx,dz))
        if len(chosen)==MAX_TORCHES:break
    return chosen


def torch_parts(x,y,z,dx,dz):
    """Stick and flame boxes on the wall, plus a light position, in Minecraft coordinates."""
    fx,fz=x+.5+dx*.5,z+.5+dz*.5
    def box(low,high):
        if dx:a=(min(fx,fx-dx*.1875),low,z+.4375);b=(max(fx,fx-dx*.1875),high,z+.5625)
        else:a=(x+.4375,low,min(fz,fz-dz*.1875));b=(x+.5625,high,max(fz,fz-dz*.1875))
        return a,b
    stick=(*box(y+.2,y+.68),('_torch_stick',)*6)
    flame=(*box(y+.68,y+.82),('_torch_flame',)*6)
    return [stick,flame],(fx-dx*.6,y+.8,fz-dz*.6)


def _light_surface_components(position, block_names, solid_cubes, translucent_cubes):
    x, y, z = position
    def is_open_air(point):
        return (
            block_names.get(point) != 'lava'
            and point not in solid_cubes
            and point not in translucent_cubes
        )

    local_space = {
        point
        for point in itertools.product(
            range(x - 2, x + 3),
            range(y - 2, y + 3),
            range(z - 2, z + 3),
        )
        if is_open_air(point)
    }
    remaining = set(local_space)
    component_by_point = {}
    components = []
    while remaining:
        pending = [min(remaining)]
        component = set()
        while pending:
            point = pending.pop()
            if point in component:
                continue
            component.add(point)
            for direction in LIGHT_FACE_DIRECTIONS:
                neighbor = tuple(point[i] + direction[i] for i in range(3))
                if neighbor in local_space and neighbor not in component:
                    pending.append(neighbor)
        component_index = len(components)
        for point in component:
            component_by_point[point] = component_index
        components.append([])
        remaining.difference_update(component)

    for direction in LIGHT_FACE_DIRECTIONS:
        surface = tuple(position[i] + direction[i] for i in range(3))
        glass_steps = 0
        if surface in translucent_cubes:
            glass_steps = 1
            surface = tuple(surface[i] + direction[i] for i in range(3))
        component_index = component_by_point.get(surface)
        if component_index is not None:
            components[component_index].append(
                (direction, surface, glass_steps)
            )
    return [component for component in components if component]


def minecraft_torch_lights(blocks):
    settings = {
        'torch': ('255 224 176 70', 520, 170),
        'soul_torch': ('128 178 255 45', 480, 160),
        'redstone_torch': ('255 80 40 30', 420, 140),
    }
    lights = []
    for x, y, z, state in blocks:
        name = state['Name'].split(':')[-1]
        texture = TORCH_BLOCK_TEXTURES.get(name)
        if texture not in settings:
            continue
        props = state.get('Properties', {})
        if texture == 'redstone_torch' and props.get('lit', 'true') == 'false':
            continue
        color, zero_distance, half_distance = settings[texture]
        if is_wall_torch(name):
            dx, dz = {
                'east': (1, 0),
                'south': (0, 1),
                'west': (-1, 0),
                'north': (0, -1),
            }.get(props.get('facing', 'north'), (0, -1))
            origin = (x + .5 + dx * .2, y + .8, z + .5 + dz * .2)
            normal = (dx, 0, dz)
        else:
            origin = (x + .5, y + .65, z + .5)
            normal = (0, 1, 0)
        surface = tuple(
            point + direction
            for point, direction in zip((x, y, z), normal)
        )
        axis = next(index for index, value in enumerate(normal) if value)
        lights.append(WorldLightSource(
            origin,
            color,
            zero_distance,
            half_distance,
            (x, y, z),
            surface,
            axis,
            2,
            normal,
        ))
    return lights


def minecraft_emissive_block_lights(blocks, solid_cubes=(), translucent_cubes=()):
    settings = {
        'glowstone': ('255 220 160 70', 520, 170),
        'lava': ('255 128 48 55', 520, 170),
    }
    block_names = {
        (x, y, z): state['Name'].split(':')[-1]
        for x, y, z, state in blocks
    }
    solid_cubes = set(solid_cubes)
    translucent_cubes = set(translucent_cubes)
    lights = []
    for x, y, z, state in blocks:
        name = state['Name'].split(':')[-1]
        setting = settings.get(name)
        if setting is None:
            continue
        color, zero_distance, half_distance = setting
        height = fluid_height(state) if name == 'lava' else 1.0
        tangent_counts = [0, 0, 0]
        for direction in LIGHT_FACE_DIRECTIONS:
            neighbor = tuple(
                position + step
                for position, step in zip((x, y, z), direction)
            )
            if block_names.get(neighbor) == name:
                for axis in range(3):
                    if direction[axis] == 0:
                        tangent_counts[axis] += 1
        for faces in _light_surface_components(
            (x, y, z),
            block_names,
            solid_cubes,
            translucent_cubes,
        ):
            direction, surface, glass_steps = min(
                faces,
                key=lambda face: (
                    face[2],
                    -tangent_counts[next(
                        axis for axis, value in enumerate(face[0]) if value
                    )],
                    LIGHT_FACE_DIRECTIONS.index(face[0]),
                ),
            )
            light_offset = .55 + glass_steps
            origin = (
                x + .5 + direction[0] * light_offset,
                y + height / 2 + direction[1] * light_offset,
                z + .5 + direction[2] * light_offset,
            )
            axis = next(index for index, value in enumerate(direction) if value)
            lights.append(WorldLightSource(
                origin,
                color,
                zero_distance,
                half_distance,
                (x, y, z),
                surface,
                axis,
                0 if name == 'lava' else 1,
                direction,
            ))
    return lights


def _light_surface_normal_sign(light):
    normal = light.surface_normal[light.surface_axis]
    if not normal:
        normal = (
            light.surface_position[light.surface_axis]
            - light.block_position[light.surface_axis]
        )
    return 1 if normal > 0 else -1 if normal < 0 else 0


def prune_redundant_surface_lights(lights):
    lights = list(lights)
    if not lights or not all(
        isinstance(light, WorldLightSource) for light in lights
    ):
        return lights

    by_surface = {}
    retained = []
    tangent_offsets = tuple(itertools.product((-1, 0, 1), repeat=2))
    for light in sorted(
        lights,
        key=lambda item: (
            item.priority,
            item.block_position,
            item.surface_axis,
            _light_surface_normal_sign(item),
            item.surface_position,
            item.origin,
        ),
    ):
        axis = light.surface_axis
        normal_sign = _light_surface_normal_sign(light)
        key = (axis, normal_sign, light.surface_position[axis])
        tangent_position = tuple(
            light.block_position[index]
            for index in range(3)
            if index != axis
        )
        occupied = by_surface.setdefault(key, set())
        if any(
            (tangent_position[0] + dx, tangent_position[1] + dz)
            in occupied
            for dx, dz in tangent_offsets
        ):
            continue
        retained.append(light)
        occupied.add(tangent_position)
    return retained


def reduce_world_light_sources(lights, maximum=MAX_WORLD_LIGHTS):
    if maximum < 1:
        raise ValueError('maximum world lights must be positive')
    lights = prune_redundant_surface_lights(lights)
    if len(lights) <= maximum:
        return lights, 1

    def grouped_at_spacing(spacing):
        grouped = {}
        for light in lights:
            origin, color, zero_distance, half_distance = light[:4]
            if isinstance(light, WorldLightSource):
                position = light.block_position
                plane = light.surface_position[light.surface_axis]
                key = (
                    math.floor(position[0] / spacing),
                    math.floor(position[1] / spacing),
                    math.floor(position[2] / spacing),
                    light.surface_axis,
                    _light_surface_normal_sign(light),
                    plane,
                    color,
                    zero_distance,
                    half_distance,
                )
            else:
                key = (
                    math.floor(origin[0] / spacing),
                    math.floor(origin[1] / spacing),
                    math.floor(origin[2] / spacing),
                    color,
                    zero_distance,
                    half_distance,
                )
            grouped.setdefault(key, light)
        return grouped

    at_one = grouped_at_spacing(1)
    if len(at_one) <= maximum:
        return list(at_one.values()), 1

    lower = 1
    upper = 2
    while len(grouped_at_spacing(upper)) > maximum:
        lower = upper
        upper *= 2
    while lower + 1 < upper:
        spacing = (lower + upper) // 2
        if len(grouped_at_spacing(spacing)) <= maximum:
            upper = spacing
        else:
            lower = spacing
    return list(grouped_at_spacing(upper).values()), upper


def load_thumbnail_image(loadscreen_path, thumbnail_path=None):
    source_path = thumbnail_path or loadscreen_path
    with Image.open(source_path) as source:
        image = source.convert('RGBA')
    if thumbnail_path is None:
        return image.resize((512,288),Image.Resampling.LANCZOS)
    if image.size != (512,288):
        raise ValueError('thumbnail must be 512x288')
    return image


_MINIMAP_BACKGROUND_COLOR = (16, 20, 26)
_MINIMAP_BASE_COLOR = (36, 36, 36)
_MINIMAP_STRUCTURE_COLOR = (137, 137, 137)
_MINIMAP_WOOD_SPECIES = (
    'oak', 'spruce', 'birch', 'jungle', 'acacia', 'dark_oak',
    'mangrove', 'cherry', 'bamboo', 'crimson', 'warped',
)
_MINIMAP_STRUCTURE_SUFFIXES = (
    '_planks', '_log', '_wood', '_stem', '_hyphae', '_bricks', '_brick',
    '_concrete', '_concrete_powder', '_terracotta', '_wool', '_carpet',
    '_glass', '_pane', '_stairs', '_slab', '_fence', '_wall', '_door',
    '_trapdoor', '_quartz', '_prismarine', '_purpur', '_copper_block',
    '_iron_block', '_gold_block', '_diamond_block', '_emerald_block',
    '_netherite_block', '_amethyst_block', '_bookshelf', '_chain', '_tiles',
)


def _minimap_surface_color(name):
    if name.endswith('_leaves') or name == 'moss_block':
        return _MINIMAP_BASE_COLOR
    if any(name.startswith(species + '_') for species in _MINIMAP_WOOD_SPECIES):
        return _MINIMAP_STRUCTURE_COLOR
    if name.startswith('stripped_') and any(
        name[9:].startswith(species + '_') for species in _MINIMAP_WOOD_SPECIES
    ):
        return _MINIMAP_STRUCTURE_COLOR
    if any(name.endswith(suffix) for suffix in _MINIMAP_STRUCTURE_SUFFIXES):
        return _MINIMAP_STRUCTURE_COLOR
    if any(
        material in name
        for material in ('brick', 'cobblestone', 'polished_', 'chiseled_')
    ):
        return _MINIMAP_STRUCTURE_COLOR
    return _MINIMAP_BASE_COLOR


def build_minimap_overview(blocks, _models, map_id, anchor, image_path, overview_path):
    """Create a two-tone top-down overview distinguishing structures from terrain."""
    columns = {}
    for x, y, z, state in blocks:
        name = state['Name'].split(':')[-1]
        if name in SKIP or is_non_colliding_block(name):
            continue
        current = columns.get((x, z))
        if current is None or y > current[0]:
            columns[x, z] = (y, state)
    if not columns:
        raise ValueError('No solid Minecraft blocks are available for the native minimap.')

    min_x = min(x for x, _ in columns)
    max_x = max(x for x, _ in columns)
    min_z = min(z for _, z in columns)
    max_z = max(z for _, z in columns)
    width = max_x - min_x + 1
    height = max_z - min_z + 1
    world_width = width * SCALE
    world_height = height * SCALE
    scale = max(world_width, world_height) / OVERVIEW_SIZE
    pixel_per_block = SCALE / scale
    map_width_px = width * pixel_per_block
    map_height_px = height * pixel_per_block
    pad_x = (OVERVIEW_SIZE - map_width_px) / 2
    pad_y = (OVERVIEW_SIZE - map_height_px) / 2
    image = Image.new('RGB', (OVERVIEW_SIZE, OVERVIEW_SIZE), _MINIMAP_BACKGROUND_COLOR)
    draw = ImageDraw.Draw(image)
    for (x, z), (level, state) in columns.items():
        name = state['Name'].split(':')[-1]
        color = _minimap_surface_color(name)
        left = pad_x + (x - min_x) * pixel_per_block
        top = pad_y + (z - min_z) * pixel_per_block
        right = pad_x + (x - min_x + 1) * pixel_per_block
        bottom = pad_y + (z - min_z + 1) * pixel_per_block
        draw.rectangle(
            (
                math.floor(left),
                math.floor(top),
                max(math.floor(left), math.ceil(right) - 1),
                max(math.floor(top), math.ceil(bottom) - 1),
            ),
            fill=color,
        )

    image_path = Path(image_path)
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(image_path)

    pos_x = (min_x - anchor[0]) * SCALE - pad_x * scale
    pos_y = -(min_z - anchor[2]) * SCALE + pad_y * scale
    overview = (
        f'"{map_id}"\n'
        '{\n'
        '    "assets"\n'
        '    {\n'
        f'        "minimap" "overviews/{map_id}"\n'
        '    }\n'
        f'    "pos_x" "{pos_x:.6f}"\n'
        f'    "pos_y" "{pos_y:.6f}"\n'
        f'    "scale" "{scale:.6f}"\n'
        '    "displayDist" "2048"\n'
        '    "threatMaxDist" "2500"\n'
        '    "threatNearDist" "500"\n'
        '    "threatFarDist" "2000"\n'
        '}\n'
    )
    overview_path = Path(overview_path)
    overview_path.parent.mkdir(parents=True, exist_ok=True)
    overview_path.write_text(overview, encoding='utf-8')
    return {
        'pos_x': pos_x,
        'pos_y': pos_y,
        'scale': scale,
    }


def build_loadscreen(out,args,level):
    """Retail loadscreen pak: one 1920x1080 single-mip BC1 texture and one _gen material."""
    if not args.loadscreen_template:
        raise ValueError('--loadscreen requires --loadscreen-template')
    if not args.loadscreen_template.with_suffix('.json').is_file() or not args.loadscreen_template.with_suffix('.uber').is_file():
        raise FileNotFoundError('Both loadscreen template .json and .uber files are required')
    assets=out/'loadscreen-assets'
    im=Image.open(args.loadscreen).convert('RGBA')
    if im.size!=LOADSCREEN_SIZE:raise ValueError('loadscreen must be 1920x1080')
    name='loadscreens/'+level+'_widescreen'
    texture='texture/'+name+'.rpak';material='material/'+name+'_gen.rpak'
    write_dds_bc1(assets/Path(texture).with_suffix('.dds'),[(*im.size,im.tobytes())])
    spec=json.loads(args.loadscreen_template.with_suffix('.json').read_text())
    spec['blendStates']=spec['blendStates']+['0x0']*(8-len(spec['blendStates']))
    spec.update(name=name);spec['$textures']={'0':texture}
    dst=assets/material;dst.parent.mkdir(parents=True,exist_ok=True)
    dst.with_suffix('.json').write_text(json.dumps(spec,indent=2))
    shutil.copyfile(args.loadscreen_template.with_suffix('.uber'),dst.with_suffix('.uber'))
    files=[{'_type':'txtr','_path':texture,'$disableStreaming':True},
           {'_type':'matl','_path':material}]
    if getattr(args,'thumbnail_method',0)==5:
        files.extend(add_lobby_thumbnail_assets(assets,args,level,True))
    manifest={'version':7,'name':level+'_loadscreen','keepDevOnly':True,'assetsDir':str(assets),
              'outputDir':str(out/'pak-build'),'compressLevel':0,'hasDynamicLibrary':False,
              'files':files}
    (out/'build-loadscreen.json').write_text(json.dumps(manifest,indent=2))
    with (out/'repak-loadscreen.log').open('wb') as log:
        subprocess.run([str(args.repak.resolve()),str(out/'build-loadscreen.json')],cwd=out,stdout=log,stderr=subprocess.STDOUT,check=True)
    return out/'pak-build'/(level+'_loadscreen.rpak')


def add_lobby_thumbnail_assets(assets,args,level,include_material):
    assets=Path(assets)
    name='loadscreens/'+level+'_lobby'
    texture='texture/'+name+'.rpak'
    thumbnail=load_thumbnail_image(args.loadscreen,getattr(args,'thumbnail',None))
    texture_path=assets/Path(texture).with_suffix('.dds')
    texture_path.parent.mkdir(parents=True,exist_ok=True)
    write_dds_bc1(texture_path,[(*thumbnail.size,thumbnail.tobytes())])
    files=[{'_type':'txtr','_path':texture,'$disableStreaming':True}]
    if include_material:
        template=getattr(args,'loadscreen_template',None)
        if not template:
            raise ValueError('A loadscreen material template is required for a lobby material.')
        if not template.with_suffix('.json').is_file() or not template.with_suffix('.uber').is_file():
            raise FileNotFoundError('Both loadscreen template .json and .uber files are required')
        material='material/'+name+'_gen.rpak'
        spec=json.loads(template.with_suffix('.json').read_text())
        spec['blendStates']=spec['blendStates']+['0x0']*(8-len(spec['blendStates']))
        spec.update(name=name,width=thumbnail.width,height=thumbnail.height)
        spec['$textures']={'0':texture}
        material_path=assets/Path(material)
        material_path.parent.mkdir(parents=True,exist_ok=True)
        material_path.with_suffix('.json').write_text(json.dumps(spec,indent=2))
        shutil.copyfile(template.with_suffix('.uber'),material_path.with_suffix('.uber'))
        files.append({'_type':'matl','_path':material})
    files.append({
        '_type':'uimg',
        '_path':f'rui/atlas/mc2ns/{level}_lobby',
        'atlas':texture,
        'images':[{
            'path':name,
            'width':thumbnail.width,
            'height':thumbnail.height,
            'posX':0,
            'posY':0,
        }],
    })
    return files


def build_lobby_thumbnail(out,args,level):
    method=getattr(args,'thumbnail_method',0)
    if method not in (1,2,3):
        raise ValueError('Standalone lobby thumbnail packages support methods 1, 2, and 3.')
    assets=out/'thumbnail-assets'
    files=add_lobby_thumbnail_assets(assets,args,level,method==2)
    manifest={'version':7,'name':level+'_lobby','keepDevOnly':True,
              'assetsDir':str(assets),'outputDir':str(out/'pak-build'),
              'compressLevel':0,'hasDynamicLibrary':False,
              'files':files}
    manifest_path=out/'build-thumbnail.json'
    manifest_path.write_text(json.dumps(manifest,indent=2))
    with (out/'repak-thumbnail.log').open('wb') as log:
        subprocess.run([str(args.repak.resolve()),str(manifest_path)],cwd=out,
                       stdout=log,stderr=subprocess.STDOUT,check=True)
    return out/'pak-build'/(level+'_lobby.rpak')


def lobby_thumbnail_registration(level,method):
    if method==0:
        return {}
    if method in (1,2):
        return {'Preload':{level+'_lobby.rpak':True}}
    if method==3:
        return {'Postload':{level+'_lobby.rpak':'common.rpak'}}
    if method in (4,5):
        return {}
    raise ValueError('The lobby thumbnail method must be between 0 and 5.')


def report_progress(percent, phase):
    print(f'MC2NS_PROGRESS:{max(0,min(100,int(percent)))}:{phase}',flush=True)


def visibility_coverage(records):
    """Check reachable refs, including byte-count truncation missed by ranges."""
    seen=set();objects=set();pending=[0]
    while pending:
        index=pending.pop()
        if index in seen:continue
        if not 0<=index<len(records[119]):raise ValueError('visibility child out of bounds')
        seen.add(index);node=records[119][index]
        children,count,first,ref=node[3],node[4],node[9],node[10]
        objects.update(r[0] for r in records[120][ref:ref+count])
        pending.extend(range(first,first+children))
    expected=set(range(records[123][0][2]))
    missing=expected-objects
    if missing:raise ValueError(f'{len(missing)} world meshes unreachable through visibility tree')
    return {'reachable_nodes':len(seen),'reachable_objects':len(objects),'expected_world_meshes':len(expected),'missing_world_meshes':0}


def bc1_block_encode(pixels):
    """Encode N 4x4 RGB blocks. Nearest-upscaled texels are mostly uniform blocks."""
    luma=pixels@np.array((.299,.587,.114))
    index=np.arange(len(pixels))
    hi=pixels[index,luma.argmax(1)].astype(np.int32);lo=pixels[index,luma.argmin(1)].astype(np.int32)
    def r565(c): return (c[...,0]>>3)<<11|(c[...,1]>>2)<<5|c[...,2]>>3
    def rgb(v): return np.stack(((v>>11&31)*255//31,(v>>5&63)*255//63,(v&31)*255//31),-1)
    c0,c1=r565(hi),r565(lo)
    swap=c0<c1;c0,c1=np.where(swap,c1,c0),np.where(swap,c0,c1)
    a,b=rgb(c0),rgb(c1)
    palette=np.stack((a,b,(2*a+b)//3,(a+2*b)//3),1)
    distance=((pixels[:,:,None,:].astype(np.int32)-palette[:,None,:,:])**2).sum(-1)
    picks=np.where(c0[:,None]==c1[:,None],0,distance.argmin(-1)).astype(np.uint32)
    bits=(picks<<(2*np.arange(16,dtype=np.uint32))).sum(1,dtype=np.uint32)
    return np.stack((c0.astype(np.uint32)|c1.astype(np.uint32)<<16,bits),1).astype('<u4').tobytes()


def bc1_level(width,height,data):
    rows=np.frombuffer(data,np.uint8).reshape(height,width,4)[...,:3]
    rows=np.pad(rows,((0,-height%4),(0,-width%4),(0,0)),'edge')
    h,w=rows.shape[:2]
    blocks=rows.reshape(h//4,4,w//4,4,3).transpose(0,2,1,3,4).reshape(-1,16,3)
    return bc1_block_encode(blocks)


def write_dds_bc1(path,levels):
    """Opaque sRGB BC1 DDS. A 256px RGBA8 mip chain costs 350 KB; UMA's 49 MB of those
    rendered only low mips in-game, so UMA's textures looked blurry."""
    width,height,_=levels[0]
    encoded=[bc1_level(*level) for level in levels]
    header=struct.pack('<4sI',b'DDS ',124)
    header+=struct.pack('<6I',0x1|0x2|0x4|0x1000|0x20000|0x80000,height,width,len(encoded[0]),0,len(levels))
    header+=bytes(44)
    header+=struct.pack('<2I4s5I',32,0x4,b'DX10',0,0,0,0,0)
    header+=struct.pack('<5I',0x1000|0x400000|0x8,0,0,0,0)
    header+=struct.pack('<5I',72,3,0,1,0)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(header+b''.join(encoded))


def bc3_level(width, height, data):
    rows = np.frombuffer(data, np.uint8).reshape(height, width, 4)
    rows = np.pad(
        rows,
        ((0, -height % 4), (0, -width % 4), (0, 0)),
        'edge',
    )
    padded_height, padded_width = rows.shape[:2]
    blocks = (
        rows.reshape(
            padded_height // 4, 4, padded_width // 4, 4, 4,
        )
        .transpose(0, 2, 1, 3, 4)
        .reshape(-1, 16, 4)
    )
    alpha = blocks[:, :, 3].astype(np.int32)
    alpha0 = alpha.max(axis=1)
    alpha1 = alpha.min(axis=1)
    palette = np.empty((len(alpha0), 8), dtype=np.int32)
    palette[:, 0] = alpha0
    palette[:, 1] = alpha1
    eight_alpha_values = alpha0 > alpha1
    palette[eight_alpha_values, 2] = (
        6 * alpha0[eight_alpha_values] + alpha1[eight_alpha_values]
    ) // 7
    palette[eight_alpha_values, 3] = (
        5 * alpha0[eight_alpha_values] + 2 * alpha1[eight_alpha_values]
    ) // 7
    palette[eight_alpha_values, 4] = (
        4 * alpha0[eight_alpha_values] + 3 * alpha1[eight_alpha_values]
    ) // 7
    palette[eight_alpha_values, 5] = (
        3 * alpha0[eight_alpha_values] + 4 * alpha1[eight_alpha_values]
    ) // 7
    palette[eight_alpha_values, 6] = (
        2 * alpha0[eight_alpha_values] + 5 * alpha1[eight_alpha_values]
    ) // 7
    palette[eight_alpha_values, 7] = (
        alpha0[eight_alpha_values] + 6 * alpha1[eight_alpha_values]
    ) // 7
    six_alpha_values = ~eight_alpha_values
    palette[six_alpha_values, 2] = (
        4 * alpha0[six_alpha_values] + alpha1[six_alpha_values]
    ) // 5
    palette[six_alpha_values, 3] = (
        3 * alpha0[six_alpha_values] + 2 * alpha1[six_alpha_values]
    ) // 5
    palette[six_alpha_values, 4] = (
        2 * alpha0[six_alpha_values] + 3 * alpha1[six_alpha_values]
    ) // 5
    palette[six_alpha_values, 5] = (
        alpha0[six_alpha_values] + 4 * alpha1[six_alpha_values]
    ) // 5
    palette[six_alpha_values, 6] = 0
    palette[six_alpha_values, 7] = 255
    alpha_indices = np.abs(
        alpha[:, :, None] - palette[:, None, :]
    ).argmin(axis=2).astype(np.uint64)
    alpha_bit_offsets = np.arange(16, dtype=np.uint64) * 3
    alpha_bits = np.sum(
        alpha_indices << alpha_bit_offsets[None, :],
        axis=1,
        dtype=np.uint64,
    )
    alpha_encoded = bytearray()
    for first, second, bits in zip(alpha0, alpha1, alpha_bits):
        alpha_encoded.extend((int(first), int(second)))
        alpha_encoded.extend(int(bits).to_bytes(6, 'little'))
    alpha_blocks = np.frombuffer(alpha_encoded, dtype=np.uint8).reshape(-1, 8)
    color_blocks = np.frombuffer(
        bc1_block_encode(blocks[:, :, :3]),
        dtype=np.uint8,
    ).reshape(-1, 8)
    encoded = np.empty((len(alpha_blocks), 16), dtype=np.uint8)
    encoded[:, :8] = alpha_blocks
    encoded[:, 8:] = color_blocks
    return encoded.tobytes()


def write_dds_bc3(path, levels):
    """Write sRGB BC3 DDS mip levels with interpolated alpha."""
    width, height, _ = levels[0]
    encoded = [bc3_level(*level) for level in levels]
    header = struct.pack('<4sI', b'DDS ', 124)
    header += struct.pack(
        '<6I',
        0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000,
        height,
        width,
        len(encoded[0]),
        0,
        len(levels),
    )
    header += bytes(44)
    header += struct.pack('<2I4s5I', 32, 0x4, b'DX10', 0, 0, 0, 0, 0)
    header += struct.pack('<5I', 0x1000 | 0x400000 | 0x8, 0, 0, 0, 0)
    header += struct.pack('<5I', 78, 3, 0, 1, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + b''.join(encoded))


def lava_fire_atlas_image(source_path=None):
    source_path = source_path or (
        Path(__file__).resolve().parents[2]
        / 'assets'
        / 'lava_fire'
        / 'fire-red-64.png'
    )
    with Image.open(source_path) as source:
        sprite_sheet = source.convert('RGBA')
    expected_size = (
        LAVA_FIRE_FRAME_WIDTH * LAVA_FIRE_FRAME_COUNT,
        LAVA_FIRE_FRAME_HEIGHT,
    )
    if sprite_sheet.size != expected_size:
        raise ValueError(
            f'lava fire sprite sheet must be {expected_size[0]}x{expected_size[1]}'
        )
    atlas = Image.new(
        'RGBA',
        (expected_size[0], LAVA_FIRE_PADDED_FRAME_HEIGHT),
        (0, 0, 0, 0),
    )
    atlas.paste(sprite_sheet, (0, 0))
    return atlas


def add_lava_fire_assets(assets, level):
    assets = Path(assets)
    texture = f'texture/cartography/{level}_lava_fire.rpak'
    atlas = lava_fire_atlas_image()
    write_dds_bc3(
        assets / Path(texture).with_suffix('.dds'),
        [(*atlas.size, atlas.tobytes())],
    )
    return [
        {'_type': 'txtr', '_path': texture, '$disableStreaming': True},
        {
            '_type': 'uimg',
            '_path': f'rui/atlas/mc2ns/{level}_lava_fire',
            'atlas': texture,
            'images': [
                {
                    'path': f'cartography/{level}_lava_fire_{frame:02d}',
                    'width': LAVA_FIRE_FRAME_WIDTH,
                    'height': LAVA_FIRE_PADDED_FRAME_HEIGHT,
                    'posX': frame * LAVA_FIRE_FRAME_WIDTH,
                    'posY': 0,
                }
                for frame in range(LAVA_FIRE_FRAME_COUNT)
            ],
        },
    ]


def block_texture(models,name):
    """A block texture as RGBA, tinted like the game; animated strips keep frame one."""
    if name=='redstone_wire':
        return Image.new('RGBA',(16,16),(235,42,32,255))
    try: im=Image.open(io.BytesIO(models.texture_bytes('assets/minecraft/textures/block/'+name+'.png'))).convert('RGBA')
    except KeyError: raise ValueError('missing block texture '+name)
    if im.height>im.width: im=im.crop((0,0,im.width,im.width))
    if name.endswith('_leaves') and not name.startswith(('cherry','azalea','flowering_azalea')):
        im=ImageChops.multiply(im,Image.new('RGBA',im.size,(115,165,80,255)))
    if name in ('grass_block_top','grass_block_side_overlay'):
        im=ImageChops.multiply(im,Image.new('RGBA',im.size,(135,185,90,255)))
    if name==WATER:
        im=ImageChops.multiply(im,Image.new('RGBA',im.size,(63,118,228,255)));im.putalpha(176)
    if name.startswith('redstone_dust_'):
        im=ImageChops.multiply(im,Image.new('RGBA',im.size,(255,48,38,255)))
    return im


def is_glass_texture(name):
    return (
        name == 'glass'
        or name in {'glass_pane_top', 'glass_pane_side'}
        or name.endswith(('_glass', '_glass_pane_top', '_glass_pane_side'))
    )


def adjust_glass_opacity(name, image):
    if not is_glass_texture(name):
        return image
    pixels = np.asarray(image.convert('RGBA')).copy()
    alpha = pixels[:, :, 3]
    visible = alpha > 0
    # Keep stacked glass surfaces from accumulating to near-opaque alpha.
    alpha[visible] = np.clip(
        np.rint(alpha[visible].astype(np.float32) * 0.6),
        112,
        144,
    ).astype(np.uint8)
    return Image.fromarray(pixels, 'RGBA')


def torch_sprite_texture(models, texture_name, part='full'):
    path = f'assets/minecraft/textures/block/{texture_name}.png'
    try:
        image = Image.open(io.BytesIO(models.texture_bytes(path))).convert('RGBA')
    except KeyError:
        raise ValueError(f'missing torch texture {texture_name}')
    if image.height > image.width:
        image = image.crop((0, 0, image.width, image.width))
    crops = {
        'full': (7, 6, 9, 16),
        'flame': (7, 6, 9, 8),
        'stick': (7, 8, 9, 16),
    }
    try:
        crop = crops[part]
    except KeyError:
        raise ValueError(f'unknown torch texture part {part}')
    return image.crop(crop)


def surface_prop_for_texture(name):
    if name in {WATER, LAVA, 'water', 'lava'}:
        return 'slosh'
    if name == 'ice' or name.endswith('_ice'):
        return 'default'
    if 'glass' in name:
        return 'glass'
    if name == 'iron_bars' or any(
        token in name for token in (
            'iron_', 'gold_', 'copper_', 'netherite_', 'chain',
            'anvil', 'metal', 'rail',
        )
    ):
        return 'metal'
    if (
        name.startswith('_minecraft_banner_')
        or name.endswith(('_wool', '_carpet', '_banner'))
    ):
        return 'cloth'
    if any(token in name for token in ('sand', 'gravel')):
        return 'sand' if 'sand' in name else 'gravel'
    if any(token in name for token in ('dirt', 'mud', 'farmland', 'podzol')):
        return 'dirt'
    if any(token in name for token in ('grass', 'leaves', 'moss', 'fern')):
        return 'grass'
    if any(
        token in name for token in (
            'planks', 'log', 'wood', 'stem', 'hyphae', 'fence',
            'trapdoor', 'door', 'button', 'sign',
        )
    ):
        return 'wood'
    if any(
        token in name for token in (
            'stone', 'brick', 'cobble', 'obsidian', 'ore', 'terracotta',
            'quartz', 'deepslate', 'blackstone', 'prismarine',
        )
    ):
        return 'stone'
    return 'default'


def texture_kinds(models,names,args):
    """{name: 'translucent' | 'cutout'} for textures drawn see-through; needs --material-templates."""
    if not getattr(args,'material_templates',None): return {}
    kinds={}
    for name in names:
        if name.startswith('_') and name not in TORCH_SEGMENT_TEXTURES:
            continue
        image = (
            torch_sprite_texture(models, *TORCH_SEGMENT_TEXTURES[name])
            if name in TORCH_SEGMENT_TEXTURES
            else block_texture(models, name)
        )
        if (
            name == 'iron_bars'
            and (np.asarray(image.getchannel('A')) < 128).any()
        ):
            kind = 'cutout'
        else:
            kind='translucent' if name==WATER else see_through_kind(name,image,args.cutout_leaves)
        if kind: kinds[name]=kind
    return kinds


def materials(models, names, out, args, prefix, kinds={}, lava_fire_level=None):
    assets = out/'assets'; files=[]; substitutions={}
    if lava_fire_level:
        files.extend(add_lava_fire_assets(assets, lava_fire_level))

    def tx(name, levels, srgb, compress=False):
        path='texture/minecraft_ports/'+args.name+'/'+name+'.rpak'
        if compress: write_dds_bc1(assets/Path(path).with_suffix('.dds'),levels)
        else: write_dds(assets/Path(path).with_suffix('.dds'),levels,srgb)
        files.append({'_type':'txtr','_path':path,'$disableStreaming':True}); return path
    overview_image=getattr(args,'overview_image',None)
    if overview_image is not None:
        map_id=args.map_id
        overview_texture='texture/overviews/'+map_id+'.rpak'
        with Image.open(overview_image) as source:
            overview=source.convert('RGBA')
        if overview.size!=(OVERVIEW_SIZE,OVERVIEW_SIZE):
            raise ValueError('native minimap overview must be 1024x1024')
        write_dds_bc1(
            assets/Path(overview_texture).with_suffix('.dds'),
            [(*overview.size,overview.tobytes())],
        )
        files.append({
            '_type':'txtr',
            '_path':overview_texture,
            '$disableStreaming':True,
        })
        overview_name='overviews/'+map_id
        files.append({
            '_type':'uimg',
            '_path':'rui/atlas/'+overview_name,
            'atlas':overview_texture,
            'images':[{
                'path':overview_name,
                'width':OVERVIEW_SIZE,
                'height':OVERVIEW_SIZE,
                'posX':0,
                'posY':0,
            }],
        })
    if (
        getattr(args,'thumbnail_method',0)==4
        and getattr(args,'loadscreen',None)
    ):
        files.extend(add_lobby_thumbnail_assets(assets,args,args.map_id,True))
    flats={str(i):tx(n,solid(c),False) for i,n,c in (
        (1,'_normal',(128,128,255,255)),(2,'_gloss',(18,18,18,255)),(3,'_spec',(5,5,5,255)))}
    shader=[]
    for name in sorted(names):
        surface_prop = surface_prop_for_texture(name)
        if name=='_nodraw':
            shader.append('textures/'+prefix+name+'\n{\n $compileflag nodraw\n}\n');continue
        if name==HIDDEN:
            shader.append('textures/'+prefix+name+'\n{\n $compileflag nodraw\n $contentflag nonsolid\n}\n');continue
        if name=='_clip':
            shader.append('textures/'+prefix+name+'\n{\n $compileflag nodraw\n $contentflag playerclip\n}\n');continue
        if name=='_sky': im=sky_texture()
        elif name=='_sky_void': im=sky_void_texture()
        elif name in BANNER_TEXTURES:
            im=Image.new(
                'RGBA',
                (1, 1),
                BANNER_COLOR_RGB[BANNER_TEXTURES[name]],
            )
        elif name in TORCH_SEGMENT_TEXTURES:
            im=torch_sprite_texture(models,*TORCH_SEGMENT_TEXTURES[name])
        elif name.startswith('_torch'):
            im=Image.open(io.BytesIO(models.texture_bytes('assets/minecraft/textures/block/torch.png'))).convert('RGBA')
            im=im.crop((7,6,9,8) if name=='_torch_flame' else (7,8,9,16)).resize((16,16),Image.Resampling.NEAREST)
        else:
            im=block_texture(models,name)
            if name in kinds:
                substitutions[name]=kinds[name]
                if kinds[name] == 'translucent':
                    im=adjust_glass_opacity(name,im)
            elif im.getextrema()[3][0]<255:
                base=Image.new('RGBA',im.size,(105,145,100,255) if 'leaves' in name else (172,192,201,255))
                base.alpha_composite(im);im=base
                substitutions[name]='alpha composited onto opaque backing'
        if not name.startswith('_sky'):
            im=im.resize((im.width*16,im.height*16),Image.Resampling.NEAREST)
        dest=assets/('textures/'+prefix+name+'.png');dest.parent.mkdir(parents=True,exist_ok=True);im.save(dest)
        # See-through textures keep their alpha, which BC1 cannot hold.
        albedo=tx(name,mip_chain(im.width,im.height,im.tobytes()),True,name not in kinds)
        kind=kinds.get(name)
        if kind:
            def clone(key,material,textures,extra={}):
                spec=json.loads((args.material_templates/(key+'.json')).read_text())
                spec.update(name=material,width=im.width,height=im.height,surfaceProp=surface_prop,**extra);spec['$textures']=textures
                dst=assets/('material/'+material+'_wld.rpak');dst.parent.mkdir(parents=True,exist_ok=True)
                dst.with_suffix('.json').write_text(json.dumps(spec,indent=2))
                shutil.copyfile(args.material_templates/(key+'.uber'),dst.with_suffix('.uber'))
                files.append({'_type':'matl','_path':dst.relative_to(assets).as_posix()})
                return dst.relative_to(assets).as_posix()
            if kind=='translucent':
                clone('translucent_wld',prefix+name,{'0':albedo,**flats})
            else:
                # Alpha-tested depth passes, or the holes cast shadows and fill the depth prepass.
                depth={f'$depth{K}Material':clone(f'cutout_{k}_wld','depth/'+prefix+name+'_'+k,{'0':albedo})
                       for k,K in (('shadow','Shadow'),('prepass','Prepass'),('vsm','VSM'))}
                colpass=clone('cutout_colpass_wld',prefix+name+'_colpass',{'0':albedo,**flats},depth)
                clone('cutout_wld',prefix+name,{'0':albedo,**flats},{**depth,'$colpassMaterial':colpass})
        for suffix in (() if kind else ('_colpass_wld','_wld')):
            src=args.material_template.with_name(args.material_template.name+suffix)
            spec=json.loads(src.with_suffix('.json').read_text())
            spec.update(name=prefix+name+('_colpass' if suffix.startswith('_colpass') else ''),width=im.width,height=im.height,surfaceProp=surface_prop)
            spec['$textures']={'0':albedo,**flats}
            spec['$colpassMaterial']='0x0' if suffix.startswith('_colpass') else 'material/'+prefix+name+'_colpass_wld.rpak'
            dst=assets/('material/'+prefix+name+suffix+'.rpak');dst.parent.mkdir(parents=True,exist_ok=True)
            dst.with_suffix('.json').write_text(json.dumps(spec,indent=2));shutil.copyfile(src.with_suffix('.uber'),dst.with_suffix('.uber'))
            files.append({'_type':'matl','_path':dst.relative_to(assets).as_posix()})
        shader.append('textures/'+prefix+name+'\n{\n $shadertype LitBumpGeneric\n'+
                      (' $compileflag sky\n' if name.startswith('_sky') else '')+
                      {'translucent':' $compileflag trans\n','cutout':' $compileflag alphashadow\n'}.get(kinds.get(name),'')+
                      (' $contentflag nonsolid\n' if name.startswith('_torch') or name in TORCH_SEGMENT_TEXTURES or name in BANNER_TEXTURES or name in (WATER,LAVA) or ((args.terrain or args.optimized_collision) and not name.startswith('_')) else '')+'}\n')
    shaders=assets/'shaders';shaders.mkdir(parents=True);(shaders/'minecraft_ports.shader').write_text('\n'.join(shader))
    manifest={'version':7,'name':'minecraft_'+args.name,'keepDevOnly':True,'assetsDir':str(assets),
              'outputDir':str(out/'pak-build'),'compressLevel':0,'hasDynamicLibrary':False,'files':files}
    (out/'build-rpak.json').write_text(json.dumps(manifest,indent=2))
    with (out/'repak.log').open('wb') as log:
        subprocess.run([str(args.repak.resolve()),str(out/'build-rpak.json')],cwd=out,stdout=log,stderr=subprocess.STDOUT,check=True)
    (out/'material-substitutions.json').write_text(json.dumps(substitutions,indent=2))
    return RPak(out/('pak-build/minecraft_'+args.name+'.rpak'))


def _default_map_id(name):
    parts=[]
    for word in name.split('_'):
        candidate='_'.join([*parts,word])
        if len(candidate)>12:
            if not parts:
                parts.append(word[:12])
            break
        parts.append(word)
    return 'mp_'+('_'.join(parts) or 'map')


def _assemble_level_script(
    liquid_script,
    redstone_header,
    map_init_script,
    redstone_script,
    climbing_script='',
    block_physics_script='',
):
    """Keep Squirrel global declarations before all generated functions."""
    return (
        'global function CodeCallback_MapInit\n'
        + redstone_header
        + liquid_script
        + climbing_script
        + block_physics_script
        + map_init_script
        + redstone_script
    )


def interaction_script_parts(
    mechs,
    transform,
    scale,
    animate_cosmetic_movers=True,
):
    if not mechs:
        return "", "", ""
    return (
        minecraft_redstone.HEADER,
        '\n bool mc2nsInteractionsEnabled = true\n'
        ' if ( mc2nsInteractionsEnabled )\n  thread RS_Init()',
        minecraft_redstone.level_script(
            mechs,
            transform,
            scale,
            animate_cosmetic_movers=animate_cosmetic_movers,
        ),
    )


def script_mover_entity(circuit_index, tag, brushes):
    solidity = '0' if tag.startswith('i') else '2'
    return '\n'.join((
        '{',
        '"classname" "func_brush"',
        f'"script_name" "mrvn_rs_{circuit_index}_{tag}"',
        f'"solidity" "{solidity}"',
        *brushes,
        '}',
    )) + '\n'


def source_units_per_block(scale_percent):
    if (
        type(scale_percent) is not int
        or not MIN_MAP_SCALE_PERCENT
        <= scale_percent
        <= MAX_MAP_SCALE_PERCENT
    ):
        raise ValueError(
            'map scale must be a whole percentage between '
            f'{MIN_MAP_SCALE_PERCENT} and {MAX_MAP_SCALE_PERCENT}'
        )
    scaled_units = (
        SOURCE_UNITS_PER_BLOCK_AT_100_PERCENT * scale_percent / 100
    )
    return int(scaled_units) if scaled_units.is_integer() else scaled_units


def build(args):
    global SCALE
    scale_percent = getattr(
        args, 'map_scale_percent', DEFAULT_MAP_SCALE_PERCENT
    )
    SCALE = source_units_per_block(scale_percent)
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    args=resolve_settings(args)
    report_progress(1,'Selecting the Minecraft build')
    blocks=json.loads(args.blocks.read_text()) if args.blocks else select_world(args.world,args.bounds)
    report_progress(8,'Reading selected blocks')
    if args.fill_floor_notches:
        filled=fill_floor_notches(blocks,args.anchor[1]);blocks+=filled
        print(f'filled {len(filled)} missing floor columns',flush=True)
    (out/'selected-blocks.json').write_text(json.dumps(blocks))
    models=Models(args.jar, args.texture_pack)
    level=args.map_id
    args.overview_image=out/'native-minimap.png'
    prefix=ASSET_ROOT+args.name+'/'
    cubes={}; small=[]; panes=[]; counts=Counter(); names={'_sky','_sky_void','_nodraw'}
    anchor=tuple(args.anchor)
    invisible=[tuple(rule.split(':')) for rule in ['barrier',*(args.invisible_block or [])]]
    clip_cells={}
    def transform(p): return ((p[0]-anchor[0])*SCALE,-(p[2]-anchor[2])*SCALE,(p[1]-anchor[1])*SCALE)
    routes=zipline_routes(blocks) if args.iron_bar_ziplines else []
    # Doors and trapdoors are interactive by default; other redstone parts are optional.
    if args.no_interactions:
        mechs,moving=[],set()
    else:
        mechs,moving=minecraft_redstone.mechanisms(blocks,include_redstone=args.redstone)
    staticize_interaction_visuals = (
        fit_interaction_model_budget(mechs, moving) if mechs else False
    )
    redstone_header, redstone_thread, redstone_script = (
        interaction_script_parts(
            mechs,
            transform,
            SCALE,
            animate_cosmetic_movers=not staticize_interaction_visuals,
        )
    )
    if staticize_interaction_visuals:
        print(
            'BSP model budget exceeded; keeping button, lever, pressure-plate, '
            'and redstone-wire visuals static while preserving circuit inputs '
            'and moving outputs.',
            flush=True,
        )
    mover_shapes={}
    non_colliding_shapes=set()
    block_progress_step=max(1,len(blocks)//16)
    for block_index,(x,y,z,state) in enumerate(blocks):
        if block_index%block_progress_step==0:
            report_progress(
                8+int(24*block_index/max(1,len(blocks))),
                'Converting block shapes',
            )
        name=state['Name'].split(':')[-1];counts[name]+=1
        # Barrier blocks, and glass the author used as a roof, keep blocking pilots unseen.
        if any(rule[0]==name and y>=int((*rule,0)[1]) for rule in invisible):
            clip_cells[x,y,z]=('_clip',)*6;continue
        if name in SKIP or (routes and name=='iron_bars'): continue
        shape_state=state
        if (x,y,z) in moving and (name.endswith('_door') or name.endswith('_trapdoor') or name.endswith('_fence_gate')):
            shape_state={**state,'Properties':{**state.get('Properties',{}),'open':'false'}}
        elif (x,y,z) in moving and (name.endswith('_button') or name == 'lever' or name.endswith('_pressure_plate')):
            shape_state={**state,'Properties':{**state.get('Properties',{}),'powered':'false'}}
        shapes=models.shapes(json.dumps(shape_state,sort_keys=True))
        if (x,y,z) in moving:
            mover_shapes[x,y,z]=[(tuple(v+a/16 for v,a in zip((x,y,z),lo)),tuple(v+b/16 for v,b in zip((x,y,z),hi)),mat) for lo,hi,mat in shapes]
            for _,_,mat in shapes: names.update(mat)
            continue
        for lo,hi,mat in shapes:
            names.update(mat)
            if lo==(0,0,0) and hi==(16,16,16) and len(shapes)==1 and not is_non_colliding_block(name): cubes[x,y,z]=mat
            else:
                shape=(
                    tuple(v+a/16 for v,a in zip((x,y,z),lo)),
                    tuple(v+b/16 for v,b in zip((x,y,z),hi)),
                    mat,
                )
                (panes if is_pane(name) else small).append(shape)
                if is_non_colliding_block(name):
                    non_colliding_shapes.add(shape)
    report_progress(34,'Checking map materials and safe spawn areas')
    if panes:
        joined=join_panes(panes,cubes);small+=joined
        print(f'panes: {len(panes)} parts joined into {len(joined)}',flush=True)
    water_slabs,water_kills=water_bodies(blocks)
    lava_slabs,_=fluid_bodies(blocks,('lava',),LAVA)
    water_contact_boxes=fluid_volume_boxes(
        blocks,('water','bubble_column'),include_waterlogged=True
    )
    water_move_boxes=fluid_volume_boxes(
        blocks,('water','bubble_column'),include_waterlogged=True,
        min_height=FLUID_MOVE_HEIGHT,
    )
    lava_contact_boxes=fluid_volume_boxes(blocks,('lava',))
    lava_fire_enabled = bool(lava_contact_boxes)
    lava_move_boxes=fluid_volume_boxes(
        blocks,('lava',),min_height=FLUID_MOVE_HEIGHT
    )
    if water_slabs:
        names.update((WATER,HIDDEN))
        print(f'water: {len(water_slabs)} surface brushes, {len(water_kills)} kill volumes',flush=True)
    if lava_slabs:
        names.update((LAVA,HIDDEN))
        print(f'lava: {len(lava_slabs)} surface brushes',flush=True)
    kinds=texture_kinds(models,names,args)
    if kinds: print('see-through textures: '+', '.join(f'{n} ({k})' for n,k in sorted(kinds.items())),flush=True)
    if args.optimized_collision and not args.terrain:
        clear={p for p,m in cubes.items() if any(f in kinds for f in m)}
        enclosed = {
            (x,y,z)
            for (x,y,z) in cubes
            if (x,y,z) not in clear
            and all(
                (x+dx,y+dy,z+dz) in cubes
                and (x+dx,y+dy,z+dz) not in clear
                for dx,dy,dz in STEPS.values()
            )
        }
        print(
            f'optimized render: {len(enclosed)} enclosed cubes excluded from rendering',
            flush=True
        )
    if args.terrain:
        see_through={(x,y,z) for x,y,z,s in blocks if any(t in s['Name'] for t in SEE_THROUGH)}
        clear={p for p,m in cubes.items() if any(f in kinds for f in m)}
        filled=bury_terrain(cubes,see_through,args.bounds,clear)
        print(f'terrain: filled {len(filled)} sealed cave cells',flush=True)
        names.add(HIDDEN)
    # Progressive spawn detection: preserve safety checks.
    occupied={(x,y,z):s for x,y,z,s in blocks if s['Name'].split(':')[-1] not in SKIP or (x,y,z) in clip_cells}
    sky_y=max(p[1] for p in occupied)
    spawn_targets=args.spawns
    middle=tuple((a+b)/2 for a,b in zip(*spawn_targets))

    # Candidate evaluation is cached to avoid repeating expensive checks.
    spawn_pool=[]

    for (x,y,z),mat in cubes.items():
        if not is_spawn_surface_material(mat[1]):
            continue

        if any((x,y+d,z) in occupied for d in (1,2,3,4)):
            continue

        if args.spawn_open_sky and any(
            (x,top,z) in occupied for top in range(y+5,sky_y+1)
        ):
            continue

        spawn_pool.append((x,y,z))

    walkable_candidates = sorted(spawn_pool)
    titan_walkable_candidates = titan_spawn_candidates(
        walkable_candidates, occupied
    )
    print(f'spawn scan: {len(spawn_pool)} positions with clear headroom',flush=True)
    fluid_positions = _fluid_cells(
        blocks,
        ('water', 'bubble_column', 'lava'),
        include_waterlogged=True,
    )
    safe_spawn_pool = filter_spawn_candidates_near_fluids(
        spawn_pool,
        fluid_positions,
        solid_cubes=cubes,
    )
    print(
        f'spawn scan: {len(safe_spawn_pool)} positions outside fluid '
        'clearance',
        flush=True,
    )
    report_progress(39,'Finding safe spawn locations')

    candidates, spawn_scan_results = find_pilot_spawn_candidates(
        safe_spawn_pool,
        cubes,
        occupied,
        middle,
        required_count=2 * PILOT_SPAWN_SITES_PER_TEAM,
        sight_distance=SPAWN_SIGHT,
        minimum_floor_radius=0,
    )
    for label, count in spawn_scan_results:
        print(f'spawn scan: {label} = {count}', flush=True)

    if len(candidates) < 2 * PILOT_SPAWN_SITES_PER_TEAM:
        print(
            f'WARNING: only {len(candidates)} safe pilot spawn candidates '
            f'were found; {2 * PILOT_SPAWN_SITES_PER_TEAM} are preferred. '
            'Continuing map creation with the available sites.',
            flush=True,
        )

    initial_candidates, initial_scan_results = find_pilot_spawn_candidates(
        safe_spawn_pool,
        cubes,
        occupied,
        middle,
        required_count=4,
        sight_distance=None,
        minimum_floor_radius=2,
    )
    if len(initial_candidates) < 4:
        relaxed_initial_candidates, relaxed_initial_scan_results = (
            find_pilot_spawn_candidates(
                safe_spawn_pool,
                cubes,
                occupied,
                middle,
                required_count=4,
                sight_distance=None,
                minimum_floor_radius=0,
            )
        )
        if len(relaxed_initial_candidates) > len(initial_candidates):
            initial_candidates = relaxed_initial_candidates
            initial_scan_results = relaxed_initial_scan_results
    for label, count in initial_scan_results:
        print(f'dropship scan: {label} = {count}', flush=True)
    if len(initial_candidates) < 4:
        print(
            f'WARNING: only {len(initial_candidates)} safe initial spawn '
            'sites were found; continuing map creation with the available '
            'sites.',
            flush=True,
        )

    pilot_cover = pilot_cover_scores(candidates, occupied)
    initial_pilot_cover = pilot_cover_scores(initial_candidates, occupied)
    chosen = choose_pilot_spawn_sites(
        candidates,
        pilot_cover,
        spawn_targets,
        PILOT_SPAWN_SITES_PER_TEAM,
        args.pilot_spawn_seed,
    )

    if sum(map(len, chosen)) < 2 * PILOT_SPAWN_SITES_PER_TEAM:
        print(
            f'WARNING: selected {sum(map(len, chosen))} pilot spawn sites; '
            f'{2 * PILOT_SPAWN_SITES_PER_TEAM} are preferred. '
            'Continuing map creation with the available sites.',
            flush=True,
        )
    initial_pilot_count = min(
        min(map(len, chosen)),
        len(initial_candidates) // 2,
    )
    if initial_pilot_count < 2:
        print(
            'WARNING: fewer than two initial spawn sites per team are '
            'available; continuing without blocking map creation.',
            flush=True,
        )
    evacuation_candidates = find_evacuation_candidates(
        candidates,
        cubes,
        occupied,
        SCALE,
    )
    print(
        f'evacuation scan: {len(evacuation_candidates)} landing areas with '
        '10 m clearance above and below',
        flush=True,
    )
    if not evacuation_candidates:
        print(
            'WARNING: no evacuation nodes will be generated because no '
            'landing area has the required clearance',
            flush=True,
        )
    report_progress(48,'Selecting spawn and objective sites')
    titan_candidates=titan_spawn_candidates(candidates,occupied)
    harvester_candidates=clear_sky_spawn_candidates(candidates,occupied)
    shop_candidates = sorted(
        point for point in walkable_candidates if point in occupied
    )
    roofed_shop_candidates = roofed_spawn_candidates(
        shop_candidates, occupied
    )
    titan_per_team=min(6,len(titan_candidates)//2)
    spawn_cache = {
        "candidates": [list(point) for point in candidates],
        "initial_candidates": [
            list(point) for point in initial_candidates
        ],
        "initial_pilot_cover_scores": [
            initial_pilot_cover[point] for point in initial_candidates
        ],
        "initial_pilot_count": initial_pilot_count,
        "evacuation_candidates": [
            list(point) for point in evacuation_candidates
        ],
        "harvester_candidates": [
            list(point) for point in harvester_candidates
        ],
        "shop_candidates": [list(point) for point in shop_candidates],
        "roofed_shop_candidates": [
            list(point) for point in roofed_shop_candidates
        ],
        "pilot_cover_scores": [pilot_cover[point] for point in candidates],
        "titan_candidates": [list(point) for point in titan_candidates],
        "walkable_candidates": [list(point) for point in walkable_candidates],
        "titan_walkable_candidates": [
            list(point) for point in titan_walkable_candidates
        ],
        "targets": [list(target) for target in spawn_targets],
        "anchor": list(anchor),
        "middle": list(middle),
        "scale": SCALE,
        "pilot_count": min(map(len, chosen)),
        "titan_count": titan_per_team,
        "ffa_count": FFA_SPAWN_SITE_TARGET,
    }
    titan_chosen=choose_team_spawn_sites(
        titan_candidates,spawn_targets,titan_per_team,6,
        seed=args.titan_spawn_seed,
    )
    spawn_cache["battery_candidates"] = [
        list(point)
        for point in lts_battery_candidates(
            titan_candidates, spawn_targets, titan_chosen
        )
    ]
    (out / 'spawn-candidates.json').write_text(
        json.dumps(spawn_cache, indent=2)
    )
    titan_counts=tuple(map(len,titan_chosen))
    print(f'titan spawnpoints: IMC {titan_counts[0]}/6, Militia {titan_counts[1]}/6',flush=True)
    if min(titan_counts)<6:
        print('WARNING: some Titan modes may have too few safe Titan spawnpoints',flush=True)
    modes=set(args.modes or SUPPORTED_MODES)
    mode_plan=game_mode_entity_plan(modes)
    ffa_extra_spawns=(
        best_effort_distributed_spawn_sites(
            candidates,
            FFA_SPAWN_SITE_TARGET,
            min_distance=6,
        )
        if mode_plan['ffa_spawns'] else []
    )
    print(f'FFA extra spawnpoints: {len(ffa_extra_spawns)}',flush=True)
    minecraft_torch_lights_found=minecraft_torch_lights(blocks)
    translucent_cubes = {
        point
        for point, materials_for_cube in cubes.items()
        if any(kinds.get(material) == 'translucent' for material in materials_for_cube)
    }
    minecraft_emissive_block_lights_found=minecraft_emissive_block_lights(
        blocks,
        cubes,
        translucent_cubes,
    )
    torches=torch_sites(
        cubes,occupied,[(x,y+1,z) for team in chosen for x,y,z in team]
    )
    lights=list(minecraft_torch_lights_found)
    lights.extend(minecraft_emissive_block_lights_found)
    for site in torches:
        parts,light=torch_parts(*site)
        small+=parts
        x,y,z,dx,dz=site
        normal_axis=0 if dx else 2
        lights.append(WorldLightSource(
            light,
            '255 224 176 70',
            520,
            170,
            (x,y,z),
            (x,y,z),
            normal_axis,
            3,
        ))
        names.update(parts[0][2]+parts[1][2])
    unoptimized_light_count = len(lights)
    lights, light_grid_spacing = reduce_world_light_sources(lights)
    if len(lights) < unoptimized_light_count:
        reduction_method = (
            f'a {light_grid_spacing}-block safety grid'
            if light_grid_spacing > 1
            else 'same-surface neighbor filtering'
        )
        print(
            f'world lighting: reduced {unoptimized_light_count} light sources '
            f'to {len(lights)} with {reduction_method}',
            flush=True,
        )
    names.add('_clip')
    stage_brushes,stage_materials=menu_stage(prefix,MENU_Z)
    names.update(stage_materials)
    # In terrain mode, cubes with every face hidden have nothing to draw; collision covers them.
    boxes=merge_cubes({
        p:m for p,m in cubes.items()
        if (not args.optimized_collision or args.terrain or p not in enclosed)
        and (not args.terrain or any(f!=HIDDEN for f in m))
    })+small+water_slabs+lava_slabs
    if args.terrain or args.optimized_collision or non_colliding_shapes:
        names.add(HIDDEN)
    report_progress(47,'Generating native minimap overview')
    build_minimap_overview(
        blocks,
        models,
        level,
        anchor,
        args.overview_image,
        out/'native-minimap.txt',
    )
    report_progress(55,'Generating map materials')
    pak=materials(
        models,
        names,
        out,
        args,
        prefix,
        kinds,
        lava_fire_level=level if lava_fire_enabled else None,
    )
    report_progress(62,'Assembling map geometry')
    brushes=[]; geometry=[]; render_only_contents=[]
    def textured(lo,hi,mat):
        a=transform(lo);b=transform(hi);low=tuple(min(v,w) for v,w in zip(a,b));high=tuple(max(v,w) for v,w in zip(a,b))
        lines=box_brush(low,high,'TEMP').splitlines()
        for i,m in enumerate(mat): lines[i+1]=lines[i+1].replace('TEMP',prefix+m).replace(' 0 0 0 1 1 0 0 0',' 0 0 0 0.1875 0.1875 0 0 0')
        return '\n'.join(lines),low,high
    brush_progress_step=max(1,len(boxes)//8)
    for brush_index,(lo,hi,mat) in enumerate(boxes):
        if brush_index%brush_progress_step==0:
            report_progress(
                62+int(5*brush_index/max(1,len(boxes))),
                'Building map geometry',
            )
        if args.terrain or args.optimized_collision or (lo,hi,mat) in non_colliding_shapes:
            if not (args.terrain or args.optimized_collision) and (lo,hi,mat) in non_colliding_shapes:
                render_only_contents.append(brush_index)
            mat=render_only_materials(mat)
        brush,low,high=textured(lo,hi,mat)
        brushes.append(brush);geometry.append([low,high,mat])
    # Each moving group is one func_brush with no origin key: remap writes brush
    # models in world coordinates, and the engine would add an origin again.
    movers=''
    for i,c in enumerate(mechs):
        groups=[(f'm{j}',m['cells']) for j,m in enumerate(c['moves'])]+[(f'd{j}',d['cells']) for j,d in enumerate(c['doors'])]+[(f't{j}',[t]) for j,t in enumerate(c['tnt'])]
        if not staticize_interaction_visuals:
            groups += [
                (f'i{j}',[p])
                for j,(_,p,_) in enumerate(c.get('visual_inputs',[]))
            ]
            if c.get('wire_cells'):
                groups.append(('w',c['wire_cells']))
        for tag,cells in groups:
            parts=[]
            for cell in cells:
                for lo,hi,mat in mover_shapes.get(cell,[]):
                    parts.append(textured(lo,hi,mat)[0])
                    # Textured faces may be render-only (terrain mode), so the group collides through nodraw.
                    parts.append(textured(lo,hi,('_nodraw',)*6)[0])
            if parts:
                movers+=script_mover_entity(i,tag,parts)
    if mechs:print(f'interactive mechanisms: {len(mechs)} circuits, {len(moving)} moving blocks',flush=True)
    if args.terrain or args.optimized_collision:
        # Collision brushes are indexed with 16 bits. Textured brushes only render here;
        # what collides is the same space merged by occupancy alone, which takes far fewer.
        if args.optimized_collision and not args.terrain:
            original_collision = merge_cubes({
                p:('_nodraw',)*6 for p in cubes
            })
            reduced_collision = merge_cubes({
                p:('_nodraw',)*6 for p in cubes if p not in enclosed
            })
            print(
                f'COLLISION TEST: original={len(original_collision)}, '
                f'without_enclosed={len(reduced_collision)}, '
                f'removed_blocks={len(enclosed)}',
                flush=True
            )
        solid=collision_brushes(cubes,small,non_colliding_shapes)
        if args.optimized_collision and not args.terrain:
            print(f'optimized collision: {len(cubes)} full cubes merged into {len(solid)} collision shapes',flush=True)
        for a,b,_ in solid:
            a=transform(a);b=transform(b)
            brushes.append(box_brush(tuple(min(v,w) for v,w in zip(a,b)),tuple(max(v,w) for v,w in zip(a,b)),prefix+'_nodraw'))
        print(f'terrain: {len(boxes)} render brushes, {len(solid)} collision brushes',flush=True)
    lo=tuple(min(b[0][i] for b in geometry) for i in range(3));hi=tuple(max(b[1][i] for b in geometry) for i in range(3))
    # Sky dome around the build. The level script kills pilots before they reach its floor.
    sky_centre=((lo[0]+hi[0])//2,(lo[1]+hi[1])//2);sky_base=lo[2]-2000
    brushes+=sky_dome(prefix+'_sky',prefix+'_sky_void',sky_centre,SKY_RADIUS,sky_base)
    brushes+=stage_brushes
    kill_z=args.kill_z if args.kill_z is not None else lo[2]-768
    for a,b,_ in merge_cubes(clip_cells):
        a=transform(a);b=transform(b)
        brushes.append(box_brush(tuple(min(v,w) for v,w in zip(a,b)),tuple(max(v,w) for v,w in zip(a,b)),prefix+'_clip'))
    def world_entity(cluster):
        return '\n'.join(['{','"classname" "worldspawn"','"skyname" "sky_day01_01"',
            '"_lightmapscale" "16"',f'"_remap_luxelsize" "{args.luxel_size}"',
            '"_remap_lightmap_by_material" "1"',
            f'"_remap_lightmap_pagesize" "{LIGHTMAP_PAGE_SIZE}"',
            '"_bouncescale" "0"','"_skyocclusion" "1"','"_skysamples" "128"','"_skyfixedpattern" "1"',
            f'"_meshcluster" "{cluster}"',*(['"_viewportals" "1"'] if args.view_portals else []),
            *[f'"_remap_contents_{i}" "0"' for i in render_only_contents],*brushes,'}'])+'\n'
    text=''
    text+=map_boundary_desertion_trigger(
        lo,hi,min(kill_z,lo[2])-128,hi[2]+DESERTION_HEADROOM,
        sky_centre,SKY_RADIUS,DESERTION_CLEARANCE,
    )
    text+=entity(
        classname='light_environment',
        origin='0 0 1024',
        angles=f'0 {args.environment_azimuth:g} 0',
        pitch=f'{args.environment_pitch:g}',
        _light=' '.join(map(str,args.environment_light)),
        _ambient=' '.join(map(str,args.environment_ambient)),
        lightEnvironmentIndex='*0',
        shadows=str(args.environment_shadows),
    )
    if water_contact_boxes:
        text += underwater_fog_controller()
    text+=entity(classname='mrvn_mp_menu',origin=f'0 0 {MENU_Z}',angles='0 -90 0',lightEnvironmentIndex='1')
    for light in lights:
        origin,color,zero_distance,half_distance=light[:4]
        # Static lights are baked and do not consume realtime light slots.
        text+=entity(
            classname='light',
            origin=' '.join(f'{v:g}' for v in transform(origin)),
            _light=color,
            realtime='0',
            _zero_percent_distance=str(zero_distance),
            _fifty_percent_distance=str(half_distance),
        )
    for i,(start,end) in enumerate(routes):
        # The far end comes first and carries the name, as in retail.
        text+=entity(**ROPE_KEYS,classname='move_rope',origin=' '.join(f'{v:g}' for v in transform(end)),targetname=f'zipline_{i}')
        text+=entity(**ROPE_KEYS,classname='move_rope',origin=' '.join(f'{v:g}' for v in transform(start)),NextKey=f'zipline_{i}')
    spawninfo=[];titan_spawninfo=[];ffa_spawninfo=[]
    if mode_plan['pilot_spawns']:
        for team,sites in zip((2,3),chosen):
            for x,y,z in sites:
                p=transform((x+.5,y+1,z+.5));p=(p[0],p[1],p[2]+2)
                # Blocks use +Z south and the map flips it, hence the negated Z difference.
                yaw=math.degrees(math.atan2(-(middle[1]-z-.5),middle[0]-x-.5))
                spawninfo.append({'team':team,'origin':p,'yaw':round(yaw)})
                for cls in ('info_spawnpoint_human','info_spawnpoint_human_start'):
                    filters={}
                    if 'ctf' in modes: filters['gamemode_ctf']='0'
                    if 'ctf_comp' in modes: filters['gamemode_ctf_comp']='0'
                    if 'cp' in modes: filters['gamemode_cp']='0'
                    filters['gamemode_ffa']='0'
                    for mode in FFA_SPAWN_MODES - {'ffa'}:
                        filters[f'gamemode_{mode}']='0'
                    text+=entity(classname=cls,origin=' '.join(f'{v:g}' for v in p),angles=f'0 {round(yaw)} 0',teamnum=str(team),**filters)
    for i,(x,y,z) in enumerate(ffa_extra_spawns):
        p=transform((x+.5,y+1,z+.5));p=(p[0],p[1],p[2]+2)
        yaw=math.degrees(math.atan2(-(middle[1]-z-.5),middle[0]-x-.5))
        ffa_spawninfo.append({'origin':p,'yaw':round(yaw)})
        ffa_filters = {
            'gamemode_ffa': '1' if 'ffa' in modes else '0',
            'gamemode_tdm': '0',
            'gamemode_lts': '0',
            **{
                f'gamemode_{mode}': '1' if mode in modes else '0'
                for mode in FFA_SPAWN_MODES - {'ffa'}
            },
        }
        for classname, targetname in (
            ('info_spawnpoint_human', f'mrvn_ffa_spawn_{i}'),
            ('info_spawnpoint_human_start', f'mrvn_ffa_start_{i}'),
        ):
            text+=entity(
                classname=classname,
                origin=' '.join(f'{v:g}' for v in p),
                angles=f'0 {round(yaw)} 0',
                teamnum='-1',
                targetname=targetname,
                **ffa_filters,
            )
    if mode_plan['titan_spawns']:
        for team,sites in zip((2,3),titan_chosen):
            for x,y,z in sites:
                p=transform((x+.5,y+1,z+.5));p=(p[0],p[1],p[2]+2)
                yaw=math.degrees(math.atan2(-(middle[1]-z-.5),middle[0]-x-.5))
                titan_spawninfo.append({'team':team,'origin':p,'yaw':round(yaw)})
                for cls in ('info_spawnpoint_titan','info_spawnpoint_titan_start'):
                    text+=entity(
                        classname=cls,
                        origin=' '.join(f'{v:g}' for v in p),
                        angles=f'0 {round(yaw)} 0',
                        teamnum=str(team),
                        gamemode_tffa='0',
                        **{
                            f'gamemode_{mode}': (
                                '1'
                                if mode in modes or (
                                    mode == 'lts' and 'alts' in modes
                                )
                                else '0'
                            )
                            for mode in TITAN_BRAWL_MODES | LTS_MODES
                        },
                    )
    if mode_plan['titan_ffa_spawns']:
        titan_ffa_sites = distributed_spawn_sites(
            titan_candidates,
            min(len(titan_candidates), max(1, 2 * titan_per_team)),
            min_distance=6,
            seed=args.titan_spawn_seed,
        )
        for i, (x, y, z) in enumerate(titan_ffa_sites):
            p=transform((x+.5,y+1,z+.5));p=(p[0],p[1],p[2]+2)
            yaw=math.degrees(math.atan2(-(middle[1]-z-.5),middle[0]-x-.5))
            titan_spawninfo.append({'origin':p,'yaw':round(yaw)})
            for cls in ('info_spawnpoint_titan','info_spawnpoint_titan_start'):
                text+=entity(
                    classname=cls,
                    origin=' '.join(f'{v:g}' for v in p),
                    angles=f'0 {round(yaw)} 0',
                    teamnum='-1',
                    targetname=f'mrvn_tffa_spawn_{i}',
                    gamemode_tffa='1',
                    gamemode_tdm='0',
                    gamemode_lts='0',
                    gamemode_ttdm='0',
                )
    if mode_plan['titan_brawl_intermission'] or modes & LTS_MODES:
        intermission=( (lo[0]+hi[0])/2, (lo[1]+hi[1])/2, hi[2]+384 )
        text+=entity(
            classname='info_intermission',
            origin=' '.join(f'{v:g}' for v in intermission),angles='60 0 0',
        )
    start_spawn = (
        spawninfo[0]['origin'] if spawninfo
        else titan_spawninfo[0]['origin'] if titan_spawninfo
        else transform((candidates[0][0]+.5,candidates[0][1]+1,candidates[0][2]+.5))
    )
    text+=entity(classname='info_player_start',origin=' '.join(str(v) for v in start_spawn))
    text+=movers
    kill_world=[]
    for a,b in water_kills:
        a,b=transform(a),transform(b)
        kill_world.append((tuple(min(v,w) for v,w in zip(a,b)),tuple(max(v,w) for v,w in zip(a,b))))
    def transform_fluid_boxes(boxes):
        world=[]
        for a,b in boxes:
            a,b=transform(a),transform(b)
            world.append((
                tuple(min(v,w) for v,w in zip(a,b)),
                tuple(max(v,w) for v,w in zip(a,b)),
            ))
        return world
    liquid_world_boxes=(
        transform_fluid_boxes(water_contact_boxes),
        transform_fluid_boxes(water_move_boxes),
        transform_fluid_boxes(lava_contact_boxes),
        transform_fluid_boxes(lava_move_boxes),
    )
    liquid_script=fluid_physics_script(
        *liquid_world_boxes,
        lava_burning_var=lava_fire_netvar_name(level),
    )
    climb_world_boxes=transform_fluid_boxes(climbable_block_boxes(blocks))
    climbing_script=climbing_physics_script(climb_world_boxes,SCALE*1.5)
    block_world_boxes={
        group: transform_fluid_boxes(boxes)
        for group, boxes in minecraft_block_physics_boxes(blocks).items()
    }
    block_physics_script=minecraft_block_physics_script(
        block_world_boxes,
        liquid_world_boxes[1]+liquid_world_boxes[3],
        climb_world_boxes,
        SCALE,
    )
    underwater_script=underwater_vision_script(
        liquid_world_boxes[0],
        level,
        bool(getattr(args, 'environment_fog_enabled', 0)),
    )
    path=out/(level+'.map')
    (out/'geometry.json').write_text(json.dumps(geometry))
    (out/'spawns.json').write_text(json.dumps(spawninfo,indent=2))
    (out/'titan-spawns.json').write_text(json.dumps(titan_spawninfo,indent=2))
    (out/'ffa-spawns.json').write_text(json.dumps(ffa_spawninfo,indent=2))
    print(f'{args.name}: {len(blocks)} blocks -> {len(boxes)} brushes, {len(names)} textures, {len(torches)} torches',flush=True)
    report_progress(72,'Writing map and spawn data')
    if args.geometry_only:
        print('GEOMETRY ONLY: geometry generated; Remap skipped.', flush=True)
        report_progress(100,'Geometry-only build complete')
        return
    cluster=args.mesh_cluster
    compile_attempt=0
    while True:
        path.write_text(world_entity(cluster)+text)
        report_progress(
            min(79,74+compile_attempt),
            'Compiling Titanfall 2 map geometry',
        )
        with (out/'compile.log').open('wb') as log:
            subprocess.run([str(args.remap.resolve()),'-game','titanfall2','-fs_basepath',str(out),'-bsp',str(path)],stdout=log,stderr=subprocess.STDOUT,check=True)
        meshes=len(load_records(path.with_suffix('.bsp'),inspect(path.with_suffix('.bsp')))[80])
        page_counts=re.findall(
            r'(\d+) lightmap pages',
            (out/'compile.log').read_text(errors='ignore'),
        )
        if not page_counts:
            raise ValueError('Remap did not report a lightmap page count')
        pages=int(page_counts[-1])
        print(
            f'{meshes} world meshes at cluster size {cluster}, '
            f'{pages} lightmap pages at {args.luxel_size} units per luxel',
            flush=True,
        )
        report_progress(min(83,80+compile_attempt),'Checking compiled map')
        if meshes<=VERIFIED_MESH_BUDGET and pages<=MAX_LIGHTMAP_PAGES:
            break
        if pages>MAX_LIGHTMAP_PAGES and args.luxel_size<MAX_LUXEL_SIZE:
            args.luxel_size=min(
                MAX_LUXEL_SIZE,
                max(
                    args.luxel_size+1,
                    round(args.luxel_size*math.sqrt(pages/MAX_LIGHTMAP_PAGES)*1.1),
                ),
            )
        elif cluster<MAX_MESH_CLUSTER:
            cluster*=2
        elif meshes > VERIFIED_MESH_BUDGET:
            enforce_verified_world_mesh_budget(meshes, cluster)
        elif args.luxel_size<MAX_LUXEL_SIZE:
            args.luxel_size=min(MAX_LUXEL_SIZE,args.luxel_size*2)
        else:
            raise ValueError(
                f'{meshes} meshes and {pages} lightmap pages exceed the '
                f'budgets of {MESH_BUDGET} meshes and {MAX_LIGHTMAP_PAGES} pages'
            )
        compile_attempt+=1
    report_progress(85,'Validating compiled map')
    report=validate(path.with_suffix('.bsp'));(out/'validation.json').write_text(json.dumps(report,indent=2))
    if report['issues']: raise ValueError(report['issues'])
    coverage=visibility_coverage(load_records(path.with_suffix('.bsp'),inspect(path.with_suffix('.bsp'))))
    (out/'visibility-coverage.json').write_text(json.dumps(coverage,indent=2))
    report_progress(89,'Packaging Northstar map files')
    stbsp.write(out/(level+'.stbsp'),[(n,a['guid']) for a,n in pak.materials() if not n.endswith('_colpass') and not n.startswith('depth/')],lo[:2],hi[:2])
    modname='Cartography.'+args.name.title().replace('_','');mod=out/modname;maps=mod/'mod/maps';maps.mkdir(parents=True)
    members={}
    for part in ('env','fx','script','snd','spawn'):
        p=out/(level+'_'+part+'.ent')
        if not p.exists():p.write_bytes(b'ENTITIES01\n\0')
    for p in out.glob(level+'*'):
        if p.suffix in ('.bsp','.ent','.stbsp'):
            shutil.copyfile(p,maps/p.name);members['maps/'+p.name]=p.read_bytes()
    pack_files(members,mod/'vpk','client_'+level+'.bsp.pak000')
    scripts=mod/'mod/scripts/vscripts/mp/levels';scripts.mkdir(parents=True)
    liquid_init=(
        '\n AddDamageCallback( "player", MC2NS_PreventFallDamageInFluid )'
        '\n thread MC2NS_UpdateLiquidPhysics()'
        if liquid_script else ''
    )
    climbing_init=(
        '\n thread MC2NS_UpdateClimbingPhysics()'
        if climbing_script else ''
    )
    block_physics_init=(
        '\n thread MC2NS_UpdateMinecraftBlockPhysics()'
        if block_physics_script else ''
    )
    map_init_script=('''void function CodeCallback_MapInit()
{
 if ( GAMETYPE == LAST_TITAN_STANDING )
  ClassicMP_SetCustomIntro( ClassicMP_DefaultNoIntro_Setup, ClassicMP_DefaultNoIntro_GetLength() )
 if ( GAMETYPE == SPEEDBALL && ENABLE_SPEEDBALL )
  SetupLiveFireMaps()
 LIQUID_INIT
 CLIMBING_INIT
 BLOCK_PHYSICS_INIT
 thread KillFallenPilots()REDSTONE_THREAD
}
void function KillFallenPilots()
{
 // Deep water: Titanfall 2 has no swimming, so pilots who go under die.
 array<vector> waterMins = [ WATER_MINS ]
 array<vector> waterMaxs = [ WATER_MAXS ]
 vector waterLo = WATER_LO
 vector waterHi = WATER_HI
 while ( true )
 {
  foreach ( entity player in GetPlayerArray() )
  {
   if ( !IsAlive( player ) )
    continue
   vector p = player.GetOrigin()
   bool dead = p.z < KILL_Z
   bool submerged = false
   bool nearWater = !player.IsTitan() && p.x >= waterLo.x && p.x <= waterHi.x && p.y >= waterLo.y && p.y <= waterHi.y && p.z >= waterLo.z && p.z <= waterHi.z
   for ( int i = 0; nearWater && i < waterMins.len() && !submerged; i++ )
   {
    vector a = waterMins[i]
    vector b = waterMaxs[i]
    submerged = p.x >= a.x && p.x <= b.x && p.y >= a.y && p.y <= b.y && p.z >= a.z && p.z <= b.z
   }
   DROWNING_DEATH
  }
  wait 0.1
 }
}
'''.replace('KILL_Z',f'{kill_z}.0').replace('WATER_LO',vectors([tuple(min(k[0][i] for k in kill_world) for i in range(3)) if kill_world else (0,0,0)]))
      .replace('WATER_HI',vectors([tuple(max(k[1][i] for k in kill_world) for i in range(3)) if kill_world else (-1,-1,-1)]))
      .replace('WATER_MINS',vectors(k[0] for k in kill_world)).replace('WATER_MAXS',vectors(k[1] for k in kill_world))
      .replace('DROWNING_DEATH',water_drowning_death_script())
      .replace('LIQUID_INIT',liquid_init)
      .replace('CLIMBING_INIT',climbing_init)
      .replace('BLOCK_PHYSICS_INIT',block_physics_init)
      .replace('ENABLE_SPEEDBALL','true' if 'speedball' in modes else 'false')
      .replace('REDSTONE_THREAD',redstone_thread)
    )
    level_script=_assemble_level_script(
        liquid_script,
        redstone_header,
        map_init_script,
        redstone_script,
        climbing_script,
        block_physics_script,
    )
    level_script=add_lts_map_script_support(
        level_script,
        auto_build_ain=bool(set(modes) & {
            'aitdm', 'at', 'fd_easy', 'fd_normal', 'fd_hard',
            'fd_master', 'fd_insane',
        }),
    )
    (scripts/(level+'.nut')).write_text(level_script)
    if underwater_script:
        (scripts/('cl_mc2ns_underwater_'+level+'.nut')).write_text(underwater_script)
    if lava_fire_enabled:
        (scripts/('sh_mc2ns_lava_fire_'+level+'.nut')).write_text(
            lava_fire_network_script(level)
        )
        (scripts/('cl_mc2ns_lava_fire_'+level+'.nut')).write_text(
            lava_fire_client_script(level)
        )
    paks=mod/'paks';paks.mkdir();pakname='minecraft_'+args.name+'.rpak'
    (out/'water-kill-volumes.json').write_text(json.dumps(kill_world))
    # Installed as <level>_patch.rpak, which the engine requests right after the level's pak, so it loads and unloads with the level. A Postload pak is never unloaded, but Coliseum, whose shader sets its materials use, is reloaded on every map change; the stale references crashed materialsystem_dx11 on the next map.
    shutil.copyfile(out/'pak-build'/pakname,paks/(level+'_patch.rpak'))
    aliases={level+'.rpak':'mp_coliseum.rpak'}
    # Northstar loads a mod pak named after the level's own loadscreen pak on request.
    thumbnail_method=getattr(args,'thumbnail_method',0)
    if args.loadscreen:
        report_progress(91,'Building custom loading screen and optional map thumbnail')
        shutil.copyfile(build_loadscreen(out,args,level),paks/(level+'_loadscreen.rpak'))
    else:aliases[level+'_loadscreen.rpak']='mp_coliseum_loadscreen.rpak'
    build_lobby_thumbnail_package = (
        thumbnail_method in (1, 2, 3)
        and (args.loadscreen or (thumbnail_method == 3 and args.thumbnail))
    )
    if build_lobby_thumbnail_package:
        shutil.copyfile(
            build_lobby_thumbnail(out,args,level),
            paks/(level+'_lobby.rpak'),
        )
    rpak_config={'Aliases':aliases}
    if build_lobby_thumbnail_package:
        rpak_config.update(lobby_thumbnail_registration(level,thumbnail_method))
    (paks/'rpak.json').write_text(json.dumps(rpak_config,indent=2))
    author=args.author;source=args.source_url
    # The loading screen and menus look up "#<level>"; without these the raw token shows.
    resource=mod/'mod/resource';resource.mkdir(parents=True)
    overview_resources=resource/'overviews';overview_resources.mkdir()
    shutil.copyfile(out/'native-minimap.txt',overview_resources/(level+'.txt'))
    description='Minecraft map made with Cartography and love'
    tokens={level:args.display_name,level+'_ALLCAPS':args.display_name.upper(),level+'_CLASSIC':args.display_name,
            level+'_CLASSIC_DESC':description,level+'_DESC':description}
    body=''.join(f'\t\t"{k}" "{v}"\n' for k,v in tokens.items())
    (resource/(level+'_english.txt')).write_bytes(b'\xff\xfe'+('"lang"\n{\n\t"Language" "english"\n\t"Tokens"\n\t{\n'+body+'\t}\n}\n').encode('utf-16-le'))
    death_source_scripts = minecraft_death_source_scripts(
        level,
        has_lava=lava_fire_enabled,
        has_drowning=bool(water_kills),
    )
    if death_source_scripts:
        (scripts / death_source_scripts['filename']).write_text(
            death_source_scripts['script']
        )
    scripts_config=[{
        'Path':'mp/levels/'+level+'.nut',
        'RunOn':'SERVER && MP && MAP_'+level,
    }]
    if death_source_scripts:
        scripts_config.append(death_source_scripts['config'])
    if underwater_script:
        scripts_config.append({
            'Path':'mp/levels/cl_mc2ns_underwater_'+level+'.nut',
            'RunOn':'CLIENT && MP && MAP_'+level,
            'ClientCallback':{
                'After':'MC2NS_UnderwaterViewInit_'+level,
            },
        })
    if lava_fire_enabled:
        scripts_config.extend(lava_fire_script_configs(level))
    (mod/'mod.json').write_text(json.dumps({
        'Name':modname,
        'Version':VERSION,
        'LoadPriority':200,
        'RequiredOnClient':False,
        'Description':description,
        'Localisation':['resource/'+level+'_%language%.txt'],
        'Scripts':scripts_config,
    },indent=2))
    if not getattr(args, 'no_minimap_debug_support', False):
        write_minimap_debug_support(mod, level)
    if args.no_interactions:
        interaction_note = (
            "Interactive Minecraft doors, fence gates, and redstone "
            "mechanisms are disabled."
        )
    elif staticize_interaction_visuals:
        interaction_note = (
            "Interactive doors, fence gates, and redstone circuits remain "
            "enabled. To stay under the BSP model budget, buttons, levers, "
            "pressure plates, and redstone wire remain visually static; "
            "circuit inputs and moving outputs still work."
        )
    else:
        interaction_note = (
            "Redstone wire is rendered in red and rises slightly while its "
            "circuit is active. E toggles doors, trapdoors, fence gates, and "
            "levers; buttons pulse, their controls animate, and pressure "
            "plates respond to any entity in their trigger. Only connected "
            "redstone components activate each other."
        )
    mode_summary=', '.join(MODE_NAMES[mode] for mode in SUPPORTED_MODES if mode in modes)
    mode_commands='\n'.join(
        f'`mp_gamemode {mode}; map {level}`'
        for mode in SUPPORTED_MODES if mode in modes
    )
    readme=f'''# {args.display_name}: Minecraft to Titanfall 2 test port

Original Minecraft map: {author}, {source}
Original game: Respawn Entertainment. Minecraft assets: Mojang/Microsoft.
Local conversion by MRVN-Radiant. Retain these credits with any derivative.

Extract {modname} into R2Northstar/mods. In a local Northstar session, use one
of these commands to set the game mode and load the map:
{mode_commands}

This experimental port prepares spawn and objective entities for: {mode_summary}.
The base converter does not bake navmeshes or AI; Cartography can add native
Attrition and Bounty Hunt entities and Recast navmeshes when configured.
Frontier Defense map data uses the Cartography.Utils runtime mod. It still
needs in-game verification. {interaction_note}
{SCALE:g} Source units per block ({scale_percent}% map scale). Shape boxes follow Java blockstate/model variants, including
common default properties omitted from newer palette entries. Bed geometry follows the
vanilla block models. Banners are static color-only approximations; banner patterns and
sign text are omitted. Plants and wall torches are rendered as non-colliding geometry.
Chains use narrow axis-aligned beams; other rotated subelements are approximated with
axis-aligned bounds. Minecraft torches add static baked light entities. Glass and water
use translucent materials when the material templates are available.
Animated textures use their first frame. Per-face model UV rotations and
subrectangle UVs are approximated by world-aligned {SCALE:g}-unit tiling.
The builder targets 12 pilot spawn sites per team and 24 FFA sites, relaxing
spacing as needed. Fewer safe sites produce a warning, not a blocked map build.
Runtime behavior still requires in-game verification; a successful compile is
not proof of playability.

Editable source: {level}.map and assets/ in the adjacent source ZIP.
Use this output directory as the editor/compiler basepath.
Third-party game assets are for local use; no redistribution license is granted.
'''
    (mod/'README.md').write_text(readme,encoding='utf-8')
    (out/'README.md').write_text(readme,encoding='utf-8')
    metadata={'level':level,'author':author,'source':source,'scale':SCALE,
        'map_scale_percent':scale_percent,'anchor_minecraft':anchor,
        'selected_blocks':len(blocks),'merged_full_cubes':len(cubes),'brushes':len(boxes),
        'textures':len(names),'omitted_model_types':dict(models.omitted),
        'defaulted_model_properties':dict(models.defaulted_properties),
        'approximated_rotated_types':dict(models.approximated),
        'approximated_thin_types':dict(models.thinned),'engine_verified':False,
        'input_sha256':hashlib.sha256((args.blocks or args.world).read_bytes()).hexdigest(),
        'selection_bounds_minecraft':args.bounds,'spawn_areas_minecraft':args.spawns,
        'world_meshes':meshes,'mesh_cluster':cluster,
        'torches':len(minecraft_torch_lights_found)+len(torches),
        'minecraft_torch_lights':len(minecraft_torch_lights_found),
        'minecraft_emissive_block_lights':len(minecraft_emissive_block_lights_found),
        'world_lights':len(lights),
        'world_light_grid_spacing_blocks':light_grid_spacing,
        'generated_torches':len(torches),'kill_z':kill_z,
        'modes':sorted(modes),'interactions_enabled':not args.no_interactions,
        'interaction_visuals_static':staticize_interaction_visuals,
        'pilot_spawn_seed':args.pilot_spawn_seed,'titan_spawn_seed':args.titan_spawn_seed}
    (out/'conversion.json').write_text(json.dumps(metadata,indent=2))
    with zipfile.ZipFile(out/(modname+'-'+VERSION+'.zip'),'x',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(mod.rglob('*')):
            if p.is_file():z.write(p,p.relative_to(out))
    with zipfile.ZipFile(out/(modname+'-source-'+VERSION+'.zip'),'x',zipfile.ZIP_DEFLATED) as z:
        for p in [path,out/'README.md',out/'conversion.json',*sorted((out/'assets').rglob('*.png')),*sorted((out/'assets').rglob('*.shader'))]:z.write(p,p.relative_to(out))
    report_progress(100,'Northstar map package complete')
    return metadata


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--name',required=True,type=lambda v:v if v.replace('_','').isalnum() and v.islower() else p.error('--name must be lowercase letters, digits and _'),
                   help='Asset name; the in-game map ID defaults to a short mp_ ID')
    p.add_argument('--map-id',help='Optional in-game map ID (new app maps use at most 15 characters)')
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument('--blocks',type=Path)
    source.add_argument('--world',type=Path,help='Original downloaded world ZIP')
    for name in ('jar','output','remap','repak','material-template'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--texture-pack',type=Path,help='Minecraft Java resource-pack ZIP or .mcpack; matching 26.3 assets override the vanilla JAR')
    p.add_argument('--display-name',help='Name shown in-game')
    p.add_argument('--map-scale-percent',type=int,
                   choices=range(MIN_MAP_SCALE_PERCENT,MAX_MAP_SCALE_PERCENT+1),
                   default=DEFAULT_MAP_SCALE_PERCENT,
                   help='Map scale percentage; 100 is recommended (1 block = 1 meter)')
    p.add_argument('--author');p.add_argument('--source-url')
    p.add_argument('--bounds',type=int,nargs=6,metavar=('X1','Y1','Z1','X2','Y2','Z2'),help='Minecraft block bounds; detected if unset')
    p.add_argument('--anchor',type=int,nargs=3,metavar=('X','Y','Z'),help='Map origin; Y is the main floor spawns stand on')
    p.add_argument('--spawns',type=int,nargs=4,metavar=('X1','Z1','X2','Z2'),help='Centre of each team\'s spawn area')
    p.add_argument('--kill-z',type=int,help='World Z below which pilots die; default is below the build')
    p.add_argument('--invisible-block',action='append',metavar='NAME[:MIN_Y]',help='Block type to make invisible but solid; barrier always is')
    p.add_argument('--iron-bar-ziplines',action='store_true',help='Turn iron bar lines into ziplines, for maps that use them that way')
    p.add_argument('--spawn-open-sky',action='store_true',help='Only spawn under open sky')
    p.add_argument('--fill-floor-notches',action='store_true',help='Complete the main floor where its rectangle is missing edge pieces')
    p.add_argument('--mesh-cluster',type=int,help='World units per render mesh cluster')
    p.add_argument('--luxel-size',type=int,help='World units per lightmap texel; raise it on large maps to stay within the mesh budget')
    p.add_argument('--environment-light',type=int,nargs=4,default=(255,244,228,510),
                   metavar=('R','G','B','BRIGHTNESS'))
    p.add_argument('--environment-ambient',type=int,nargs=4,default=(232,247,255,170),
                   metavar=('R','G','B','BRIGHTNESS'))
    p.add_argument('--environment-azimuth',type=float,default=135)
    p.add_argument('--environment-pitch',type=float,default=-45)
    p.add_argument('--environment-shadows',type=int,choices=(0,1),default=1)
    p.add_argument('--environment-fog-enabled',type=int,choices=(0,1),default=0)
    p.add_argument('--material-templates',type=Path,help='Directory from extract_material_templates.py: glass draws translucent, textures with holes alpha-tested')
    p.add_argument('--cutout-leaves',action='store_true',help='With --material-templates, draw leaves alpha-tested instead of on a solid backing')
    p.add_argument('--redstone',action='store_true',help='Enable scripted redstone inputs and outputs, including buttons, levers, pressure plates, pistons and TNT')
    p.add_argument('--no-interactions',action='store_true',help='Disable all interactive Minecraft blocks')
    p.add_argument('--modes',nargs='+',choices=SUPPORTED_MODES,help='Game modes to prepare; defaults to all supported modes')
    p.add_argument('--pilot-spawn-seed',type=int,help='Seed for choosing a new safe pilot spawn layout')
    p.add_argument('--titan-spawn-seed',type=int,help='Seed for choosing a new safe Titan spawn layout')
    p.add_argument('--geometry-only',action='store_true',help='Generate geometry without compiling BSP')
    p.add_argument('--optimized-collision',action='store_true',help='Experimental: merge collision independently of textures')
    p.add_argument('--terrain',action='store_true',help='Natural worlds: fill sealed caves and hide faces between blocks so buried ground merges')
    p.add_argument('--view-portals',action='store_true',help='Build visibility cells and portals (experimental culling)')
    p.add_argument('--loadscreen',type=Path,help='1920x1080 image; without it the map shows Coliseum\'s')
    p.add_argument('--no-minimap-debug-support',action='store_true',
                   help='Do not register the generated M-key overview script')
    p.add_argument('--thumbnail',type=Path,help='512x288 lobby/map-picker image; defaults to a resize of the loadscreen')
    p.add_argument('--thumbnail-method',type=int,choices=range(0,6),default=0,
                   help='Optional lobby image test: 0 disabled, 1 UIMG preload, 2 UIMG and material preload, 3 common postload, 4 map patch, 5 loadscreen pak')
    p.add_argument('--loadscreen-template',type=Path,help='Base path of a retail loadscreen _gen material .json/.uber pair')
    parsed=p.parse_args()
    if parsed.map_id and not re.fullmatch(r"mp_[a-z0-9_]{1,12}", parsed.map_id):
        p.error("--map-id must be mp_ followed by 1 to 12 lowercase letters, digits, or underscores")
    if parsed.spawns:parsed.spawns=[parsed.spawns[:2],parsed.spawns[2:]]
    print(json.dumps(build(parsed),indent=2))
