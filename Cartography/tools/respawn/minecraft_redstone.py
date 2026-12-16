"""Minecraft redstone mechanisms as Titanfall 2 script movers.

Copyright (C) 2026 MRVN-Radiant contributors. GPL-2.0-or-later.

Titanfall 2 has no redstone, so each circuit becomes a scripted approximation:

- **Circuits** follow touching redstone parts and connected wire runs; nearby,
  disconnected components do not activate each other.
- **Inputs:** buttons and levers are used with the use key while looking at them
  (buttons spring back after a second); pressure plates activate for any entity
  inside their trigger volume.
- **Outputs**, which all switch together when the circuit's state flips:
  pistons move the block in front of them (sticky pistons that are already
  extended pull their head and block back), doors and trapdoors rotate within
  their Minecraft block footprint, and TNT explodes after a short fuse. Their
  facing, hinge direction, and initial open state are retained. Standalone doors,
  trapdoors, and fence gates also work with the use key even without a circuit.
- Not reproduced: timing and logic (repeater delays, torch inversion, clocks),
  so circuits that sequence or combine inputs simply toggle everything at once;
  dispensers, lamps, and note blocks stay static.

``mechanisms`` finds them; the converter emits each moving group as a
``func_brush`` without an origin key (remap stores brush models in world
coordinates, and the engine adds the origin again) and ``level_script``
writes the Squirrel that drives them.
"""
from collections import defaultdict

PARTS = {'redstone_wire', 'repeater', 'comparator', 'redstone_torch', 'redstone_wall_torch', 'piston', 'sticky_piston',
         'piston_head', 'stone_button', 'oak_button', 'spruce_button', 'birch_button', 'polished_blackstone_button', 'lever',
         'stone_pressure_plate', 'oak_pressure_plate', 'light_weighted_pressure_plate', 'heavy_weighted_pressure_plate',
         'tnt', 'dispenser', 'redstone_lamp',
         'note_block', 'redstone_block', 'observer', 'dropper', 'tripwire_hook', 'target', 'daylight_detector'}
CONNECTORS = {'redstone_wire', 'repeater', 'comparator', 'redstone_torch',
              'redstone_wall_torch', 'redstone_block', 'observer', 'daylight_detector'}
DIRECTIONS = {'up': (0, 1, 0), 'down': (0, -1, 0), 'north': (0, 0, -1), 'south': (0, 0, 1), 'east': (1, 0, 0), 'west': (-1, 0, 0)}
# Blocks a piston cannot move, and air.
IMMOVABLE = {'air', 'cave_air', 'obsidian', 'bedrock', 'piston_head', 'water', 'lava', 'chest', 'barrier'}


def name_of(state):
    return state['Name'].split(':')[-1]


def is_button(n): return n.endswith('_button')
def is_plate(n): return n.endswith('_pressure_plate')
def is_door(n): return n.endswith('_door')
def is_trapdoor(n): return n.endswith('_trapdoor')
def is_fence_gate(n): return n.endswith('_fence_gate')


def add(p, d, k=1): return (p[0]+d[0]*k, p[1]+d[1]*k, p[2]+d[2]*k)


def is_control(n):
    return is_button(n) or n == 'lever' or is_plate(n)


def is_output(n):
    return n in ('piston', 'sticky_piston', 'tnt') or is_door(n) or is_trapdoor(n) or is_fence_gate(n)


def control_support(p, state):
    props = state.get('Properties', {})
    face = props.get('face', 'wall')
    if face == 'floor':
        return add(p, (0, -1, 0))
    if face == 'ceiling':
        return add(p, (0, 1, 0))
    facing = DIRECTIONS.get(props.get('facing', 'north'), DIRECTIONS['north'])
    return tuple(p[i] - facing[i] for i in range(3))


