"""Client networking and control flow."""

from __future__ import annotations

import argparse
import asyncio
import curses
import json
import sys
from typing import Dict, List

from core import actions as actions_logic
from core.config import CONFIG
from client.input_mapper import map_key_to_intent
from client.state import ClientState, PlayerInfo
from client.view_ascii import AsciiView, ViewState

NEWLINE = "\n"
PLAYER_CFG = CONFIG["PLAYER"]
QUEST_CFG = CONFIG["QUEST"]
UI_CFG = CONFIG["UI"]
ACTIONS_CFG = CONFIG["ACTIONS"]
ITEMS = CONFIG["ITEMS"]

ALLOWED_COLORS = set(PLAYER_CFG["colors"])
DEFAULT_COLOR = PLAYER_CFG["default_color"]

QUEST_DESC = str(QUEST_CFG["description"])
MENU_LABELS = UI_CFG["menu_labels"]
MOVE_KEYS_CFG = PLAYER_CFG["move_keys"]
UI_KEYS = UI_CFG["keys"]
MENU_KEYS = ACTIONS_CFG["menu_keys"]
ITEM_NAMES = {item_id: item.get("name", str(item_id)) for item_id, item in ITEMS.items()}


def _expand_key(token: str) -> List[int]:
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
    codes: set[int] = set()
    for token in tokens:
        codes.update(_expand_key(token))
    return codes


MOVE_KEYS = {direction: _key_set(tokens) for direction, tokens in MOVE_KEYS_CFG.items()}
UI_KEY_SETS = {name: _key_set([token]) for name, token in UI_KEYS.items()}


async def send_json(writer: asyncio.StreamWriter, payload: Dict[str, object]) -> None:
    data = (json.dumps(payload) + NEWLINE).encode("utf-8")
    writer.write(data)
    await writer.drain()


def append_chat(state: ClientState, msg: str, max_messages: int = 200) -> None:
    state.chat.append(msg)
    if len(state.chat) > max_messages:
        state.chat[:] = state.chat[-max_messages:]


def coerce_inventory(raw: object) -> Dict[int, int]:
    # Responsibility change: inventory uses numeric item IDs.
    if not isinstance(raw, dict):
        return {}
    inventory: Dict[int, int] = {}
    for key, value in raw.items():
        try:
            item_id = int(key)
        except (TypeError, ValueError):
            continue
        try:
            amount = int(value)
        except (TypeError, ValueError):
            amount = 0
        if amount > 0:
            inventory[item_id] = amount
    return inventory


def coerce_map_grid(raw: object) -> List[List[int]]:
    # Responsibility change: map payload uses numeric tile IDs.
    if not isinstance(raw, list):
        return []
    grid: List[List[int]] = []
    for row in raw:
        if not isinstance(row, list):
            continue
        converted_row: List[int] = []
        for tile in row:
            try:
                converted_row.append(int(tile))
            except (TypeError, ValueError):
                converted_row.append(0)
        grid.append(converted_row)
    return grid


async def read_server(reader: asyncio.StreamReader, state: ClientState, lock: asyncio.Lock) -> None:
    known_names: set[str] = set()
    while True:
        line = await reader.readline()
        if not line:
            break
        try:
            msg = json.loads(line.decode("utf-8").strip())
        except json.JSONDecodeError:
            continue

        mtype = msg.get("type")
        if mtype == "login_ok":
            name = str(msg.get("name", "")).strip()
            color = str(msg.get("color", DEFAULT_COLOR)).strip().lower()
            async with lock:
                state.logged_in = True
                state.local_name = name
                state.local_color = color if color in ALLOWED_COLORS else DEFAULT_COLOR
                append_chat(state, f"* Logged in as {state.local_name} ({state.local_color})")
            continue

        if mtype == "state":
            map_grid = coerce_map_grid(msg.get("map"))
            players_raw = msg.get("players") or []
            players: Dict[str, PlayerInfo] = {}
            new_names: set[str] = set()
            for item in players_raw:
                name = str(item.get("name", "")).strip()
                if not name:
                    continue
                player = PlayerInfo(
                    name=name,
                    x=int(item.get("x", 0)),
                    y=int(item.get("y", 0)),
                    color=str(item.get("color", DEFAULT_COLOR)).strip().lower(),
                    busy=bool(item.get("busy", False)),
                    quest=str(item.get("quest", "available")),
                    inventory=coerce_inventory(item.get("inventory")),
                )
                players[name] = player
                new_names.add(name)

            joins = new_names - known_names
            leaves = known_names - new_names
            known_names = new_names

            async with lock:
                if map_grid:
                    state.map_grid = map_grid
                state.players = players
                if state.local_name and state.local_name in players:
                    state.quest_status = players[state.local_name].quest
                    state.inventory = dict(players[state.local_name].inventory)
                local_name = state.local_name
                for name in sorted(joins):
                    if name != local_name:
                        append_chat(state, f"* Player joined: {name}")
                for name in sorted(leaves):
                    if name != local_name:
                        append_chat(state, f"* Player left: {name}")
            continue

        if mtype == "chat":
            from_name = str(msg.get("from", "")).strip() or "SERVER"
            text = str(msg.get("text", "")).strip()
            if not text:
                continue
            line_text = f"* {text}" if from_name == "SERVER" else f"{from_name}: {text}"
            async with lock:
                append_chat(state, line_text)


