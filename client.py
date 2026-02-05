#!/usr/bin/env python3
# Python 3.11+
# Curses client for a shared ASCII world.

import argparse
import asyncio
import curses
import json
import sys
from dataclasses import dataclass, field
from typing import Dict, List

from config import CONFIG

NEWLINE = "\n"
WORLD = CONFIG["WORLD"]
TIMING = CONFIG["TIMING"]
PLAYER_CFG = CONFIG["PLAYER"]
QUEST_CFG = CONFIG["QUEST"]
UI_CFG = CONFIG["UI"]
ITEMS_CFG = CONFIG["ITEMS"]  # Added item config for tree planting.

ALLOWED_COLORS = set(PLAYER_CFG["colors"])
DEFAULT_COLOR = PLAYER_CFG["default_color"]
QUEST_ID = QUEST_CFG["id"]
QUEST_DESC = str(QUEST_CFG["description"])
QUEST_POS = tuple(QUEST_CFG["npc_pos"])
NPC_SYMBOLS = WORLD["npc_symbols"]
PLAYER_SYMBOLS = WORLD["player_symbols"]
TERRAIN = WORLD["terrain"]
TREE_TILE = TERRAIN["tree"]
GROUND_TILE = TERRAIN["ground"]  # Added ground tile for tree planting checks.
GRASS_TILE = TERRAIN["grass"]  # Added grass tile for tree planting checks.
MENU_LABELS = UI_CFG["menu_labels"]
MOVE_KEYS_CFG = PLAYER_CFG["move_keys"]
UI_KEYS = UI_CFG["keys"]
WOOD_ITEM = str(ITEMS_CFG["WOOD"])  # Added wood item lookup for tree planting.


@dataclass
class PlayerInfo:
    name: str
    x: int
    y: int
    color: str
    busy: bool = False
    # Quest status for local journal.
    quest: str = "available"
    # Inventory snapshot from server (per player entry).
    inventory: Dict[str, int] = field(default_factory=dict)


@dataclass
class GameState:
    # Authoritative state from server plus local UI info.
    map_rows: List[str] = field(default_factory=list)
    players: Dict[str, PlayerInfo] = field(default_factory=dict)
    chat: List[str] = field(default_factory=list)
    connected: bool = False
    logged_in: bool = False
    local_name: str = ""
    local_color: str = DEFAULT_COLOR
    # Quest state for journal overlay.
    quest_status: str = "available"
    # Inventory state for local overlay.
    inventory: Dict[str, int] = field(default_factory=dict)


def safe_addstr(win: "curses._CursesWindow", y: int, x: int, text: str, attr: int = 0) -> None:
    height, width = win.getmaxyx()
    if y < 0 or x < 0 or y >= height or x >= width:
        return
    if not text:
        return
    avail = width - x
    if avail <= 0:
        return
    try:
        win.addstr(y, x, text[:avail], attr)
    except curses.error:
        pass


def safe_addch(win: "curses._CursesWindow", y: int, x: int, ch: str, attr: int = 0) -> None:
    height, width = win.getmaxyx()
    if y < 0 or x < 0 or y >= height or x >= width:
        return
    try:
        win.addch(y, x, ch, attr)
    except curses.error:
        pass


def append_chat(state: GameState, msg: str, max_messages: int = 200) -> None:
    state.chat.append(msg)
    if len(state.chat) > max_messages:
        state.chat[:] = state.chat[-max_messages:]


def init_colors() -> Dict[str, int]:
    # Map color names to curses color pairs.
    pairs: Dict[str, int] = {}
    if not curses.has_colors():
        return pairs
    curses.start_color()
    try:
        curses.use_default_colors()
    except curses.error:
        pass

    color_map: Dict[str, int] = {}
    for name in ALLOWED_COLORS:
        const_name = f"COLOR_{name.upper()}"
        if hasattr(curses, const_name):
            color_map[name] = getattr(curses, const_name)
    pair_id = 1
    for name, color in color_map.items():
        if name not in ALLOWED_COLORS:
            continue
        try:
            curses.init_pair(pair_id, color, -1)
            pairs[name] = pair_id
            pair_id += 1
        except curses.error:
            pass
    return pairs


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


def _is_adjacent_tree(map_rows: List[str], x: int, y: int) -> bool:
    # Tree chopping requires adjacency to a tree tile.
    if not map_rows:
        return False
    height = len(map_rows)
    width = len(map_rows[0]) if height else 0
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < width and 0 <= ny < height:
            if map_rows[ny][nx] == TREE_TILE:
                return True
    return False