def parts_connected(a, b, names, states=None):
    dx, dy, dz = (b[i] - a[i] for i in range(3))
    na, nb = names[a], names[b]
    if abs(dx) + abs(dy) + abs(dz) == 1:
        if (
            states is not None and dx == dz == 0 and na == nb and is_door(na)
            and {states[a].get('Properties', {}).get('half'),
                 states[b].get('Properties', {}).get('half')} == {'lower', 'upper'}
        ):
            return True
        if na in CONNECTORS or nb in CONNECTORS:
            return True
        return (is_control(na) and is_output(nb)) or (is_output(na) and is_control(nb))
    if states is not None:
        if is_control(na) and is_output(nb):
            support = control_support(a, states[a])
            if sum(abs(support[i] - b[i]) for i in range(3)) == 1:
                return True
        if is_output(na) and is_control(nb):
            support = control_support(b, states[b])
            if sum(abs(support[i] - a[i]) for i in range(3)) == 1:
                return True
    return (
        abs(dx) + abs(dz) == 1
        and abs(dy) == 1
        and (na == 'redstone_wire' or nb == 'redstone_wire')
    )


def circuits(parts):
    """Group directly connected components and contiguous wire runs."""
    seen = set(); groups = []
    names = {p: name_of(state) for p, state in parts.items()}
    for start in sorted(parts):
        if start in seen: continue
        stack = [start]; seen.add(start); group = []
        while stack:
            q = stack.pop(); group.append(q)
            for dx, dy, dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1),
                               (1,1,0),(1,-1,0),(-1,1,0),(-1,-1,0),
                               (0,1,1),(0,-1,1),(0,1,-1),(0,-1,-1),
                               (2,0,0),(-2,0,0),(0,2,0),(0,-2,0),(0,0,2),(0,0,-2)):
                r = (q[0]+dx, q[1]+dy, q[2]+dz)
                if r in parts and r not in seen and parts_connected(q, r, names, parts):
                    seen.add(r); stack.append(r)
        groups.append(sorted(group))
    return groups


def door_mechanism(world, p, state):
    props = state.get('Properties', {})
    upper = add(p, (0, 1, 0))
    facing_name = props.get('facing', 'north')
    facing = DIRECTIONS[facing_name]
    right = (-facing[2], 0, facing[0])
    hinge_side = props.get('hinge', 'left')
    side = -1 if hinge_side == 'left' else 1
    hinge = (p[0] + 0.5, p[1], p[2] + 0.5)
    return {
        'cells': [p, upper] if upper in world and name_of(world[upper]) == name_of(state) else [p],
        'hinge': hinge,
        'turn': (0, -90 if side < 0 else 90, 0),
        'facing': facing_name,
        'hinge_side': hinge_side,
        'open': props.get('open') == 'true',
    }


def trapdoor_mechanism(p, state):
    props = state.get('Properties', {})
    facing = props.get('facing', 'north')
    top = props.get('half') == 'top'
    hinge = (p[0]+0.5, p[1]+0.5, p[2]+0.5)
    if facing == 'north':
        angle = -90 if not top else 90
        turn = (0, 0, angle)
    elif facing == 'south':
        angle = 90 if not top else -90
        turn = (0, 0, angle)
    elif facing == 'east':
        angle = 90 if not top else -90
        turn = (angle, 0, 0)
    else:
        angle = -90 if not top else 90
        turn = (angle, 0, 0)
    return {
        'cells': [p],
        'hinge': hinge,
        'turn': turn,
        'facing': facing,
        'half': 'top' if top else 'bottom',
        'open': props.get('open') == 'true',
    }


def fence_gate_mechanism(p, state):
    props = state.get('Properties', {})
    return {
        'cells': [p],
        'hinge': (p[0] + 0.5, p[1] + 0.5, p[2] + 0.5),
        'turn': (0, 90, 0),
        'facing': props.get('facing', 'north'),
        'open': props.get('open') == 'true',
    }


