"""Asyncio server orchestration for the game."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from core import actions as actions_logic
from core import quests as quests_logic
from core import world as world_logic
from core.config import CONFIG
from core.player import add_item, remove_item
from core.state import PlayerState
from core.world import GROWING_TILE_ID, SAPLING_TILE_ID
from server import delta as delta_proto
from server.definitions import load_definitions
from server.persistence import coerce_inventory, coerce_quests, load_player_record, save_player_record

NEWLINE = "\n"
TIMING_CFG = CONFIG["TIMING"]
PLAYER_CFG = CONFIG["PLAYER"]
UI_CFG = CONFIG["UI"]

ALLOWED_COLORS = set(PLAYER_CFG["colors"])
DEFAULT_COLOR = PLAYER_CFG["default_color"]

ACTION_DISPLAY = UI_CFG["menu_labels"]
ACTION_NAMES = CONFIG["ACTION_NAMES"]

HEARTBEAT_INTERVAL = float(TIMING_CFG["heartbeat_interval_s"])

PLAYER_STORE_PATH = Path("data/players.json")
WORLD_DEF_PATH = Path("data/world.json")
NPC_DEF_PATH = Path("data/npcs.json")
QUEST_DEF_PATH = Path("data/quests.json")
ITEM_DEF_PATH = Path("data/items.json")


@dataclass
class Session:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    peer: str
    player: Optional[PlayerState] = None
    player_id: Optional[int] = None
    tick: int = 0
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class GameServer:
    """Network server that delegates game rules to core modules."""

    def __init__(self, host: str = "0.0.0.0", port: int = 7777) -> None:
        self.host = host
        self.port = port
        PLAYER_STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.definitions = load_definitions(WORLD_DEF_PATH, NPC_DEF_PATH, QUEST_DEF_PATH, ITEM_DEF_PATH)
        self.world = world_logic.build_world_from_map(self._copy_world_tiles(), self._quest_pos_from_defs())
        # Register pre-placed growables so they advance under the same heartbeat timing.
        crop_growth = int(TIMING_CFG["crop_growth_heartbeats"])
        tree_growth = int(TIMING_CFG.get("tree_growth_heartbeats", 0))
        for y, row in enumerate(self.world.map_grid):
            for x, tile_id in enumerate(row):
                if tile_id == GROWING_TILE_ID:
                    self.world.growing_crops[(x, y)] = crop_growth
                elif tile_id == SAPLING_TILE_ID and tree_growth > 0:
                    self.world.growing_trees[(x, y)] = tree_growth
        self.sessions: Dict[asyncio.StreamWriter, Session] = {}
        self.next_player_id = 1
        self.chests: Dict[tuple[int, int], Dict[int, int]] = {}

    @property
    def players(self) -> List[PlayerState]:
        return [session.player for session in self.sessions.values() if session.player]

    def _copy_world_tiles(self) -> List[List[int]]:
        tiles = self.definitions.world.get("tiles")
        if not isinstance(tiles, list):
            return []
        return [list(map(int, row)) for row in tiles if isinstance(row, list)]

    def _quest_pos_from_defs(self) -> tuple[int, int]:
        for npc_id in sorted(self.definitions.npcs):
            npc = self.definitions.npcs[npc_id]
            return int(npc.get("x", 0)), int(npc.get("y", 0))
        return 0, 0

    def _adjacent_chest_pos(self, player: PlayerState) -> Optional[tuple[int, int]]:
        return world_logic.adjacent_tile_pos(self.world, player.x, player.y, world_logic.CHEST_TILE_ID)

    async def _send(self, writer: asyncio.StreamWriter, payload: Dict[str, object]) -> None:
        data = (json.dumps(payload) + NEWLINE).encode("utf-8")
        writer.write(data)
        await writer.drain()

    def _allocate_player_id(self) -> int:
        # Server-scoped IDs let clients refer to players without exposing storage keys.
        player_id = self.next_player_id
        self.next_player_id += 1
        return player_id

    def _build_snapshot_players(self) -> List[Dict[str, object]]:
        players_list: List[Dict[str, object]] = []
        for session in self.sessions.values():
            if not session.player or session.player_id is None:
                continue
            player = session.player
            players_list.append(
                {
                    "id": session.player_id,
                    "name": player.name,
                    "x": player.x,
                    "y": player.y,
                    "color": player.color,
                    "busy": player.action_remaining > 0,
                    "inventory": dict(player.inventory),
                    "quest": player.quests.get(quests_logic.QUEST_ID, "available"),
                }
            )
        return players_list

    async def _send_delta(self, session: Session, changes: List[Dict[str, object]]) -> None:
        if not changes:
            return
        failed = False
        # Per-session tick and lock preserve ordering on a single client stream.
        async with session.send_lock:
            session.tick += 1
            payload = delta_proto.build_delta(session.tick, changes)
            try:
                await self._send(session.writer, payload)
            except Exception:
                failed = True
        if failed:
            await self._drop_session(session.writer)

    async def _broadcast_delta(
        self,
        changes: List[Dict[str, object]],
        exclude: Optional[Session] = None,
    ) -> None:
        if not changes:
            return
        tasks = []
        for session in list(self.sessions.values()):
            if session is exclude or not session.player:
                continue
            tasks.append(self._send_delta(session, changes))
        if tasks:
            await asyncio.gather(*tasks)

    async def _send_snapshot(self, session: Session, changes: Optional[List[Dict[str, object]]] = None) -> None:
        failed = False
        # Snapshots reuse the current tick to let clients resume delta sequencing.
        async with session.send_lock:
            payload = delta_proto.build_snapshot(
                session.tick,
                self.world.map_grid,
                self._build_snapshot_players(),
                session.player_id or 0,
                changes or [],
            )
            try:
                await self._send(session.writer, payload)
            except Exception:
                failed = True
        if failed:
            await self._drop_session(session.writer)

    async def _send_definitions(self, session: Session) -> None:
        # Definitions are sent once per login/resync so deltas can stay compact.
        world = self.definitions.world
        await self._send(
            session.writer,
            delta_proto.build_world_def(
                int(world.get("width", 0)),
                int(world.get("height", 0)),
                world.get("tiles") if isinstance(world.get("tiles"), list) else [],
            ),
        )
        await self._send(session.writer, delta_proto.build_npc_def(list(self.definitions.npcs.values())))
        await self._send(session.writer, delta_proto.build_quest_def(list(self.definitions.quests.values())))
        await self._send(session.writer, delta_proto.build_item_def(list(self.definitions.items.values())))

    async def _broadcast_chat(self, name: str, text: str) -> None:
        await self._broadcast_delta([delta_proto.op_chat(name, text)])

    async def _heartbeat_loop(self) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_INTERVAL)
            changes: List[Dict[str, object]] = []
            for gx, gy, tile_id in world_logic.advance_growth(self.world):
                changes.append(delta_proto.op_tile_set(gx, gy, tile_id))
            for session in list(self.sessions.values()):
                player = session.player
                if not player or player.action_remaining <= 0:
                    continue
                player_id = session.player_id
                player.action_remaining -= 1
                if player.action_remaining > 0:
                    continue
                if player.action:
                    # Bug fix: complete actions before clearing action state so mutations apply.
                    result = actions_logic.complete_action(self.world, player)
                    action = player.action
                    player.action = None
                    player.action_pos = None
                    if result.tree_removed_pos:
                        ax, ay = result.tree_removed_pos
                        print(f"[EVENT] tree removed at ({ax},{ay})")
                    for delta in result.item_deltas:
                        if delta.delta > 0:
                            print(f"[EVENT] {player.name} gained {delta.item} (total={delta.total})")
                            if player_id is not None:
                                changes.append(delta_proto.op_inv_add(player_id, delta.item, delta.delta))
                        else:
                            print(f"[EVENT] {player.name} consumed {delta.item} (total={delta.total})")
                            if player_id is not None:
                                changes.append(delta_proto.op_inv_del(player_id, delta.item, -delta.delta))
                    for ax, ay, tile_id in result.tile_changes:
                        changes.append(delta_proto.op_tile_set(ax, ay, tile_id))
                    if action == "chop":
                        print(f"[EVENT] {player.name} finished chopping tree")
                    else:
                        print(f"[EVENT] {player.name} finished action: {ACTION_DISPLAY.get(action, action)}")
                    if result.quest_ready:
                        print(f"[EVENT] {player.name} quest ready")
                        if player_id is not None:
                            changes.append(
                                delta_proto.op_quest_set(
                                    player_id,
                                    quests_logic.QUEST_ID,
                                    quests_logic.get_quest_state(player),
                                )
                            )
                if player_id is not None:
                    changes.append(delta_proto.op_player_busy(player_id, False))
            await self._broadcast_delta(changes)

    async def _drop_session(self, writer: asyncio.StreamWriter) -> None:
        session = self.sessions.pop(writer, None)
        if not session:
            return
        player_id = session.player_id
        if session.player:
            save_player_record(PLAYER_STORE_PATH, session.player)
            print(f"[EVENT] player logout: {session.player.name}")
        print(f"[EVENT] client disconnected: {session.peer}")
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
        if player_id is not None:
            await self._broadcast_delta([delta_proto.op_player_leave(player_id)])

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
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

                mtype = str(msg.get("type", "")).upper()

                if mtype == "LOGIN":
                    if session.player:
                        await self._send_delta(session, [delta_proto.op_chat("SERVER", "Already logged in")])
                        continue
                    name = str(msg.get("name", "")).strip()
                    mode = str(msg.get("mode", "create")).strip().lower()
                    color = str(msg.get("color", "")).strip().lower()
                    if not name:
                        await self._send_delta(session, [delta_proto.op_chat("SERVER", "Name required")])
                        continue
                    if any(player.name == name for player in self.players):
                        await self._send_delta(session, [delta_proto.op_chat("SERVER", "Name already in use")])
                        continue
                    if mode == "login":
                        record = load_player_record(PLAYER_STORE_PATH, name)
                        if not record:
                            await self._send_delta(session, [delta_proto.op_chat("SERVER", "Character not found")])
                            continue
                        saved_color = str(record.get("color", DEFAULT_COLOR)).strip().lower()
                        if saved_color not in ALLOWED_COLORS:
                            saved_color = DEFAULT_COLOR
                        x = int(record.get("x", 0))
                        y = int(record.get("y", 0))
                        x = max(0, min(self.world.width - 1, x))
                        y = max(0, min(self.world.height - 1, y))
                        session.player = PlayerState(name=name, color=saved_color, x=x, y=y)
                        inventory = coerce_inventory(record.get("inventory"))
                        quests = coerce_quests(record.get("quests"))
                        session.player.inventory = inventory
                        session.player.quests = quests or {quests_logic.QUEST_ID: "available"}
                        print(f"[EVENT] player logged in: {name}")
                        print(f"[EVENT] player loaded at ({x},{y})")
                    else:
                        if color not in ALLOWED_COLORS:
                            color = DEFAULT_COLOR
                        if load_player_record(PLAYER_STORE_PATH, name):
                            await self._send_delta(session, [delta_proto.op_chat("SERVER", "Character already exists")])
                            continue
                        x, y = world_logic.find_spawn(self.world, self.players)
                        session.player = PlayerState(name=name, color=color, x=x, y=y)
                        session.player.quests = {quests_logic.QUEST_ID: "available"}
                        print(f"[EVENT] player created: {name}")

                    session.player_id = self._allocate_player_id()
                    await self._send_definitions(session)
                    await self._send_snapshot(session)
                    quest_state = session.player.quests.get(quests_logic.QUEST_ID, "available")
                    await self._broadcast_delta(
                        [
                            delta_proto.op_player_join(
                                session.player_id,
                                session.player.name,
                                session.player.color,
                                session.player.x,
                                session.player.y,
                                session.player.action_remaining > 0,
                                quest_state,
                            )
                        ],
                        exclude=session,
                    )

                elif mtype == "MOVE":
                    if not session.player or session.player_id is None:
                        continue
                    dx = int(msg.get("dx", 0))
                    dy = int(msg.get("dy", 0))
                    dx = max(-1, min(1, dx))
                    dy = max(-1, min(1, dy))
                    if dx == 0 and dy == 0:
                        continue
                    player = session.player
                    nx, ny = player.x + dx, player.y + dy
                    if not world_logic.is_blocked(self.world, nx, ny, self.players, ignore=player):
                        player.x, player.y = nx, ny
                        await self._broadcast_delta([delta_proto.op_player_pos(session.player_id, nx, ny)])

                elif mtype == "CHAT":
                    if not session.player:
                        continue
                    text = str(msg.get("text", "")).strip()
                    if not text:
                        continue
                    await self._broadcast_chat(session.player.name, text)

                elif mtype == "ACTION":
                    if not session.player or session.player_id is None:
                        continue
                    action_id = int(msg.get("action", 0))
                    action = ACTION_NAMES.get(action_id)
                    if not action or actions_logic.action_duration(action) is None:
                        # Always return a clear error when the client selects an invalid action.
                        await self._send_delta(session, [delta_proto.op_chat("SERVER", "Invalid action")])
                        continue
                    player = session.player
                    if player.action_remaining > 0:
                        await self._send_delta(session, [delta_proto.op_chat("SERVER", "You are busy")])
                        continue
                    start = actions_logic.start_action(self.world, player, action)
                    if not start.ok:
                        if start.message:
                            await self._send_delta(session, [delta_proto.op_chat("SERVER", start.message)])
                        continue
                    player.action = action
                    player.action_remaining = actions_logic.action_duration(action) or 0
                    player.action_pos = start.action_pos
                    if action == "chop" and player.action_pos:
                        ax, ay = player.action_pos
                        print(f"[EVENT] {player.name} started chopping tree at ({ax},{ay})")
                    else:
                        print(f"[EVENT] {player.name} started action: {ACTION_DISPLAY.get(action, action)}")
                    changes = []
                    for ax, ay, tile_id in start.tile_changes:
                        changes.append(delta_proto.op_tile_set(ax, ay, tile_id))
                    changes.append(delta_proto.op_player_busy(session.player_id, True))
                    await self._broadcast_delta(changes)

                elif mtype == "CHEST_MOVE":
                    if not session.player or session.player_id is None:
                        continue
                    player = session.player
                    try:
                        chest_x = int(msg.get("x", 0))
                        chest_y = int(msg.get("y", 0))
                        item_id = int(msg.get("item", 0))
                        amount = int(msg.get("n", 0))
                    except (TypeError, ValueError):
                        continue
                    source = str(msg.get("from", ""))
                    if amount <= 0:
                        continue
                    chest_pos = (chest_x, chest_y)
                    if self._adjacent_chest_pos(player) != chest_pos:
                        await self._send_delta(session, [delta_proto.op_chat("SERVER", "No chest nearby")])
                        continue
                    chest = self.chests.setdefault(chest_pos, {})
                    changes = []
                    if source == "player":
                        available = player.inventory.get(item_id, 0)
                        if available <= 0:
                            await self._send_delta(session, [delta_proto.op_chat("SERVER", "Item not in inventory")])
                            continue
                        move_amount = min(amount, available)
                        new_total = remove_item(player, item_id, move_amount)
                        if new_total is not None:
                            changes.append(delta_proto.op_inv_del(session.player_id, item_id, move_amount))
                        chest[item_id] = chest.get(item_id, 0) + move_amount
                    elif source == "chest":
                        available = chest.get(item_id, 0)
                        if available <= 0:
                            await self._send_delta(session, [delta_proto.op_chat("SERVER", "Item not in chest")])
                            continue
                        move_amount = min(amount, available)
                        chest[item_id] = available - move_amount
                        if chest[item_id] <= 0:
                            chest.pop(item_id, None)
                        new_total = add_item(player, item_id, move_amount)
                        if new_total is not None:
                            changes.append(delta_proto.op_inv_add(session.player_id, item_id, move_amount))
                    else:
                        continue
                    changes.append(delta_proto.op_chest_set(chest_x, chest_y, dict(chest)))
                    await self._broadcast_delta(changes)

                elif mtype == "INTERACT":
                    if not session.player or session.player_id is None:
                        continue
                    player = session.player
                    chest_pos = self._adjacent_chest_pos(player)
                    if chest_pos:
                        chest = self.chests.setdefault(chest_pos, {})
                        cx, cy = chest_pos
                        await self._send_delta(session, [delta_proto.op_chest_open(cx, cy, dict(chest))])
                        continue
                    if not world_logic.is_adjacent_to_quest(self.world, player.x, player.y):
                        continue
                    quest_result = quests_logic.apply_quest_interaction(player)
                    if quest_result.changed:
                        state = quests_logic.get_quest_state(player)
                        if state == "active":
                            print(f"[EVENT] {player.name} accepted quest")
                        elif state == "done":
                            print(f"[EVENT] {player.name} completed quest")
                        changes = [delta_proto.op_quest_set(session.player_id, quests_logic.QUEST_ID, state)]
                        for delta in quest_result.item_deltas:
                            if delta.delta > 0:
                                print(f"[EVENT] {player.name} gained {delta.item} (total={delta.total})")
                                changes.append(delta_proto.op_inv_add(session.player_id, delta.item, delta.delta))
                            else:
                                print(f"[EVENT] {player.name} consumed {delta.item} (total={delta.total})")
                                changes.append(delta_proto.op_inv_del(session.player_id, delta.item, -delta.delta))
                        await self._broadcast_delta(changes)

                elif mtype == "RESYNC":
                    if session.player:
                        # Resync replays static definitions plus a full snapshot.
                        await self._send_definitions(session)
                        await self._send_snapshot(session)

        finally:
            await self._drop_session(writer)

    async def run(self) -> None:
        print(f"[SERVER] started on {self.host}:{self.port}")
        server = await asyncio.start_server(self.handle_client, self.host, self.port)
        asyncio.create_task(self._heartbeat_loop())
        async with server:
            await server.serve_forever()


def main() -> None:
    gs = GameServer(host="0.0.0.0", port=7777)
    asyncio.run(gs.run())


if __name__ == "__main__":
    main()
