# Architectural Patterns in the Codebase

IMPORTANT  
This document is intentionally written as **one single Markdown code block**.  
All example code is shown as indented text, not fenced blocks, so nothing breaks.

---

## 1) Authoritative Server (Client–Server Separation)

**Where**
- server/server.py
- client/client.py
- core/*

**What**
- The server is the only authority that mutates gameplay state.
- Clients send *intents*, never state changes.
- Clients render cached server state.

**Example**

Client sends intent:
    await send_json(writer, {"type": "ACTION", "action": action_id})

Server validates and applies:
    start = actions_logic.start_action(self.world, player, action)
    if not start.ok:
        return
    player.action = action
    player.action_remaining = actions_logic.action_duration(action)

**Why**
- Prevents cheating and desync
- Enables reconnect/resync
- Centralizes rules

---

## 2) Layered Architecture

**Where**
- core/
- server/
- client/
- tools/

**What**
Each layer has exactly one responsibility.

- core: rules + state only
- server: orchestration + authority
- client: input + rendering
- tools: offline editors

**Example**

Core has no I/O:
    def start_action(world, player, action):
        ...

Server orchestrates:
    result = actions_logic.complete_action(self.world, player)

**Why**
- Replaceable UI (ASCII → 3D)
- Easier testing
- Clear ownership

---

## 3) Command Pattern (Lightweight)

**Where**
- client/input_mapper.py
- client/client.py
- server/server.py
- core/actions.py

**What**
User actions are represented as commands/messages.

**Example**

Key → intent:
    return InputIntent(type="MOVE", payload={"dx": 1, "dy": 0})

Intent → protocol:
    await send_json(writer, {"type": "MOVE", "dx": dx, "dy": dy})

Protocol → execution:
    elif mtype == "MOVE":
        player.x += dx

**Why**
- Network friendly
- Easy to log and extend

---

## 4) Strategy Pattern (Dict Dispatch)

**Where**
- core/actions.py

**What**
Behavior is selected via lookup tables instead of conditionals.

**Example**

    START_HANDLERS = {
        "tile": _start_tile,
        "plant": _start_plant,
        "chop": _start_chop,
    }

Usage:
    handler = START_HANDLERS.get(action)
    return handler(world, player)

**Why**
- Adding actions is trivial
- No giant if/elif chains

---

## 5) State Machine (Implicit)

**Where**
- core/state.py
- core/quests.py
- server/server.py

**What**
Gameplay depends on explicit states, not flags.

**Example**

    player.quests[quest_id] = "active"

Transition:
    if requirements_met(...):
        set_quest_state(player, quest_id, "ready")

**Why**
- Predictable progression
- Easy debugging

---

## 6) Event / Delta-Based Synchronization

**Where**
- server/delta.py
- client/delta.py

**What**
Server sends only changes, not full state.

**Example**

Server:
    changes.append(op_tile_set(x, y, tile_id))

Client:
    elif op == "TILE_SET":
        state.map_grid[y][x] = tile_id

**Why**
- Efficient
- Scales better than snapshots

---

## 7) Snapshot + Delta Protocol

**Where**
- server/delta.py
- client/delta.py
- server/server.py

**What**
- Snapshot = full state
- Delta = incremental changes

**Example**

Snapshot send:
    payload = build_snapshot(tick, map_grid, players, self_id, changes)

Client apply:
    state.map_grid = coerce_map_grid(payload["map"])

**Why**
- Safe reconnects
- Handles packet loss

---

## 8) Adapter Pattern

**Where**
- client/delta.py
- server/persistence.py

**What**
Translates external data formats to internal ones.

**Example**

    def coerce_inventory(raw):
        return {int(k): int(v) for k, v in raw.items()}

**Why**
- Keeps core logic clean
- Isolates format quirks

---

## 9) Data Mapper Pattern

**Where**
- server/persistence.py

**What**
Maps stored data to runtime objects.

**Example**

    record = load_player_record(path, name)
    player.inventory = coerce_inventory(record["inventory"])

**Why**
- Storage stays simple
- Runtime stays typed

---

## 10) Repository Pattern (Lightweight)

**Where**
- server/persistence.py

**What**
Persistence access is centralized.

**Example**

    save_player_record(PLAYER_STORE_PATH, player)

**Why**
- Easy to swap storage later
- No scattered file I/O

---

## 11) Template Method (Functional Variant)

**Where**
- core/actions.py

**What**
Common lifecycle, custom steps.

**Example**

    def complete_action(world, player):
        handler = COMPLETE_HANDLERS.get(player.action)
        handler(world, player, result)

**Why**
- Consistent action flow
- Isolated behavior

---

## 12) Data-Oriented Design (DOD-ish)

**Where**
- core/state.py
- core/world.py
- client/state.py

**What**
State is plain data, not deep objects.

**Example**

    map_grid: List[List[int]]
    inventory: Dict[int, int]

**Why**
- Easy serialization
- Editor-friendly
- Delta-friendly

---

## 13) Dependency Direction Rule

**Where**
- core/*

**What**
Core depends on nothing external.

**Example**

    def is_walkable(world, x, y):
        return TILE_PROPS[tile_id]["walkable"]

**Why**
- Core is reusable
- Multiple frontends possible

---

## Summary

You are using **far more patterns than Adapter**:

- Authoritative Server
- Layered Architecture
- Command
- Strategy
- State Machine
- Event/Delta
- Snapshot + Delta
- Adapter
- Data Mapper
- Repository
- Template Method
- Data-Oriented Design
- Dependency Direction

Most of them emerged naturally from good constraints — not from forcing patterns.

Abstraction is introduced only when it reduces cognitive load and clarifies intent.
Data definitions are the primary source of truth; code exists to interpret them.