def mechanisms(blocks, include_redstone=True):
    """Working circuits: [{'inputs': [(kind, pos, props)], 'moves': [{'cells', 'delta'}],
    'doors': [{'cells', 'hinge', 'turn'}], 'tnt': [pos]}], plus every moving cell.

    Standalone doors, trapdoors, and fence gates are always interactive. Other
    redstone parts only participate when ``include_redstone`` is true.
    """
    world = {(x, y, z): s for x, y, z, s in blocks}
    parts = {
        p: s for p, s in world.items()
        if name_of(s) in PARTS or is_button(name_of(s)) or is_plate(name_of(s))
        or is_door(name_of(s)) or is_trapdoor(name_of(s)) or is_fence_gate(name_of(s))
    }
    if not include_redstone:
        result = []
        moving = set()
        for p, state in sorted(parts.items()):
            n = name_of(state)
            props = state.get('Properties', {})
            if is_door(n):
                if props.get('half') != 'lower':
                    continue
                door = door_mechanism(world, p, state)
            elif is_trapdoor(n):
                door = trapdoor_mechanism(p, state)
            elif is_fence_gate(n):
                door = fence_gate_mechanism(p, state)
            else:
                continue
            moving.update(door['cells'])
            result.append({
                'inputs': [('lever', p, props)],
                'visual_inputs': [],
                'moves': [],
                'doors': [door],
                'tnt': [],
                'initial': door['open'],
            })
        return result, moving

    result = []; moving = set()
    for group in circuits(parts):
        inputs = []; visual_inputs = []; moves = defaultdict(list); doors = []; tnt = []; initial = False
        wire_cells = [p for p in group if name_of(parts[p]) == 'redstone_wire']
        for p in group:
            n = name_of(parts[p]); props = parts[p].get('Properties', {})
            if is_button(n) or n == 'lever':
                item = ('button' if is_button(n) else 'lever', p, props)
                inputs.append(item); visual_inputs.append(item)
            elif is_plate(n):
                item = ('plate', p, props)
                inputs.append(item); visual_inputs.append(item)
            elif n == 'tnt': tnt.append(p)
            elif n in ('piston', 'sticky_piston'):
                d = DIRECTIONS[props.get('facing', 'up')]
                head = add(p, d); front = add(p, d, 2)
                if props.get('extended') == 'true':
                    cells = [head] if head in world and name_of(world[head]) == 'piston_head' else []
                    if n == 'sticky_piston' and front in world and name_of(world[front]) not in IMMOVABLE | PARTS:
                        cells.append(front)
                    if cells: moves[tuple(-v for v in d)] += cells
                elif head in world and name_of(world[head]) not in IMMOVABLE | PARTS:
                    moves[d].append(head)
            elif is_door(n) and props.get('half') == 'lower':
                door = door_mechanism(world, p, parts[p])
                doors.append(door)
                inputs.append(('lever', p, props))
                initial = initial or door['open']
            elif is_trapdoor(n):
                door = trapdoor_mechanism(p, parts[p])
                doors.append(door)
                inputs.append(('lever', p, props))
                initial = initial or door['open']
            elif is_fence_gate(n):
                gate = fence_gate_mechanism(p, parts[p])
                doors.append(gate)
                inputs.append(('lever', p, props))
                initial = initial or gate['open']
        if not inputs: continue
        movegroups = [{'cells': sorted(set(c)), 'delta': d} for d, c in sorted(moves.items())]
        for m in movegroups: moving.update(m['cells'])
        for d in doors: moving.update(d['cells'])
        moving.update(tnt)
        moving.update(p for _, p, _ in visual_inputs)
        moving.update(wire_cells)
        result.append({'inputs': inputs, 'visual_inputs': visual_inputs,
                       'moves': movegroups, 'doors': doors, 'tnt': sorted(tnt),
                       'wire_cells': wire_cells, 'initial': initial})
    # A cell claimed by two circuits moves with the first.
    claimed = set()
    for c in result:
        for m in c['moves']: m['cells'] = [p for p in m['cells'] if p not in claimed]; claimed.update(m['cells'])
        c['moves'] = [m for m in c['moves'] if m['cells']]
    return result, moving


def vec(p):
    return '< '+', '.join(f'{v:.1f}' for v in p)+' >'


