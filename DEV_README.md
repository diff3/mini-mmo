# DEV_README.md

## High-Level Architecture

This project is split into four layers: `core/`, `server/`, `client/`, and `tools/`.

- **`core/`** contains pure game rules and data structures. It has no networking, no I/O, and no rendering.
- **`server/`** owns authoritative state. It loads definitions, runs the game loop, validates actions, mutates world/player state, and emits deltas to clients.
- **`client/`** is presentation-only. It keeps a local cache of server state, renders it, and sends intents. It never mutates game state directly.
- **`tools/`** are offline editors that only read/write JSON definition files. They do not connect to the server.

The server is the only component allowed to mutate gameplay state. The client and editors only read or request changes.

## Server

### Authoritative Model

The server is the single source of truth for:
- **World state**: the tile grid and growth timers.
- **Player state**: positions, busy/action state, inventory, quest state.
- **Shared storage**: chest contents are stored server-side.

All mutations happen in `server/server.py` using core logic.

### World State

The world is built from static definitions:
- `data/world.json` provides the tile grid, width, and height.
- `data/npcs.json` and `data/quests.json` define NPCs and quest linkage.
- These are loaded once at startup using `server/definitions.py`.

The runtime world is a `core.state.WorldState` instance:
- `map_grid` holds numeric tile IDs.
- `growing_crops` and `growing_trees` track time-based tile transitions.

### Player State

Players are `core.state.PlayerState` objects:
- Location, action state, inventory, and quest state.
- Persistence is intentionally minimal and handled in `server/persistence.py`, stored in `data/players.json`.

World state resets on server restart by design. Persistence is scoped to basic player records and is not a durability guarantee.

### Action Handling

Actions are validated and applied through `core/actions.py`:
- Start handlers validate conditions.
- Complete handlers mutate tiles and inventory and report deltas.
- The server emits deltas derived from action results.

### Snapshot vs Delta

The server sends:
- **Definitions** (world, NPCs, quests, items) on login or resync.
- **Snapshot** once after definitions on login/resync.
- **Delta** as changes occur after the snapshot.

Snapshot and delta messages are built in `server/delta.py`.

### Heartbeat / Tick

The server uses a heartbeat loop to:
- Advance time-based growth.
- Complete pending actions.
- Emit deltas and busy-state updates.

Ticks exist to order updates and detect missed changes; they are not meant as a gameplay clock.

## Client

### Networking Model

The client uses asyncio with two concurrent loops:
- A reader task (`read_server`) that applies definitions, snapshots, and deltas.
- A curses render loop that reads a snapshot of shared state for display.

### ClientState

`client.state.ClientState` is the local cache:
- `map_grid`, `players`, `inventory`, `quest_status`, and definitions.
- This cache is updated by deltas; the render loop never mutates it.

### Snapshot Copying Before Rendering

The render loop copies `ClientState` under a lock to prevent:
- Rendering from partially-updated state.
- Data races with the network reader task.

### Input → Intent Mapping

`client/input_mapper.py` converts raw key codes into intent objects. This keeps:
- Input bindings centralized and configurable.
- Client logic decoupled from raw key handling.
- The same mapping usable in tools/editors.

### No Direct Mutation

The client never changes gameplay state. It only:
- Sends intents (`MOVE`, `ACTION`, `CHAT`, `INTERACT`, `RESYNC`).
- Applies server deltas to its cache.

## Core Module

### What Belongs in Core

Core contains:
- Data structures (`core/state.py`).
- Rules for world traversal and mutations (`core/world.py`).
- Action validation and completion (`core/actions.py`).
- Inventory helpers (`core/player.py`).
- Quest logic (`core/quests.py`).
- Config and numeric IDs (`core/config.py`).

### What Must Not Belong in Core

Core must not import:
- Networking (`asyncio`, sockets).
- Rendering (`curses`, ASCII symbols for logic).
- File I/O for definitions or persistence.
- Any client/server protocol code.

### Determinism and Side Effects

Core logic must be deterministic and side-effect free except for explicit state mutation on passed-in objects. This contract supports testability, editor tooling, and alternative views.

### Numeric IDs

All gameplay logic uses numeric IDs:
- Tile IDs (`CONFIG["TILES"]`, `CONFIG["TILE_IDS"]`).
- Item IDs (`CONFIG["ITEMS"]`, `CONFIG["ITEM_IDS"]`).
- Action IDs (`CONFIG["ACTION_IDS"]`).

ASCII symbols only exist in render metadata for views.

## Delta / Snapshot Protocol

### Login Flow

On login:
1. Server sends definitions in opcode order:
   - 1000 WORLD_DEF
   - 1100 NPC_DEF
   - 1200 QUEST_DEF
   - 1300 ITEM_DEF
2. Server sends a snapshot (op 2000).
3. Server resumes deltas (op 3000).

### Definitions

Definitions are static data:
- world tiles
- NPCs
- quests
- items

The client caches them and never requests again unless resyncing.

### Snapshot Usage

Snapshots include:
- Full map
- Full player list
- Local player ID
- Optional changes list

Snapshots are used only on login or resync.

### Delta Usage

Deltas contain ordered operations:
- Player joins/leaves/pos/busy
- Tile updates
- Inventory changes
- Quest updates
- Chat messages

Deltas contain only changes since the last acknowledged tick; redundant state is never sent. Minimizing data transfer is a core protocol goal.

### Resync Logic

If the client detects a tick gap, it sends `RESYNC`:
- The server replies with definitions + snapshot.
- Client resets tick tracking.

## Data Files

Static definition files (loaded at startup, never mutated at runtime):
- `data/world.json`
- `data/npcs.json`
- `data/quests.json`
- `data/items.json`

Dynamic persistence (server-written, intentionally minimal):
- `data/players.json` (player records)

World state resets on server restart by design.

## Editors

### World Editor (`tools/editor.py`)

- Reads and writes `data/world.json` and `data/npcs.json`.
- Uses the ASCII renderer for map visualization.
- Provides a hotbar and replace mode for tile/NPC/quest/item references.
- No networking and no gameplay logic.

### Quest Editor (`tools/quest_editor.py`)

- Edits `data/quests.json` and `data/npcs.json`.
- Allows creating quests, NPCs, and linking them.
- Validates item and NPC references before saving.
- No networking and no gameplay logic.

Editors are offline tools. They never execute gameplay logic, never modify runtime state, and only operate on static JSON definition files.

## Design Principles

- **Separation of concerns**: Core rules are isolated from server orchestration and client rendering.
- **Data-driven design**: Numeric IDs and JSON definitions drive behavior and content.
- **Protocol constraints**: Snapshot/delta boundaries are stable; new features must fit existing action/delta patterns.
- **Content-first evolution**: Engine changes are driven by content needs; speculative expansion is avoided, and the engine is treated as frozen unless content proves otherwise.

To extend the game:
- Add new IDs and properties in `core/config.py`.
- Implement rules in `core/actions.py` and `core/world.py`.
- Emit deltas on the server.
- Render using client definitions, never hardcoded logic.
