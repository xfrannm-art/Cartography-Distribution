from bisect import bisect_left, bisect_right
import itertools
import math
import random
import re
from collections import defaultdict, deque


BATTERY_MIN_COUNT = 2
BATTERY_MAX_COUNT = 4
BATTERY_MIN_SPACING = 33
BATTERY_MIN_SPAWN_CLEARANCE = 12
BATTERY_PLATFORM_MODEL = "models/props/turret_base/turret_base.mdl"
BATTERY_ITEM_REF = "mp_loot_titan_build_credit_lts"
FREE_AGENT_BATTERY_ITEM_REF = "mp_loot_titan_build_credit"
UNREGISTERED_POWERUP_ITEM_REFS = frozenset({"mp_loot_titan_battery"})
PILOT_SPAWN_SITES_PER_TEAM = 12
FFA_SPAWN_SITE_TARGET = 24
HARDPOINT_MODEL = "models/Robots/mobile_hardpoint/mobile_hardpoint.mdl"
AI_MODE_ALIASES = frozenset({"aitdm", "at"})
FFA_MODE_ALIASES = frozenset({
    "ffa", "gg", "chamber", "sns", "tt", "inf", "kr", "fra", "hs",
})
TITAN_BRAWL_MODE_ALIASES = frozenset({"ttdm", "attdm", "turbo_ttdm"})
LTS_MODE_ALIASES = frozenset({"lts", "alts", "turbo_lts"})
CTF_MODE_ALIASES = frozenset({"ctf", "ctf_comp"})
LIVE_FIRE_MODE_ALIASES = frozenset({
    "speedball", "rocket_lf", "holopilot_lf",
})
PILOT_RESPAWN_ZONE_MODES = frozenset({
    "tdm", "ps", "mfd", "aitdm", "at",
})
TITAN_RESPAWN_ZONE_MODES = frozenset({
    *TITAN_BRAWL_MODE_ALIASES,
    "tffa",
})
MANUAL_RESPAWN_ZONE_RADIUS_METERS = 15
ATTRITION_BANK_MODEL = HARDPOINT_MODEL
ATTRITION_BANK_MIN_SEPARATION_METERS = 50
GAME_UNITS_PER_METER = 39.37007874015748
EVAC_CLEARANCE_METERS = 10
EVAC_CLEARANCE_RADIUS_BLOCKS = 2
PILOT_SPAWN_FLUID_CLEARANCE_BLOCKS = 4
PILOT_SPAWN_FLUID_DEPTH_BLOCKS = 10
FD_MODE_ALIASES = frozenset({
    "fd_easy", "fd_normal", "fd_hard", "fd_master", "fd_insane",
})
SPAWN_MODE_ALIASES = frozenset({
    "tdm", "ps", "speedball", "mfd", "ffa", "lts", "ttdm", "ctf",
    "cp", "aitdm", "at", "gg", "chamber", "sns", "tt", "inf", "kr",
    "ctf_comp", "fra", "attdm", "turbo_ttdm", "rocket_lf",
    "holopilot_lf", "tffa", "alts", "turbo_lts", "arena", "hidden", "hs",
    "sbox",
    *FD_MODE_ALIASES,
})
FD_HARVESTER_OPEN_RADIUS_METERS = 10
FD_HARVESTER_MIN_OPEN_CANDIDATES = 20
FD_PLAYER_RESPAWN_MIN_HARVESTER_DISTANCE_METERS = 15
FD_SHOP_MAX_DISTANCE_METERS = 40
FD_SHOP_MIN_HARVESTER_DISTANCE_METERS = 8
FD_SHOP_MIN_SEPARATION_METERS = 2
FD_MIN_INFANTRY_SPAWN_DISTANCE_METERS = 80
FD_MIN_TITAN_SPAWN_DISTANCE_METERS = 140
FD_MIN_SPAWN_SITE_COUNT = 4
FD_WAVE_MIN_COUNT = 4
FD_WAVE_MAX_COUNT = 5
FD_WAVE_MIN_ENEMIES = 40
FD_WAVE_MAX_ENEMIES = 120
FD_WAVE_INFANTRY_BATCH_SIZE = 4
FD_WAVE_INFANTRY_SPAWN_DELAY_RANGE = (1.0, 4.0)
FD_WAVE_TITAN_SPAWN_DELAY_RANGE = (1.0, 6.0)
FD_WAVE_TITAN_TYPES = frozenset({
    "Tone", "Ion", "Scorch", "Mortar", "Ronin", "Northstar", "Legion",
    "Monarch", "Nuke", "ArcTitan", "Sniper",
})
FD_WAVE_REAPER_TYPES = frozenset({"Reaper", "TickReaper"})
FD_WAVE_INFANTRY_TYPES_BY_TIER = (
    ("PodGrunt", "Spectre"),
    ("PodGrunt", "Spectre", "MortarSpectre", "Stalker", "Reaper"),
    (
        "PodGrunt", "Spectre", "MortarSpectre", "Stalker", "Tick",
        "Reaper", "TickReaper", "CloakDrone",
    ),
    (
        "PodGrunt", "Spectre", "MortarSpectre", "Stalker", "Tick",
        "Reaper", "TickReaper", "CloakDrone", "Drone",
    ),
    (
        "PodGrunt", "Spectre", "MortarSpectre", "Stalker", "Tick",
        "Reaper", "TickReaper", "CloakDrone", "Drone",
    ),
)
FD_WAVE_TITAN_TYPES_BY_TIER = (
    ("Tone", "Ion"),
    ("Tone", "Ion", "Scorch", "Mortar"),
    (
        "Tone", "Ion", "Scorch", "Mortar", "Ronin", "Northstar",
        "Legion", "Monarch",
    ),
    (
        "Tone", "Ion", "Scorch", "Mortar", "Ronin", "Northstar",
        "Legion", "Monarch", "Nuke", "ArcTitan", "Sniper",
    ),
    (
        "Tone", "Ion", "Scorch", "Mortar", "Ronin", "Northstar",
        "Legion", "Monarch", "Nuke", "ArcTitan", "Sniper",
    ),
)
FD_WAVE_TITAN_SHARE_RANGES = {
    4: (
        (0.0, 0.025),
        (0.10, 0.20),
        (0.25, 0.38),
        (0.40, 0.60),
    ),
    5: (
        (0.0, 0.025),
        (0.07, 0.15),
        (0.18, 0.28),
        (0.31, 0.39),
        (0.40, 0.60),
    ),
}
FD_WAVE_NAME_ALTERNATIVES = (
    (
        "Ecos bajo la hierba",
        "Antorchas en la mina",
        "La guardia de la aldea",
        "Huellas junto al portal",
        "Patrulla de piedra",
        "Sombras entre cultivos",
        "El sendero de grava",
        "Señales en el bioma",
        "La cantera despierta",
        "Defensa del refugio",
        "Picos en la oscuridad",
        "Vigilancia de redstone",
        "Luces en la cueva",
        "El primer asedio",
        "Aldeanos en alerta",
        "La muralla de madera",
        "Ronda del bosque",
        "El camino de carbón",
        "Un mal presagio",
        "Noche de supervivencia",
    ),
    (
        "Creepers en el camino",
        "La mina se agita",
        "Saqueadores del valle",
        "Lluvia sobre la aldea",
        "Espectros en la muralla",
        "Peligro en el desfiladero",
        "El portal parpadea",
        "La cantera bajo asedio",
        "Avance entre antorchas",
        "La grieta de obsidiana",
        "Guardia del bastión",
        "El bosque pierde la calma",
        "La horda del Overworld",
        "Caminos cubiertos de polvo",
        "Redstone en alerta roja",
        "El asalto de los saqueadores",
        "La aldea pide refuerzos",
        "Llamas al otro lado",
        "El muro comienza a ceder",
        "Tormenta sobre la mina",
    ),
    (
        "Fuego en el portal carmesí",
        "Los titanes despiertan",
        "Asalto al bastion",
        "La fortaleza se estremece",
        "El Nether responde",
        "Marcha de los gigantes",
        "Ríos de lava",
        "El asedio de la piedra negra",
        "Columnas contra el cielo",
        "El rugido de la caverna",
        "Guardianes de la fortaleza",
        "Redstone fuera de control",
        "La horda cruza el portal",
        "La muralla de obsidiana",
        "Sombras en la fortaleza",
        "La mina de los condenados",
        "Choque en el bioma profundo",
        "Los bastiones caen",
        "El valle de los titanes",
        "El Nether avanza",
    ),
    (
        "Tormenta de obsidiana",
        "Invasión desde el Nether",
        "La fortaleza de fuego",
        "Colapso de redstone",
        "El asedio de los bastiones",
        "Marcha de los titanes",
        "La cantera en llamas",
        "El portal se abre por completo",
        "La noche de los saqueadores",
        "El último bastion del Overworld",
        "Lava hasta el horizonte",
        "La muralla hecha polvo",
        "El despertar de la fortaleza",
        "Enjambre sobre la aldea",
        "La ruta de los titanes",
        "El bioma queda en ruinas",
        "El Nether toma la superficie",
        "La defensa se resquebraja",
        "La tormenta del dragón",
        "La antesala del End",
    ),
    (
        "El End se desata",
        "La última noche del Overworld",
        "Apocalipsis de obsidiana",
        "El dragon de la frontera",
        "Asedio de los titanes",
        "La extinción de la aldea",
        "La batalla final del End",
        "El eclipse del Nether",
        "El mundo al borde del vacío",
        "La caída de la última fortaleza",
        "Legión sobre el Overworld",
        "El portal del fin se rompe",
        "La tormenta que devora biomas",
        "El ultimo refugio de piedra",
        "La noche de los mil titanes",
        "El fin de todas las minas",
        "El End reclama la superficie",
        "La guerra de los tres mundos",
        "El apocalipsis de redstone",
        "La última defensa de Minecraft",
    ),
)


def frontier_defense_spawn_batches(composition, rng=None):
    rng = rng or random.Random()
    events = []
    for spawn_type, count in composition:
        batch_limit = (
            1
            if spawn_type in FD_WAVE_TITAN_TYPES
            or spawn_type in FD_WAVE_REAPER_TYPES
            or spawn_type == "CloakDrone"
            else FD_WAVE_INFANTRY_BATCH_SIZE
        )
        remaining = count
        while remaining:
            batch = min(batch_limit, remaining)
            events.append((spawn_type, batch))
            remaining -= batch
    rng.shuffle(events)
    return events


def frontier_defense_wave_plan(seed=None):
    rng = random.Random(seed)
    wave_count = rng.randint(FD_WAVE_MIN_COUNT, FD_WAVE_MAX_COUNT)
    enemy_totals = sorted(
        rng.sample(
            range(FD_WAVE_MIN_ENEMIES, FD_WAVE_MAX_ENEMIES + 1),
            wave_count,
        )
    )
    titan_share_ranges = FD_WAVE_TITAN_SHARE_RANGES[wave_count]
    waves = []
    previous_total = 0
    previous_titans = 0

    for wave_index, total_enemies in enumerate(enemy_totals):
        minimum_share, maximum_share = titan_share_ranges[wave_index]
        minimum_titans = math.ceil(total_enemies * minimum_share)
        maximum_titans = math.floor(total_enemies * maximum_share)
        if wave_index == 0:
            maximum_titans = min(maximum_titans, 1)
        else:
            minimum_titans = max(
                minimum_titans,
                (previous_titans * total_enemies) // previous_total + 1,
            )
        if minimum_titans > maximum_titans:
            raise RuntimeError(
                "The Frontier Defense wave limits cannot produce a "
                "strictly increasing Titan ratio."
            )

        titan_count = rng.randint(minimum_titans, maximum_titans)
        infantry_count = total_enemies - titan_count
        titan_types = FD_WAVE_TITAN_TYPES_BY_TIER[wave_index]
        infantry_types = FD_WAVE_INFANTRY_TYPES_BY_TIER[wave_index]
        composition_counts = defaultdict(int)
        for _ in range(titan_count):
            composition_counts[rng.choice(titan_types)] += 1
        for _ in range(infantry_count):
            composition_counts[rng.choice(infantry_types)] += 1
        composition = tuple(
            (spawn_type, composition_counts[spawn_type])
            for spawn_type in (*titan_types, *infantry_types)
            if composition_counts[spawn_type]
        )

        event_rng = random.Random(
            f"mc2ns-fd:{seed!r}:wave:{wave_index + 1}"
        )
        spawn_events = tuple(
            {
                "type": spawn_type,
                "amount": amount,
                "wait_time": round(
                    event_rng.uniform(*(
                        FD_WAVE_TITAN_SPAWN_DELAY_RANGE
                        if spawn_type in FD_WAVE_TITAN_TYPES
                        else FD_WAVE_INFANTRY_SPAWN_DELAY_RANGE
                    )),
                    2,
                ),
            }
            for spawn_type, amount in frontier_defense_spawn_batches(
                composition, event_rng
            )
        )
        waves.append({
            "name": rng.choice(
                FD_WAVE_NAME_ALTERNATIVES[wave_index]
            ),
            "total_enemies": total_enemies,
            "titan_count": titan_count,
            "titan_ratio": titan_count / total_enemies,
            "composition": composition,
            "spawn_events": spawn_events,
        })
        previous_total = total_enemies
        previous_titans = titan_count

    return {
        "seed": seed,
        "waves": tuple(waves),
        "wave_names": tuple(wave["name"] for wave in waves),
    }


def clear_sky_spawn_candidates(candidates, occupied):
    highest_occupied_by_column = {}
    for x, y, z in occupied:
        column = (x, z)
        highest_occupied_by_column[column] = max(
            y, highest_occupied_by_column.get(column, y)
        )
    return [
        tuple(map(int, point))
        for point in candidates
        if all(
            highest_occupied_by_column.get(
                (point[0] + dx, point[2] + dz), point[1]
            ) <= point[1]
            for dx in (-1, 0, 1)
            for dz in (-1, 0, 1)
        )
    ]


def roofed_spawn_candidates(candidates, occupied, clear_height=4):
    highest_occupied_by_column = {}
    for x, y, z in occupied:
        column = (x, z)
        highest_occupied_by_column[column] = max(
            y, highest_occupied_by_column.get(column, y)
        )
    return [
        tuple(map(int, point))
        for point in candidates
        if highest_occupied_by_column.get(
            (point[0], point[2]), point[1]
        ) > point[1] + clear_height
    ]