def feedback_delta(kind, props, transform):
    face = props.get('face', 'wall')
    if kind == 'plate':
        offset = (0, 1 / 32, 0)
    elif kind == 'button':
        if face == 'floor':
            offset = (0, -1 / 16, 0)
        elif face == 'ceiling':
            offset = (0, 1 / 16, 0)
        else:
            facing = DIRECTIONS.get(props.get('facing', 'north'), DIRECTIONS['north'])
            offset = tuple(-v / 16 for v in facing)
    elif face == 'floor':
        offset = (0, 1 / 16, 0)
    elif face == 'ceiling':
        offset = (0, -1 / 16, 0)
    else:
        facing = DIRECTIONS.get(props.get('facing', 'north'), DIRECTIONS['north'])
        offset = tuple(v / 16 for v in facing)
    moved = transform(offset)
    origin = transform((0, 0, 0))
    return tuple(a - b for a, b in zip(moved, origin))


def use_target_offset(kind, props):
    if kind not in ('button', 'lever') or props.get('face', 'wall') != 'wall':
        return (0, 0, 0)
    facing = DIRECTIONS.get(props.get('facing', 'north'), DIRECTIONS['north'])
    return tuple(value * 3 / 8 for value in facing)


# Must precede every function in the level script.
HEADER = 'global function RS_SetCircuit\n'


