#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run the client-side networking loop and curses UI for the game.

This module owns client orchestration, input handling, and rendering setup.
It does not implement game rules or authoritative state changes.
It sits in the client layer and consumes core definitions plus server deltas.
"""

from __future__ import annotations

import argparse
import asyncio
import curses
import json
import sys
from typing import Dict, List, Optional, Tuple

from core import actions as actions_logic
from core.config import CONFIG
from client.delta import apply_delta, apply_snapshot, coerce_map_grid
from client.input_mapper import map_key_to_intent
from client.state import ClientState
from client.view_ascii import AsciiView, ViewState

NEWLINE = "\n"
PLAYER_CFG = CONFIG["PLAYER"]
UI_CFG = CONFIG["UI"]
ACTIONS_CFG = CONFIG["ACTIONS"]
ACTION_IDS = CONFIG["ACTION_IDS"]
NPC_SYMBOLS = CONFIG["WORLD"]["npc_symbols"]

ALLOWED_COLORS = set(PLAYER_CFG["colors"])
DEFAULT_COLOR = PLAYER_CFG["default_color"]

MENU_LABELS = UI_CFG["menu_labels"]
MOVE_KEYS_CFG = PLAYER_CFG["move_keys"]
UI_KEYS = UI_CFG["keys"]
MENU_KEYS = ACTIONS_CFG["menu_keys"]

OP_WORLD_DEF = 1000
OP_NPC_DEF = 1100
OP_QUEST_DEF = 1200
OP_ITEM_DEF = 1300
OP_SNAPSHOT = 2000
OP_DELTA = 3000


def _expand_key(token: str) -> List[int]:
    """Expand a key token into curses keycodes for input matching."""
    if token.upper() == "ESC":
        return [27]
    if token.startswith("KEY_"):
        return [getattr(curses, token)]
    if len(token) == 1:
        if token.isalpha():
            return [ord(token.lower()), ord(token.upper())]
        return [ord(token)]
    return []


def _key_set(tokens: List[str]) -> set[int]:
    """Build a normalized keycode set from configured token strings."""
    codes: set[int] = set()
    for token in tokens:
        codes.update(_expand_key(token))
    return codes


MOVE_KEYS = {direction: _key_set(tokens) for direction, tokens in MOVE_KEYS_CFG.items()}
UI_KEY_SETS = {name: _key_set([token]) for name, token in UI_KEYS.items()}


async def send_json(writer: asyncio.StreamWriter, payload: Dict[str, object]) -> None:
    """Send one JSON message to the server.

    Inputs: writer (asyncio.StreamWriter), payload (dict to serialize).
    Outputs: None.
    Side effects: writes to the network stream.
    """
    data = (json.dumps(payload) + NEWLINE).encode("utf-8")
    writer.write(data)
    await writer.drain()


def append_chat(state: ClientState, msg: str, max_messages: int = 200) -> None:
    """Append a chat line and trim to a bounded history.

    Inputs: state (ClientState), msg (text), max_messages (history limit).
    Outputs: None.
    Side effects: mutates state.chat in place.
    """
    state.chat.append(msg)
    if len(state.chat) > max_messages:
        state.chat[:] = state.chat[-max_messages:]


def _index_defs(raw: object) -> Dict[int, Dict[str, object]]:
    """Index a list of definition dicts by integer id for fast lookup."""
    if not isinstance(raw, list):
        return {}
    indexed: Dict[int, Dict[str, object]] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            entry_id = int(entry.get("id", 0))
        except (TypeError, ValueError):
            continue
        if entry_id <= 0:
            continue
        indexed[entry_id] = dict(entry)
    return indexed


def _coerce_world_def(payload: Dict[str, object]) -> Dict[str, object]:
    """Normalize a world definition payload into width/height/tiles."""
    width = int(payload.get("width", 0))
    height = int(payload.get("height", 0))
    tiles = coerce_map_grid(payload.get("tiles"))
    return {"width": width, "height": height, "tiles": tiles}


async def read_server(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    state: ClientState,
    lock: asyncio.Lock,
) -> None:
    """Process server messages and update local state caches.

    Inputs: reader/writer (asyncio streams), state (ClientState), lock (asyncio.Lock).
    Outputs: None.
    Side effects: mutates state, sends RESYNC requests on tick gaps.
    """
    # Track last applied server tick to enforce strict ordering and detect gaps.
    last_tick: Optional[int] = None
    while True:
        line = await reader.readline()
        if not line:
            break
        try:
            msg = json.loads(line.decode("utf-8").strip())
        except json.JSONDecodeError:
            continue

        op = int(msg.get("op", 0))
        if op == OP_WORLD_DEF:
            world_def = _coerce_world_def(msg)
            async with lock:
                state.world_def = world_def
            continue

        if op == OP_NPC_DEF:
            npc_defs = _index_defs(msg.get("npcs"))
            async with lock:
                state.npc_defs = npc_defs
            continue

        if op == OP_QUEST_DEF:
            quest_defs = _index_defs(msg.get("quests"))
            async with lock:
                state.quest_defs = quest_defs
                if state.primary_quest_id is None and quest_defs:
                    state.primary_quest_id = min(quest_defs)
            continue

        if op == OP_ITEM_DEF:
            item_defs = _index_defs(msg.get("items"))
            async with lock:
                state.item_defs = item_defs
            continue

        if op == OP_SNAPSHOT:
            tick = int(msg.get("tick", 0))
            async with lock:
                was_logged_in = state.logged_in
                chat_lines = apply_snapshot(state, msg)
                for line_text in chat_lines:
                    append_chat(state, line_text)
                if not was_logged_in and state.local_name:
                    append_chat(state, f"* Logged in as {state.local_name} ({state.local_color})")
            last_tick = tick
            continue

        if op == OP_DELTA:
            tick = int(msg.get("tick", 0))
            # If ticks are not sequential, the client may be out of sync, so request a resync.
            if last_tick is not None and tick != last_tick + 1:
                await send_json(writer, {"type": "RESYNC"})
                last_tick = None
                continue
            async with lock:
                chat_lines = apply_delta(state, msg)
                for line_text in chat_lines:
                    append_chat(state, line_text)
            last_tick = tick
            continue


def build_menu_entries(menu_actions: List[str]) -> List[str]:
    """Format action names into menu display lines.

    Inputs: menu_actions (list of action identifiers).
    Outputs: list of formatted strings.
    Side effects: none.
    """
    entries: List[str] = []
    for action in menu_actions:
        key = MENU_KEYS.get(action, "?")
        label = MENU_LABELS.get(action, action)
        entries.append(f"- {key}) {label}")
    return entries


def build_prompt(input_mode: bool, chat_input: str) -> str:
    """Build the status prompt line for the bottom UI bar.

    Inputs: input_mode (bool), chat_input (current text).
    Outputs: formatted prompt string.
    Side effects: none.
    """
    if input_mode:
        return "> " + chat_input
    return (
        f"Enter to chat, {UI_KEYS['escape']} to quit, {UI_CFG['move_hint']}, "
        f"{UI_KEYS['menu']} for menu, {UI_KEYS['interact']} interact, "
        f"{UI_KEYS['journal']} journal, {UI_KEYS['inventory']} inventory"
    )


async def curses_loop(
    stdscr: "curses._CursesWindow",
    writer: asyncio.StreamWriter,
    state: ClientState,
    lock: asyncio.Lock,
) -> None:
    """Run the interactive curses UI loop.

    Inputs: stdscr (curses window), writer (server stream), state (ClientState), lock (asyncio.Lock).
    Outputs: None.
    Side effects: reads keyboard input, updates UI state, sends network intents.
    """
    stdscr.nodelay(True)
    stdscr.keypad(True)
    try:
        curses.curs_set(0)
    except curses.error:
        pass

    view = AsciiView(stdscr)
    # These flags gate mutually exclusive UI overlays that control the right-panel content.
    input_mode = False
    chat_input = ""
    menu_open = False
    journal_open = False
    inventory_open = False
    chest_focus = "player"
    chest_inv_index = 0
    chest_box_index = 0
    last_chest_pos: Optional[Tuple[int, int]] = None

    while True:
        async with lock:
            # Copy shared state to avoid rendering from mutable data updated by the network task.
            snapshot = ClientState(
                map_grid=[list(row) for row in state.map_grid],
                players=dict(state.players),
                chat=list(state.chat),
                connected=state.connected,
                logged_in=state.logged_in,
                local_player_id=state.local_player_id,
                local_name=state.local_name,
                local_color=state.local_color,
                quest_status=state.quest_status,
                world_def=dict(state.world_def),
                npc_defs=dict(state.npc_defs),
                quest_defs=dict(state.quest_defs),
                item_defs=dict(state.item_defs),
                primary_quest_id=state.primary_quest_id,
                quest_states=dict(state.quest_states),
                inventory=dict(state.inventory),
                chest_pos=state.chest_pos,
                chest_inventory=dict(state.chest_inventory),
                dog_pos=state.dog_pos,
            )

        status = "Connecting..."
        if snapshot.connected and not snapshot.logged_in:
            status = "Logging in..."
        if snapshot.logged_in:
            status = (
                f"Logged in as {snapshot.local_name} ({snapshot.local_color}) | "
                f"Players: {len(snapshot.players)}"
            )

        height, width = stdscr.getmaxyx()
        log_height = max(0, height - 2)

        local_player = snapshot.players.get(snapshot.local_player_id)
        # Always show the full action list; server-side validation provides error feedback.
        menu_actions = actions_logic.action_order()
        map_width = int(snapshot.world_def.get("width", 0)) if snapshot.world_def else 0
        if not map_width and snapshot.map_grid:
            map_width = len(snapshot.map_grid[0])
        info_width = max(0, width - (map_width + 2))
        chest_pos = snapshot.chest_pos
        chest_open = chest_pos is not None
        if chest_pos != last_chest_pos:
            chest_focus = "player"
            chest_inv_index = 0
            chest_box_index = 0
            last_chest_pos = chest_pos
            if chest_open:
                input_mode = False
                menu_open = False
                journal_open = False
                inventory_open = False
        player_items: List[Tuple[int, str, int]] = []
        chest_items: List[Tuple[int, str, int]] = []
        if chest_open:
            for item_id, count in snapshot.inventory.items():
                if count <= 0:
                    continue
                name = snapshot.item_defs.get(item_id, {}).get("name", str(item_id))
                player_items.append((item_id, str(name), count))
            for item_id, count in snapshot.chest_inventory.items():
                if count <= 0:
                    continue
                name = snapshot.item_defs.get(item_id, {}).get("name", str(item_id))
                chest_items.append((item_id, str(name), count))
            player_items.sort(key=lambda entry: entry[0])
            chest_items.sort(key=lambda entry: entry[0])
        npc_markers: List[Tuple[int, int, str]] = []
        quest_states = snapshot.quest_states
        priority = {"ready": 0, "available": 1, "active": 2, "done": 3}
        for npc in snapshot.npc_defs.values():
            try:
                nx = int(npc.get("x", -1))
                ny = int(npc.get("y", -1))
            except (TypeError, ValueError):
                continue
            quests_list = npc.get("quests")
            if not isinstance(quests_list, list):
                quest_id = int(npc.get("quest", 0))
                quests_list = [quest_id] if quest_id else []
            best_state = None
            for quest_id in quests_list:
                qid = int(quest_id)
                quest_state = quest_states.get(qid)
                if not quest_state:
                    continue
                if best_state is None or priority.get(quest_state, 99) < priority.get(best_state, 99):
                    best_state = quest_state
            symbol_state = best_state or "done"
            npc_markers.append((nx, ny, NPC_SYMBOLS.get(symbol_state, "N")))
        quest_id = snapshot.primary_quest_id
        if quest_id is None and snapshot.quest_defs:
            quest_id = min(snapshot.quest_defs)
        quest_desc = ""
        if quest_id is not None:
            quest_def = snapshot.quest_defs.get(quest_id, {})
            quest_desc = str(quest_def.get("text") or quest_def.get("description") or "")

        if chest_open:
            left_width = max(1, info_width // 2)
            gap = 2
            right_width = max(0, info_width - left_width - gap)

            def format_columns(left: str, right: str) -> str:
                if right_width <= 0:
                    return left
                return f"{left.ljust(left_width)}{' ' * gap}{right}"

            if player_items:
                chest_inv_index = min(chest_inv_index, len(player_items) - 1)
            else:
                chest_inv_index = 0
            if chest_items:
                chest_box_index = min(chest_box_index, len(chest_items) - 1)
            else:
                chest_box_index = 0

            def format_entry(
                items: List[Tuple[int, str, int]],
                index: int,
                selected: int,
                focused: bool,
            ) -> str:
                if not items:
                    prefix = ">" if focused and selected == 0 else " "
                    return f"{prefix} (empty)" if index == 0 else ""
                if index >= len(items):
                    return ""
                _, name, count = items[index]
                prefix = ">" if focused and index == selected else " "
                return f"{prefix} {name} x{count}"

            left_title = "Inventory" + (" *" if chest_focus == "player" else "")
            right_title = "Chest" + (" *" if chest_focus == "chest" else "")
            info_lines = [format_columns(left_title, right_title)]
            rows = max(len(player_items), len(chest_items), 1)
            for idx in range(rows):
                left_text = format_entry(
                    player_items,
                    idx,
                    chest_inv_index,
                    chest_focus == "player",
                )
                right_text = format_entry(
                    chest_items,
                    idx,
                    chest_box_index,
                    chest_focus == "chest",
                )
                info_lines.append(format_columns(left_text, right_text))
            info_lines.append(" ")
            info_lines.append("Space switch | Enter move | Esc close")
        elif menu_open:
            info_lines = ["Action menu:"] + build_menu_entries(menu_actions) + [f"Press number to select, {UI_KEYS['escape']} to close",
            ]
        elif inventory_open:
            items = [
                (snapshot.item_defs.get(item_id, {}).get("name", str(item_id)), count)
                for item_id, count in snapshot.inventory.items()
                if count > 0
            ]
            if items:
                info_lines = ["Inventory:"] + [f"- {name} x{count}" for name, count in sorted(items)]
            else:
                info_lines = ["Inventory:", "(empty)"]
        elif journal_open:
            if snapshot.quest_status in ("active", "ready"):
                info_lines = ["Quest:", quest_desc]
            elif snapshot.quest_status == "done":
                info_lines = ["Quest:", "Completed."]
            else:
                info_lines = ["Quest:", "No active quest."]
        else:
            info_lines = snapshot.chat[-log_height:]

        prompt_line = build_prompt(input_mode, chat_input)
        if chest_open:
            prompt_line = "Chest: Space switch, Enter move, Esc close"

        view_state = ViewState(
            map_grid=snapshot.map_grid,
            map_width=map_width,
            players=snapshot.players,
            npc_markers=npc_markers,
            dog_pos=snapshot.dog_pos,
            local_name=snapshot.local_name,
            quest_status=snapshot.quest_status,
            status_line=status,
            info_lines=info_lines,
            prompt_line=prompt_line,
        )
        view.render(view_state)

        key = stdscr.getch()
        if key == -1:
            await asyncio.sleep(0.02)
            continue
        shift_enter = key == getattr(curses, "KEY_SENTER", -1)
        if key == curses.KEY_ENTER:
            key = 10
        if key == curses.KEY_BACKSPACE:
            key = 127

        # Abstract raw key handling to support rebinding and reuse across client/editor contexts.
        intent = map_key_to_intent(key, UI_KEY_SETS, MOVE_KEYS)
        if not intent:
            continue

        if intent.type == "ESCAPE":
            if chest_open:
                async with lock:
                    state.chest_pos = None
                    state.chest_inventory = {}
                continue
            if menu_open:
                menu_open = False
                continue
            if journal_open:
                journal_open = False
                continue
            if inventory_open:
                inventory_open = False
                continue
            if local_player and local_player.busy and snapshot.logged_in:
                await send_json(writer, {"type": "MOVE", "dx": 0, "dy": 0})
                continue
            return

        if input_mode:
            if intent.type == "ENTER":
                if chat_input.strip() and snapshot.logged_in:
                    await send_json(writer, {"type": "CHAT", "text": chat_input})
                chat_input = ""
                input_mode = False
                continue
            if intent.type == "BACKSPACE":
                chat_input = chat_input[:-1]
                continue
            if intent.type == "CHAR" and intent.payload:
                chat_input += str(intent.payload["ch"])
                continue
            continue

        if chest_open:
            if intent.type == "MOVE" and intent.payload:
                dy = int(intent.payload["dy"])
                if dy < 0:
                    if chest_focus == "player":
                        chest_inv_index = max(0, chest_inv_index - 1)
                    else:
                        chest_box_index = max(0, chest_box_index - 1)
                elif dy > 0:
                    if chest_focus == "player":
                        if player_items:
                            chest_inv_index = min(len(player_items) - 1, chest_inv_index + 1)
                    else:
                        if chest_items:
                            chest_box_index = min(len(chest_items) - 1, chest_box_index + 1)
                continue
            if intent.type == "CHAR" and intent.payload:
                key_chr = str(intent.payload["ch"])
                if key_chr == " ":
                    chest_focus = "chest" if chest_focus == "player" else "player"
                continue
            if intent.type == "ENTER" and chest_pos and snapshot.logged_in:
                if chest_focus == "player":
                    items = player_items
                    index = chest_inv_index
                    source = "player"
                else:
                    items = chest_items
                    index = chest_box_index
                    source = "chest"
                if items and 0 <= index < len(items):
                    item_id, _, count = items[index]
                    move_count = count if shift_enter else 1
                    await send_json(
                        writer,
                        {
                            "type": "CHEST_MOVE",
                            "x": chest_pos[0],
                            "y": chest_pos[1],
                            "item": item_id,
                            "n": move_count,
                            "from": source,
                        },
                    )
                continue
            continue

        if intent.type == "TOGGLE_MENU":
            menu_open = not menu_open
            continue

        if intent.type == "TOGGLE_JOURNAL":
            journal_open = not journal_open
            if journal_open:
                inventory_open = False
            continue

        if intent.type == "TOGGLE_INVENTORY":
            inventory_open = not inventory_open
            if inventory_open:
                journal_open = False
            continue

        if menu_open:
            if intent.type == "CHAR" and intent.payload:
                key_chr = str(intent.payload["ch"])
                menu_map = {MENU_KEYS[action]: action for action in menu_actions if action in MENU_KEYS}
                if key_chr in menu_map and snapshot.logged_in:
                    action_name = menu_map[key_chr]
                    action_id = ACTION_IDS.get(action_name)
                    if action_id is not None:
                        await send_json(writer, {"type": "ACTION", "action": action_id})
                        menu_open = False
            continue

        if intent.type == "ENTER":
            input_mode = True
            continue

        if intent.type == "INTERACT" and snapshot.logged_in:
            await send_json(writer, {"type": "INTERACT"})
            continue

        if intent.type == "MOVE" and snapshot.logged_in and intent.payload:
            await send_json(writer, {"type": "MOVE", "dx": intent.payload["dx"], "dy": intent.payload["dy"]})
            continue


async def run_client(
    stdscr: "curses._CursesWindow",
    host: str,
    port: int,
    name: str,
    color: str,
    login_mode: str,
) -> None:
    """Connect to the server and run the client event loops.

    Inputs: stdscr (curses window), host/port (server address), name/color/login_mode.
    Outputs: None.
    Side effects: opens network connection and drives async tasks.
    """
    reader, writer = await asyncio.open_connection(host, port)
    state = ClientState(connected=True, local_name=name, local_color=color)
    lock = asyncio.Lock()

    async with lock:
        append_chat(state, f"* Connected to {host}:{port}")

    login_payload = {"type": "LOGIN", "name": name, "mode": login_mode}
    if login_mode == "create":
        login_payload["color"] = color
    await send_json(writer, login_payload)

    reader_task = asyncio.create_task(read_server(reader, writer, state, lock))
    try:
        await curses_loop(stdscr, writer, state, lock)
    finally:
        reader_task.cancel()
        try:
            await reader_task
        except asyncio.CancelledError:
            pass
        writer.close()
        await writer.wait_closed()


def curses_main(stdscr: "curses._CursesWindow", host: str, port: int, name: str, color: str, login_mode: str) -> None:
    """Bridge curses wrapper callback into the async client runner.

    Inputs: stdscr (curses window), host/port/name/color/login_mode.
    Outputs: None.
    Side effects: runs an asyncio event loop.
    """
    asyncio.run(run_client(stdscr, host, port, name, color, login_mode))


def prompt_name() -> str:
    """Prompt for a non-empty player name.

    Inputs: none.
    Outputs: name string.
    Side effects: reads from stdin.
    """
    while True:
        name = input("Name: ").strip()
        if name:
            return name


def prompt_color() -> str:
    """Prompt for a player color with fallback to default.

    Inputs: none.
    Outputs: color string (validated or default).
    Side effects: reads from stdin.
    """
    choices = "/".join(PLAYER_CFG["colors"])
    color = input(f"Color ({choices}): ").strip().lower()
    return color if color in ALLOWED_COLORS else DEFAULT_COLOR


def prompt_login_mode() -> str:
    """Prompt for login vs create mode.

    Inputs: none.
    Outputs: \"login\" or \"create\".
    Side effects: reads from stdin.
    """
    while True:
        choice = input("Login to existing character or create new? (L/C): ").strip().lower()
        if choice in {"l", "login"}:
            return "login"
        if choice in {"c", "create"}:
            return "create"


def main() -> None:
    """Entry point for CLI parsing and curses startup.

    Inputs: CLI args via sys.argv.
    Outputs: None.
    Side effects: reads stdin and starts curses UI.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7777)
    args = parser.parse_args()

    name = prompt_name()
    login_mode = prompt_login_mode()
    color = ""
    if login_mode == "create":
        color = prompt_color()

    curses.wrapper(curses_main, args.host, args.port, name, color, login_mode)


if __name__ == "__main__":
    sys.setrecursionlimit(10_000)
    main()