def pilot_cover_scores(candidates, occupied):
    offsets = (
        (3, 0), (-3, 0), (0, 3), (0, -3),
        (4, 0), (-4, 0), (0, 4), (0, -4),
    )
    return {
        point: sum(
            any(
                (point[0] + dx, point[1] + height, point[2] + dz) in occupied
                for height in (1, 2, 3)
            )
            for dx, dz in offsets
        )
        for point in candidates
    }


def filter_spawn_candidates_near_fluids(
    candidates,
    fluid_positions,
    horizontal_clearance=PILOT_SPAWN_FLUID_CLEARANCE_BLOCKS,
    vertical_depth=PILOT_SPAWN_FLUID_DEPTH_BLOCKS,
    headroom=4,
    solid_cubes=None,
):
    fluid_columns = defaultdict(list)
    for x, y, z in fluid_positions:
        fluid_columns[(x, z)].append(y)

    solid_columns = defaultdict(list)
    if solid_cubes is not None:
        for x, y, z in solid_cubes:
            solid_columns[(x, z)].append(y)
        for levels in solid_columns.values():
            levels.sort()

    offsets = tuple(
        (dx, dz)
        for dx in range(-horizontal_clearance, horizontal_clearance + 1)
        for dz in range(-horizontal_clearance, horizontal_clearance + 1)
    )
    safe_candidates = []
    for point in candidates:
        x, y, z = point
        if any(
            y - vertical_depth <= fluid_y <= y + headroom
            and not (
                fluid_y < y
                and (levels := solid_columns.get((x + dx, z + dz), ()))
                and (blocker := bisect_right(levels, fluid_y)) < len(levels)
                and levels[blocker] <= y
            )
            for dx, dz in offsets
            for fluid_y in fluid_columns.get((x + dx, z + dz), ())
        ):
            continue
        safe_candidates.append(tuple(map(int, point)))
    return safe_candidates


def find_evacuation_candidates(
    candidates,
    cubes,
    occupied,
    scale,
    clearance_meters=EVAC_CLEARANCE_METERS,
    footprint_radius=EVAC_CLEARANCE_RADIUS_BLOCKS,
):
    clearance_blocks = math.ceil(
        clearance_meters * GAME_UNITS_PER_METER / float(scale)
    )
    clearance_height = 2 * clearance_blocks
    footprint = tuple(itertools.product(
        range(-footprint_radius, footprint_radius + 1), repeat=2
    ))
    return [
        tuple(map(int, point))
        for point in candidates
        if all(
            (point[0] + dx, point[1], point[2] + dz) in cubes
            and not any(
                (point[0] + dx, point[1] + height, point[2] + dz)
                in occupied
                for height in range(1, clearance_height + 1)
            )
            for dx, dz in footprint
        )
    ]


def find_pilot_spawn_candidates(
    spawn_pool,
    cubes,
    occupied,
    middle,
    required_count=10,
    sight_distance=8,
    minimum_floor_radius=0,
):
    searches = (
        ("strict 5x5", 2, True),
        ("relaxed 3x3", 1, True),
        ("relaxed visibility", 1, False),
        ("relaxed 1x1", 0, False),
    )
    scan_results = []
    candidates = []

    for label, radius, require_sight in searches:
        if radius < minimum_floor_radius:
            continue
        found = []
        around = tuple(itertools.product(
            range(-radius, radius + 1), repeat=2
        ))

        for x, y, z in spawn_pool:
            if not all(
                (x + dx, y, z + dz) in cubes
                for dx, dz in around
            ):
                continue

            if any(
                (x + dx, y + height, z + dz) in occupied
                for dx, dz in around
                for height in (1, 2, 3)
            ):
                continue

            if require_sight and sight_distance is not None:
                heading = math.atan2(middle[1] - z, middle[0] - x)
                if any(
                    (
                        x + round(distance * math.cos(heading)),
                        y + 2,
                        z + round(distance * math.sin(heading)),
                    ) in occupied
                    for distance in range(3, sight_distance)
                ):
                    continue

            found.append((x, y, z))

        candidates = found
        scan_results.append((label, len(candidates)))
        if len(candidates) >= required_count:
            break

    return candidates, scan_results


def choose_pilot_spawn_sites(candidates, cover_scores, targets, count, seed=None):
    jitter = {}
    if seed is not None:
        rng = random.Random(seed)
        jitter = {point: rng.random() * 1.5 for point in candidates}

    ranked = [
        sorted(
            candidates,
            key=lambda point: (
                math.dist((point[0], point[2]), target)
                - min(cover_scores[point], 4) * 3
                + jitter.get(point, 0)
            ),
        )
        for target in targets
    ]
    for min_distance in (4, 3, 2, 1, 0):
        chosen = [[], []]
        used = []
        for _ in range(count):
            for team_index, points in enumerate(ranked):
                point = next(
                    (
                        candidate for candidate in points
                        if all(
                            candidate != other
                            and math.dist(
                                (candidate[0], candidate[2]),
                                (other[0], other[2]),
                            ) >= min_distance
                            for other in used
                        )
                    ),
                    None,
                )
                if point is not None:
                    chosen[team_index].append(point)
                    used.append(point)
        if all(len(team_sites) >= count for team_sites in chosen):
            return chosen
    return chosen


def choose_team_spawn_sites(candidates, targets, count, min_distance, seed=None):
    chosen = [[], []]
    used = []
    jitter = {}
    if seed is not None:
        rng = random.Random(seed)
        jitter = {point: rng.random() * 1.5 for point in candidates}
    ranked = [
        sorted(
            candidates,
            key=lambda point: (
                math.dist((point[0], point[2]), target) + jitter.get(point, 0),
                point,
            ),
        )
        for target in targets
    ]
    for _ in range(count):
        for team_index, points in enumerate(ranked):
            point = next(
                (
                    candidate for candidate in points
                    if all(
                        math.dist(
                            (candidate[0], candidate[2]),
                            (other[0], other[2]),
                        ) >= min_distance
                        for other in used
                    )
                ),
                None,
            )
            if point is not None:
                chosen[team_index].append(point)
                used.append(point)
    return chosen


def distributed_spawn_sites(
    candidates,
    count,
    excluded=(),
    min_distance=6,
    seed=None,
):
    pool = sorted(set(candidates))
    anchors = list(excluded)
    chosen = []
    rng = random.Random(seed) if seed is not None else None
    if not pool or count <= 0:
        return chosen
    center = (
        sum(point[0] for point in pool) / len(pool),
        sum(point[2] for point in pool) / len(pool),
    )
    nearest_distance_squared = [
        min(
            (
                (point[0] - other[0]) ** 2
                + (point[2] - other[2]) ** 2
                for other in anchors
            ),
            default=float("inf"),
        )
        for point in pool
    ]
    min_distance_squared = max(0, min_distance) ** 2
    chosen_indices = set()
    while len(chosen) < count:
        has_anchors = bool(anchors or chosen)
        available = [
            index for index, distance_squared in enumerate(
                nearest_distance_squared
            )
            if index not in chosen_indices
            and (
                not has_anchors
                or distance_squared >= min_distance_squared
            )
        ]
        if not available:
            break
        if has_anchors:
            selected_index = max(
                available,
                key=lambda index: (
                    nearest_distance_squared[index],
                    rng.random() if rng is not None else 0.0,
                    -pool[index][0],
                    -pool[index][2],
                ),
            )
        elif rng is not None:
            selected_index = rng.choice(available)
        else:
            selected_index = max(
                available,
                key=lambda index: (
                    (pool[index][0] - center[0]) ** 2
                    + (pool[index][2] - center[1]) ** 2,
                    -pool[index][0],
                    -pool[index][2],
                ),
            )
        point = pool[selected_index]
        chosen.append(point)
        chosen_indices.add(selected_index)
        for index, candidate in enumerate(pool):
            distance_squared = (
                (candidate[0] - point[0]) ** 2
                + (candidate[2] - point[2]) ** 2
            )
            if distance_squared < nearest_distance_squared[index]:
                nearest_distance_squared[index] = distance_squared
    return chosen


def best_effort_distributed_spawn_sites(
    candidates,
    count,
    excluded=(),
    min_distance=6,
    seed=None,
):
    """Relax spacing only as needed to maximize distinct spawn sites."""
    if count <= 0:
        return []

    distances = [max(0, min_distance)]
    while distances[-1] > 1:
        next_distance = max(1, distances[-1] / 2)
        if next_distance == distances[-1]:
            break
        distances.append(next_distance)
    if distances[-1] != 0:
        distances.append(0)

    best = []
    for distance in distances:
        selected = distributed_spawn_sites(
            candidates,
            count,
            excluded=excluded,
            min_distance=distance,
            seed=seed,
        )
        if len(selected) > len(best):
            best = selected
        if len(selected) >= count:
            return selected
    return best


def choose_bounty_drop_pod_sites(candidates, count, min_distance, seed=None):
    pool = sorted(set(tuple(point) for point in candidates))
    if not pool or count <= 0:
        return []

    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    rng.shuffle(pool)
    chosen = []
    for point in pool:
        if all(
            math.dist((point[0], point[2]), (other[0], other[2]))
            >= min_distance
            for other in chosen
        ):
            chosen.append(point)
            if len(chosen) == count:
                return chosen

    for point in pool:
        if point not in chosen:
            chosen.append(point)
            if len(chosen) == count:
                break
    return chosen


def choose_attrition_dropship_sites(team_sites, count=3):
    sites = [
        (team, tuple(point))
        for team, points in zip((2, 3), team_sites)
        for point in points
    ]
    selected = []
    for team in (2, 3):
        first_site = next(
            (site for site in sites if site[0] == team),
            None,
        )
        if first_site is not None:
            selected.append(first_site)

    remaining = [site for site in sites if site not in selected]
    while len(selected) < count and remaining:
        site = max(
            remaining,
            key=lambda candidate: min(
                _horizontal_distance(candidate[1], chosen[1])
                for chosen in selected
            ),
        ) if selected else remaining[0]
        selected.append(site)
        remaining.remove(site)
    return selected


def choose_attrition_camp_sites(candidates, count=3, seed=None):
    sites = distributed_spawn_sites(
        candidates, count, min_distance=8, seed=seed
    )
    if len(sites) < 2:
        sites = distributed_spawn_sites(
            candidates, count, min_distance=0, seed=seed
        )
    if len(sites) < 2:
        raise ValueError(
            "Bounty Hunt requires at least two valid, separated camp locations."
        )
    return sites


def choose_attrition_bank_sites(
    candidates,
    camp_sites,
    seed=None,
    min_distance=8,
):
    pool = sorted(set(tuple(point) for point in candidates))
    eligible = [
        point for point in pool
        if all(
            _horizontal_distance(point, camp) >= 8
            for camp in camp_sites
        )
    ]
    if len({(point[0], point[2]) for point in eligible}) < 2:
        eligible = pool

    if seed is not None and eligible:
        first = random.Random(seed).choice(eligible)
        second = max(
            eligible,
            key=lambda point: _horizontal_distance(first, point),
        )
        if (
            first != second
            and _horizontal_distance(first, second) >= min_distance
        ):
            return [first, second]

    sites = _farthest_horizontal_pair(eligible)
    if len(sites) < 2:
        sites = _farthest_horizontal_pair(pool)
    if len(sites) < 2:
        raise ValueError(
            "Bounty Hunt requires at least two valid deposit bank locations."
        )
    return sites


def _horizontal_distance(first, second):
    return math.dist((first[0], first[2]), (second[0], second[2]))


def _farthest_horizontal_pair(points):
    by_position = {}
    for point in sorted(set(tuple(point) for point in points)):
        by_position.setdefault((point[0], point[2]), point)
    hull = sorted(by_position)
    if len(hull) < 2:
        return []

    def cross(first, second, third):
        return (
            (second[0] - first[0]) * (third[1] - first[1])
            - (second[1] - first[1]) * (third[0] - first[0])
        )

    lower = []
    for point in hull:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    upper = []
    for point in reversed(hull):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    hull = lower[:-1] + upper[:-1]
    if len(hull) == 2:
        return [by_position[point] for point in hull]

    best_distance = -1
    best_pair = None

    def consider(first_index, second_index):
        nonlocal best_distance, best_pair
        first = hull[first_index]
        second = hull[second_index]
        distance = (
            (first[0] - second[0]) ** 2
            + (first[1] - second[1]) ** 2
        )
        if distance > best_distance:
            best_distance = distance
            best_pair = (first, second)

    opposite = 1
    for index in range(len(hull)):
        next_index = (index + 1) % len(hull)
        while abs(cross(
            hull[index],
            hull[next_index],
            hull[(opposite + 1) % len(hull)],
        )) > abs(cross(
            hull[index],
            hull[next_index],
            hull[opposite],
        )):
            opposite = (opposite + 1) % len(hull)
        consider(index, opposite)
        consider(next_index, opposite)
        next_opposite = (opposite + 1) % len(hull)
        if abs(cross(
            hull[index],
            hull[next_index],
            hull[next_opposite],
        )) == abs(cross(
            hull[index],
            hull[next_index],
            hull[opposite],
        )):
            consider(index, next_opposite)
            consider(next_index, next_opposite)

    return [by_position[point] for point in best_pair]


def _ctf_third(value, low, high):
    if high == low:
        return 0
    return min(2, int((value - low) * 3 / (high - low)))


def _ctf_flag_pairs(candidates, rng, sample_limit=48):
    pool = sorted(set(tuple(point) for point in candidates))
    if len(pool) < 2:
        raise ValueError("At least two safe map sites are required for CTF flags.")

    min_x = min(point[0] for point in pool)
    max_x = max(point[0] for point in pool)
    min_z = min(point[2] for point in pool)
    max_z = max(point[2] for point in pool)
    min_distance = max(max_x - min_x, max_z - min_z) / 3

    cells = {}
    for point in pool:
        cell = (
            _ctf_third(point[0], min_x, max_x),
            _ctf_third(point[2], min_z, max_z),
        )
        cells.setdefault(cell, []).append(point)

    pairs = []
    ordered_cells = sorted(cells)
    for first_index, first_cell in enumerate(ordered_cells):
        for second_cell in ordered_cells[first_index + 1:]:
            x_separation = abs(first_cell[0] - second_cell[0])
            z_separation = abs(first_cell[1] - second_cell[1])
            # Keep the flags at least one third apart on one axis, but not
            # diagonally in opposite corners.
            if (x_separation >= 2) == (z_separation >= 2):
                continue

            first_sites = cells[first_cell]
            second_sites = cells[second_cell]
            if len(first_sites) > sample_limit:
                first_sites = sorted(rng.sample(first_sites, sample_limit))
            if len(second_sites) > sample_limit:
                second_sites = sorted(rng.sample(second_sites, sample_limit))
            pairs.extend(
                (first, second)
                for first in first_sites
                for second in second_sites
                if _horizontal_distance(first, second) >= min_distance
            )

    if not pairs:
        raise ValueError(
            "CTF needs safe flag sites in non-adjacent map thirds, "
            "without placing them in opposite corners."
        )
    return sorted(pairs)