def level_script(mechs, transform, scale, animate_cosmetic_movers=True):
    """Squirrel functions RS_Init (thread it from map init) and helpers. Movers are
    named mrvn_rs_<circuit>_<n>; transform maps block coordinates to world units."""
    lines = []
    names, deltas, pivots, turns, circuit_of, kinds, initial_open = (
        [], [], [], [], [], [], []
    )
    door_bounds = []
    for i, c in enumerate(mechs):
        for j, m in enumerate(c['moves']):
            d = transform(m['delta']); o = transform((0, 0, 0))
            names.append(f'mrvn_rs_{i}_m{j}'); kinds.append(0); circuit_of.append(i)
            deltas.append(tuple(a-b for a, b in zip(d, o))); pivots.append((0, 0, 0)); turns.append((0, 0, 0))
            initial_open.append(False); door_bounds.append(((0, 0, 0), (0, 0, 0)))
        for j, door in enumerate(c['doors']):
            names.append(f'mrvn_rs_{i}_d{j}'); kinds.append(1); circuit_of.append(i)
            deltas.append((0, 0, 0)); pivots.append(transform(door['hinge']))
            turns.append((0, door['turn'], 0) if isinstance(door['turn'], (int, float)) else door['turn'])
            initial_open.append(bool(door.get('open', False)))
            corners = []
            for cell in door['cells']:
                corners.extend((
                    transform(cell),
                    transform(tuple(value + 1 for value in cell)),
                ))
            door_bounds.append((
                tuple(min(point[axis] for point in corners) for axis in range(3)),
                tuple(max(point[axis] for point in corners) for axis in range(3)),
            ))
        for j, t in enumerate(c['tnt']):
            names.append(f'mrvn_rs_{i}_t{j}'); kinds.append(2); circuit_of.append(i)
            deltas.append((0, 0, 0)); pivots.append(transform((t[0]+.5, t[1]+.5, t[2]+.5))); turns.append((0, 0, 0))
            initial_open.append(False); door_bounds.append(((0, 0, 0), (0, 0, 0)))
        if animate_cosmetic_movers and c.get('wire_cells'):
            names.append(f'mrvn_rs_{i}_w'); kinds.append(3); circuit_of.append(i)
            d = transform((0, 1 / 32, 0)); o = transform((0, 0, 0))
            deltas.append(tuple(a-b for a, b in zip(d, o)))
            pivots.append((0, 0, 0)); turns.append((0, 0, 0))
            initial_open.append(False); door_bounds.append(((0, 0, 0), (0, 0, 0)))
    input_visuals = {}
    if animate_cosmetic_movers:
        for i, c in enumerate(mechs):
            for j, (kind, pos, props) in enumerate(c.get('visual_inputs', [])):
                input_visuals[i, kind, pos] = (
                    f'mrvn_rs_{i}_i{j}',
                    feedback_delta(kind, props, transform),
                )
    door_input_targets = {
        (i, door['cells'][0]): (f'mrvn_rs_{i}_d{j}', door['cells'])
        for i, c in enumerate(mechs)
        for j, door in enumerate(c['doors'])
    }
    inputs = []
    for i, c in enumerate(mechs):
        for kind, pos, props in c['inputs']:
            visual_name, visual_delta = input_visuals.get((i, kind, pos), ('', (0, 0, 0)))
            offset = use_target_offset(kind, props)
            point = transform((
                pos[0]+.5+offset[0],
                pos[1]+(.05 if kind == 'plate' else .5)+offset[1],
                pos[2]+.5+offset[2],
            ))
            target_info = door_input_targets.get((i, pos))
            target_name = target_info[0] if target_info else ''
            if target_info:
                corners = []
                for cell in target_info[1]:
                    corners.extend((
                        transform(cell),
                        transform(tuple(value + 1 for value in cell)),
                    ))
                target_bounds = (
                    tuple(min(corner[axis] for corner in corners) for axis in range(3)),
                    tuple(max(corner[axis] for corner in corners) for axis in range(3)),
                )
            else:
                target_bounds = ((0, 0, 0), (0, 0, 0))
            inputs.append((
                kind,
                point,
                i,
                visual_name,
                visual_delta,
                target_name,
                target_bounds,
            ))
    kind_id = {'button': 0, 'lever': 1, 'plate': 2}
    text = f'''
// Redstone mechanisms (minecraft_redstone.py): {len(mechs)} circuits, {len(names)} movers, {len(inputs)} inputs.
// RS_SetCircuit is global (HEADER) so the console can call it: script RS_SetCircuit( 0, true )
struct
{{
 array<string> names
 array<int> kinds
 array<int> circuitOf
 array<vector> deltas
 array<vector> pivots
 array<vector> turns
 array<bool> moverInitialOpen
 array<vector> moverDoorMins
 array<vector> moverDoorMaxs
 array<int> inputKinds
 array<vector> inputPos
 array<int> inputCircuit
 array<string> inputTargetNames
 array<vector> inputTargetMins
 array<vector> inputTargetMaxs
 array<string> inputMoverNames
 array<vector> inputMoverDeltas
 array<entity> inputTargets
 array<entity> inputVisualMovers
 array<vector> inputVisualHomes
 array<entity> plateTriggers
 array<entity> plateOccupants
 array<int> plateOccupantInputs
 array<int> doorPassThroughTokens
 array<entity> brushes
 array<entity> movers
 array<vector> homes
 array<bool> circuitOn
 array<bool> circuitInitial
 array<bool> plateDown
 array<bool> exploded
}} file

void function RS_Init()
{{
 file.names = [ {', '.join('"'+n+'"' for n in names)} ]
 file.kinds = [ {', '.join(map(str, kinds))} ]
 file.circuitOf = [ {', '.join(map(str, circuit_of))} ]
 file.deltas = [ {', '.join(vec(d) for d in deltas)} ]
 file.pivots = [ {', '.join(vec(p) for p in pivots)} ]
 file.turns = [ {', '.join(vec(t) for t in turns)} ]
 file.moverInitialOpen = [ {', '.join(str(value).lower() for value in initial_open)} ]
 file.moverDoorMins = [ {', '.join(vec(bounds[0]) for bounds in door_bounds)} ]
 file.moverDoorMaxs = [ {', '.join(vec(bounds[1]) for bounds in door_bounds)} ]
 file.inputKinds = [ {', '.join(str(kind_id[kind]) for kind, _, _, _, _, _, _ in inputs)} ]
 file.inputPos = [ {', '.join(vec(p) for _, p, _, _, _, _, _ in inputs)} ]
 file.inputCircuit = [ {', '.join(str(i) for _, _, i, _, _, _, _ in inputs)} ]
 file.inputTargetNames = [ {', '.join('"'+name+'"' for _, _, _, _, _, name, _ in inputs)} ]
 file.inputTargetMins = [ {', '.join(vec(bounds[0]) for _, _, _, _, _, _, bounds in inputs)} ]
 file.inputTargetMaxs = [ {', '.join(vec(bounds[1]) for _, _, _, _, _, _, bounds in inputs)} ]
 file.inputMoverNames = [ {', '.join('"'+name+'"' for _, _, _, name, _, _, _ in inputs)} ]
 file.inputMoverDeltas = [ {', '.join(vec(delta) for _, _, _, _, delta, _, _ in inputs)} ]
 file.circuitInitial = [ {', '.join(str(bool(c.get('initial', False))).lower() for c in mechs)} ]
 file.inputTargets = []
 file.inputVisualMovers = []
 file.inputVisualHomes = []
 file.plateTriggers = []
 file.plateOccupants = []
 file.plateOccupantInputs = []
 file.doorPassThroughTokens = []
 file.plateDown = []
 WaitFrame()
 for ( int c = 0; c < {len(mechs)}; c++ )
  file.circuitOn.append( file.circuitInitial[c] )
 foreach ( string name in file.inputTargetNames )
 {{
  entity target = null
  if ( name != "" )
  {{
   target = GetEntByScriptName( name )
   if ( !IsValid( target ) )
    printt( "[MRVN.Redstone] missing input target", name )
  }}
  file.inputTargets.append( target )
 }}
 foreach ( int i, string name in file.inputMoverNames )
 {{
  entity mover = null
  vector home = < 0, 0, 0 >
  if ( name != "" )
  {{
   entity brush = GetEntByScriptName( name )
   if ( IsValid( brush ) )
   {{
    mover = CreateScriptMover( < 0, 0, 0 >, < 0, 0, 0 > )
    brush.SetParent( mover, "", true, 0 )
    home = mover.GetOrigin()
   }}
   else
    printt( "[MRVN.Redstone] missing input", name )
  }}
  file.inputVisualMovers.append( mover )
  file.inputVisualHomes.append( home )
 }}
 foreach ( int i, string name in file.names )
 {{
  entity brush = GetEntByScriptName( name )
  entity mover = null
  if ( IsValid( brush ) )
  {{
   // Door-like outputs use their baked pivot; other movers translate from origin.
   vector at = < 0, 0, 0 >
   if ( file.kinds[i] == 1 )
    at = file.pivots[i]
   mover = CreateScriptMover( at, < 0, 0, 0 > )
   brush.SetParent( mover, "", true, 0 )
  }}
  else
   printt( "[MRVN.Redstone] missing mover", name )
  file.brushes.append( brush )
  file.movers.append( mover )
  vector home = < 0, 0, 0 >
  if ( IsValid( mover ) )
  {{
   if ( file.kinds[i] == 1 && file.moverInitialOpen[i] )
    mover.SetAngles( file.turns[i] )
   home = mover.GetOrigin()
  }}
  file.homes.append( home )
  file.exploded.append( false )
  file.doorPassThroughTokens.append( 0 )
 }}
 foreach ( int i, vector p in file.inputPos )
 {{
  file.plateDown.append( false )
  entity trigger = null
  if ( file.inputKinds[i] == 2 )
  {{
   trigger = CreateEntity( "trigger_cylinder" )
   trigger.SetRadius( {scale*0.45:.1f} )
   trigger.SetAboveHeight( {scale*0.55:.1f} )
   trigger.SetBelowHeight( {scale*0.15:.1f} )
   trigger.SetOrigin( p )
   DispatchSpawn( trigger )
   trigger.SetEnterCallback( RS_OnPlateEnter )
   trigger.SetLeaveCallback( RS_OnPlateLeave )
  }}
  file.plateTriggers.append( trigger )
 }}
 AddCallback_OnClientConnected( RS_OnClientConnected )
 foreach ( entity player in GetPlayerArray() )
  RS_OnClientConnected( player )
 printt( "[MRVN.Redstone] ready", file.movers.len(), "movers" )
 while ( true )
 {{
  foreach ( int i, vector p in file.inputPos )
   if ( file.inputKinds[i] == 2 )
    RS_RefreshPlate( i )
  wait 0.1
 }}
}}

int function RS_FindPlateInput( entity trigger )
{{
 foreach ( int i, entity plate in file.plateTriggers )
  if ( plate == trigger )
   return i
 return -1
}}

void function RS_OnPlateEnter( entity trigger, entity other )
{{
 if ( !IsValid( other ) )
  return
 int i = RS_FindPlateInput( trigger )
 if ( i < 0 )
  return
 for ( int j = 0; j < file.plateOccupants.len(); j++ )
  if ( file.plateOccupantInputs[j] == i && file.plateOccupants[j] == other )
   return
 file.plateOccupants.append( other )
 file.plateOccupantInputs.append( i )
 RS_RefreshPlate( i )
}}

void function RS_OnPlateLeave( entity trigger, entity other )
{{
 int i = RS_FindPlateInput( trigger )
 if ( i < 0 )
  return
 for ( int j = file.plateOccupants.len() - 1; j >= 0; j-- )
 {{
  if ( file.plateOccupantInputs[j] == i && file.plateOccupants[j] == other )
  {{
   file.plateOccupants.remove( j )
   file.plateOccupantInputs.remove( j )
  }}
 }}
 RS_RefreshPlate( i )
}}

void function RS_RefreshPlate( int i )
{{
 bool down = false
 entity activator = null
 for ( int j = file.plateOccupants.len() - 1; j >= 0; j-- )
 {{
  if ( !IsValid( file.plateOccupants[j] ) )
  {{
   file.plateOccupants.remove( j )
   file.plateOccupantInputs.remove( j )
   continue
  }}
  if ( file.plateOccupantInputs[j] == i )
  {{
   down = true
   if ( IsValid( file.plateOccupants[j] ) )
    activator = file.plateOccupants[j]
  }}
 }}
 if ( down != file.plateDown[i] )
 {{
  file.plateDown[i] = down
  RS_AnimateInput( i, down )
  EmitSoundAtPosition( TEAM_UNASSIGNED, file.inputPos[i], "Switch_Activate" )
  RS_SetCircuit( file.inputCircuit[i], down, activator )
 }}
}}

void function RS_AnimateInput( int i, bool active )
{{
 entity mover = file.inputVisualMovers[i]
 if ( !IsValid( mover ) )
  return
 vector target = file.inputVisualHomes[i]
 if ( active )
  target = target + file.inputMoverDeltas[i]
 mover.NonPhysicsMoveTo( target, 0.1, 0.0, 0.0 )
}}

void function RS_OnClientConnected( entity player )
{{
 AddButtonPressedPlayerInputCallback( player, IN_USE, RS_OnUse )
}}

void function RS_OnUse( entity player )
{{
 vector eye = player.EyePosition()
 vector view = player.GetViewVector()
 int best = -1
 float maxDistance = {scale*2.5:.1f}
 float bestDistance = maxDistance
 float bestAlignment = 0.8
 TraceResults useTrace = TraceLine(
  eye,
  eye + view * maxDistance,
  [ player ],
  TRACE_MASK_SHOT,
  TRACE_COLLISION_GROUP_NONE
 )
 foreach ( int i, entity target in file.inputTargets )
 {{
  if ( IsValid( target ) && useTrace.hitEnt == target )
  {{
   best = i
   break
  }}
 }}
 if ( best < 0 )
 {{
  foreach ( int i, string targetName in file.inputTargetNames )
  {{
   if ( targetName == "" || !RS_PlayerInsideDoorBlock( player, i ) )
    continue
   float distance = Length( file.inputPos[i] - eye )
   if ( distance < bestDistance )
   {{
    best = i
    bestDistance = distance
   }}
  }}
 }}
 bool exactDoorTarget = best >= 0
 foreach ( int i, vector p in file.inputPos )
 {{
  if ( exactDoorTarget || file.inputTargetNames[i] != "" )
   continue
  if ( file.inputKinds[i] == 2 )
   continue
  vector to = p - eye
  float distance = Length( to )
  if ( distance >= maxDistance )
   continue
  float alignment = DotProduct( Normalize( to ), view )
  if ( alignment > 0.8 && ( alignment > bestAlignment || ( alignment == bestAlignment && distance < bestDistance ) ) )
  {{
   best = i
   bestDistance = distance
   bestAlignment = alignment
  }}
 }}
 if ( best < 0 )
  return
 EmitSoundAtPosition( TEAM_UNASSIGNED, file.inputPos[best], "Switch_Activate" )
 int c = file.inputCircuit[best]
 if ( file.inputKinds[best] == 1 )
 {{
  bool active = !file.circuitOn[c]
  RS_AnimateInput( best, active )
  RS_SetCircuit( c, active, player )
 }}
 else
  thread RS_PressButton( best, player )
}}

bool function RS_PlayerInsideDoorBlock( entity player, int i )
{{
 if ( !IsValid( player ) || !player.IsPlayer() )
  return false
 vector playerMin = player.GetOrigin() + player.GetBoundingMins()
 vector playerMax = player.GetOrigin() + player.GetBoundingMaxs()
 vector doorMin = file.inputTargetMins[i]
 vector doorMax = file.inputTargetMaxs[i]
 return playerMin.x < doorMax.x && playerMax.x > doorMin.x
  && playerMin.y < doorMax.y && playerMax.y > doorMin.y
  && playerMin.z < doorMax.z && playerMax.z > doorMin.z
}}

void function RS_RestoreDoorSolidity( int i, int token )
{{
 wait 0.1
 if ( file.doorPassThroughTokens[i] != token )
  return
 entity brush = file.brushes[i]
 if ( IsValid( brush ) )
  brush.Solid()
}}

void function RS_AllowOverlappingPlayerThroughDoor( entity player, int i )
{{
 if ( !IsValid( player ) || !player.IsPlayer() )
  return
 vector playerMin = player.GetOrigin() + player.GetBoundingMins()
 vector playerMax = player.GetOrigin() + player.GetBoundingMaxs()
 vector doorMin = file.moverDoorMins[i]
 vector doorMax = file.moverDoorMaxs[i]
 if ( !(playerMin.x < doorMax.x && playerMax.x > doorMin.x
  && playerMin.y < doorMax.y && playerMax.y > doorMin.y
  && playerMin.z < doorMax.z && playerMax.z > doorMin.z) )
  return
 entity brush = file.brushes[i]
 if ( !IsValid( brush ) )
  return
 file.doorPassThroughTokens[i]++
 brush.NotSolid()
 thread RS_RestoreDoorSolidity( i, file.doorPassThroughTokens[i] )
}}

void function RS_PressButton( int i, entity player )
{{
 int c = file.inputCircuit[i]
 RS_AnimateInput( i, true )
 RS_SetCircuit( c, true, player )
 wait 1.5
 RS_AnimateInput( i, false )
 RS_SetCircuit( c, false, player )
}}

void function RS_SetCircuit( int c, bool on, entity activator = null )
{{
 if ( file.circuitOn[c] == on )
  return
 file.circuitOn[c] = on
 int moved = 0
 foreach ( int i, entity mover in file.movers )
 {{
  if ( file.circuitOf[i] != c || !IsValid( mover ) )
   continue
  moved++
  if ( file.kinds[i] == 0 || file.kinds[i] == 3 )
  {{
   vector target = file.homes[i]
   if ( on )
    target = target + file.deltas[i]
   mover.NonPhysicsMoveTo( target, 0.15, 0.0, 0.0 )
  }}
  else if ( file.kinds[i] == 1 )
  {{
   RS_AllowOverlappingPlayerThroughDoor( activator, i )
   vector angle = < 0, 0, 0 >
   if ( on )
    angle = file.turns[i]
   mover.NonPhysicsRotateTo( angle, 0.3, 0.0, 0.0 )
   EmitSoundAtPosition( TEAM_UNASSIGNED, file.homes[i], "fracture_scr_intro_dropship_dooropen" )
  }}
  else if ( on && !file.exploded[i] )
  {{
   file.exploded[i] = true
   thread RS_Explode( i )
  }}
 }}
 printt( "[MRVN.Redstone] circuit", c, on, moved, "movers" )
}}

void function RS_Explode( int i )
{{
 wait 2.0
 vector origin = file.pivots[i]
 if ( IsValid( file.brushes[i] ) )
  file.brushes[i].Destroy()
 RadiusDamage( origin, svGlobal.worldspawn, svGlobal.worldspawn, 150, 1500, {scale*1.5:.1f}, {scale*4:.1f}, 0, 0, 5000, 0, eDamageSourceId.mp_weapon_frag_grenade )
}}
'''
    return text
