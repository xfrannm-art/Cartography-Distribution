# Cartography

Cartography is the desktop application for converting Minecraft worlds into
Northstar-compatible Titanfall 2 maps.

## Install for Windows

Run `Cartography Setup.exe` and choose an empty installation folder. The setup
downloads the latest Cartography release, verifies the package's SHA-256
checksum, and installs the app with its conversion tools. Choose whether Setup
should create a Desktop shortcut. Friends can use the
setup from the latest public `Cartography-Distribution` release.

On startup, Cartography checks the latest GitHub release. If a newer version is
available, it blocks the main app and shows a `New update` dialog; `Update App`
starts the update helper. The helper downloads and verifies the latest package,
installs it side-by-side under `%LOCALAPPDATA%\Programs\Cartography\versions`,
updates an existing Desktop shortcut, launches the new version, and removes the
old executable after the update helper exits. Version checks read the
executable's embedded Windows version metadata, so renaming the EXE does not
bypass updates. Cancel the update prompt to exit without starting the download;
cancel or close the progress window to stop an update in progress. The progress
window closes automatically when the update finishes. A network connection
and a public distribution repository are required to verify and install
releases. If GitHub cannot be reached, Cartography records the check failure
and continues startup.

## Source repository contents

This folder contains the application and converter source, build scripts,
material templates, and the bug-report Worker. Test suites and generated
executables are intentionally not included.

The public source tree intentionally omits
`assets/northstar_fd_runtime.zip`. That archive contains Titanfall 2 and
Northstar game data and scripts for which this repository does not have
redistribution authorization. Do not add it to this repository. A local
distribution build requires all licensed runtime dependencies and assets to
be supplied separately.

## Run from source

From this directory, run:

```powershell
python app.py
```

The distribution archive keeps the app and README at its root, with conversion
tools, the private Python runtime, RePak, Remap, Recast, and the RPAK decoder
under `runtime/`; images, material templates, and bundled support-mod data are
under `resources/`. Test suites, caches, and Minecraft client/server JARs are
not included. Minecraft JARs are downloaded from Mojang when needed.
Titanfall 2 with Northstar installed is still required; map artwork reads the
Coliseum loading-screen pak from that game installation. Java is needed only
when upgrading legacy Minecraft worlds. On the first launch, Cartography asks
the user to select the `Titanfall2\R2Northstar\mods` folder in a required
dialog, then opens the Community section. Cartography automatically installs
and enables the shared `Cartography.Utils` Northstar mod; no manual mod setup
is needed. This is the only required user-configured path; there is no
hardcoded Titanfall installation location. Texture packs are optional, and
Java must be on `PATH` only for legacy-world upgrades. Keep the distribution
folder together because the converter tools and `RecastDemo.exe` are resolved
relative to it. The first time each version opens, a brief patch-notes window
highlights its improvements.

## Build Cartography

```powershell
.\build_cartography.ps1 -Version 0.1.12
```

Build the complete runtime archive and the Windows setup executable with:

```powershell
.\build_cartography_setup.ps1 -Version 0.1.12
```

Pass the release version explicitly; use the version supplied for that release
(for example, `0.1.12`). The build creates `Cartography v<version>.exe` beside
`RecastDemo.exe`, its SDL2 runtime and font, the portable Python runtime, and
the converter's required tools and data. It copies the executable to the
Desktop as a shortcut to the executable in this distribution folder, keeping
the external conversion tools beside the app where it can find them. After a
successful build, it removes older Cartography executables and obsolete
`mc2ns vN.exe` copies from the app folder and Desktop only when they are not
running; running or Windows-locked executables are kept.
Cartography resolves its runtime dependencies relative to its own folder;
settings remain under the current user's existing application-data directory.
AI game modes detect `RecastDemo.exe` beside the app automatically; no
executable path needs to be configured. The main-window banner and animated
startup screen use separate bundled images.
The app window and executable use the multi-resolution `Cartography.ico`,
generated from `assets/cartography-icon.png`; the spec also embeds the custom
pencil action icon.
The startup screen holds at 67% for at least four seconds, then animates to
100% before opening the main window.