def choose_manual_initial_spawn_sites(
    candidates,
    target,
    count,
    scale,
    cover_scores=None,
    min_distances=(4, 3, 2),
    used=(),
):
    if count <= 0:
        return []
    if scale <= 0:
        raise ValueError("Manual spawn locations require a positive map scale.")
    radius_blocks = 15 * GAME_UNITS_PER_METER / scale
    unique_candidates = sorted({
        tuple(map(int, point)) for point in candidates
    })
    nearby = [
        point for point in unique_candidates
        if math.dist((point[0], point[2]), (target[0], target[2]))
        < radius_blocks
    ]
    if not nearby:
        raise ValueError(
            "No safe initial spawn sites were found within 15 m of a manual "
            "First Spawn Set location."
        )
    cover_scores = cover_scores or {}
    ranked = sorted(
        nearby,
        key=lambda point: (
            math.dist((point[0], point[2]), (target[0], target[2]))
            - min(cover_scores.get(point, 0), 4) * 3,
            point,
        ),
    )
    occupied = [
        tuple(map(int, point)) for point in used
    ]
    for min_distance in min_distances:
        selected = []
        for point in ranked:
            if all(
                math.dist((point[0], point[2]), (other[0], other[2]))
                >= min_distance
                for other in (*occupied, *selected)
            ):
                selected.append(point)
                if len(selected) == count:
                    return selected
    raise ValueError(
        "There are not enough safely spaced initial spawn sites within 15 m "
        "of a manual First Spawn Set location."
    )


def choose_manual_respawn_sites(
    candidates,
    targets,
    count,
    scale,
    min_distance,
    cover_scores=None,
    label="Manual respawn",
):
    if not targets:
        return []
    if scale <= 0:
        raise ValueError("Manual respawn zones require a positive map scale.")
    radius_blocks = (
        MANUAL_RESPAWN_ZONE_RADIUS_METERS * GAME_UNITS_PER_METER / scale
    )
    unique_candidates = sorted({
        tuple(map(int, point)) for point in candidates
    })
    zones = [
        [
            point for point in unique_candidates
            if math.dist((point[0], point[2]), (target[0], target[2]))
            < radius_blocks
        ]
        for target in targets
    ]
    for zone_index, zone_candidates in enumerate(zones, start=1):
        if not zone_candidates:
            raise ValueError(
                f"No safe {label} site was found within "
                f"{MANUAL_RESPAWN_ZONE_RADIUS_METERS} m of zone {zone_index}."
            )

    cover_scores = cover_scores or {}

    def rank(point):
        return (
            min(
                math.dist((point[0], point[2]), (target[0], target[2]))
                for target in targets
            ) - min(cover_scores.get(point, 0), 4) * 3,
            point,
        )

    selected = []
    thresholds = [
        *range(max(0, int(min_distance)), 0, -1),
        0,
    ]
    for zone_candidates in zones:
        if any(point in zone_candidates for point in selected):
            continue
        ranked = sorted(zone_candidates, key=rank)
        for threshold in thresholds:
            point = next(
                (
                    candidate for candidate in ranked
                    if all(
                        math.dist(
                            (candidate[0], candidate[2]),
                            (other[0], other[2]),
                        ) >= threshold
                        for other in selected
                    )
                ),
                None,
            )
            if point is not None:
                selected.append(point)
                break

    zone_candidates = sorted(
        {point for zone in zones for point in zone},
        key=rank,
    )
    target_count = min(
        len(zone_candidates),
        max(max(0, int(count)), len(selected)),
    )
    for threshold in thresholds:
        for point in zone_candidates:
            if len(selected) >= target_count:
                return selected
            if point in selected:
                continue
            if all(
                math.dist(
                    (point[0], point[2]),
                    (other[0], other[2]),
                ) >= threshold
                for other in selected
            ):
                selected.append(point)
    return selected


def choose_ctf_flag_sites(candidates, seed=None):
    """Choose distant, non-corner CTF flags in non-adjacent map thirds."""
    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    return list(rng.choice(_ctf_flag_pairs(candidates, rng)))


def _parse_manual_coordinate(position, label):
    number_pattern = re.compile(
        r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
    )
    if isinstance(position, str):
        values = number_pattern.findall(position)
        remainder = number_pattern.sub("", position)
        if (
            len(values) != 3
            or re.sub(r"[\s,<>()[\]]", "", remainder)
        ):
            raise ValueError(
                f"{label} must contain exactly three coordinates, "
                "such as '123.4 -56.7 89.0'."
            )
    elif isinstance(position, (list, tuple)) and len(position) == 3:
        values = position
    else:
        raise ValueError(
            f"{label} must contain exactly three coordinates."
        )

    try:
        coordinates = tuple(float(value) for value in values)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} coordinates must be numbers.") from error
    if any(not math.isfinite(value) for value in coordinates):
        raise ValueError(f"{label} coordinates must be finite numbers.")
    return list(coordinates)


def _parse_manual_coordinate_entries(positions, label, accepted_counts):
    if positions is None:
        return []
    if isinstance(positions, (str, bytes)):
        positions = [positions]
    elif not isinstance(positions, (list, tuple)):
        raise ValueError(f"{label} must be a list of coordinate positions.")
    elif accepted_counts == (1,) and len(positions) == 3 and all(
        not isinstance(value, (list, tuple)) for value in positions
    ):
        positions = [positions]

    nonempty = [
        position for position in positions
        if not (position is None or (
            isinstance(position, str) and not position.strip()
        ))
    ]
    if not nonempty:
        return []
    if accepted_counts is not None and len(nonempty) not in accepted_counts:
        counts = " or ".join(str(count) for count in accepted_counts)
        raise ValueError(
            f"{label} requires {counts} complete coordinate position(s)."
        )
    return [
        _parse_manual_coordinate(position, label)
        for position in nonempty
    ]


def parse_manual_ctf_flag_spawns(positions):
    if positions is None or (
        isinstance(positions, (list, tuple)) and not positions
    ):
        return []
    if not isinstance(positions, (list, tuple)) or len(positions) != 2:
        raise ValueError("Manual CTF configuration needs exactly two flag positions.")
    return _parse_manual_coordinate_entries(
        positions, "Each manual CTF flag position", (2,)
    )


def parse_manual_locations(locations):
    if locations is None:
        locations = {}
    if not isinstance(locations, dict):
        raise ValueError("Manual map locations must be an object.")

    specifications = {
        "hardpoints": ("Manual Hardpoint locations", (3,)),
        "bounty_banks": ("Manual Bounty Hunt bank locations", (2,)),
        "live_fire_flag": ("Manual Live Fire flag location", (1,)),
        "frontier_defense_harvester": (
            "Manual Frontier Defense Harvester location",
            (1,),
        ),
        "frontier_defense_bank": (
            "Manual Frontier Defense bank location",
            (1,),
        ),
        "initial_spawn_set_team_a": (
            "Manual First Spawn Set Team A",
            (1,),
        ),
        "initial_spawn_set_team_b": (
            "Manual First Spawn Set Team B",
            (1,),
        ),
        "lts_batteries": ("Manual LTS Battery locations", (2, 3)),
        "pilot_respawn_zones": (
            "Manual Pilot Respawn Zones",
            None,
        ),
        "titan_respawn_zones": (
            "Manual Titan Respawn Zones",
            None,
        ),
    }
    return {
        key: _parse_manual_coordinate_entries(
            locations.get(key, []), label, counts
        )
        for key, (label, counts) in specifications.items()
    }


def choose_hardpoint_sites(candidates, cover_scores=None, seed=None):
    """Spread three hardpoints across the map, preferring cover for the center."""
    pool = list(set(tuple(point) for point in candidates))
    if len(pool) < 3:
        raise ValueError(
            "Amped Hardpoint needs at least three safe ground sites."
        )
    x_span = max(point[0] for point in pool) - min(point[0] for point in pool)
    z_span = max(point[2] for point in pool) - min(point[2] for point in pool)
    axis = 0 if x_span >= z_span else 2
    pool.sort(key=lambda point: (point[axis], point))
    rng = random.Random(seed) if seed is not None else None
    if rng is None:
        first, last = pool[0], pool[-1]
    else:
        span = pool[-1][axis] - pool[0][axis]
        edge_width = max(1.0, span * 0.05)
        first_sites = [
            point for point in pool
            if point[axis] <= pool[0][axis] + edge_width
        ]
        last_sites = [
            point for point in pool
            if point[axis] >= pool[-1][axis] - edge_width
        ]
        pairs = [
            (first_site, last_site)
            for first_site in first_sites
            for last_site in last_sites
            if _horizontal_distance(first_site, last_site) >= span * 0.8
        ]
        if not pairs:
            raise ValueError(
                "Amped Hardpoint needs three separated objective locations."
            )
        max_distance = max(
            _horizontal_distance(first_site, last_site)
            for first_site, last_site in pairs
        )
        eligible = sorted(
            pair for pair in pairs
            if _horizontal_distance(pair[0], pair[1])
            >= max_distance - max(2.0, max_distance * 0.05)
        )
        first, last = rng.choice(eligible)
    span = last[axis] - first[axis]
    lower = first[axis] + span * 0.35
    upper = first[axis] + span * 0.65
    middle_pool = [
        point for point in pool
        if lower <= point[axis] <= upper
        and _horizontal_distance(point, first) >= 6
        and _horizontal_distance(point, last) >= 6
    ]
    if not middle_pool:
        middle_pool = [
            point for point in pool
            if point not in (first, last)
            and _horizontal_distance(point, first) >= 6
            and _horizontal_distance(point, last) >= 6
        ]
    scores = cover_scores or {}
    if not any(scores.get(point, 0) > 0 for point in middle_pool):
        covered_sites = [
            point for point in pool
            if scores.get(point, 0) > 0
            and _horizontal_distance(point, first) >= 6
            and _horizontal_distance(point, last) >= 6
        ]
        if covered_sites:
            middle_pool = covered_sites
    if not middle_pool:
        raise ValueError(
            "Amped Hardpoint needs three separated objective locations."
        )
    midpoint = (first[axis] + last[axis]) / 2
    if rng is None:
        middle = max(
            middle_pool,
            key=lambda point: (
                scores.get(point, 0),
                -abs(point[axis] - midpoint),
                point,
            ),
        )
    else:
        best_cover = max(scores.get(point, 0) for point in middle_pool)
        preferred = [
            point for point in middle_pool
            if scores.get(point, 0) == best_cover
        ]
        middle = rng.choice(sorted(preferred))
    return [first, middle, last]


def _select_objective_spawns(candidates, origin, cover_scores, count, used=()):
    pool = [
        tuple(point) for point in candidates
        if tuple(point) not in used
        and 2.0 <= _horizontal_distance(point, origin) <= 20.0
    ]
    selected = []
    while pool and len(selected) < count:
        point = max(
            pool,
            key=lambda candidate: (
                cover_scores.get(candidate, 0) * 4
                - _horizontal_distance(candidate, origin) * 0.1
                + min(
                    (
                        _horizontal_distance(candidate, other)
                        for other in selected
                    ),
                    default=0,
                ),
                candidate,
            ),
        )
        selected.append(point)
        pool.remove(point)
        pool = [
            candidate for candidate in pool
            if all(_horizontal_distance(candidate, other) >= 4 for other in selected)
        ]
    return selected