def build_menu_entries(menu_actions: List[str]) -> List[str]:
    entries: List[str] = []
    for action in menu_actions:
        key = MENU_KEYS.get(action, "?")
        label = MENU_LABELS.get(action, action)
        entries.append(f"- {key}) {label}")
    return entries


def build_prompt(input_mode: bool, chat_input: str) -> str:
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
    stdscr.nodelay(True)
    stdscr.keypad(True)
    try:
        curses.curs_set(0)
    except curses.error:
        pass

    view = AsciiView(stdscr)
    input_mode = False
    chat_input = ""
    menu_open = False
    journal_open = False
    inventory_open = False

    while True:
        async with lock:
            snapshot = ClientState(
                map_grid=[list(row) for row in state.map_grid],
                players=dict(state.players),
                chat=list(state.chat),
                connected=state.connected,
                logged_in=state.logged_in,
                local_name=state.local_name,
                local_color=state.local_color,
                quest_status=state.quest_status,
                inventory=dict(state.inventory),
            )

        status = "Connecting..."
        if snapshot.connected and not snapshot.logged_in:
            status = "Logging in..."
        if snapshot.logged_in:
            status = (
                f"Logged in as {snapshot.local_name} ({snapshot.local_color}) | "
                f"Players: {len(snapshot.players)}"
            )

        height, _ = stdscr.getmaxyx()
        log_height = max(0, height - 2)

        local_player = snapshot.players.get(snapshot.local_name)
        menu_actions = actions_logic.available_actions(snapshot.map_grid, local_player, snapshot.inventory)

        if menu_open:
            info_lines = ["Action menu:"] + build_menu_entries(menu_actions) + [
                f"Press number to select, {UI_KEYS['escape']} to close",
            ]
        elif inventory_open:
            items = [
                (ITEM_NAMES.get(item_id, str(item_id)), count)
                for item_id, count in snapshot.inventory.items()
                if count > 0
            ]
            if items:
                info_lines = ["Inventory:"] + [f"- {name} x{count}" for name, count in sorted(items)]
            else:
                info_lines = ["Inventory:", "(empty)"]
        elif journal_open:
            if snapshot.quest_status in ("active", "ready"):
                info_lines = ["Quest:", QUEST_DESC]
            elif snapshot.quest_status == "done":
                info_lines = ["Quest:", "Completed."]
            else:
                info_lines = ["Quest:", "No active quest."]
        else:
            info_lines = snapshot.chat[-log_height:]

        view_state = ViewState(
            map_grid=snapshot.map_grid,
            players=snapshot.players,
            local_name=snapshot.local_name,
            quest_status=snapshot.quest_status,
            status_line=status,
            info_lines=info_lines,
            prompt_line=build_prompt(input_mode, chat_input),
        )
        view.render(view_state)

        key = stdscr.getch()
        if key == -1:
            await asyncio.sleep(0.02)
            continue
        if key == curses.KEY_ENTER:
            key = 10
        if key == curses.KEY_BACKSPACE:
            key = 127

        intent = map_key_to_intent(key, UI_KEY_SETS, MOVE_KEYS)
        if not intent:
            continue

        if intent.type == "ESCAPE":
            if menu_open:
                menu_open = False
                continue
            if journal_open:
                journal_open = False
                continue
            if inventory_open:
                inventory_open = False
                continue
            return

        if input_mode:
            if intent.type == "ENTER":
                if chat_input.strip() and snapshot.logged_in:
                    await send_json(writer, {"type": "chat", "text": chat_input})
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
                    await send_json(writer, {"type": "action", "action": menu_map[key_chr]})
                    menu_open = False
            continue

        if intent.type == "ENTER":
            input_mode = True
            continue

        if intent.type == "INTERACT" and snapshot.logged_in:
            await send_json(writer, {"type": "interact"})
            continue

        if intent.type == "MOVE" and snapshot.logged_in and intent.payload:
            await send_json(writer, {"type": "move", "dx": intent.payload["dx"], "dy": intent.payload["dy"]})
            continue


async def run_client(
    stdscr: "curses._CursesWindow",
    host: str,
    port: int,
    name: str,
    color: str,
    login_mode: str,
) -> None:
    reader, writer = await asyncio.open_connection(host, port)
    state = ClientState(connected=True, local_name=name, local_color=color)
    lock = asyncio.Lock()

    async with lock:
        append_chat(state, f"* Connected to {host}:{port}")

    login_payload = {"type": "login", "name": name, "mode": login_mode}
    if login_mode == "create":
        login_payload["color"] = color
    await send_json(writer, login_payload)

    reader_task = asyncio.create_task(read_server(reader, state, lock))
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
    asyncio.run(run_client(stdscr, host, port, name, color, login_mode))


def prompt_name() -> str:
    while True:
        name = input("Name: ").strip()
        if name:
            return name


def prompt_color() -> str:
    choices = "/".join(PLAYER_CFG["colors"])
    color = input(f"Color ({choices}): ").strip().lower()
    return color if color in ALLOWED_COLORS else DEFAULT_COLOR


def prompt_login_mode() -> str:
    while True:
        choice = input("Login to existing character or create new? (L/C): ").strip().lower()
        if choice in {"l", "login"}:
            return "login"
        if choice in {"c", "create"}:
            return "create"


def main() -> None:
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
