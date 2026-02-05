"""Standalone terminal editor for world definitions."""

from __future__ import annotations

import curses
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT_PATH = Path(__file__).resolve().parents[1]
if str(ROOT_PATH) not in sys.path:
    sys.path.insert(0, str(ROOT_PATH))

from client.input_mapper import map_key_to_intent
from client.view_ascii import AsciiView, ViewState
from core.config import CONFIG
from server.definitions import load_definitions

WORLD_DEF_PATH = Path("data/world.json")
NPC_DEF_PATH = Path("data/npcs.json")
QUEST_DEF_PATH = Path("data/quests.json")
ITEM_DEF_PATH = Path("data/items.json")

PLAYER_CFG = CONFIG["PLAYER"]
TILES = CONFIG["TILES"]
TILE_IDS = CONFIG["TILE_IDS"]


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


def _load_world_defs() -> Tuple[Dict[str, object], Dict[int, Dict[str, object]], Dict[int, Dict[str, object]], Dict[int, Dict[str, object]]]:
    definitions = load_definitions(WORLD_DEF_PATH, NPC_DEF_PATH, QUEST_DEF_PATH, ITEM_DEF_PATH)
    return definitions.world, definitions.npcs, definitions.quests, definitions.items


def _save_world(world_def: Dict[str, object], map_grid: List[List[int]]) -> None:
    payload = {
        "width": int(world_def.get("width", 0)),
        "height": int(world_def.get("height", 0)),
        "tiles": map_grid,
    }
    WORLD_DEF_PATH.parent.mkdir(parents=True, exist_ok=True)
    with WORLD_DEF_PATH.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)


def _save_npcs(npcs: Dict[int, Dict[str, object]]) -> None:
    payload = {"npcs": [npcs[npc_id] for npc_id in sorted(npcs)]}
    NPC_DEF_PATH.parent.mkdir(parents=True, exist_ok=True)
    with NPC_DEF_PATH.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)


def _build_move_keys() -> Dict[str, set[int]]:
    return {direction: _key_set(tokens) for direction, tokens in PLAYER_CFG["move_keys"].items()}


def _build_ui_keys() -> Dict[str, set[int]]:
    return {
        "escape": _key_set(["ESC"]),
        "menu": set(),
        "journal": set(),
        "inventory": set(),
        "interact": set(),
    }


def _entity_name(kind: str, entity_id: int, npcs: Dict[int, Dict[str, object]], quests: Dict[int, Dict[str, object]], items: Dict[int, Dict[str, object]]) -> str:
    if kind == "tile":
        return str(TILES.get(entity_id, {}).get("name", entity_id))
    if kind == "npc":
        return str(npcs.get(entity_id, {}).get("name", entity_id))
    if kind == "quest":
        return str(quests.get(entity_id, {}).get("name", entity_id))
    if kind == "item":
        return str(items.get(entity_id, {}).get("name", entity_id))
    return str(entity_id)


def _entities_for(kind: str, npcs: Dict[int, Dict[str, object]], quests: Dict[int, Dict[str, object]], items: Dict[int, Dict[str, object]]) -> List[Tuple[int, str]]:
    if kind == "tile":
        return [(tile_id, str(tile.get("name", tile_id))) for tile_id, tile in sorted(TILES.items())]
    if kind == "npc":
        return [(npc_id, str(npc.get("name", npc_id))) for npc_id, npc in sorted(npcs.items())]
    if kind == "quest":
        return [(quest_id, str(quest.get("name", quest_id))) for quest_id, quest in sorted(quests.items())]
    if kind == "item":
        return [(item_id, str(item.get("name", item_id))) for item_id, item in sorted(items.items())]
    return []


def _default_hotbar() -> List[Dict[str, object]]:
    defaults = [
        TILE_IDS["ground"],
        TILE_IDS["grass"],
        TILE_IDS["tilled_soil"],
        TILE_IDS["growing_crop"],
        TILE_IDS["grown_crop"],
        TILE_IDS["tree"],
        TILE_IDS["water"],
        TILE_IDS["bridge"],
        TILE_IDS["stone"],
        TILE_IDS["mountain"],
    ]
    return [{"kind": "tile", "id": tile_id} for tile_id in defaults]


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _find_npc_at(npcs: Dict[int, Dict[str, object]], x: int, y: int) -> Optional[int]:
    for npc_id, npc in npcs.items():
        if int(npc.get("x", -1)) == x and int(npc.get("y", -1)) == y:
            return npc_id
    return None