## Map management

Choose the Northstar mods directory itself, usually:

```text
Titanfall2\R2Northstar\mods
```

Cartography creates map mods named `Cartography.<MapName>`. It continues to
recognize older `MRVN.Minecraft*` map mods so existing installations remain
manageable. Older mods did not save their source-world path; choose the
original Minecraft world before updating one. Updating an existing mod creates
a temporary rollback copy under
`%LOCALAPPDATA%\Cartography\backups`; Cartography removes it after a successful
update and retains it if the update fails.

Cartography stores settings, map IDs, logs, and caches under
`%LOCALAPPDATA%\Cartography`. The app creates this directory when it first
needs to store local data; downloading the app from GitHub does not create it. The
directory is needed to preserve settings and caches. On first launch after an
update, existing data is migrated from the older `mc2ns_v2` directory, while
old backup archives are discarded.

The My Maps list shows edit and delete actions, the numeric manager ID, map
name, and last modification date and time. Its count and sort control share
the row immediately above the table; maps can be sorted by ID, map name, or
last modified date.
Manager IDs such as `ID32` are stable and separate from the Northstar launch map
ID. The name defaults to the Minecraft world folder name and can be changed
after creation from the map settings page; this updates the name shown in
Cartography without changing the Northstar map ID, mod folder, or generated
game code. If a map ID or mod folder already exists, Cartography adds a
numbered suffix. Deleting a map
from its settings permanently removes only the Northstar mod and its internal
map record; the Minecraft save is left untouched.

The share action on an owned map can create a ZIP in Downloads and open it
selected in Explorer so it can be sent directly to friends without accounts.
The ZIP is a copy and omits the local Minecraft save path from its map settings.
Community publishing collects a display name, author, description, loading
screen, and up to four optional screenshots. Before submission, the user can
open the map settings to review its configured modes and rules. Submissions
are stored privately for moderation and do not appear in the public catalog
until an administrator approves them.

