#!/usr/bin/env python3
# Python 3.11+
# Minimal asyncio server for a shared ASCII world.

import asyncio
import json
import time
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from config import CONFIG

NEWLINE = "\n"
WORLD = CONFIG["WORLD"]
TIMING = CONFIG["TIMING"]
PLAYER_CFG = CONFIG["PLAYER"]
QUEST_CFG = CONFIG["QUEST"]
UI_CFG = CONFIG["UI"]
INVENTORY_CFG = CONFIG["INVENTORY"]
ITEMS_CFG = CONFIG["ITEMS"]

MAP_WIDTH = WORLD["width"]
MAP_HEIGHT = WORLD["height"]
TERRAIN = WORLD["terrain"]
TERRAIN_PROPS = WORLD["terrain_props"]
GROUND_TILE = TERRAIN["ground"]
GRASS_TILE = TERRAIN["grass"]
TILLED_TILE = TERRAIN["tilled"]
GROWING_TILE = TERRAIN["growing"]
GROWN_TILE = TERRAIN["grown"]
TREE_TILE = TERRAIN["tree"]
WATER_TILE = TERRAIN["water"]
BRIDGE_TILE = TERRAIN["bridge"]
STONE_TILE = TERRAIN["stone"]
MOUNTAIN_TILE = TERRAIN["mountain"]
WALL_TILE = TERRAIN["wall"]
CHEST_TILE = TERRAIN["chest"]
TILE_PROPS = {TERRAIN[name]: props for name, props in TERRAIN_PROPS.items() if name in TERRAIN}
NPC_SYMBOLS = WORLD["npc_symbols"]

ALLOWED_COLORS = set(PLAYER_CFG["colors"])
DEFAULT_COLOR = PLAYER_CFG["default_color"]
PLAYER_STORE_PATH = "players.json"  # Added player persistence store.

ACTION_DURATIONS = TIMING["action_durations"]
CROP_GROWTH = TIMING["crop_growth_heartbeats"]
HEARTBEAT_INTERVAL = TIMING["heartbeat_interval_s"]
TICK_HZ = TIMING["tick_hz"]

ACTION_DISPLAY = UI_CFG["menu_labels"]

QUEST_ID = QUEST_CFG["id"]
QUEST_ITEM = str(QUEST_CFG["required_item"])
QUEST_AMOUNT = int(QUEST_CFG["required_amount"])
QUEST_POS = tuple(QUEST_CFG["npc_pos"])
WHEAT_ITEM = str(ITEMS_CFG["WHEAT"])
WOOD_ITEM = str(ITEMS_CFG["WOOD"])


@dataclass
class Player:
    name: str
    color: str
    x: int
    y: int
    # Action timing state for farming actions.
    action: Optional[str] = None
    action_remaining: int = 0
    action_pos: Optional[Tuple[int, int]] = None
    # Quest/inventory state (single quest).
    inventory: Dict[str, int] = field(default_factory=dict)
    quests: Dict[str, str] = field(default_factory=dict)


@dataclass
class Session:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    peer: str
    player: Optional[Player] = None