def _apply_place(
    slot: Dict[str, object],
    x: int,
    y: int,
    map_grid: List[List[int]],
    npcs: Dict[int, Dict[str, object]],
    world_def: Dict[str, object],
    message: List[str],
) -> None:
    kind = str(slot.get("kind", "tile"))
    entity_id = int(slot.get("id", 0))
    if kind == "tile":
        if 0 <= y < len(map_grid) and 0 <= x < len(map_grid[y]):
            map_grid[y][x] = entity_id
            _save_world(world_def, map_grid)
    elif kind == "npc":
        if entity_id in npcs:
            npcs[entity_id]["x"] = x
            npcs[entity_id]["y"] = y
            _save_npcs(npcs)
    else:
        message.append("Selected entity cannot be placed")


def _apply_delete(
    x: int,
    y: int,
    map_grid: List[List[int]],
    npcs: Dict[int, Dict[str, object]],
    world_def: Dict[str, object],
) -> None:
    npc_id = _find_npc_at(npcs, x, y)
    if npc_id is not None:
        npcs.pop(npc_id, None)
        _save_npcs(npcs)
        return
    if 0 <= y < len(map_grid) and 0 <= x < len(map_grid[y]):
        map_grid[y][x] = TILE_IDS["ground"]
        _save_world(world_def, map_grid)


def _build_info_lines(
    cursor_x: int,
    cursor_y: int,
    hotbar: List[Dict[str, object]],
    selected_slot: int,
    npcs: Dict[int, Dict[str, object]],
    quests: Dict[int, Dict[str, object]],
    items: Dict[int, Dict[str, object]],
    messages: List[str],
) -> List[str]:
    lines = ["Editor", f"Cursor: {cursor_x},{cursor_y}", "Hotbar:"]
    for idx, slot in enumerate(hotbar):
        prefix = ">" if idx == selected_slot else " "
        kind = str(slot.get("kind", "tile")).upper()
        entity_id = int(slot.get("id", 0))
        name = _entity_name(str(slot.get("kind", "tile")), entity_id, npcs, quests, items)
        lines.append(f"{prefix} {idx}: {kind} {entity_id} ({name})")
    if messages:
        lines.append("")
        lines.extend(messages[-3:])
    return lines


def _build_replace_lines(
    slot_index: Optional[int],
    category: str,
    entity_id: Optional[int],
    entity_name: str,
) -> List[str]:
    lines = ["REPLACE MODE", f"Slot: {slot_index if slot_index is not None else '-'}", f"Category: {category.upper()}"]
    if entity_id is not None:
        lines.append(f"Selected: {entity_id} ({entity_name})")
        lines.append("[ / ] change   Enter confirm   Esc cancel")
    else:
        lines.append("Selected: (none)")
        lines.append("Press 0-9 to select slot   Esc cancel")
    return lines


def _render(
    view: AsciiView,
    map_grid: List[List[int]],
    map_width: int,
    cursor_x: int,
    cursor_y: int,
    npc_positions: List[Tuple[int, int]],
    info_lines: List[str],
    prompt_line: str,
) -> None:
    view_state = ViewState(
        map_grid=map_grid,
        map_width=map_width,
        players={},
        npc_positions=npc_positions,
        local_name="",
        quest_status="available",
        status_line="EDITOR",
        info_lines=info_lines,
        prompt_line=prompt_line,
    )
    view.render(view_state)
    if 0 <= cursor_y < len(map_grid):
        row = map_grid[cursor_y]
        if 0 <= cursor_x < len(row):
            tile_id = row[cursor_x]
            tile_char = str(TILES.get(tile_id, {}).get("render", {}).get("ascii", "?"))[:1]
            pair = view.color_pairs.get("red", 0)
            attr = curses.color_pair(pair) if pair else 0
            try:
                view.stdscr.addch(cursor_y, cursor_x, tile_char, attr)
                view.stdscr.refresh()
            except curses.error:
                pass