Community loads its catalog, map packages, and gallery images from the public
[Cartography Community Maps GitHub project](https://github.com/xfrannm-art/Cartography-Community-Maps).
Each package preserves the map's
`mc2ns-map.json` settings, including its compatible game modes, along with a
16:9 loading-screen thumbnail and gallery previews. Search by map name and
filter by a mode the map supports. Gallery cards rotate through their previews
every 2.5 seconds while hovered and expand to twice their size after one
second. Gallery images are cached locally; a map ZIP is downloaded only when
selected and safely extracted into the configured Northstar mods folder.
Existing maps are not overwritten. Community installs appear in My Maps with
Duplicate and Delete actions; deleting removes only the downloaded local
installation, which can be downloaded again later. A duplicate receives its own
map identity and can be edited without changing the Community original.

## Bug reports

The sidebar's `Report bug` form accepts a title and description, and lets the
user select the affected mod from the maps installed in My Maps. Critical and
warning dialogs offer the same form with their error text prefilled. The app
does not submit anything until the user reviews and submits the report, and it
does not keep an in-app report history. Reports are intended for the private
`xfrannm-art/Cartography-Bug-Reports` repository.

The secure Cloudflare Worker source and deployment steps are in
[`bug-report-worker/README.md`](./bug-report-worker/README.md). The Worker is
deployed at `https://cartography-bug-report.cartography.workers.dev`.
Bug reports use `/report`; Community submissions use `/community-submission`.
Its GitHub token remains a Cloudflare secret and is never placed in the app or
its distribution. The application interface is in Spanish; map names,
descriptions, and environment-preset names are kept as entered by users.

Map creation can optionally be limited to inclusive Minecraft block coordinates
using `From` and `To` values for X, Y, and Z. Leave all six values blank to
analyze and import the full world. A selected range is used for both analysis
and conversion and is retained for later `Rebuild from Minecraft` operations.
Automatic bounds detection keeps sparse sections connected to the main build,
so smaller groups of blocks in neighboring chunks are not dropped.
Block analysis and conversion read the Overworld region from the world root's
`region` folder, or `dimensions/minecraft/overworld/region` for namespaced world
layouts. Nether, End, and custom-dimension region folders are not imported.
The map-selection page starts with this range enabled: From `-911 55 631` to
`-827 90 683`. Edit the values or select whole-map import to use the full world.
Tab moves through each coordinate in order: From X/Y/Z, then To X/Y/Z.
Each analysis also records diagnostic details and exception tracebacks
under `%LOCALAPPDATA%\Cartography\logs`.
If analysis finds pre-1.13 numeric block IDs inside chunks, Cartography offers to
upgrade a temporary copy with the official Minecraft 1.20.6 server. With a
selected range, the copy includes only intersecting chunks; the server upgrades
their full vertical columns because Minecraft stores chunks by X/Z. The original
save is not modified. Chunks whose numeric IDs conflict with a modern
`DataVersion` are marked as legacy in that temporary copy so Minecraft's data
fixer converts them. This may download the server JAR and requires Java and
acceptance of the Minecraft EULA.

For newer worlds, conversion selects the official client data for the exact
Minecraft release recorded in `level.dat`; older worlds use the official 1.20.6
client data. Cartography downloads the required client JAR from Mojang on first
use, verifies its SHA-1, and caches it under
`%LOCALAPPDATA%\Cartography\minecraft-client-cache`. Conversion therefore requires
Internet access the first time a Minecraft version is used. Minecraft client
and server JARs are not included in the Cartography distribution. The original
save is not modified.

Configuration can select a local Minecraft Java resource-pack `.zip` or
`.mcpack`, or download one from a direct HTTPS URL. The selected pack's block
textures take priority over the version-matched client JAR; any texture it
doesn't provide falls back to the JAR. For Minecraft 26.3, overlays declaring
resource-pack format 97.1 are applied. The pack path is saved in
`%LOCALAPPDATA%\Cartography\settings.json`, and downloaded packs are kept under
`%LOCALAPPDATA%\Cartography\texture-packs`. Packs are applied when creating a map
or rebuilding it; already-ported maps are not changed until they are rebuilt.

Each generated map is a standalone Northstar mod, with its own map-specific
BSP, VPK, RPAK/material assets, overview and data; maps do not require a
separate Cartography runtime mod. Northstar's MAD may automatically deliver
verified map mods when the client build supports it and the map has been
accepted into Northstar's verified catalogue. Existing map folders are not
renamed automatically, to avoid disrupting installed mods; new maps use the
`Cartography.<MapName>` prefix.
Map mods are not marked as required on every client, so owning an unrelated
map is not a condition for joining a lobby. Gameplay scripts remain gated by
the selected map ID; clients still need the chosen map's mod and assets when
that map is loaded, and missing them can prevent that map from starting.

The creation wizard has four tabs: Map selection, World analysis, Mod name and
view, and World capabilities. The Next button unlocks each following tab, while
visited tabs can be revisited freely. Map selection also sets the map scale from
25% to 200%. The recommended 100% scale maps one Minecraft block to one meter;
the previous 79% geometry is now the 100% reference. The chosen value affects
map geometry and is saved with the installed map. The scale guide lists pilot
and Titan standing and crouching heights. Maps without a custom lobby thumbnail
use the bundled MINEFALL image. Map preparation starts in the background after
analysis, and the final installation log includes the messages collected during
that preparation. Older maps saved at 79% are promoted to 100% when opened so
their rebuilt geometry retains the same size. Mod name and view previews the selected loading screen, or the bundled MINEFALL image
used by default for both the loading screen and lobby thumbnail. General
settings in the map editor shows the same preview. World capabilities enable all gamemodes by
default; turn that option off to choose modes by category. Frontier Defense is
one checkbox and includes all difficulties. Additional Northstar modes include
Coliseum, The Hidden, Hide and Seek, and Sandbox; Fastball and Frontier War are
not enabled.

The map editor has General settings, Gamemodes, In-game settings, and a
temporarily disabled Environment tab. Hover over Environment to see
**Próximamente**.
Rebuild Map and Delete Mod are in the Map Actions section of General settings;
Save Changes stays at the bottom right. In-game Settings Mode choices are saved
with the map and restored when it is opened again; maps without a saved choice
default to Easy Mode. Leaving the settings page with unsaved edits requires
two confirmations.

`Save Changes` updates map settings without reconverting the Minecraft world or
rebuilding geometry. The editable display name is saved with the map record and
does not affect its Northstar identity. Spawn regeneration rewrites only the
spawn entity package using safe locations cached during conversion. New maps
prepare spawn locations and assets for all supported modes. Older mods without
the spawn cache or interactive geometry need one explicit `Rebuild from
Minecraft` to enable those incremental features. That button is the only
settings action that rereads the selected Minecraft save; edits to that save
are otherwise not imported automatically.

Environment is paused and does not participate in map creation, rebuilds, or
settings edits. Existing Environment values in map manifests and map files are
left untouched by settings edits; newly created or rebuilt maps use the
converter's default environment behavior. The Environment controls and their
in-game effects will return after they are working reliably.

After creating, editing, or rebuilding a map, Cartography checks whether Titanfall 2
is running. If it is, close the game completely and reopen it before playing
so the updated mod files are loaded.

Desired Batteries and the grouped game-mode selector appear before the settings
mode selector. **Easy Mode** displays Regenerate and Miscellaneous; **Advanced
Mode** displays Player Spawning and Object Spawning. The selector explains
which section will appear below it. Use Select All or Unselect All to change
all game-mode checkboxes at once. The display name can be edited independently
from the map ID and generated code.

Advanced Mode displays Player Spawning and Object Spawning coordinate fields
directly. Enter each location as three space-separated Titanfall world
coordinates (`x y z`). Player Spawning contains First Spawn Sets, Pilot Respawn
Zones, and Titan Respawn Zones; the respawn-zone controls allow any number of
coordinates. Object Spawning contains CTF flags, LTS batteries, the Live Fire
flag, Hardpoints, Bounty Hunt banks, and Frontier Defense locations. Leave a
section empty to keep its generated locations.
Manual locations are stored with the map and disable the matching regeneration
control. Changing CTF flag positions also regenerates their associated CTF
spawn groups without changing unrelated spawn locations. First Spawn Sets
affect only initial or round-start spawns in team modes; safe pilot and Titan
starts are prioritized within a 15 m horizontal radius while ordinary
respawns remain unchanged.

Pilot Respawn Zones and Titan Respawn Zones accept any number of coordinate
triples.
Safe respawn locations are selected near each coordinate while preserving
spawn validation and spacing rules; these zones do not change initial spawns.
Pilot zones apply only to general respawn modes and not modes with dedicated
objective spawns. Titan zones apply only to Titan Brawl and Titan Free-for-All.
Manual respawn zones disable the corresponding spawn regeneration option.

**Rebuild Map** opens a dialog showing the saved Minecraft world path and a
**Change Map Folder** button, and lets you change the map scale before rebuilding.
Scale is adjustable from 25% to 200%; 100% is the recommended scale (one
Minecraft block equals one meter). The chosen percentage is saved with the map
and restored the next time it is rebuilt. Use rebuild only after changing the
Minecraft world or map scale.
Changes to other settings in Cartography are applied with **Save Changes** and
do not require a rebuild.

New conversions enable the experimental redstone approximation: E toggles
doors, trapdoors, and fence gates; E-operated buttons and levers drive nearby
connected mechanisms; pressure plates use trigger volumes and respond to any
entity that enters them. Redstone wire is rendered as a visible path, and the
buttons, levers, and plates animate when activated. Nearby but disconnected
components do not share a circuit; a wall control can also power an adjacent
mechanism through its supporting block. Door halves belong to the same circuit.
The interaction handler is packaged in each map's own server level script, so
E interactions do not require Cartography.Utils or another support mod.
Doors and trapdoors preserve their Minecraft facing and initial open state;
their swing endpoints match the vanilla block models and stay within the
block footprint. Interaction targets the moving brush's current hitbox, with
a 0.1-second collision grace only when the activating player overlaps the
door's block at the start of the animation.
This is an approximation, not a complete simulation of Minecraft redstone:
timing and logic are not reproduced, and unsupported devices such as lamps and
dispensers remain static. Existing maps need an explicit rebuild to receive
these features and the non-colliding plant geometry.

New conversions also assign Titanfall surface types for block footsteps,
including wood, stone, metal, cloth, and slosh for water and lava; buttons,
levers, and pressure plates play a switch sound when activated. Liquid surface
types provide footstep sounds, not continuous ambient loops. Ladders and vines
can be climbed by pilots, while ladders, buttons, and levers do not block
movement. Diagonal standing banners use segmented geometry to approximate
their Minecraft rotation, and End Rods receive dedicated attachment geometry.
Iron bars use cutout materials to preserve their gaps. These conversions need
an explicit rebuild on existing maps, and their in-game appearance, movement,
and sound behavior still require verification in Titanfall 2.

New conversions also detect Minecraft ice, packed ice, blue ice, slime blocks,
cobwebs, and cacti for pilot movement physics. Ice preserves momentum while
reducing ground acceleration and braking; slime blocks bounce on landing unless
the pilot is crouching; cobwebs are non-solid and slow movement without damage;
cacti slow and periodically damage pilots on contact. Liquids and climbable
surfaces take precedence so their movement controllers do not compete. Rebuild
existing maps to include these effects. Lava deals 20 damage per second, half
its former value, and damage continues for three seconds after leaving; lava
movement and jump modifiers reset immediately on exit. On Northstar 1.9.4+
clients, lava and drowning deaths display as "Lava" and "Ahogado". An animated
flame is shown on burning pilots for the full damage interval, including that
residual period.

Mode names are shown in English. Launch commands first set Northstar's
`mp_gamemode` and then load the map (for example, `mp_gamemode ps; map
mp_example`). Besides Skirmish (`tdm`), Pilots vs. Pilots (`ps`), Live Fire
(`speedball`), Marked for Death (`mfd`), Free-for-All (`ffa`), Last Titan
Standing (`lts`), Titan Brawl (`ttdm`), Capture the Flag (`ctf`), Amped
Hardpoint (`cp`), Attrition (`aitdm`) and Bounty Hunt (`at`), the selector
includes Gun Game (`gg`), One in the Chamber (`chamber`), Sticks and Stones
(`sns`), Titan Tag (`tt`), Infection (`inf`), Amped Killrace (`kr`),
Competitive CTF (`ctf_comp`), Free Agents (`fra`), Aegis and Turbo Titan
Brawl (`attdm`, `turbo_ttdm`), Rocket Arena and Holopilot Live Fire
(`rocket_lf`, `holopilot_lf`), Titan Free-for-All (`tffa`) and Turbo LTS
(`turbo_lts`). FFA variants reuse pilot FFA spawn locations; Titan Brawl and
LTS variants reuse their corresponding Titan spawns. TFFA uses randomized
Titan-safe sites across the map, and Free Agents gets independently placed
battery pickups.
Generated private-match playlists preserve Titanfall's native Vanilla mode
ordering, so the lobby's mode/map preview keeps the clicked mode label aligned
with the actual mode selected for launch.
Attrition and Bounty Hunt require a Northstar-compatible
[R2Recast batch build](https://github.com/r-ex/r2recast/tree/Change-XZY-to-XYZ-coordinates).
Configure its executable in the app before converting with either AI mode.
Use that branch specifically: the manager exports Titanfall's native Z-up
coordinates and compensates for its PLY winding convention; generic Recast
builds are not compatible.
The manager exports collision-box geometry, generates and validates all four
Northstar navmesh hulls, then adds native AI spawnpoints and node entities.
Known non-colliding plants and flowers remain visible without adding blocking
collision brushes.
Bounty Hunt adds three camps with the original 768-unit base-radius cap and at
least five seeded-random drop-pod sites per camp, expanding a camp only when
needed to include five safe sites. It also adds two deposit banks placed at
least 50 m apart when the map has enough space; bank locations can be
regenerated independently from map settings. Drop-pod locations are registered
for the active gamemode, allowing the native spawner to choose randomly among
them. Attrition includes both initial and reusable drop-pod spawnpoints so its
native spawner can replenish infantry as the match progresses. Three
reusable Attrition spawnpoints are exposed to Northstar's native dropship
validation; when all three are valid, its grunt spawns choose a dropship route
about two-thirds of the time and otherwise use drop pods. AI modes require all
four generated navmeshes. If no valid `.ain` graph exists, Cartography adds a
map-start hook that runs `buildainfile` the first time the map launches in
Attrition, Bounty Hunt, or Frontier Defense. The graph is written to Titanfall
2's global graph directory; later launches check that it is current and skip
rebuilding it.
The first build may disrupt or restart that match, so NPC gameplay should be
verified on a subsequent launch. This automatic in-game generation has not
been verified in Titanfall 2 yet. Team modes retain Northstar's native opening
dropship sequence and generated evacuation nodes, so the standard epilogue can
run on maps that support it. Custom NPC dropship deployment still requires
in-game validation. New conversions generate a native HUD minimap overview as a
top-down height map, rather than sampling Minecraft block textures. Press M to
open the large overview; the presentation still needs in-game validation.
Last Titan Standing (`lts`) restores the generated-map Titan hotdrop sequence
without adding a custom countdown; this also needs in-game validation. It swaps
Titan spawn teams after the side switch. Capture the Flag (`ctf`) places randomized flags in non-adjacent
map thirds without forcing them into opposite corners; mirrored spawn
candidates let Northstar keep each team on its flag's side after switching.
Amped Hardpoint (`cp`) creates three native hardpoints with capture triggers
and nearby team spawns; the middle point prefers a site with nearby cover when
the map provides one. Objective locations are estimated from walkable block
surfaces, not verified against an in-game navigation mesh. Generated map bounds
use non-solid native out-of-bounds triggers; players who leave the imported
area receive Titanfall's desertion timer instead of hitting invisible walls.
The map settings page can regenerate CTF and Live Fire flag locations, Amped
Hardpoint locations, battery pickups and Bounty Hunt deposit banks
independently, without rebuilding map geometry, unless their corresponding
manual locations have been confirmed.
Frontier Defense is available in five difficulties when `Cartography.Utils` is
enabled. Cartography installs the Frontier Defense runtime in
`Cartography.Utils`, removes the obsolete standalone runtime and
coordinate-clipboard mods, and registers each generated
`mp/levels/<map>_fd.nut` script for its server map. F3 coordinate clipboard
support is currently disabled because `NSCopyToClipboard` is unavailable in
the Northstar script runtime. The utility mod loads before the map mod so the
map's Frontier Defense initialization function is available. Existing
installations are updated on app startup and when the Northstar mods folder is
selected or saved in Configuration.
Each saved seed generates four or five progressively larger waves
of 40–120 enemies. Wave 1 uses only Grunts and Spectres and has at most one
Titan; later waves have a strictly increasing Titan share, with 40–60% Titans
in the final wave. Each wave title is chosen from 20 Minecraft-themed Spanish
names. Infantry drops contain up to four units and are paced using the vanilla
`MID_SPEC_MAX_AI_COUNT` infantry limit and `AI_HARD_LIMIT` total-AI limit, with
a randomized 1–4 second delay between spawn events; Titan spawn events retain
their 1–6 second delay. Spawn locations and wave composition are reproducible
from the saved seed. Generated routes use corner-aware, multi-waypoint paths
through connected walkable sites toward the Harvester. Mortar Spectres use
registered siege positions and their vanilla FD attack behavior; generated
Titan and Reaper waves also register their required stationary-position types.
private-match playlists enable the FD boost store and the standard between-wave
credits. Titan build and rebuild times are set to 450 seconds by default.
Spawn locations are chosen from
connected walkable pilot and Titan grids, targeting at least 80 m for infantry
and 140 m for Titans from the Harvester. Infantry uses only sites meeting the
80 m target when any such connected site exists; if none exist, the farthest
available sites are used and the app warns. Titans also use the farthest
connected sites available on small maps. The initial pilot spawn targets 2–8 m
from the Harvester. This grid check is an offline connectivity approximation,
not a runtime navmesh path query; AI movement and the shop still require
in-game validation. Maps created before these route grids were added can still
use their cached spawn sites, with a warning that route connectivity is less
complete; use `Rebuild from Minecraft` for the fuller walkable-grid check.
Harvester locations require a clear vertical footprint to the sky so the
objective cannot be placed under a roof. The FD shop uses a separate solid,
walkable floor site at least 8 m and under 40 m from the Harvester, preferring
a covered location and falling back to an open one when needed. Maps with an
older spawn cache must be rebuilt from Minecraft before regenerating Frontier
Defense; if no open-sky Harvester site or nearby accessible shop site exists,
generation reports an error instead of overlapping the shop with another
objective.
When a map is too small to meet the preferred spawn distances, Cartography warns and
uses the farthest connected sites it can find instead of blocking generation.

World preparation runs in the background while the creation options are chosen.
Create opens a progress dialog immediately even if preparation is still running;
the build can be cancelled after confirmation. Build dialogs show elapsed time
and a predictive remaining-time estimate. Progress advances smoothly between
worker updates, stays below 100% until the worker completes, and shows a
finishing state rather than appearing stalled during long final steps. If
background preparation fails, Cartography asks before retrying as a full conversion,
rather than starting that retry automatically.

Generated maps are registered in Northstar's private-match selector. The
generated playlist data includes only the modes enabled in the app, allowing
Northstar's existing selector to gray out unsupported mode/map combinations.
Competitive CTF and Turbo LTS are also added to their own mode playlists when
selected, so maps enabled for those modes are available in the lobby.
Each map uses a uniquely named registration script and function so multiple
generated map mods can coexist without Northstar loading duplicate script paths.
Map IDs use Northstar's `mp_` prefix and are limited to 15 characters total.
Rebuilding a map preserves its existing valid ID even if its display name has
changed. Rebuilding an older map with an overlong ID shortens it; its launch
commands then use the new ID. Map creation is a four-tab flow: select the map,
analyze the world, name the mod and optionally choose a loading screen, then
select modes and map features. Both creation and editing preview the chosen
loading screen, or the generated default when no custom image is selected. All supported modes start selected;
mode names are sorted alphabetically down the first column and then the second.
Attrition, Bounty Hunt and Frontier Defense prepare their shared AI navigation
in the background. If that preparation fails, Cartography retries a full conversion
with the selected modes instead of requiring those modes to be deselected.
Thumbnail selection, thumbnail-method controls, and `Create Minimap` are not
exposed in the UI; the backend continues to generate lobby thumbnails
automatically. Selected loading-screen artwork is center-cropped to 16:9 and
resized to 1920 × 1080. Northstar reads newly installed mod metadata on startup.
Selected artwork is copied into the map mod, so the mod does not depend on the
original image file remaining at its source path.

Structureless Java Superflat worlds are also supported: Cartography derives
bounds, the floor anchor and team spawn areas from the largest connected, level
region of saved terrain. If a world has no detectable authored build, Cartography
also checks its natural terrain, which supports newer Minecraft saves that omit
the older flat-world metadata. Mostly continuous platforms can include open
areas; terrain with substantial gaps or uneven floors still needs a smaller
import range or authored build.

## Estimates

The version indicator compares Minecraft DataVersion with the converter's
Minecraft 1.20.6 baseline (DataVersion 3839). Newer releases are marked
compatible because conversion uses their matching official client assets. The
complexity indicator is a rough visual estimate based on detected block count
and the map's three dimensions. Neither indicator guarantees that a map will
compile or play well.