class GameServer:
    # Owns authoritative game state and client sessions.
    def __init__(self, host: str = "0.0.0.0", port: int = 7777, width: int = MAP_WIDTH, height: int = MAP_HEIGHT) -> None:
        self.host = host
        self.port = port
        self.width = width
        self.height = height
        self.map_grid = self._build_map()
        self.map_rows = ["".join(row) for row in self.map_grid]
        # Quest NPC position is global; quest state is per player.
        self.quest_pos = QUEST_POS
        self.growing_crops: Dict[Tuple[int, int], int] = {}
        self.sessions: Dict[asyncio.StreamWriter, Session] = {}
        self.start_time = time.monotonic()
        self.player_store_path = Path(PLAYER_STORE_PATH)  # Added persistence file path.

    @property
    def player_count(self) -> int:
        return sum(1 for s in self.sessions.values() if s.player)

    def _build_map(self) -> List[List[str]]:
        # Fixed map with blocking terrain.
        grid = [[GROUND_TILE for _ in range(self.width)] for _ in range(self.height)]
        # Updated deterministic terrain layout to include all tiles and a continuous river.
        for y in range(1, min(self.height, 5)):
            for x in range(1, self.width - 1):
                if (x + y) % 2 == 0:
                    grid[y][x] = GRASS_TILE
        river_y = max(1, self.height // 2)
        for x in range(self.width):
            grid[river_y][x] = WATER_TILE
        for x in {self.width // 3, (2 * self.width) // 3}:
            if 0 <= x < self.width:
                grid[river_y][x] = BRIDGE_TILE
        for y in range(1, min(self.height, 4)):
            for x in range(max(0, self.width - 7), self.width - 1):
                if y != river_y:
                    grid[y][x] = STONE_TILE
        for y in range(max(1, self.height - 5), self.height - 1):
            for x in range(max(0, self.width - 8), self.width - 1):
                if y != river_y:
                    grid[y][x] = MOUNTAIN_TILE
        wall_top = max(1, self.height - 5)
        wall_bottom = min(self.height - 2, wall_top + 3)
        wall_left = 2
        wall_right = min(self.width - 2, wall_left + 5)
        for x in range(wall_left, wall_right + 1):
            for y in (wall_top, wall_bottom):
                if y != river_y:
                    grid[y][x] = WALL_TILE
        for y in range(wall_top, wall_bottom + 1):
            for x in (wall_left, wall_right):
                if y != river_y:
                    grid[y][x] = WALL_TILE
        chest_x = min(self.width - 2, wall_left + 1)
        chest_y = min(self.height - 2, wall_top + 1)
        if chest_y != river_y:
            grid[chest_y][chest_x] = CHEST_TILE
        trees = [
            (4, 2), (5, 2), (6, 3),
            (self.width - 6, 3), (self.width - 7, 4), (self.width - 5, 4),
            (self.width - 10, self.height - 4), (self.width - 9, self.height - 4),
            (8, self.height - 3), (9, self.height - 3), (10, self.height - 4),
        ]
        for x, y in trees:
            if 0 <= x < self.width and 0 <= y < self.height:
                if grid[y][x] not in (WATER_TILE, BRIDGE_TILE, WALL_TILE):
                    grid[y][x] = TREE_TILE
        farm_y = river_y + 2 if river_y + 2 < self.height else max(1, river_y - 2)
        farm_x = min(self.width - 4, max(2, self.width // 2 - 2))
        if farm_y != river_y:
            grid[farm_y][farm_x] = TILLED_TILE
            grid[farm_y][farm_x + 1] = GROWING_TILE
            grid[farm_y][farm_x + 2] = GROWN_TILE
        return grid

    def _is_blocked(self, x: int, y: int, ignore: Optional[Player] = None) -> bool:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return True
        tile = self.map_grid[y][x]
        if not TILE_PROPS.get(tile, {}).get("walkable", False):
            return True
        if (x, y) == self.quest_pos:
            return True
        for s in self.sessions.values():
            p = s.player
            if not p or p is ignore:
                continue
            if p.x == x and p.y == y:
                return True
        return False

    def _find_spawn(self) -> Tuple[int, int]:
        for y in range(self.height):
            for x in range(self.width):
                if self.map_grid[y][x] == TREE_TILE:
                    continue
                if not self._is_blocked(x, y):
                    return x, y
        return 0, 0

    def _get_tile(self, x: int, y: int) -> str:
        return self.map_grid[y][x]

    def _set_tile(self, x: int, y: int, ch: str, log: bool = True) -> None:
        old = self.map_grid[y][x]
        if old == ch:
            return
        self.map_grid[y][x] = ch
        self.map_rows[y] = "".join(self.map_grid[y])
        if log:
            print(f"[EVENT] tile ({x},{y}) changed '{old}' -> '{ch}'")

    def _load_player_store(self) -> Dict[str, Dict[str, object]]:
        # Added player persistence load.
        if not self.player_store_path.exists():
            return {}
        try:
            with self.player_store_path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write_player_store(self, store: Dict[str, Dict[str, object]]) -> None:
        # Added player persistence save.
        try:
            with self.player_store_path.open("w", encoding="utf-8") as handle:
                json.dump(store, handle)
        except OSError:
            pass

    def _load_player_record(self, name: str) -> Optional[Dict[str, object]]:
        # Added player record lookup for login/create.
        record = self._load_player_store().get(name)
        return record if isinstance(record, dict) else None

    def _save_player_record(self, player: Player) -> None:
        # Added player record update on logout.
        store = self._load_player_store()
        store[player.name] = {
            "color": player.color,
            "x": player.x,
            "y": player.y,
            "inventory": dict(player.inventory),
            "quests": dict(player.quests),
        }
        self._write_player_store(store)

    def _is_adjacent_to_quest(self, x: int, y: int) -> bool:
        # Quest interaction requires 4-neighbor adjacency.
        qx, qy = self.quest_pos
        return abs(x - qx) + abs(y - qy) == 1

    def _adjacent_tree_pos(self, x: int, y: int) -> Optional[Tuple[int, int]]:
        # Tree chopping requires adjacency to a tree tile.
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < self.width and 0 <= ny < self.height:
                if self.map_grid[ny][nx] == TREE_TILE:
                    return nx, ny
        return None

    def _get_quest_state(self, player: Player) -> str:
        return player.quests.get(QUEST_ID, "available")

    def _set_quest_state(self, player: Player, state: str) -> None:
        player.quests[QUEST_ID] = state

    def _has_item(self, player: Player, item: str, amount: int) -> bool:
        return player.inventory.get(item, 0) >= amount

    def _add_item(self, player: Player, item: str, amount: int) -> None:
        # Inventory gain is server-authoritative.
        if amount <= 0:
            return
        prev = player.inventory.get(item, 0)
        new_total = prev + amount
        player.inventory[item] = new_total
        if new_total != prev:
            print(f"[EVENT] {player.name} gained {item} (total={new_total})")

    def _remove_item(self, player: Player, item: str, amount: int) -> None:
        # Inventory consumption is server-authoritative.
        if amount <= 0:
            return
        prev = player.inventory.get(item, 0)
        if prev <= 0:
            return
        new_total = max(0, prev - amount)
        if new_total <= 0:
            player.inventory.pop(item, None)
        else:
            player.inventory[item] = new_total
        if new_total != prev:
            print(f"[EVENT] {player.name} consumed {item} (total={new_total})")

    def _maybe_set_quest_ready(self, player: Player) -> bool:
        # Quest becomes ready when the player has required items.
        if self._get_quest_state(player) != "active":
            return False
        if not self._has_item(player, QUEST_ITEM, QUEST_AMOUNT):
            return False
        self._set_quest_state(player, "ready")
        print(f"[EVENT] {player.name} quest ready")
        return True

    async def _send(self, writer: asyncio.StreamWriter, payload: Dict[str, object]) -> None:
        # Protocol: newline-delimited JSON.
        data = (json.dumps(payload) + NEWLINE).encode("utf-8")
        writer.write(data)
        await writer.drain()

    async def _broadcast(self, payload: Dict[str, object]) -> None:
        dead: List[asyncio.StreamWriter] = []
        for session in list(self.sessions.values()):
            try:
                await self._send(session.writer, payload)
            except Exception:
                dead.append(session.writer)
        for writer in dead:
            await self._drop_session(writer)

    async def _broadcast_state(self) -> None:
        # Full state sync for clients to render.
        players_list = [
            {
                "name": s.player.name,
                "x": s.player.x,
                "y": s.player.y,
                "color": s.player.color,
                "busy": s.player.action_remaining > 0,
                # Inventory state is scoped to the owning player entry.
                "inventory": dict(s.player.inventory),
                # Quest status for local journal.
                "quest": s.player.quests.get(QUEST_ID, "available"),
            }
            for s in self.sessions.values()
            if s.player
        ]
        payload = {"type": "state", "map": self.map_rows, "players": players_list}
        await self._broadcast(payload)

    async def _broadcast_chat(self, name: str, text: str) -> None:
        await self._broadcast({"type": "chat", "from": name, "text": text})

    async def _heartbeat_loop(self, interval_s: float = HEARTBEAT_INTERVAL) -> None:
        # Periodic summary for server logs only.
        while True:
            await asyncio.sleep(interval_s)
            changed = False
            for (gx, gy), remaining in list(self.growing_crops.items()):
                remaining -= 1
                if remaining <= 0:
                    if self._get_tile(gx, gy) == GROWING_TILE:
                        self._set_tile(gx, gy, GROWN_TILE)
                        changed = True
                    self.growing_crops.pop((gx, gy), None)
                else:
                    self.growing_crops[(gx, gy)] = remaining
            for session in list(self.sessions.values()):
                player = session.player
                if not player or player.action_remaining <= 0:
                    continue
                player.action_remaining -= 1
                if player.action_remaining > 0:
                    continue
                action = player.action
                action_pos = player.action_pos
                player.action = None
                player.action_pos = None
                if action and action_pos:
                    ax, ay = action_pos
                    if action == "tile" and self._get_tile(ax, ay) == GROUND_TILE:
                        self._set_tile(ax, ay, TILLED_TILE)
                        changed = True
                    elif action == "plant" and self._get_tile(ax, ay) in {GROWING_TILE, TILLED_TILE}:
                        extra_growth = max(0, CROP_GROWTH - ACTION_DURATIONS["plant"])
                        if extra_growth > 0:
                            self.growing_crops[(ax, ay)] = extra_growth
                        else:
                            self._set_tile(ax, ay, GROWN_TILE)
                        changed = True
                    elif action == "harvest" and self._get_tile(ax, ay) == GROWN_TILE:
                        self._set_tile(ax, ay, TILLED_TILE)
                        self.growing_crops.pop((ax, ay), None)
                        self._add_item(player, WHEAT_ITEM, 1)
                        print(f"[DEBUG] inventory now for {player.name}: {player.inventory}")
                        if self._maybe_set_quest_ready(player):
                            changed = True
                        changed = True
                    elif action == "plant_tree":  # Added plant tree completion handling.
                        if self._get_tile(ax, ay) in {GROUND_TILE, GRASS_TILE}:
                            self._set_tile(ax, ay, TREE_TILE)
                            self._remove_item(player, WOOD_ITEM, 1)
                            changed = True
                    elif action == "chop":
                        if self._get_tile(ax, ay) == TREE_TILE:
                            self._set_tile(ax, ay, GROUND_TILE, log=False)
                            print(f"[EVENT] tree removed at ({ax},{ay})")
                            self._add_item(player, WOOD_ITEM, 1)
                            print(f"[DEBUG] inventory now for {player.name}: {player.inventory}")
                            changed = True
                        print(f"[EVENT] {player.name} finished chopping tree")
                        changed = True
                    if action != "chop":
                        print(f"[EVENT] {player.name} finished action: {ACTION_DISPLAY.get(action, action)}")
                    changed = True
            if changed:
                await self._broadcast_state()

    async def _drop_session(self, writer: asyncio.StreamWriter) -> None:
        session = self.sessions.pop(writer, None)
        if not session:
            return
        if session.player:
            self._save_player_record(session.player)  # Added persistence on logout.
            print(f"[EVENT] player logout: {session.player.name}")
        print(f"[EVENT] client disconnected: {session.peer}")
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
        if session.player:
            await self._broadcast_state()

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        # Per-connection message loop.
        peer = "unknown"
        info = writer.get_extra_info("peername")
        if info:
            peer = f"{info[0]}:{info[1]}"

        session = Session(reader=reader, writer=writer, peer=peer)
        self.sessions[writer] = session
        print(f"[EVENT] client connected: {peer}")

        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line.decode("utf-8").strip())
                except json.JSONDecodeError:
                    continue

                mtype = msg.get("type")

                if mtype == "login":
                    if session.player:
                        await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Already logged in"})
                        continue
                    name = str(msg.get("name", "")).strip()
                    mode = str(msg.get("mode", "create")).strip().lower()  # Added login/create mode.
                    color = str(msg.get("color", "")).strip().lower()
                    if not name:
                        await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Name required"})
                        continue
                    if any(s.player and s.player.name == name for s in self.sessions.values()):
                        await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Name already in use"})
                        continue
                    if mode == "login":
                        record = self._load_player_record(name)
                        if not record:
                            await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Character not found"})
                            continue
                        saved_color = str(record.get("color", DEFAULT_COLOR)).strip().lower()
                        if saved_color not in ALLOWED_COLORS:
                            saved_color = DEFAULT_COLOR
                        x = int(record.get("x", 0))
                        y = int(record.get("y", 0))
                        x = max(0, min(self.width - 1, x))
                        y = max(0, min(self.height - 1, y))
                        session.player = Player(name=name, color=saved_color, x=x, y=y)
                        inventory = record.get("inventory")
                        quests = record.get("quests")
                        session.player.inventory = dict(inventory) if isinstance(inventory, dict) else {}
                        session.player.quests = dict(quests) if isinstance(quests, dict) and quests else {QUEST_ID: "available"}
                        print(f"[EVENT] player logged in: {name}")
                        print(f"[EVENT] player loaded at ({x},{y})")
                        await self._send(writer, {"type": "login_ok", "name": name, "color": saved_color, "x": x, "y": y})
                        await self._broadcast_state()
                        continue
                    if color not in ALLOWED_COLORS:
                        color = DEFAULT_COLOR
                    if self._load_player_record(name):
                        await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Character already exists"})
                        continue

                    x, y = self._find_spawn()
                    session.player = Player(name=name, color=color, x=x, y=y)
                    session.player.quests = {QUEST_ID: "available"}
                    print(f"[EVENT] player created: {name}")
                    await self._send(writer, {"type": "login_ok", "name": name, "color": color, "x": x, "y": y})
                    await self._broadcast_state()

                elif mtype == "move":
                    if not session.player:
                        continue
                    dx = int(msg.get("dx", 0))
                    dy = int(msg.get("dy", 0))
                    dx = max(-1, min(1, dx))
                    dy = max(-1, min(1, dy))
                    if dx == 0 and dy == 0:
                        continue
                    p = session.player
                    nx, ny = p.x + dx, p.y + dy
                    if not self._is_blocked(nx, ny, ignore=p):
                        p.x, p.y = nx, ny
                        await self._broadcast_state()

                elif mtype == "chat":
                    if not session.player:
                        continue
                    text = str(msg.get("text", "")).strip()
                    if not text:
                        continue
                    await self._broadcast_chat(session.player.name, text)

                elif mtype == "action":
                    # Heartbeat-timed action menu support.
                    if not session.player:
                        continue
                    action = str(msg.get("action", "")).strip().lower()
                    if action not in ACTION_DURATIONS:
                        continue
                    player = session.player
                    if player.action_remaining > 0:
                        await self._send(writer, {"type": "chat", "from": "SERVER", "text": "You are busy"})
                        continue
                    ax, ay = player.x, player.y
                    tile = self._get_tile(ax, ay)
                    if action == "tile":
                        if tile != GROUND_TILE:
                            await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Cannot tile here"})
                            continue
                    elif action == "plant":
                        if tile != TILLED_TILE:
                            await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Must plant on tilled soil"})
                            continue
                        self._set_tile(ax, ay, GROWING_TILE)
                    elif action == "harvest":
                        if tile != GROWN_TILE:
                            await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Nothing to harvest"})
                            continue
                    elif action == "plant_tree":  # Added plant tree validation.
                        if tile not in {GROUND_TILE, GRASS_TILE}:
                            await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Cannot plant tree here"})
                            continue
                        if not self._has_item(player, WOOD_ITEM, 1):
                            await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Need wood to plant a tree"})
                            continue
                    elif action == "chop":
                        tree_pos = self._adjacent_tree_pos(ax, ay)
                        if not tree_pos:
                            await self._send(writer, {"type": "chat", "from": "SERVER", "text": "No adjacent tree"})
                            continue
                        ax, ay = tree_pos

                    player.action = action
                    player.action_remaining = ACTION_DURATIONS[action]
                    player.action_pos = (ax, ay)
                    if action == "chop":
                        print(f"[EVENT] {player.name} started chopping tree at ({ax},{ay})")
                    else:
                        print(f"[EVENT] {player.name} started action: {ACTION_DISPLAY.get(action, action)}")
                    await self._broadcast_state()

                elif mtype == "interact":
                    # Quest interaction (adjacent only).
                    if not session.player:
                        continue
                    player = session.player
                    if not self._is_adjacent_to_quest(player.x, player.y):
                        continue
                    state = self._get_quest_state(player)
                    if state == "available":
                        self._set_quest_state(player, "active")
                        print(f"[EVENT] {player.name} accepted quest")
                        self._maybe_set_quest_ready(player)
                        await self._broadcast_state()
                    elif state == "ready":
                        if not self._has_item(player, QUEST_ITEM, QUEST_AMOUNT):
                            continue
                        self._remove_item(player, QUEST_ITEM, QUEST_AMOUNT)
                        self._set_quest_state(player, "done")
                        print(f"[EVENT] {player.name} completed quest")
                        await self._broadcast_state()

        finally:
            await self._drop_session(writer)

    async def run(self) -> None:
        print(f"[SERVER] started on {self.host}:{self.port}")
        server = await asyncio.start_server(self.handle_client, self.host, self.port)
        asyncio.create_task(self._heartbeat_loop(HEARTBEAT_INTERVAL))
        async with server:
            await server.serve_forever()


def main() -> None:
    gs = GameServer(host="0.0.0.0", port=7777, width=MAP_WIDTH, height=MAP_HEIGHT)
    asyncio.run(gs.run())


if __name__ == "__main__":
    main()