def _action_menu_actions(
    map_rows: List[str],
    player: PlayerInfo | None,
    inventory: Dict[str, int],
) -> List[tuple[str, str]]:
    # Action menu availability is computed dynamically from local state.
    actions: List[tuple[str, str]] = [("1", "tile"), ("2", "plant"), ("3", "harvest")]
    if not player:
        return actions
    if _is_adjacent_tree(map_rows, player.x, player.y):
        actions.append(("4", "chop"))
    if 0 <= player.y < len(map_rows):
        row = map_rows[player.y]
        if 0 <= player.x < len(row):
            tile = row[player.x]
            if inventory.get(WOOD_ITEM, 0) >= 1 and tile in (GROUND_TILE, GRASS_TILE):
                actions.append(("5", "plant_tree"))
    return actions


MOVE_KEYS = {direction: _key_set(tokens) for direction, tokens in MOVE_KEYS_CFG.items()}
UI_KEY_SETS = {name: _key_set([token]) for name, token in UI_KEYS.items()}


async def send_json(writer: asyncio.StreamWriter, payload: Dict[str, object]) -> None:
    data = (json.dumps(payload) + NEWLINE).encode("utf-8")
    writer.write(data)
    await writer.drain()


async def read_server(reader: asyncio.StreamReader, state: GameState, lock: asyncio.Lock) -> None:
    # Reads protocol messages and updates shared state.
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
            map_rows = msg.get("map") or []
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
                    inventory=dict(item.get("inventory") or {}),
                )
                players[name] = player
                new_names.add(name)

            joins = new_names - known_names
            leaves = known_names - new_names
            known_names = new_names

            async with lock:
                if map_rows:
                    state.map_rows = [str(row) for row in map_rows]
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


def draw_ui(
    stdscr: "curses._CursesWindow",
    state: GameState,
    color_pairs: Dict[str, int],
    input_mode: bool,
    chat_input: str,
    menu_open: bool,
    journal_open: bool,
    inventory_open: bool,
) -> None:
    # Layout: map on left, text on right.
    height, width = stdscr.getmaxyx()
    map_width = WORLD["width"]
    info_x = map_width + 2
    info_width = max(0, width - info_x)
    input_y = height - 1

    status = "Connecting..."
    if state.connected and not state.logged_in:
        status = "Logging in..."
    if state.logged_in:
        status = f"Logged in as {state.local_name} ({state.local_color}) | Players: {len(state.players)}"

    stdscr.erase()

    map_rows = state.map_rows or ["Loading map..."]
    map_height = min(len(map_rows), height)
    for y in range(map_height):
        row = map_rows[y] if y < len(map_rows) else ""
        safe_addstr(stdscr, y, 0, row[:map_width])

    # Quest NPC icon is rendered per player based on their quest state.
    quest_icon = NPC_SYMBOLS["active"]
    if state.quest_status == "available":
        quest_icon = NPC_SYMBOLS["available"]
    elif state.quest_status == "ready":
        quest_icon = NPC_SYMBOLS["ready"]
    elif state.quest_status == "done":
        quest_icon = NPC_SYMBOLS["done"]
    qx, qy = QUEST_POS
    if 0 <= qy < map_height and 0 <= qx < map_width:
        safe_addch(stdscr, qy, qx, quest_icon)

    for player in state.players.values():
        if 0 <= player.y < map_height and 0 <= player.x < map_width:
            pair = color_pairs.get(player.color, 0)
            attr = curses.color_pair(pair) if pair else 0
            ch = PLAYER_SYMBOLS["busy"] if player.busy else PLAYER_SYMBOLS["idle"]
            safe_addch(stdscr, player.y, player.x, ch, attr)

    # Right panel status and log.
    if info_width > 0:
        safe_addstr(stdscr, 0, info_x, " " * info_width)
        safe_addstr(stdscr, 0, info_x, status)
    local_player = state.players.get(state.local_name)
    menu_actions = _action_menu_actions(map_rows, local_player, state.inventory)  # Action menu availability comes from local state.

    log_y = 1
    log_height = max(0, height - 2)
    if menu_open:
        # Action menu overlay uses the same list rendering as inventory/journal.
        menu_entries = [f"- {key}) {MENU_LABELS[action]}" for key, action in menu_actions]
        log_lines = ["Action menu:"] + menu_entries + [
            f"Press number to select, {UI_KEYS['escape']} to close",
        ]
    elif inventory_open:
        # Inventory overlay (right panel only).
        items = [(name, count) for name, count in state.inventory.items() if count > 0]
        if items:
            log_lines = ["Inventory:"] + [f"- {name} x{count}" for name, count in sorted(items)]
        else:
            log_lines = ["Inventory:", "(empty)"]
    elif journal_open:
        # Quest journal overlay.
        if state.quest_status in ("active", "ready"):
            log_lines = ["Quest:", QUEST_DESC]
        elif state.quest_status == "done":
            log_lines = ["Quest:", "Completed."]
        else:
            log_lines = ["Quest:", "No active quest."]
    else:
        log_lines = state.chat[-log_height:]
    for i, line in enumerate(log_lines[:log_height]):
        safe_addstr(stdscr, log_y + i, info_x, line)
    prompt = "> " if input_mode else (
        f"Enter to chat, {UI_KEYS['escape']} to quit, {UI_CFG['move_hint']}, "
        f"{UI_KEYS['menu']} for menu, {UI_KEYS['interact']} interact, "
        f"{UI_KEYS['journal']} journal, {UI_KEYS['inventory']} inventory"
    )
    line = (prompt + chat_input) if input_mode else prompt
    if info_width > 0:
        safe_addstr(stdscr, input_y, info_x, " " * info_width)
    safe_addstr(stdscr, input_y, info_x, line)

    stdscr.refresh()