def _editor_loop(stdscr: "curses._CursesWindow") -> None:
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    stdscr.nodelay(True)
    stdscr.keypad(True)
    view = AsciiView(stdscr)

    world_def, npcs, quests, items = _load_world_defs()
    map_grid = [list(map(int, row)) for row in world_def.get("tiles", [])]
    map_width = int(world_def.get("width", 0))
    map_height = int(world_def.get("height", 0))

    cursor_x, cursor_y = 0, 0
    hotbar = _default_hotbar()
    selected_slot = 0
    messages: List[str] = []

    replace_mode = False
    replace_slot: Optional[int] = None
    replace_category = "tile"
    replace_index = 0

    move_keys = _build_move_keys()
    ui_keys = _build_ui_keys()

    while True:
        npc_positions = [(int(npc.get("x", 0)), int(npc.get("y", 0))) for npc in npcs.values()]

        if replace_mode:
            entity_list = _entities_for(replace_category, npcs, quests, items)
            if entity_list:
                replace_index = _clamp(replace_index, 0, len(entity_list) - 1)
                entity_id, entity_name = entity_list[replace_index]
            else:
                entity_id, entity_name = None, ""
            info_lines = _build_replace_lines(replace_slot, replace_category, entity_id, entity_name)
        else:
            info_lines = _build_info_lines(
                cursor_x,
                cursor_y,
                hotbar,
                selected_slot,
                npcs,
                quests,
                items,
                messages,
            )

        _render(
            view,
            map_grid,
            map_width,
            cursor_x,
            cursor_y,
            npc_positions,
            info_lines,
            "WASD/arrows move | E place | Q delete | R replace | 0-9 slot | Esc quit",
        )

        key = stdscr.getch()
        if key == -1:
            curses.napms(16)
            continue
        if key == curses.KEY_ENTER:
            key = 10
        if key == curses.KEY_BACKSPACE:
            key = 127

        intent = map_key_to_intent(key, ui_keys, move_keys)
        if intent and intent.type == "ESCAPE":
            if replace_mode:
                # Replace mode cancel.
                replace_mode = False
                replace_slot = None
                continue
            break

        if replace_mode:
            # Replace mode input flow.
            if intent and intent.type == "CHAR" and intent.payload:
                ch = str(intent.payload.get("ch", ""))
                if replace_slot is None and ch.isdigit():
                    replace_slot = int(ch)
                    replace_index = 0
                    continue
                if ch in {"[", "]"}:
                    entity_list = _entities_for(replace_category, npcs, quests, items)
                    if entity_list:
                        delta = -1 if ch == "[" else 1
                        replace_index = (replace_index + delta) % len(entity_list)
                    continue
                upper = ch.upper()
                if upper == "T":
                    replace_category = "tile"
                    replace_index = 0
                    continue
                if upper == "N":
                    replace_category = "npc"
                    replace_index = 0
                    continue
                if upper == "Q":
                    replace_category = "quest"
                    replace_index = 0
                    continue
                if upper == "I":
                    replace_category = "item"
                    replace_index = 0
                    continue
            if intent and intent.type == "ENTER" and replace_slot is not None:
                entity_list = _entities_for(replace_category, npcs, quests, items)
                if entity_list:
                    replace_index = _clamp(replace_index, 0, len(entity_list) - 1)
                    entity_id, entity_name = entity_list[replace_index]
                    hotbar[replace_slot] = {"kind": replace_category, "id": entity_id}
                    messages.append(f"Slot {replace_slot} = {replace_category.upper()} {entity_id} ({entity_name})")
                replace_mode = False
                replace_slot = None
            continue

        if intent and intent.type == "MOVE" and intent.payload:
            dx = int(intent.payload.get("dx", 0))
            dy = int(intent.payload.get("dy", 0))
            cursor_x = _clamp(cursor_x + dx, 0, map_width - 1)
            cursor_y = _clamp(cursor_y + dy, 0, map_height - 1)
            continue

        if intent and intent.type == "CHAR" and intent.payload:
            ch = str(intent.payload.get("ch", ""))
            if ch.isdigit():
                selected_slot = int(ch)
                continue
            if ch in {"e", "E"}:
                _apply_place(hotbar[selected_slot], cursor_x, cursor_y, map_grid, npcs, world_def, messages)
                continue
            if ch in {"q", "Q"}:
                _apply_delete(cursor_x, cursor_y, map_grid, npcs, world_def)
                continue
            if ch in {"r", "R"}:
                # Replace mode entry.
                replace_mode = True
                replace_slot = None
                replace_category = "tile"
                replace_index = 0
                continue


def main() -> None:
    curses.wrapper(_editor_loop)


if __name__ == "__main__":
    main()