def choose_ctf_spawn_groups(candidates, flag_sites, cover_scores=None):
    """Choose three home-half spawn groups around each team's own flag."""
    pool = list(set(tuple(point) for point in candidates))
    scores = cover_scores or {}
    groups_by_team = []
    for team_index, own_flag in enumerate(flag_sites):
        enemy_flag = flag_sites[1 - team_index]
        home_sites = [
            point for point in pool
            if _horizontal_distance(point, own_flag) >= 2
            and _horizontal_distance(point, own_flag)
            <= max(
                12.0,
                _horizontal_distance(own_flag, enemy_flag) * 0.45,
            )
            and _horizontal_distance(point, own_flag)
            < _horizontal_distance(point, enemy_flag)
        ]
        if len(home_sites) < 3:
            raise ValueError(
                "CTF needs three safe spawn groups on each team's own half."
            )
        home_sites.sort(
            key=lambda point: (_horizontal_distance(point, own_flag), point)
        )
        buckets = [
            home_sites[index * len(home_sites) // 3:
                       (index + 1) * len(home_sites) // 3]
            for index in range(3)
        ]
        team_groups = []
        used = set()
        for bucket in buckets:
            target_distance = sum(
                _horizontal_distance(point, own_flag) for point in bucket
            ) / len(bucket)
            selected = []
            remaining = list(bucket)
            for _ in range(min(2, len(bucket))):
                if not remaining:
                    break
                point = max(
                    remaining,
                    key=lambda candidate: (
                        scores.get(candidate, 0) * 4
                        - abs(
                            _horizontal_distance(candidate, own_flag)
                            - target_distance
                        ),
                        min(
                            (
                                _horizontal_distance(candidate, other)
                                for other in used | set(selected)
                            ),
                            default=0,
                        ),
                        candidate,
                    ),
                )
                selected.append(point)
                remaining = [
                    candidate for candidate in remaining
                    if candidate != point
                    and _horizontal_distance(candidate, point) >= 4
                ]
            if not selected:
                raise ValueError(
                    "CTF could not find a safe spawn in each flag-area group."
                )
            used.update(selected)
            team_groups.append(selected)
        groups_by_team.append(team_groups)
    return groups_by_team


def choose_hardpoint_spawn_groups(
    candidates, hardpoint_sites, cover_scores=None
):
    """Choose nearby safe spawn sites for each team around all three points."""
    scores = cover_scores or {}
    used = set()
    groups = [[], []]
    for site in hardpoint_sites:
        for team_index in range(2):
            selected = _select_objective_spawns(
                candidates, site, scores, 2, used
            )
            if not selected:
                raise ValueError(
                    "Amped Hardpoint could not find spawns near every point."
                )
            groups[team_index].append(selected)
            used.update(selected)
    return groups


def _walkable_neighbors(point, steps=(1, 1, 1)):
    x, y, z = point
    x_step, y_step, z_step = steps
    for dx in (-x_step, 0, x_step):
        for dy in (-y_step, 0, y_step):
            for dz in (-z_step, 0, z_step):
                if dx or dy or dz:
                    yield x + dx, y + dy, z + dz


def _walkable_edge_is_clear(start, end, available):
    dx, dy, dz = (
        end[axis] - start[axis]
        for axis in range(3)
    )
    if not dx or not dz:
        return True
    intermediate_points = (
        (end[0], start[1], start[2]),
        (end[0], end[1], start[2]),
        (start[0], start[1], end[2]),
        (start[0], end[1], end[2]),
    )
    return any(point in available for point in intermediate_points)


def _walkable_components(candidates, prevent_corner_cutting=False):
    remaining = set(tuple(point) for point in candidates)
    if not remaining:
        return [], {}
    available = set(remaining)
    axes = [
        sorted({point[axis] for point in remaining})
        for axis in range(3)
    ]
    steps = tuple(
        min(
            (right - left for left, right in zip(values, values[1:])),
            default=1,
        )
        for values in axes
    )
    components = []
    component_for = {}
    while remaining:
        start = remaining.pop()
        component = {start}
        pending = deque([start])
        while pending:
            point = pending.popleft()
            for neighbor in _walkable_neighbors(point, steps):
                if (
                    neighbor in remaining
                    and (
                        not prevent_corner_cutting
                        or _walkable_edge_is_clear(point, neighbor, available)
                    )
                ):
                    remaining.remove(neighbor)
                    component.add(neighbor)
                    pending.append(neighbor)
        component_index = len(components)
        components.append(component)
        for point in component:
            component_for[point] = component_index
    return components, component_for


def _walkable_route_tree(root, candidates):
    available = set(tuple(point) for point in candidates)
    root = tuple(root)
    if root not in available:
        return {}
    axes = [
        sorted({point[axis] for point in available})
        for axis in range(3)
    ]
    steps = tuple(
        min(
            (right - left for left, right in zip(values, values[1:])),
            default=1,
        )
        for values in axes
    )
    parent_by_point = {root: None}
    pending = deque([root])
    while pending:
        point = pending.popleft()
        for neighbor in _walkable_neighbors(point, steps):
            if (
                neighbor in available
                and neighbor not in parent_by_point
                and _walkable_edge_is_clear(point, neighbor, available)
            ):
                parent_by_point[neighbor] = point
                pending.append(neighbor)
    return parent_by_point


def _walkable_route_from_tree(start, parent_by_point):
    start = tuple(start)
    if start not in parent_by_point:
        return None
    path = [start]
    while parent_by_point[path[-1]] is not None:
        path.append(parent_by_point[path[-1]])
    if len(path) < 3:
        return path

    simplified = [path[0]]
    previous_direction = tuple(
        (path[1][axis] > path[0][axis])
        - (path[1][axis] < path[0][axis])
        for axis in range(3)
    )
    for index in range(1, len(path) - 1):
        direction = tuple(
            (path[index + 1][axis] > path[index][axis])
            - (path[index + 1][axis] < path[index][axis])
            for axis in range(3)
        )
        if direction != previous_direction:
            simplified.append(path[index])
        previous_direction = direction
    simplified.append(path[-1])
    return simplified


def connected_titan_walkable_sites(candidates, titan_sites):
    """Keep titan floor sites connected to at least one spawn for each team."""
    components, component_for = _walkable_components(candidates)
    if not components:
        return []

    team_components = [set(), set()]

    for team_index, sites in enumerate(titan_sites):
        for site in sites:
            component_index = component_for.get(tuple(site))
            if component_index is not None:
                team_components[team_index].add(component_index)

    shared = team_components[0] & team_components[1]
    return sorted(
        point
        for component_index in shared
        for point in components[component_index]
    )


def lts_battery_candidates(candidates, targets, titan_sites):
    """Choose central, connected Titan floor sites accessible from both teams."""
    walkable = connected_titan_walkable_sites(candidates, titan_sites)
    return filter_lts_battery_candidates(walkable, targets, titan_sites)


def filter_lts_battery_candidates(candidates, targets, titan_sites):
    """Keep battery sites balanced between team starts and away from the pads."""
    if not candidates or len(titan_sites) < 2 or any(not sites for sites in titan_sites):
        return []

    walkable = [tuple(point) for point in candidates]
    team_targets = [tuple(target) for target in targets]
    team_sites = [
        [tuple(point) for point in sites]
        for sites in titan_sites
    ]
    team_span = math.dist(team_targets[0], team_targets[1])
    max_team_distance = max(40.0, team_span * 1.5)
    result = []
    for point in walkable:
        team_distances = [
            min(
                math.dist((point[0], point[2]), (site[0], site[2]))
                for site in sites
            )
            for sites in team_sites
        ]
        if min(team_distances) < BATTERY_MIN_SPAWN_CLEARANCE:
            continue
        if max(team_distances) > max_team_distance:
            continue
        if abs(team_distances[0] - team_distances[1]) > max(
            20.0, team_span * 0.8
        ):
            continue
        result.append(point)
    return result


def choose_battery_sites(candidates, count, seed=None):
    """Find a well-spaced plan of up to four valid battery locations."""
    count = min(max(0, int(count)), BATTERY_MAX_COUNT)
    pool = sorted(set(tuple(point) for point in candidates))
    if not pool or count == 0:
        return []

    rng = random.Random(seed)
    cells = {}
    for point in pool:
        cells.setdefault((point[0] // 16, point[2] // 16), []).append(point)
    starts = set()
    for (cell_x, cell_z), points in cells.items():
        low_x, low_z = cell_x * 16, cell_z * 16
        corners = (
            (low_x + 8, low_z + 8),
            (low_x, low_z),
            (low_x + 15, low_z),
            (low_x, low_z + 15),
            (low_x + 15, low_z + 15),
        )
        for corner in corners:
            starts.add(min(
                points,
                key=lambda point: (
                    math.dist((point[0], point[2]), corner),
                    point,
                ),
            ))
    starts = sorted(starts)
    if len(starts) > 96:
        low_x = min(point[0] for point in starts)
        high_x = max(point[0] for point in starts)
        low_z = min(point[2] for point in starts)
        high_z = max(point[2] for point in starts)
        span_x = max(1, high_x - low_x)
        span_z = max(1, high_z - low_z)
        grid_x = min(
            96,
            max(1, round(math.sqrt(96 * span_x / span_z))),
        )
        grid_z = max(1, 96 // grid_x)
        representatives = {}
        for point in starts:
            cell_x = min(
                grid_x - 1,
                int((point[0] - low_x) * grid_x / (span_x + 1)),
            )
            cell_z = min(
                grid_z - 1,
                int((point[2] - low_z) * grid_z / (span_z + 1)),
            )
            center = (
                low_x + (cell_x + 0.5) * span_x / grid_x,
                low_z + (cell_z + 0.5) * span_z / grid_z,
            )
            key = (cell_x, cell_z)
            if key not in representatives or (
                math.dist((point[0], point[2]), center),
                point,
            ) < representatives[key][0]:
                representatives[key] = (
                    (math.dist((point[0], point[2]), center), point),
                    point,
                )
        starts = sorted(point for _, point in representatives.values())
    if seed is not None:
        rng.shuffle(starts)

    best = []
    for start in starts:
        chosen = [start]
        while len(chosen) < count:
            available = [
                point for point in pool
                if all(
                    math.dist(
                        (point[0], point[2]),
                        (other[0], other[2]),
                    ) >= BATTERY_MIN_SPACING
                    for other in chosen
                )
            ]
            if not available:
                break
            point = max(
                available,
                key=lambda candidate: (
                    min(
                        math.dist(
                            (candidate[0], candidate[2]),
                            (other[0], other[2]),
                        )
                        for other in chosen
                    ),
                    rng.random() if seed is not None else 0.0,
                    -candidate[0],
                    -candidate[2],
                ),
            )
            chosen.append(point)
        if len(chosen) > len(best):
            best = chosen
        if len(best) >= count:
            return best
    return best


def lts_battery_plan(cache, battery_count, titan_seed=None, battery_seed=None):
    titan_candidates = [tuple(point) for point in cache["titan_candidates"]]
    targets = [tuple(target) for target in cache["targets"]]
    titan_sites = choose_team_spawn_sites(
        titan_candidates,
        targets,
        int(cache["titan_count"]),
        6,
        seed=titan_seed,
    )
    cached_battery_candidates = cache.get("battery_candidates")
    if cached_battery_candidates is None:
        battery_candidates = lts_battery_candidates(
            titan_candidates, targets, titan_sites
        )
    else:
        battery_candidates = filter_lts_battery_candidates(
            cached_battery_candidates, targets, titan_sites
        )
    max_sites = choose_battery_sites(
        battery_candidates, BATTERY_MAX_COUNT, battery_seed
    )
    maximum = len(max_sites)
    if maximum < BATTERY_MIN_COUNT:
        return 0, []
    if int(battery_count) <= 0:
        return maximum, []
    requested = min(max(int(battery_count), BATTERY_MIN_COUNT), maximum)
    selected = choose_battery_sites(
        battery_candidates, requested, battery_seed
    )
    return maximum, selected


def battery_capacity(cache, titan_seed=None, battery_seed=None, modes=()):
    lts_maximum = lts_battery_plan(
        cache, BATTERY_MAX_COUNT, titan_seed, battery_seed
    )[0]
    mode_set = set(modes)
    if not mode_set:
        return lts_maximum
    lts_selected = bool(mode_set & LTS_MODE_ALIASES)
    if "fra" not in mode_set:
        return lts_maximum if lts_selected else 0
    fra_maximum = len(
        choose_battery_sites(
            cache["candidates"], BATTERY_MAX_COUNT, battery_seed
        )
    )
    return min(lts_maximum, fra_maximum) if lts_selected else fra_maximum


def frontier_defense_plan(cache, seed=None, manual_locations=None):
    manual_locations = parse_manual_locations(manual_locations)
    candidates = sorted({tuple(map(int, point)) for point in cache["candidates"]})
    titan_candidates = sorted({
        tuple(map(int, point)) for point in cache["titan_candidates"]
    })
    if "harvester_candidates" not in cache:
        raise ValueError(
            "This map's spawn cache cannot verify open-sky Harvester sites. "
            "Use Rebuild from Minecraft to refresh it."
        )
    harvester_candidates = {
        tuple(map(int, point)) for point in cache["harvester_candidates"]
    }
    if not harvester_candidates:
        raise ValueError(
            "Frontier Defense could not find a Harvester site with a clear "
            "vertical area. Remove overhead blocks or choose another area, "
            "then rebuild the map from Minecraft."
        )
    scale = float(cache["scale"])
    if scale <= 0:
        raise ValueError("Frontier Defense requires a positive map scale.")
    anchor = tuple(map(float, cache["anchor"]))

    def world_to_grid(position):
        x, y, z = position
        return (
            x / scale + anchor[0] - 0.5,
            z / scale + anchor[1] - 1,
            -y / scale + anchor[2] - 0.5,
        )

    manual_harvester = (
        world_to_grid(manual_locations["frontier_defense_harvester"][0])
        if manual_locations["frontier_defense_harvester"] else None
    )
    manual_shop = (
        world_to_grid(manual_locations["frontier_defense_bank"][0])
        if manual_locations["frontier_defense_bank"] else None
    )
    if not candidates or not titan_candidates:
        raise ValueError(
            "Frontier Defense requires safe walkable sites for the Harvester "
            "and enemy Titans."
        )
    shop_candidates = {
        tuple(map(int, point))
        for point in (
            cache["shop_candidates"]
            if "shop_candidates" in cache
            else candidates
        )
    }
    if not shop_candidates:
        raise ValueError(
            "Frontier Defense could not find a shop site with solid floor "
            "and player clearance."
        )
    roofed_shop_candidates = {
        tuple(map(int, point))
        for point in cache.get("roofed_shop_candidates", [])
    }
    warnings = []
    has_navigation_grid = bool(
        cache.get("walkable_candidates")
        and cache.get("titan_walkable_candidates")
    )
    if not has_navigation_grid:
        warnings.append(
            "This map uses legacy spawn data, so route connectivity is an "
            "approximation. Rebuild from Minecraft for a more complete "
            "walkable grid."
        )
    navigation_candidates = sorted({
        tuple(map(int, point))
        for point in (cache.get("walkable_candidates") or candidates)
    } | set(candidates))
    titan_navigation_candidates = sorted({
        tuple(map(int, point))
        for point in (
            cache.get("titan_walkable_candidates") or titan_candidates
        )
    } | set(titan_candidates))

    radius_blocks = (
        FD_HARVESTER_OPEN_RADIUS_METERS * GAME_UNITS_PER_METER / scale
    )
    bucket_size = max(1, int(radius_blocks / 3))
    components, component_for = _walkable_components(
        navigation_candidates,
        prevent_corner_cutting=True,
    )
    titan_components, titan_component_for = _walkable_components(
        titan_navigation_candidates,
        prevent_corner_cutting=True,
    )
    if not components or not titan_components:
        raise ValueError(
            "Frontier Defense requires connected walkable navigation sites."
        )
    bucket_counts = defaultdict(int)
    for x, y, z in navigation_candidates:
        component_index = component_for[(x, y, z)]
        bucket_counts[
            (component_index, x // bucket_size, y, z // bucket_size)
        ] += 1
    bucket_radius = max(1, math.ceil(radius_blocks / bucket_size))
    plane_counts = defaultdict(lambda: defaultdict(int))
    for (component_index, bucket_x, y, bucket_z), count in bucket_counts.items():
        plane_counts[(component_index, y)][(bucket_x, bucket_z)] += count
    bucket_prefixes = {}
    for plane, cells in plane_counts.items():
        bucket_xs = sorted({bucket_x for bucket_x, _ in cells})
        bucket_zs = sorted({bucket_z for _, bucket_z in cells})
        bucket_x_indices = {
            value: index for index, value in enumerate(bucket_xs)
        }
        bucket_z_indices = {
            value: index for index, value in enumerate(bucket_zs)
        }
        prefix = [
            [0] * (len(bucket_zs) + 1)
            for _ in range(len(bucket_xs) + 1)
        ]
        for (bucket_x, bucket_z), count in cells.items():
            prefix[bucket_x_indices[bucket_x] + 1][
                bucket_z_indices[bucket_z] + 1
            ] = count
        for x_index in range(1, len(prefix)):
            row_sum = 0
            for z_index in range(1, len(prefix[x_index])):
                row_sum += prefix[x_index][z_index]
                prefix[x_index][z_index] = (
                    prefix[x_index - 1][z_index] + row_sum
                )
        bucket_prefixes[plane] = (bucket_xs, bucket_zs, prefix)

    def nearby_bucket_count(component_index, y, bucket_x, bucket_z):
        count = 0
        for level in (y - 1, y, y + 1):
            plane = bucket_prefixes.get((component_index, level))
            if plane is None:
                continue
            bucket_xs, bucket_zs, prefix = plane
            x_start = bisect_left(bucket_xs, bucket_x - bucket_radius)
            x_end = bisect_right(bucket_xs, bucket_x + bucket_radius)
            z_start = bisect_left(bucket_zs, bucket_z - bucket_radius)
            z_end = bisect_right(bucket_zs, bucket_z + bucket_radius)
            count += (
                prefix[x_end][z_end]
                - prefix[x_start][z_end]
                - prefix[x_end][z_start]
                + prefix[x_start][z_start]
            )
        return count

    open_scores = []
    for point in candidates:
        if point not in harvester_candidates:
            continue
        x, y, z = point
        component_index = component_for.get(point)
        if component_index is None:
            continue
        bucket_x, bucket_z = x // bucket_size, z // bucket_size
        nearby_count = nearby_bucket_count(
            component_index, y, bucket_x, bucket_z
        )
        open_scores.append((point, nearby_count))

    if not open_scores:
        raise ValueError(
            "Frontier Defense could not connect its safe spawn sites to the "
            "available walkable locations."
        )
    best_open_count = max(score for _, score in open_scores)
    if best_open_count < FD_HARVESTER_MIN_OPEN_CANDIDATES:
        warnings.append(
            "This map has limited open space for the Harvester "
            f"({best_open_count} nearby walkable sites; "
            f"{FD_HARVESTER_MIN_OPEN_CANDIDATES} is recommended)."
        )

    min_x = min(point[0] for point in candidates)
    max_x = max(point[0] for point in candidates)
    min_z = min(point[2] for point in candidates)
    max_z = max(point[2] for point in candidates)
    map_center = ((min_x + max_x) / 2, (min_z + max_z) / 2)
    def horizontal_distance_m(first, second):
        return math.dist(
            (first[0], first[2]), (second[0], second[2])
        ) * scale / GAME_UNITS_PER_METER

    def distance_m(first, second):
        return math.dist(first, second) * scale / GAME_UNITS_PER_METER

    def one_floor_per_column(points, reference):
        by_column = {}
        for point in points:
            column = (point[0], point[2])
            previous = by_column.get(column)
            if previous is None or (
                abs(point[1] - reference[1]), point[1]
            ) < (
                abs(previous[1] - reference[1]), previous[1]
            ):
                by_column[column] = point
        return list(by_column.values())

    component_points = defaultdict(list)
    component_shop_points = defaultdict(list)
    titan_component_points = defaultdict(list)
    component_open_scores = defaultdict(list)
    best_score_by_component = {}
    for point in candidates:
        component_index = component_for.get(point)
        if component_index is not None:
            component_points[component_index].append(point)
    for point in shop_candidates:
        component_index = component_for.get(point)
        if component_index is not None:
            component_shop_points[component_index].append(point)
    for point in titan_candidates:
        component_index = titan_component_for.get(point)
        if component_index is not None:
            titan_component_points[component_index].append(point)
    for point, score in open_scores:
        component_index = component_for[point]
        component_open_scores[component_index].append((point, score))
        best_score_by_component[component_index] = max(
            score, best_score_by_component.get(component_index, 0)
        )

    titan_components_with_sites = set(titan_component_points)

    def nearby_titan_component(point):
        for radius in range(9):
            matching_components = set()
            for dx in range(-radius, radius + 1):
                for dy in range(-radius, radius + 1):
                    for dz in range(-radius, radius + 1):
                        if max(abs(dx), abs(dy), abs(dz)) != radius:
                            continue
                        component_index = titan_component_for.get(
                            (point[0] + dx, point[1] + dy, point[2] + dz)
                        )
                        if component_index in titan_components_with_sites:
                            matching_components.add(component_index)
            if matching_components:
                return min(matching_components)
        return None

    rng = random.Random(seed)
    component_order = sorted(
        best_score_by_component,
        key=lambda component_index: (
            -best_score_by_component[component_index],
            min(component_points[component_index]),
        ),
    )
    viable_locations = []
    for component_index in component_order:
        locations = sorted(
            component_open_scores[component_index],
            key=lambda item: (
                -item[1],
                math.dist((item[0][0], item[0][2]), map_center),
                item[0],
            ),
        )
        component_viable_count = 0
        for point, score in locations:
            titan_component_index = nearby_titan_component(point)
            if titan_component_index is None:
                continue
            reachable_candidates = one_floor_per_column(
                component_points[component_index], point
            )
            reachable_titan_candidates = one_floor_per_column(
                titan_component_points[titan_component_index], point
            )
            if not reachable_candidates or not reachable_titan_candidates:
                continue
            viable_locations.append(
                (
                    point,
                    score,
                    reachable_candidates,
                    reachable_titan_candidates,
                )
            )
            component_viable_count += 1
            if component_viable_count == 32:
                break
    if not viable_locations:
        raise ValueError(
            "Frontier Defense could not find a Harvester area connected to "
            "safe infantry and Titan spawn sites."
        )
    roomy_locations = [
        location for location in viable_locations
        if location[1] >= FD_HARVESTER_MIN_OPEN_CANDIDATES
    ]
    if roomy_locations:
        viable_locations = roomy_locations

    def harvester_rank(location):
        point, score, _, titan_sites = location
        titan_distances = [
            horizontal_distance_m(site, point)
            for site in titan_sites
        ]
        far_site_count = sum(
            distance >= FD_MIN_TITAN_SPAWN_DISTANCE_METERS
            for distance in titan_distances
        )
        farthest_sites = sorted(titan_distances, reverse=True)
        return (
            min(far_site_count, FD_MIN_SPAWN_SITE_COUNT),
            farthest_sites[0],
            sum(farthest_sites[:FD_MIN_SPAWN_SITE_COUNT]),
            score,
        )

    best_rank = max(map(harvester_rank, viable_locations))
    best_locations = [
        location for location in viable_locations
        if harvester_rank(location) == best_rank
    ]
    (
        harvester,
        chosen_open_score,
        flat_candidates,
        titan_floor_candidates,
    ) = rng.choice(best_locations)
    harvester_component_site = harvester
    if manual_harvester is not None:
        nearby_harvester_sites = [
            point for point in harvester_candidates
            if (
                point in component_for
                and horizontal_distance_m(point, manual_harvester) < 15
            )
        ]
        if not nearby_harvester_sites:
            raise ValueError(
                "The manual Frontier Defense Harvester location must be "
                "within 15 m of a connected, open-sky Harvester site."
            )
        harvester_component_site = min(
            nearby_harvester_sites,
            key=lambda point: (
                distance_m(point, manual_harvester),
                point,
            ),
        )
        component_index = component_for[harvester_component_site]
        titan_component_index = nearby_titan_component(
            harvester_component_site
        )
        if titan_component_index is None:
            raise ValueError(
                "The manual Frontier Defense Harvester location is not "
                "connected to safe Titan spawn sites."
            )
        flat_candidates = one_floor_per_column(
            component_points[component_index],
            harvester_component_site,
        )
        titan_floor_candidates = one_floor_per_column(
            titan_component_points[titan_component_index],
            harvester_component_site,
        )
        if not flat_candidates or not titan_floor_candidates:
            raise ValueError(
                "The manual Frontier Defense Harvester location has no "
                "connected safe player and Titan spawn sites."
            )
        chosen_open_score = best_score_by_component[component_index]
        harvester = manual_harvester

    infantry_route_tree = _walkable_route_tree(
        harvester_component_site,
        navigation_candidates,
    )
    flat_candidates = [
        point for point in flat_candidates
        if point in infantry_route_tree
    ]
    if not flat_candidates:
        raise ValueError(
            "Frontier Defense could not find a safe infantry route to the "
            "Harvester."
        )

    titan_component_index = titan_component_for.get(
        tuple(titan_floor_candidates[0])
    )
    if titan_component_index is None:
        raise ValueError(
            "Frontier Defense could not connect its Titan sites to a "
            "walkable route."
        )
    titan_route_root = min(
        titan_component_points[titan_component_index],
        key=lambda point: (
            distance_m(point, harvester_component_site),
            point,
        ),
    )
    titan_route_tree = _walkable_route_tree(
        titan_route_root,
        titan_navigation_candidates,
    )
    titan_floor_candidates = [
        point for point in titan_floor_candidates
        if point in titan_route_tree
    ]
    if not titan_floor_candidates:
        raise ValueError(
            "Frontier Defense could not find a safe Titan route to the "
            "Harvester."
        )

    ground_options = [
        point for point in flat_candidates
        if horizontal_distance_m(point, harvester)
        >= FD_PLAYER_RESPAWN_MIN_HARVESTER_DISTANCE_METERS
    ]
    if ground_options:
        ground_spawn = min(
            ground_options,
            key=lambda point: (
                horizontal_distance_m(point, harvester),
                abs(point[1] - harvester[1]),
                point,
            ),
        )
    else:
        warnings.append(
            "There is no connected player respawn site at least "
            f"{FD_PLAYER_RESPAWN_MIN_HARVESTER_DISTANCE_METERS} m from the "
            "Harvester; using the farthest safe site available."
        )
        ground_spawn = max(
            flat_candidates,
            key=lambda point: (
                horizontal_distance_m(point, harvester),
                -abs(point[1] - harvester[1]),
            ),
        )
    if manual_shop is not None:
        shop = manual_shop
        shop_is_roofed = False
    else:
        shop_locations = one_floor_per_column(
            component_shop_points[component_for[harvester_component_site]],
            ground_spawn,
        )
        nearby_shop_locations = [
            point for point in shop_locations
            if (
                FD_SHOP_MIN_HARVESTER_DISTANCE_METERS
                <= distance_m(point, harvester)
                < FD_SHOP_MAX_DISTANCE_METERS
            )
        ]
        separated_shop_locations = [
            point for point in nearby_shop_locations
            if distance_m(point, ground_spawn) >= FD_SHOP_MIN_SEPARATION_METERS
        ]
        if separated_shop_locations:
            shop_options = separated_shop_locations
        else:
            shop_options = [
                point for point in nearby_shop_locations
                if point != harvester and point != ground_spawn
            ]
            if shop_options:
                warnings.append(
                    "The connected FD shop area is very small; the shop may "
                    "be closer than 2 m to the player spawn."
                )
        if not shop_options:
            raise ValueError(
                "Frontier Defense could not find a separate solid-floor shop "
                "site between "
                f"{FD_SHOP_MIN_HARVESTER_DISTANCE_METERS} and "
                f"{FD_SHOP_MAX_DISTANCE_METERS} m from the Harvester."
            )
        covered_shop_options = [
            point for point in shop_options
            if point in roofed_shop_candidates
        ]
        shop_is_roofed = bool(covered_shop_options)
        if covered_shop_options:
            shop_options = covered_shop_options
        else:
            warnings.append(
                "No covered, connected FD shop site is available between "
                f"{FD_SHOP_MIN_HARVESTER_DISTANCE_METERS} and "
                f"{FD_SHOP_MAX_DISTANCE_METERS} m; using an accessible open "
                "site."
            )
        shop = min(
            shop_options,
            key=lambda point: (
                distance_m(point, ground_spawn),
                distance_m(point, harvester),
                point,
            ),
        )

    def spread_sites(
        points,
        minimum_distance,
        desired_count,
        label,
        preferred_only=False,
        farthest_fallback=False,
    ):
        eligible = list(points)
        if not eligible:
            raise ValueError(
                f"Frontier Defense has no connected safe {label} spawn sites."
            )
        preferred = [
            point for point in eligible
            if horizontal_distance_m(point, harvester) >= minimum_distance
        ]
        use_preferred = bool(
            preferred
            and (
                preferred_only
                or len(preferred) >= min(FD_MIN_SPAWN_SITE_COUNT, len(eligible))
            )
        )
        remaining = preferred if use_preferred else eligible
        selected = []
        remaining = list(remaining)
        while remaining and len(selected) < desired_count:
            if selected:
                if farthest_fallback and not use_preferred:
                    point = max(
                        remaining,
                        key=lambda candidate: (
                            horizontal_distance_m(candidate, harvester),
                            min(
                                horizontal_distance_m(candidate, other)
                                for other in selected
                            ),
                            rng.random(),
                        ),
                    )
                else:
                    point = max(
                        remaining,
                        key=lambda candidate: (
                            min(
                                horizontal_distance_m(candidate, other)
                                for other in selected
                            ),
                            horizontal_distance_m(candidate, harvester),
                            rng.random(),
                        ),
                    )
            else:
                point = max(
                    remaining,
                    key=lambda candidate: (
                        horizontal_distance_m(candidate, harvester),
                        rng.random(),
                    ),
                )
            selected.append(point)
            remaining.remove(point)
        return selected

    infantry_sites = spread_sites(
        flat_candidates,
        FD_MIN_INFANTRY_SPAWN_DISTANCE_METERS,
        8,
        "infantry",
        preferred_only=True,
        farthest_fallback=True,
    )
    titan_sites = spread_sites(
        titan_floor_candidates,
        FD_MIN_TITAN_SPAWN_DISTANCE_METERS,
        6,
        "Titan",
        farthest_fallback=True,
    )
    infantry_distances = [
        horizontal_distance_m(point, harvester)
        for point in infantry_sites
    ]
    titan_distances = [
        horizontal_distance_m(point, harvester)
        for point in titan_sites
    ]
    infantry_at_recommended_distance = sum(
        distance >= FD_MIN_INFANTRY_SPAWN_DISTANCE_METERS
        for distance in infantry_distances
    )
    titans_at_recommended_distance = sum(
        distance >= FD_MIN_TITAN_SPAWN_DISTANCE_METERS
        for distance in titan_distances
    )
    if infantry_at_recommended_distance < FD_MIN_SPAWN_SITE_COUNT:
        farthest_infantry_distance = max(infantry_distances, default=0)
        warnings.append(
            "This map is small for Frontier Defense: only "
            f"{infantry_at_recommended_distance} connected infantry sites "
            f"meet the recommended {FD_MIN_INFANTRY_SPAWN_DISTANCE_METERS} m; "
            f"the farthest selected sites reach "
            f"{farthest_infantry_distance:.0f} m."
        )
    if titans_at_recommended_distance < FD_MIN_SPAWN_SITE_COUNT:
        farthest_titan_distance = max(titan_distances, default=0)
        warnings.append(
            "This map is small for Frontier Defense: Titans will use the "
            "farthest connected sites available "
            f"({farthest_titan_distance:.0f} m maximum; "
            f"{FD_MIN_TITAN_SPAWN_DISTANCE_METERS} m recommended)."
        )
    safe_drop_pod_candidates = [
        point for point in flat_candidates
        if horizontal_distance_m(point, harvester)
        >= FD_PLAYER_RESPAWN_MIN_HARVESTER_DISTANCE_METERS
    ]
    drop_pod_candidates = [
        point for point in safe_drop_pod_candidates
        if horizontal_distance_m(point, harvester) <= 35
    ]
    if not drop_pod_candidates:
        if safe_drop_pod_candidates:
            warnings.append(
                "There is no preferred drop-pod distance around the "
                "Harvester; using connected sites at least "
                f"{FD_PLAYER_RESPAWN_MIN_HARVESTER_DISTANCE_METERS} m away."
            )
            drop_pod_candidates = safe_drop_pod_candidates
        else:
            warnings.append(
                "There is no connected drop-pod site at least "
                f"{FD_PLAYER_RESPAWN_MIN_HARVESTER_DISTANCE_METERS} m from "
                "the Harvester; using the farthest safe site available."
            )
            drop_pod_candidates = [
                max(
                    flat_candidates,
                    key=lambda point: horizontal_distance_m(
                        point, harvester
                    ),
                )
            ]
    drop_pod_sites = spread_sites(
        drop_pod_candidates,
        0,
        min(4, len(drop_pod_candidates)),
        "player drop-pod",
    )

    def route_to_harvester(start, parent_by_point):
        route = _walkable_route_from_tree(start, parent_by_point)
        if route is None:
            raise ValueError(
                "Frontier Defense selected a spawn site without a safe "
                "route to the Harvester."
            )
        harvester_point = tuple(harvester)
        if route[-1] != harvester_point:
            route.append(harvester_point)
        return route

    infantry_routes = [
        route_to_harvester(point, infantry_route_tree)
        for point in infantry_sites
    ]
    titan_routes = [
        route_to_harvester(point, titan_route_tree)
        for point in titan_sites
    ]
    return {
        "harvester": harvester,
        "ground_spawn": ground_spawn,
        "shop": shop,
        "shop_is_roofed": shop_is_roofed,
        "infantry_spawns": infantry_sites,
        "titan_spawns": titan_sites,
        "infantry_routes": infantry_routes,
        "titan_routes": titan_routes,
        "drop_pod_spawns": drop_pod_sites,
        "open_area_candidate_count": chosen_open_score,
        "warnings": warnings,
        "warning": "\n".join(warnings) if warnings else None,
    }


def frontier_defense_map_script(
    cache, seed=None, plan=None, manual_locations=None, wave_plan=None
):
    plan = plan or frontier_defense_plan(
        cache, seed, manual_locations=manual_locations
    )
    wave_plan = wave_plan or frontier_defense_wave_plan(seed)
    anchor = tuple(map(float, cache["anchor"]))
    middle = tuple(map(float, cache["middle"]))
    scale = float(cache["scale"])

    def origin_and_yaw(point, lift=2):
        x, y, z = point
        origin = (
            (x + 0.5 - anchor[0]) * scale,
            -(z + 0.5 - anchor[2]) * scale,
            (y + 1 - anchor[1]) * scale + lift,
        )
        yaw = round(math.degrees(math.atan2(
            -(middle[1] - z - 0.5),
            middle[0] - x - 0.5,
        )))
        return origin, yaw

    def vector(point, lift=2):
        origin, _ = origin_and_yaw(point, lift)
        return "< " + ", ".join(f"{value:.1f}" for value in origin) + " >"

    def vector_route(points):
        return "[ " + ", ".join(vector(point) for point in points) + " ]"

    def angles(point):
        _, yaw = origin_and_yaw(point)
        return f"< 0, {yaw}, 0 >"

    def fd_call(name, *arguments):
        return f'\t{name}( {", ".join(arguments)} )'

    def fd_array_append(name, value):
        return f"\t{name}.append( {value} )"

    def fd_table_set(table_name, key, value):
        return f'\troutes["{key}"] <- {value}'

    lines = [
        "// Cartography FD generated support v1",
        "global function initFrontierDefenseData",
        "void function initFrontierDefenseData()",
        "{",
        "\tuseCustomFDLoad = true",
        ' printt("[Cartography FD] Initializing generated Frontier Defense data")',
        "\tAddCallback_RegisterCustomFDContent( MC2NS_RegisterFrontierDefenseContent )",
        ' printt("[Cartography FD] Custom content callback registered")',
        fd_call("PlaceFDShop", vector(plan["shop"]), angles(plan["shop"])),
        fd_call(
            "SetFDGroundSpawn",
            vector(plan["ground_spawn"]),
            angles(plan["ground_spawn"]),
        ),
        fd_call(
            "OverrideFDHarvesterLocation",
            vector(plan["harvester"]),
            angles(plan["harvester"]),
        ),
        fd_call("SetFDAIDefenseLocation", vector(plan["harvester"])),
        fd_call("AddWaveAnnouncement", '"fd_introMedium"'),
        fd_call("AddWaveAnnouncement", '"fd_waveTypeInfantry"'),
        fd_call("AddWaveAnnouncement", '"fd_waveTypeTitanMortar"'),
    ]
    for point in plan["drop_pod_spawns"]:
        lines.append(fd_call("AddFDDropPodSpawn", vector(point, lift=0)))

    lines.extend([
        "}",
        "void function MC2NS_RegisterFrontierDefenseContent()",
        "{",
        ' printt("[Cartography FD] RegisterCustomFDContent invoked")',
        (
            ' printt("[Cartography FD] Registering '
            f'{len(wave_plan["waves"])} generated waves")'
        ),
    ])
    for index, route in enumerate(plan["infantry_routes"]):
        lines.append(
            fd_table_set(
                "routes",
                f"mc2ns_infantry_{index}",
                vector_route(route),
            )
        )
    for index, route in enumerate(plan["titan_routes"]):
        lines.append(
            fd_table_set(
                "routes",
                f"mc2ns_titan_{index}",
                vector_route(route),
            )
        )

    for wave_number, wave_data in enumerate(
        wave_plan["waves"], start=1
    ):
        wave = f"wave{wave_number}"
        lines.append(f"\tarray<WaveSpawnEvent> {wave} = []")
        infantry_event_index = 0
        titan_event_index = 0
        for spawn_event in wave_data["spawn_events"]:
            spawn_type = spawn_event["type"]
            spawn_amount = spawn_event["amount"]
            wait_time = spawn_event["wait_time"]
            is_titan = spawn_type in FD_WAVE_TITAN_TYPES
            is_reaper = spawn_type in FD_WAVE_REAPER_TYPES
            if not is_titan and not is_reaper:
                lines.append(
                    fd_call(
                        "WaveSpawn_WaitEnemyAliveAmount",
                        wave,
                        "( MID_SPEC_MAX_AI_COUNT "
                        f"- {spawn_amount} )",
                        "eFDHT.SMALL",
                    )
                )
            lines.append(
                fd_call(
                    "WaveSpawn_WaitEnemyAliveAmount",
                    wave,
                    "( AI_HARD_LIMIT "
                    f"- {spawn_amount} )",
                    "eFDHT.ALL",
                )
            )
            if is_titan or is_reaper:
                titan_index = (
                    titan_event_index + wave_number - 1
                ) % len(plan["titan_spawns"])
                point = plan["titan_spawns"][titan_index]
                spawn_function = (
                    "WaveSpawn_ReaperSpawn"
                    if is_reaper
                    else "WaveSpawn_TitanSpawn"
                )
                lines.append(
                    fd_call(
                        spawn_function,
                        wave,
                        f'"{spawn_type}"',
                        vector(point),
                        str(origin_and_yaw(point)[1]),
                        f'"mc2ns_titan_{titan_index}"',
                        f"{wait_time:.2f}",
                    )
                )
                titan_event_index += 1
            else:
                infantry_index = (
                    infantry_event_index + wave_number - 1
                ) % len(plan["infantry_spawns"])
                point = plan["infantry_spawns"][infantry_index]
                lines.append(
                    fd_call(
                        "WaveSpawn_InfantrySpawn",
                        wave,
                        f'"{spawn_type}"',
                        vector(point),
                        str(origin_and_yaw(point)[1]),
                        f'"mc2ns_infantry_{infantry_index}"',
                        f"{wait_time:.2f}",
                        '""',
                        "0.0",
                        "eFDSD.ALL",
                        str(spawn_amount),
                    )
                )
                infantry_event_index += 1
        lines.extend([
            fd_call("WaveSpawn_WaitEnemyAliveAmount", wave, "0"),
            fd_array_append("WaveSpawnEvents", wave),
            (
                f' printt("[Cartography FD] Added generated wave '
                f'{wave_number} to WaveSpawnEvents")'
            ),
        ])

    lines.append(
        fd_call(
            "AddTestTargetPosForStationaryPositionValidation",
            vector(plan["harvester"]),
        )
    )
    for point in plan["infantry_spawns"]:
        lines.append(
            fd_call(
                "AddStationaryAIPosition",
                vector(point),
                "eStationaryAIPositionTypes.MORTAR_SPECTRE",
            )
        )
    for point in plan["titan_spawns"]:
        for stationary_type in (
            "MORTAR_TITAN",
            "SNIPER_TITAN",
            "LAUNCHER_REAPER",
        ):
            lines.append(
                fd_call(
                    "AddStationaryAIPosition",
                    vector(point),
                    f"eStationaryAIPositionTypes.{stationary_type}",
                )
            )
    lines.extend([
        (
            f' printt("[Cartography FD] Registered '
            f'{len(wave_plan["waves"])} generated waves")'
        ),
        "}",
        "// Cartography FD generated support end",
    ])
    return "\n".join(lines) + "\n"


def spawn_entity_payload(
    cache,
    pilot_seed=None,
    titan_seed=None,
    battery_seed=None,
    battery_count=0,
    modes=(),
    ctf_seed=None,
    cp_seed=None,
    npc_seed=None,
    bank_seed=None,
    manual_ctf_flag_spawns=None,
    manual_locations=None,
):
    modes = set(modes)
    ctf_enabled = bool(modes & CTF_MODE_ALIASES)
    hardpoint_enabled = "cp" in modes
    live_fire_enabled = bool(modes & LIVE_FIRE_MODE_ALIASES)
    attrition_enabled = "aitdm" in modes
    bounty_enabled = "at" in modes
    ai_modes_enabled = attrition_enabled or bounty_enabled
    candidates = [tuple(point) for point in cache["candidates"]]
    initial_candidates = [
        tuple(point)
        for point in cache.get("initial_candidates", candidates)
    ]
    titan_candidates = [tuple(point) for point in cache["titan_candidates"]]
    targets = [tuple(target) for target in cache["targets"]]
    cover_scores = {
        point: score
        for point, score in zip(candidates, cache["pilot_cover_scores"])
    }
    initial_cover_scores = {
        point: score
        for point, score in zip(
            initial_candidates,
            cache.get(
                "initial_pilot_cover_scores",
                cache["pilot_cover_scores"],
            ),
        )
    }
    initial_cover_scores.update({
        point: 0
        for point in initial_candidates
        if point not in initial_cover_scores
    })
    anchor = tuple(cache["anchor"])
    middle = tuple(cache["middle"])
    scale = float(cache["scale"])
    manual_ctf_flag_spawns = parse_manual_ctf_flag_spawns(
        manual_ctf_flag_spawns
    )
    manual_locations = parse_manual_locations(manual_locations)

    def world_to_grid(position):
        x, y, z = position
        return (
            x / scale + anchor[0] - 0.5,
            z / scale + anchor[1] - 1,
            -y / scale + anchor[2] - 0.5,
        )

    pilot_sites = choose_pilot_spawn_sites(
        candidates,
        cover_scores,
        targets,
        max(
            PILOT_SPAWN_SITES_PER_TEAM,
            int(cache["pilot_count"]),
        ),
        pilot_seed,
    )
    evacuation_candidates = [
        tuple(point)
        for point in cache.get("evacuation_candidates", ())
    ]
    evac_sites = distributed_spawn_sites(
        evacuation_candidates,
        min(4, len(evacuation_candidates)),
        excluded=pilot_sites[0] + pilot_sites[1],
        min_distance=12,
    )
    if not evac_sites and evacuation_candidates:
        evac_sites = distributed_spawn_sites(
            evacuation_candidates,
            min(4, len(evacuation_candidates)),
            min_distance=0,
        )
    titan_sites = choose_team_spawn_sites(
        titan_candidates,
        targets,
        int(cache["titan_count"]),
        6,
        seed=titan_seed,
    )
    ffa_sites = best_effort_distributed_spawn_sites(
        candidates,
        max(
            FFA_SPAWN_SITE_TARGET,
            int(cache.get("ffa_count", FFA_SPAWN_SITE_TARGET)),
        ),
        min_distance=6,
    )
    titan_ffa_sites = (
        distributed_spawn_sites(
            titan_candidates,
            min(2 * int(cache["titan_count"]), len(titan_candidates)),
            min_distance=6,
            seed=titan_seed,
        )
        if "tffa" in modes else []
    )
    manual_live_fire_flag = manual_locations["live_fire_flag"]
    live_fire_sites = (
        [world_to_grid(manual_live_fire_flag[0])]
        if live_fire_enabled and manual_live_fire_flag
        else (
            distributed_spawn_sites(candidates, 1, seed=ctf_seed)
            if live_fire_enabled else []
        )
    )
    if ctf_enabled and manual_ctf_flag_spawns:
        ctf_flag_sites = [
            (
                point[0] / scale + anchor[0] - 0.5,
                point[2] / scale + anchor[1] - 1,
                -point[1] / scale + anchor[2] - 0.5,
            )
            for point in manual_ctf_flag_spawns
        ]
    else:
        ctf_flag_sites = (
            choose_ctf_flag_sites(candidates, ctf_seed) if ctf_enabled else []
        )
    ctf_spawn_groups = (
        choose_ctf_spawn_groups(candidates, ctf_flag_sites, cover_scores)
        if ctf_enabled else [[], []]
    )
    hardpoint_sites = (
        [
            world_to_grid(position)
            for position in manual_locations["hardpoints"]
        ]
        if hardpoint_enabled and manual_locations["hardpoints"]
        else choose_hardpoint_sites(candidates, cover_scores, cp_seed)
        if hardpoint_enabled else []
    )
    hardpoint_spawn_groups = (
        choose_hardpoint_spawn_groups(candidates, hardpoint_sites, cover_scores)
        if hardpoint_enabled else [[], []]
    )
    manual_spawn_targets = [
        (
            world_to_grid(manual_locations[key][0])
            if manual_locations[key] else None
        )
        for key in (
            "initial_spawn_set_team_a",
            "initial_spawn_set_team_b",
        )
    ]
    team_pilot_modes = {
        "tdm", "cp", "ctf", "ctf_comp", "speedball", "rocket_lf",
        "holopilot_lf", "mfd", "gg", "chamber", "sns", "tt", "inf",
        "kr", "ps", "aitdm", "at", "fd", "arena", "hidden", "sbox",
    }
    team_titan_modes = {
        "tdm", "lts", "alts", "turbo_lts", "ttdm", "attdm", "turbo_ttdm",
    }
    active_pilot_zone_modes = modes & PILOT_RESPAWN_ZONE_MODES
    active_titan_zone_modes = modes & TITAN_RESPAWN_ZONE_MODES
    active_titan_brawl_zone_modes = (
        active_titan_zone_modes & TITAN_BRAWL_MODE_ALIASES
    )
    manual_pilot_respawn_sites = (
        choose_manual_respawn_sites(
            candidates,
            [
                world_to_grid(position)
                for position in manual_locations["pilot_respawn_zones"]
            ],
            max(
                int(cache["pilot_count"]),
                len(manual_locations["pilot_respawn_zones"]),
            ),
            scale,
            4,
            cover_scores=cover_scores,
            label="Pilot respawn",
        )
        if active_pilot_zone_modes
        and manual_locations["pilot_respawn_zones"]
        else []
    )
    titan_zone_count = int(cache["titan_count"])
    if "tffa" in active_titan_zone_modes:
        titan_zone_count = max(
            titan_zone_count,
            2 * int(cache["titan_count"]),
        )
    manual_titan_respawn_sites = (
        choose_manual_respawn_sites(
            titan_candidates,
            [
                world_to_grid(position)
                for position in manual_locations["titan_respawn_zones"]
            ],
            max(
                titan_zone_count,
                len(manual_locations["titan_respawn_zones"]),
            ),
            scale,
            6,
            label="Titan respawn",
        )
        if active_titan_zone_modes
        and manual_locations["titan_respawn_zones"]
        else []
    )

    def prioritize_manual_initial_sites(
        default_sites,
        available_sites,
        active_modes,
        min_distances,
        site_cover_scores=None,
    ):
        prioritized = [list(sites) for sites in default_sites]
        if not modes & active_modes:
            return prioritized
        manual_teams = [
            index for index, target in enumerate(manual_spawn_targets)
            if target is not None
        ]
        if not manual_teams:
            return prioritized
        used = [
            point
            for index, sites in enumerate(prioritized)
            if index not in manual_teams
            for point in sites
        ]
        for team_index in manual_teams:
            team_sites = available_sites
            if ctf_enabled:
                own_flag = ctf_flag_sites[team_index]
                enemy_flag = ctf_flag_sites[1 - team_index]
                team_sites = [
                    point for point in available_sites
                    if math.dist(
                        (point[0], point[2]),
                        (own_flag[0], own_flag[2]),
                    )
                    < math.dist(
                        (point[0], point[2]),
                        (enemy_flag[0], enemy_flag[2]),
                    )
                ]
            selected = choose_manual_initial_spawn_sites(
                team_sites,
                manual_spawn_targets[team_index],
                len(prioritized[team_index]),
                scale,
                cover_scores=site_cover_scores,
                min_distances=min_distances,
                used=used,
            )
            prioritized[team_index] = selected
            used.extend(selected)
        return prioritized

    initial_pilot_count = min(
        int(cache.get("initial_pilot_count", cache["pilot_count"])),
        len(initial_candidates) // 2,
    )
    initial_pilot_sites = choose_pilot_spawn_sites(
        initial_candidates,
        initial_cover_scores,
        targets,
        initial_pilot_count,
        pilot_seed,
    )
    initial_pilot_sites = prioritize_manual_initial_sites(
        initial_pilot_sites,
        initial_candidates,
        team_pilot_modes,
        (4, 3, 2),
        initial_cover_scores,
    )
    initial_titan_sites = prioritize_manual_initial_sites(
        titan_sites,
        titan_candidates,
        team_titan_modes,
        (6, 5, 4),
    )
    ai_drop_sites = (
        choose_team_spawn_sites(
            candidates,
            targets,
            min(8, max(4, len(candidates) // 4)),
            12,
            seed=npc_seed,
        )
        if attrition_enabled else [[], []]
    )
    ai_dropship_sites = (
        set(choose_attrition_dropship_sites(ai_drop_sites))
        if attrition_enabled else set()
    )
    camp_sites = (
        choose_attrition_camp_sites(candidates, seed=npc_seed)
        if bounty_enabled else []
    )
    manual_bounty_banks = manual_locations["bounty_banks"]
    bank_sites = (
        [
            world_to_grid(position)
            for position in manual_bounty_banks
        ]
        if bounty_enabled and manual_bounty_banks
        else choose_attrition_bank_sites(
            candidates,
            camp_sites,
            seed=bank_seed,
            min_distance=(
                ATTRITION_BANK_MIN_SEPARATION_METERS
                * GAME_UNITS_PER_METER
                / scale
            ),
        )
        if bounty_enabled else []
    )
    if modes:
        battery_modes = modes & LTS_MODE_ALIASES
        free_agent_batteries = "fra" in modes
    else:
        battery_modes = {"lts"}
        free_agent_batteries = False
    manual_lts_batteries = manual_locations["lts_batteries"]
    _, lts_battery_sites = lts_battery_plan(
        cache,
        battery_count if battery_modes and not manual_lts_batteries else 0,
        titan_seed,
        battery_seed,
    )
    if battery_modes and manual_lts_batteries:
        lts_battery_sites = [
            world_to_grid(position) for position in manual_lts_batteries
        ]
    free_agent_battery_sites = (
        choose_battery_sites(candidates, battery_count, battery_seed)
        if free_agent_batteries else []
    )

    def origin_and_yaw(point, lift=2):
        x, y, z = point
        origin = (
            (x + 0.5 - anchor[0]) * scale,
            -(z + 0.5 - anchor[2]) * scale,
            (y + 1 - anchor[1]) * scale + lift,
        )
        yaw = round(math.degrees(math.atan2(
            -(middle[1] - z - 0.5),
            middle[0] - x - 0.5,
        )))
        return origin, yaw

    entities = []

    def add_entity(**values):
        lines = ["{"]
        lines.extend(f'"{key}" "{value}"' for key, value in values.items())
        lines.append("}")
        entities.append("\n".join(lines) + "\n")

    for point in evac_sites:
        origin, yaw = origin_and_yaw(
            point,
            lift=EVAC_CLEARANCE_METERS * GAME_UNITS_PER_METER,
        )
        add_entity(
            classname="info_target",
            script_name="mrvn_evac_node",
            origin=" ".join(f"{value:g}" for value in origin),
            angles=f"0 {yaw} 0",
        )

    for team_index, (team, sites) in enumerate(zip((2, 3), pilot_sites)):
        for site_index, point in enumerate(sites):
            origin, yaw = origin_and_yaw(point)
            values = dict(
                classname="info_spawnpoint_human",
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                teamnum=str(team),
                targetname=f"mrvn_pilot_spawn_team_{team}_site_{site_index}",
            )
            for mode in FFA_MODE_ALIASES:
                values[f"gamemode_{mode}"] = "0"
            values["gamemode_ffa"] = "0"
            values["gamemode_tffa"] = "0"
            if modes & CTF_MODE_ALIASES:
                values["gamemode_ctf"] = "0"
                values["gamemode_ctf_comp"] = "0"
            if hardpoint_enabled:
                values["gamemode_cp"] = "0"
            for mode in active_pilot_zone_modes:
                values[f"gamemode_{mode}"] = "0"
            add_entity(**values)

        manual_start = bool(
            manual_spawn_targets[team_index] is not None
            and modes & team_pilot_modes
        )
        for site_index, point in enumerate(initial_pilot_sites[team_index]):
            origin, yaw = origin_and_yaw(point)
            values = dict(
                classname="info_spawnpoint_human_start",
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                teamnum=str(team),
                targetname=f"mrvn_pilot_start_team_{team}_site_{site_index}",
            )
            for mode in FFA_MODE_ALIASES:
                values[f"gamemode_{mode}"] = "0"
            values["gamemode_ffa"] = "0"
            values["gamemode_tffa"] = "0"
            if modes & CTF_MODE_ALIASES:
                values["gamemode_ctf"] = (
                    "1" if manual_start and "ctf" in modes else "0"
                )
                values["gamemode_ctf_comp"] = (
                    "1" if manual_start and "ctf_comp" in modes else "0"
                )
            if hardpoint_enabled:
                values["gamemode_cp"] = "1" if manual_start else "0"
            add_entity(**values)

        for site_index, point in enumerate(initial_pilot_sites[team_index][:2]):
            origin, yaw = origin_and_yaw(point, lift=512)
            add_entity(
                classname="info_spawnpoint_dropship_start",
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                teamnum=str(team),
                targetname=(
                    f"mrvn_pilot_dropship_start_team_{team}_site_{site_index}"
                ),
            )

    for team in (2, 3):
        for site_index, point in enumerate(manual_pilot_respawn_sites):
            origin, yaw = origin_and_yaw(point)
            mode_filters = {
                f"gamemode_{mode}": (
                    "1" if mode in active_pilot_zone_modes else "0"
                )
                for mode in sorted(SPAWN_MODE_ALIASES)
            }
            add_entity(
                classname="info_spawnpoint_human",
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                teamnum=str(team),
                targetname=(
                    f"mrvn_pilot_respawn_zone_team_{team}_site_{site_index}"
                ),
                **mode_filters,
            )

    def add_mode_spawn(team, point, mode, group_name):
        origin, yaw = origin_and_yaw(point)
        spawn_classes = ("info_spawnpoint_human",)
        if (
            manual_spawn_targets[team - 2] is None
            or not modes & team_pilot_modes
        ):
            spawn_classes += ("info_spawnpoint_human_start",)
        for classname in spawn_classes:
            add_entity(
                classname=classname,
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                teamnum=str(team),
                targetname=f"mrvn_{mode}_spawn_{group_name}",
                gamemode_tdm="0",
                gamemode_lts="0",
                gamemode_ffa="0",
                gamemode_ctf="1" if mode == "ctf" else "0",
                gamemode_ctf_comp=(
                    "1" if "ctf_comp" in modes else "0"
                ),
                gamemode_cp="1" if mode == "cp" else "0",
            )

    for index, point in enumerate(ffa_sites):
        origin, yaw = origin_and_yaw(point)
        ffa_filters = {
            "gamemode_ffa": "1",
            "gamemode_tdm": "0",
            "gamemode_lts": "0",
            **{
                f"gamemode_{mode}": "1" if mode in modes else "0"
                for mode in FFA_MODE_ALIASES
                if mode != "ffa"
            },
        }
        for classname, targetname in (
            ("info_spawnpoint_human", f"mrvn_ffa_spawn_{index}"),
            ("info_spawnpoint_human_start", f"mrvn_ffa_start_{index}"),
        ):
            add_entity(
                classname=classname,
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                teamnum="-1",
                targetname=targetname,
                **ffa_filters,
            )

    for index, point in enumerate(titan_ffa_sites):
        origin, yaw = origin_and_yaw(point)
        spawn_classes = (
            ("info_spawnpoint_titan_start",)
            if "tffa" in active_titan_zone_modes
            else (
                "info_spawnpoint_titan",
                "info_spawnpoint_titan_start",
            )
        )
        for classname in spawn_classes:
            add_entity(
                classname=classname,
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                teamnum="-1",
                targetname=f"mrvn_tffa_spawn_{index}",
                gamemode_tffa="1",
                gamemode_tdm="0",
                gamemode_lts="0",
                gamemode_ttdm="0",
            )

    if "tffa" in active_titan_zone_modes:
        for site_index, point in enumerate(manual_titan_respawn_sites):
            origin, yaw = origin_and_yaw(point)
            mode_filters = {
                f"gamemode_{mode}": "1" if mode == "tffa" else "0"
                for mode in sorted(SPAWN_MODE_ALIASES)
            }
            add_entity(
                classname="info_spawnpoint_titan",
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                teamnum="-1",
                targetname=f"mrvn_titan_respawn_zone_tffa_site_{site_index}",
                **mode_filters,
            )

    def ai_mode_filters():
        active_modes = set()
        if attrition_enabled:
            active_modes.update(("tdm", "aitdm"))
        if bounty_enabled:
            active_modes.add("at")
        return {
            f"gamemode_{mode}": "1" if mode in active_modes else "0"
            for mode in (
                "tdm", "sur", "lts", "lh", "fd", "ps", "speedball",
                "mfd", "ffa", "ttdm", "ctf", "cp", "aitdm", "at",
            )
        }

    for team_index, (team, sites) in enumerate(zip((2, 3), titan_sites)):
        for site_index, point in enumerate(sites):
            origin, yaw = origin_and_yaw(point)
            values = dict(
                classname="info_spawnpoint_titan",
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                teamnum=str(team),
                targetname=f"mrvn_titan_spawn_team_{team}_site_{site_index}",
            )
            for mode in TITAN_BRAWL_MODE_ALIASES | LTS_MODE_ALIASES:
                mode_enabled = mode in modes or (
                    mode == "lts" and "alts" in modes
                )
                values[f"gamemode_{mode}"] = (
                    "0"
                    if mode in active_titan_brawl_zone_modes
                    else "1" if mode_enabled else "0"
                )
            if ai_modes_enabled:
                values["gamemode_aitdm"] = "0"
                values["gamemode_at"] = "0"
            add_entity(**values)

        if active_titan_brawl_zone_modes:
            for site_index, point in enumerate(manual_titan_respawn_sites):
                origin, yaw = origin_and_yaw(point)
                mode_filters = {
                    f"gamemode_{mode}": (
                        "1" if mode in active_titan_brawl_zone_modes else "0"
                    )
                    for mode in sorted(SPAWN_MODE_ALIASES)
                }
                add_entity(
                    classname="info_spawnpoint_titan",
                    origin=" ".join(f"{value:g}" for value in origin),
                    angles=f"0 {yaw} 0",
                    teamnum=str(team),
                    targetname=(
                        f"mrvn_titan_respawn_zone_team_{team}_site_{site_index}"
                    ),
                    **mode_filters,
                )

        manual_start = bool(
            manual_spawn_targets[team_index] is not None
            and modes & team_titan_modes
        )
        for site_index, point in enumerate(initial_titan_sites[team_index]):
            origin, yaw = origin_and_yaw(point)
            values = dict(
                classname="info_spawnpoint_titan_start",
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                teamnum=str(team),
                targetname=f"mrvn_titan_start_team_{team}_site_{site_index}",
            )
            for mode in TITAN_BRAWL_MODE_ALIASES | LTS_MODE_ALIASES:
                mode_enabled = mode in modes or (
                    mode == "lts" and "alts" in modes
                )
                values[f"gamemode_{mode}"] = (
                    "1" if mode_enabled else "0"
                )
            if ai_modes_enabled:
                values["gamemode_aitdm"] = "0"
                values["gamemode_at"] = "0"
            add_entity(**values)

    for point in live_fire_sites:
        if manual_live_fire_flag:
            origin = manual_live_fire_flag[0]
        else:
            origin, _ = origin_and_yaw(point, lift=0)
        add_entity(
            classname="script_ref",
            editorclass="info_speedball_flag",
            origin=" ".join(f"{value:g}" for value in origin),
            targetname="mrvn_speedball_flag",
            gamemode_lf="1",
            gamemode_speedball="1" if "speedball" in modes else "0",
            gamemode_rocket_lf="1" if "rocket_lf" in modes else "0",
            gamemode_holopilot_lf=(
                "1" if "holopilot_lf" in modes else "0"
            ),
        )

    for team_index, (team, flag_site) in enumerate(zip((2, 3), ctf_flag_sites)):
        if manual_ctf_flag_spawns:
            origin = manual_ctf_flag_spawns[team_index]
            yaw = origin_and_yaw(flag_site, lift=0)[1]
        else:
            origin, yaw = origin_and_yaw(flag_site)
        add_entity(
            classname="info_spawnpoint_flag",
            origin=" ".join(f"{value:g}" for value in origin),
            angles=f"0 {yaw} 0",
            teamnum=str(team),
            targetname=f"mrvn_ctf_flag_{team}",
            gamemode_ctf="1" if "ctf" in modes else "0",
            gamemode_ctf_comp="1" if "ctf_comp" in modes else "0",
        )
        for group_index, group in enumerate(ctf_spawn_groups[team_index]):
            for point_index, point in enumerate(group):
                for spawn_team in (2, 3):
                    add_mode_spawn(
                        spawn_team,
                        point,
                        "ctf",
                        f"team{spawn_team}_group{group_index + 1}_site{team}_{point_index}",
                    )

    for hardpoint_index, (group_name, point) in enumerate(
        zip(("A", "B", "C"), hardpoint_sites)
    ):
        if manual_locations["hardpoints"]:
            origin = manual_locations["hardpoints"][hardpoint_index]
            yaw = origin_and_yaw(point)[1]
        else:
            origin, yaw = origin_and_yaw(point)
        origin_text = " ".join(f"{value:g}" for value in origin)
        trigger_name = f"mrvn_hardpoint_trigger_{group_name}"
        add_entity(
            classname="info_hardpoint",
            origin=origin_text,
            angles=f"0 {yaw} 0",
            model=HARDPOINT_MODEL,
            targetname=f"mrvn_hardpoint_{group_name}",
            triggerTarget=trigger_name,
            hardpointGroup=group_name,
            hardpointName=f"mrvn_{group_name.lower()}",
            hardpointFrontlineYaw="0",
            hardpointFrontlineOverride="0",
            gamemode_tdm="0",
            gamemode_lts="0",
            gamemode_ffa="0",
            gamemode_ctf="0",
            gamemode_cp="1",
        )
        trigger_radius = 480
        trigger_height = 240
        add_entity(
            classname="trigger_capture_point",
            origin=origin_text,
            targetname=trigger_name,
            spawnflags="3",
            triggerNearbyRadius="0",
            triggerFilterTeamMilitia="1",
            triggerFilterTeamIMC="1",
            triggerFilterTeamOther="0",
            triggerFilterTeamNeutral="0",
            triggerFilterTeamBeast="0",
            triggerFilterPlayer="all",
            triggerFilterPhaseShift="nonphaseshift",
            triggerFilterNpcOwnedByPlayer="any",
            triggerFilterNpcFlip="0",
            triggerFilterNpc="all",
            triggerFilterNonCharacter="0",
            triggerFilterUseNew="1",
            StartDisabled="0",
            gamemode_cp="1",
            **{
                "*trigger_brush_0_plane_0": f"-1 0 0 {trigger_radius}",
                "*trigger_brush_0_plane_1": f"1 0 0 {trigger_radius}",
                "*trigger_brush_0_plane_2": f"0 -1 0 {trigger_radius}",
                "*trigger_brush_0_plane_3": f"0 1 0 {trigger_radius}",
                "*trigger_brush_0_plane_4": f"0 0 -1 {trigger_height}",
                "*trigger_brush_0_plane_5": f"0 0 1 {trigger_height}",
                "*trigger_bounds_mins": (
                    f"{-trigger_radius} {-trigger_radius} {-trigger_height}"
                ),
                "*trigger_bounds_maxs": (
                    f"{trigger_radius} {trigger_radius} {trigger_height}"
                ),
            },
        )
        for team_index, team in enumerate((2, 3)):
            for point_index, spawn_site in enumerate(
                hardpoint_spawn_groups[team_index][hardpoint_index]
            ):
                add_mode_spawn(
                    team,
                    spawn_site,
                    "cp",
                    f"team{team}_{group_name}_{point_index}",
                )

    battery_groups = []
    if battery_modes:
        battery_groups.append((lts_battery_sites, battery_modes, False))
    if free_agent_batteries:
        battery_groups.append((free_agent_battery_sites, set(), True))
    battery_index = 0
    for sites, enabled_lts_modes, enabled_fra in battery_groups:
        for site_index, point in enumerate(sites):
            if not enabled_fra and manual_lts_batteries:
                origin = manual_lts_batteries[site_index]
            else:
                origin, _ = origin_and_yaw(point, lift=0)
            origin_text = " ".join(f"{value:g}" for value in origin)
            mode_filters = {
                "gamemode_lts": (
                    "1"
                    if enabled_lts_modes & {"lts", "alts"}
                    else "0"
                ),
                "gamemode_alts": "1" if "alts" in enabled_lts_modes else "0",
                "gamemode_turbo_lts": (
                    "1" if "turbo_lts" in enabled_lts_modes else "0"
                ),
                "gamemode_fra": "1" if enabled_fra else "0",
            }
            add_entity(
                classname="prop_dynamic",
                model=BATTERY_PLATFORM_MODEL,
                origin=origin_text,
                angles="0 0 0",
                solid="0",
                gamemode_tdm="0",
                gamemode_sur="0",
                gamemode_lh="0",
                gamemode_fd="0",
                gamemode_ctf="0",
                gamemode_cp="0",
                gamemode_ps="0",
                gamemode_speedball="0",
                gamemode_mfd="0",
                gamemode_ffa="0",
                gamemode_ttdm="0",
                targetname=f"mrvn_battery_platform_{battery_index}",
                **mode_filters,
            )
            add_entity(
                classname="script_ref",
                editorclass="script_power_up_other",
                model="models/communication/flag_base_red.mdl",
                origin=origin_text,
                angles="0 0 0",
                powerUpType=(
                    FREE_AGENT_BATTERY_ITEM_REF
                    if enabled_fra else BATTERY_ITEM_REF
                ),
                gamemode_tdm="0",
                gamemode_sur="0",
                gamemode_lh="0",
                gamemode_fd="0",
                gamemode_ctf="0",
                gamemode_cp="0",
                gamemode_ps="0",
                gamemode_speedball="0",
                gamemode_mfd="0",
                gamemode_ffa="0",
                gamemode_ttdm="0",
                targetname=f"mrvn_battery_{battery_index}",
                **mode_filters,
            )
            battery_index += 1

    if ai_modes_enabled:
        for node_index, point in enumerate(
            distributed_spawn_sites(
                candidates,
                min(192, len(candidates)),
                min_distance=4,
                seed=npc_seed,
            )
        ):
            origin, _ = origin_and_yaw(point, lift=0)
            add_entity(
                classname="info_node",
                origin=" ".join(f"{value:g}" for value in origin),
                targetname=f"mrvn_ai_node_{node_index}",
            )

        if attrition_enabled:
            for team, sites in zip((2, 3), ai_drop_sites):
                for point in sites:
                    origin, yaw = origin_and_yaw(point)
                    values = dict(
                        origin=" ".join(f"{value:g}" for value in origin),
                        angles=f"0 {yaw} 0",
                        teamnum=str(team),
                        **ai_mode_filters(),
                    )
                    add_entity(
                        classname="info_spawnpoint_droppod_start",
                        **values,
                    )
                    # Native Attrition chooses a ship when RandomInt(point_count)
                    # is nonzero; three valid points give it a 2-in-3 chance.
                    if (team, tuple(point)) in ai_dropship_sites:
                        add_entity(
                            classname="info_spawnpoint_droppod",
                            **values,
                        )
                    add_entity(
                        classname="info_spawnpoint_dropship_start",
                        **values,
                    )

    if bounty_enabled:
        scaled_camps = [
            tuple(value * scale for value in point)
            for point in camp_sites
        ]
        minimum_gap = min(
            _horizontal_distance(first, second)
            for index, first in enumerate(scaled_camps)
            for second in scaled_camps[index + 1:]
        )
        base_camp_radius = max(1, min(768, int(minimum_gap * 0.45)))
        camp_spawn_plans = []
        unique_candidates = sorted(set(tuple(point) for point in candidates))
        if len(unique_candidates) < 5:
            raise ValueError(
                "Bounty Hunt requires at least five safe drop-pod locations "
                "per camp."
            )

        for camp_index, camp in enumerate(camp_sites):
            scaled_camp = tuple(value * scale for value in camp)
            local_sites = [
                point for point in unique_candidates
                if math.dist(
                    tuple(value * scale for value in point),
                    scaled_camp,
                ) <= base_camp_radius * 0.9
            ]
            camp_radius = base_camp_radius
            if len(local_sites) < 5:
                local_sites = sorted(
                    unique_candidates,
                    key=lambda point: (
                        math.dist(
                            tuple(value * scale for value in point),
                            scaled_camp,
                        ),
                        point,
                    ),
                )[:5]
                required_radius = math.ceil(max(
                    math.dist(
                        tuple(value * scale for value in point),
                        scaled_camp,
                    )
                    for point in local_sites
                ) / 0.9)
                camp_radius = max(camp_radius, required_radius)

            local_sites.sort(
                key=lambda point: (
                    math.dist(
                        tuple(value * scale for value in point),
                        scaled_camp,
                    ),
                    point,
                )
            )
            drop_pod_sites = choose_bounty_drop_pod_sites(
                local_sites,
                min(8, len(local_sites)),
                min(12, max(2, int(camp_radius / scale / 3))),
                seed=None if npc_seed is None else npc_seed + camp_index,
            )
            if len(drop_pod_sites) < 5:
                raise ValueError(
                    "Bounty Hunt requires at least five safe drop-pod locations "
                    "inside each camp."
                )
            camp_spawn_plans.append(
                (camp_radius, local_sites, drop_pod_sites)
            )

        for camp_index, camp in enumerate(camp_sites):
            camp_radius, local_sites, drop_pod_sites = camp_spawn_plans[
                camp_index
            ]
            origin, yaw = origin_and_yaw(camp, lift=0)
            add_entity(
                classname="info_target",
                editorclass="info_attrition_camp",
                targetname=f"mrvn_bounty_camp_{camp_index}",
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                radius=str(camp_radius),
                height=str(camp_radius),
                gamemode_at="1",
                **{
                    f"phase_{phase}": "1"
                    for phase in range(1, 10)
                },
            )
            for site_index, point in enumerate(drop_pod_sites):
                spawn_origin, spawn_yaw = origin_and_yaw(point)
                for classname in (
                    "info_spawnpoint_droppod_start",
                    "info_spawnpoint_droppod",
                ):
                    add_entity(
                        classname=classname,
                        origin=" ".join(f"{value:g}" for value in spawn_origin),
                        angles=f"0 {spawn_yaw} 0",
                        teamnum=str((2, 3)[site_index % 2]),
                        **ai_mode_filters(),
                    )
            for point in local_sites[:2]:
                spawn_origin, spawn_yaw = origin_and_yaw(point)
                for team in (2, 3):
                    for classname in (
                        "info_spawnpoint_titan",
                        "info_spawnpoint_titan_start",
                    ):
                        add_entity(
                            classname=classname,
                            origin=" ".join(f"{value:g}" for value in spawn_origin),
                            angles=f"0 {spawn_yaw} 0",
                            teamnum=str(team),
                            gamemode_aitdm="0",
                            gamemode_at="1",
                        )

        for bank_index, point in enumerate(bank_sites):
            if manual_bounty_banks:
                origin = manual_bounty_banks[bank_index]
                yaw = origin_and_yaw(point, lift=0)[1]
            else:
                origin, yaw = origin_and_yaw(point, lift=0)
            add_entity(
                classname="info_target",
                editorclass="info_attrition_bank",
                targetname=f"mrvn_bounty_bank_{bank_index}",
                model=ATTRITION_BANK_MODEL,
                origin=" ".join(f"{value:g}" for value in origin),
                angles=f"0 {yaw} 0",
                radius="256",
                height="256",
                scale="1",
                gamemode_at="1",
            )

    return ("ENTITIES01\n" + "".join(entities) + "\0").encode("ascii")