async def curses_loop(
    stdscr: "curses._CursesWindow",
    writer: asyncio.StreamWriter,
    state: GameState,
    lock: asyncio.Lock,
) -> None:
    stdscr.nodelay(True)
    stdscr.keypad(True)
    try:
        curses.curs_set(0)
    except curses.error:
        pass

    color_pairs = init_colors()
    input_mode = False
    chat_input = ""
    menu_open = False
    journal_open = False
    inventory_open = False

    while True:
        async with lock:
            snapshot = GameState(
                map_rows=list(state.map_rows),
                players=dict(state.players),
                chat=list(state.chat),
                connected=state.connected,
                logged_in=state.logged_in,
                local_name=state.local_name,
                local_color=state.local_color,
                quest_status=state.quest_status,
                inventory=dict(state.inventory),
            )

        draw_ui(stdscr, snapshot, color_pairs, input_mode, chat_input, menu_open, journal_open, inventory_open)

        local_player = snapshot.players.get(snapshot.local_name)
        menu_actions = _action_menu_actions(snapshot.map_rows, local_player, snapshot.inventory)  # Action menu availability comes from local state.

        key = stdscr.getch()
        if key == -1:
            await asyncio.sleep(0.02)
            continue

        if key in UI_KEY_SETS["escape"]:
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
            if key in (curses.KEY_ENTER, 10, 13):
                if chat_input.strip() and snapshot.logged_in:
                    await send_json(writer, {"type": "chat", "text": chat_input})
                chat_input = ""
                input_mode = False
                continue
            if key in (curses.KEY_BACKSPACE, 127, 8):
                chat_input = chat_input[:-1]
                continue
            if 32 <= key <= 126:
                chat_input += chr(key)
                continue
            continue

        if key in UI_KEY_SETS["journal"]:
            journal_open = not journal_open
            if journal_open:
                inventory_open = False
            continue

        if key in UI_KEY_SETS["inventory"]:
            inventory_open = not inventory_open
            if inventory_open:
                journal_open = False
            continue

        if key in UI_KEY_SETS["menu"]:
            menu_open = not menu_open  # Toggle action menu visibility on M, even when already open.
            continue

        if menu_open:
            if snapshot.logged_in:
                key_chr = chr(key) if 0 <= key <= 255 else ""
                menu_map = {menu_key: action for menu_key, action in menu_actions}
                if key_chr in menu_map:
                    await send_json(writer, {"type": "action", "action": menu_map[key_chr]})
                    menu_open = False
            continue

        if key in (curses.KEY_ENTER, 10, 13):
            input_mode = True
            continue

        if key in UI_KEY_SETS["interact"] and snapshot.logged_in:
            await send_json(writer, {"type": "interact"})
            continue

        if not snapshot.logged_in:
            continue

        dx, dy = 0, 0
        if key in MOVE_KEYS["up"]:
            dy = -1
        elif key in MOVE_KEYS["down"]:
            dy = 1
        elif key in MOVE_KEYS["left"]:
            dx = -1
        elif key in MOVE_KEYS["right"]:
            dx = 1

        if dx or dy:
            await send_json(writer, {"type": "move", "dx": dx, "dy": dy})


async def run_client(stdscr: "curses._CursesWindow", host: str, port: int, name: str, color: str, login_mode: str) -> None:
    reader, writer = await asyncio.open_connection(host, port)
    state = GameState(connected=True, local_name=name, local_color=color)
    lock = asyncio.Lock()

    async with lock:
        append_chat(state, f"* Connected to {host}:{port}")

    login_payload = {"type": "login", "name": name, "mode": login_mode}  # Added login/create mode payload.
    if login_mode == "create":
        login_payload["color"] = color  # Added color only for create flow.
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
    asyncio.run(run_client(stdscr, host, port, name, color, login_mode))  # Added login/create mode forwarding.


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
    # Added login vs create prompt.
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
    login_mode = prompt_login_mode()  # Added login/create mode selection.
    color = ""
    if login_mode == "create":
        color = prompt_color()

    curses.wrapper(curses_main, args.host, args.port, name, color, login_mode)  # Added login/create mode to wrapper.


if __name__ == "__main__":
    sys.setrecursionlimit(10_000)
    main()
