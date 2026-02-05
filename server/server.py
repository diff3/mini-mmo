"""Asyncio server orchestration for the game."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from core import actions as actions_logic
from core import quests as quests_logic
from core import world as world_logic
from core.config import CONFIG
from core.state import PlayerState
from server.persistence import coerce_inventory, load_player_record, save_player_record

NEWLINE = "\n"
TIMING_CFG = CONFIG["TIMING"]
PLAYER_CFG = CONFIG["PLAYER"]
UI_CFG = CONFIG["UI"]

ALLOWED_COLORS = set(PLAYER_CFG["colors"])
DEFAULT_COLOR = PLAYER_CFG["default_color"]

ACTION_DISPLAY = UI_CFG["menu_labels"]

HEARTBEAT_INTERVAL = float(TIMING_CFG["heartbeat_interval_s"])

PLAYER_STORE_PATH = Path("players.json")


@dataclass
class Session:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    peer: str
    player: Optional[PlayerState] = None


class GameServer:
    """Network server that delegates game rules to core modules."""

    def __init__(self, host: str = "0.0.0.0", port: int = 7777) -> None:
        self.host = host
        self.port = port
        self.world = world_logic.build_world()
        self.sessions: Dict[asyncio.StreamWriter, Session] = {}

    @property
    def players(self) -> List[PlayerState]:
        return [session.player for session in self.sessions.values() if session.player]

    async def _send(self, writer: asyncio.StreamWriter, payload: Dict[str, object]) -> None:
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
        players_list = [
            {
                "name": player.name,
                "x": player.x,
                "y": player.y,
                "color": player.color,
                "busy": player.action_remaining > 0,
                "inventory": dict(player.inventory),
                "quest": player.quests.get(quests_logic.QUEST_ID, "available"),
            }
            for player in self.players
        ]
        payload = {"type": "state", "map": self.world.map_grid, "players": players_list}
        await self._broadcast(payload)

    async def _broadcast_chat(self, name: str, text: str) -> None:
        await self._broadcast({"type": "chat", "from": name, "text": text})

    async def _heartbeat_loop(self) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_INTERVAL)
            changed = world_logic.advance_growth(self.world)
            for session in list(self.sessions.values()):
                player = session.player
                if not player or player.action_remaining <= 0:
                    continue
                player.action_remaining -= 1
                if player.action_remaining > 0:
                    continue
                action = player.action
                player.action = None
                player.action_pos = None
                if action:
                    result = actions_logic.complete_action(self.world, player)
                    if result.tree_removed_pos:
                        ax, ay = result.tree_removed_pos
                        print(f"[EVENT] tree removed at ({ax},{ay})")
                    for delta in result.item_deltas:
                        if delta.delta > 0:
                            print(f"[EVENT] {player.name} gained {delta.item} (total={delta.total})")
                        else:
                            print(f"[EVENT] {player.name} consumed {delta.item} (total={delta.total})")
                    if action == "chop":
                        print(f"[EVENT] {player.name} finished chopping tree")
                    else:
                        print(f"[EVENT] {player.name} finished action: {ACTION_DISPLAY.get(action, action)}")
                    if result.quest_ready:
                        print(f"[EVENT] {player.name} quest ready")
                    changed = changed or result.changed
            if changed:
                await self._broadcast_state()

    async def _drop_session(self, writer: asyncio.StreamWriter) -> None:
        session = self.sessions.pop(writer, None)
        if not session:
            return
        if session.player:
            save_player_record(PLAYER_STORE_PATH, session.player)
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
                    mode = str(msg.get("mode", "create")).strip().lower()
                    color = str(msg.get("color", "")).strip().lower()
                    if not name:
                        await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Name required"})
                        continue
                    if any(player.name == name for player in self.players):
                        await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Name already in use"})
                        continue
                    if mode == "login":
                        record = load_player_record(PLAYER_STORE_PATH, name)
                        if not record:
                            await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Character not found"})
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
                        quests = record.get("quests")
                        session.player.inventory = inventory
                        session.player.quests = dict(quests) if isinstance(quests, dict) and quests else {
                            quests_logic.QUEST_ID: "available"
                        }
                        print(f"[EVENT] player logged in: {name}")
                        print(f"[EVENT] player loaded at ({x},{y})")
                        await self._send(writer, {"type": "login_ok", "name": name, "color": saved_color, "x": x, "y": y})
                        await self._broadcast_state()
                        continue
                    if color not in ALLOWED_COLORS:
                        color = DEFAULT_COLOR
                    if load_player_record(PLAYER_STORE_PATH, name):
                        await self._send(writer, {"type": "chat", "from": "SERVER", "text": "Character already exists"})
                        continue
                    x, y = world_logic.find_spawn(self.world, self.players)
                    session.player = PlayerState(name=name, color=color, x=x, y=y)
                    session.player.quests = {quests_logic.QUEST_ID: "available"}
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
                    player = session.player
                    nx, ny = player.x + dx, player.y + dy
                    if not world_logic.is_blocked(self.world, nx, ny, self.players, ignore=player):
                        player.x, player.y = nx, ny
                        await self._broadcast_state()

                elif mtype == "chat":
                    if not session.player:
                        continue
                    text = str(msg.get("text", "")).strip()
                    if not text:
                        continue
                    await self._broadcast_chat(session.player.name, text)

                elif mtype == "action":
                    if not session.player:
                        continue
                    action = str(msg.get("action", "")).strip().lower()
                    if actions_logic.action_duration(action) is None:
                        continue
                    player = session.player
                    if player.action_remaining > 0:
                        await self._send(writer, {"type": "chat", "from": "SERVER", "text": "You are busy"})
                        continue
                    start = actions_logic.start_action(self.world, player, action)
                    if not start.ok:
                        if start.message:
                            await self._send(writer, {"type": "chat", "from": "SERVER", "text": start.message})
                        continue
                    player.action = action
                    player.action_remaining = actions_logic.action_duration(action) or 0
                    player.action_pos = start.action_pos
                    if action == "chop" and player.action_pos:
                        ax, ay = player.action_pos
                        print(f"[EVENT] {player.name} started chopping tree at ({ax},{ay})")
                    else:
                        print(f"[EVENT] {player.name} started action: {ACTION_DISPLAY.get(action, action)}")
                    await self._broadcast_state()

                elif mtype == "interact":
                    if not session.player:
                        continue
                    player = session.player
                    if not world_logic.is_adjacent_to_quest(self.world, player.x, player.y):
                        continue
                    quest_result = quests_logic.apply_quest_interaction(player)
                    if quest_result.changed:
                        state = quests_logic.get_quest_state(player)
                        if state == "active":
                            print(f"[EVENT] {player.name} accepted quest")
                        elif state == "done":
                            print(f"[EVENT] {player.name} completed quest")
                        for delta in quest_result.item_deltas:
                            if delta.delta > 0:
                                print(f"[EVENT] {player.name} gained {delta.item} (total={delta.total})")
                            else:
                                print(f"[EVENT] {player.name} consumed {delta.item} (total={delta.total})")
                        await self._broadcast_state()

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
