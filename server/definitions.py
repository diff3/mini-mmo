"""Static definition loading for the server."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from core.config import CONFIG

TILES = CONFIG["TILES"]


@dataclass(frozen=True)
class Definitions:
    world: Dict[str, object]
    npcs: Dict[int, Dict[str, object]]
    quests: Dict[int, Dict[str, object]]
    items: Dict[int, Dict[str, object]]


def _load_json(path: Path) -> Dict[str, object]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def _validate_world(world: Dict[str, object]) -> None:
    # Hard-fail early so the server never boots with an inconsistent map layout.
    width = int(world.get("width", 0))
    height = int(world.get("height", 0))
    tiles = world.get("tiles")
    if width <= 0 or height <= 0 or not isinstance(tiles, list):
        raise ValueError("world.json missing width/height/tiles")
    if len(tiles) != height:
        raise ValueError("world.json height mismatch")
    for row in tiles:
        if not isinstance(row, list) or len(row) != width:
            raise ValueError("world.json width mismatch")
        for tile_id in row:
            if int(tile_id) not in TILES:
                raise ValueError(f"Unknown tile id {tile_id} in world.json")


def _index_defs(raw: object, key: str) -> Dict[int, Dict[str, object]]:
    # Index by numeric ID to support fast validation and lookup on the server.
    if not isinstance(raw, dict):
        raise ValueError(f"{key}.json must contain a JSON object")
    entries = raw.get(key)
    if not isinstance(entries, list):
        raise ValueError(f"{key}.json missing {key} list")
    indexed: Dict[int, Dict[str, object]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_id = int(entry.get("id", 0))
        if entry_id <= 0:
            raise ValueError(f"{key} entry missing valid id")
        indexed[entry_id] = dict(entry)
    return indexed


def _validate_refs(
    world: Dict[str, object],
    npcs: Dict[int, Dict[str, object]],
    quests: Dict[int, Dict[str, object]],
    items: Dict[int, Dict[str, object]],
) -> None:
    # Enforce cross-file referential integrity before any clients connect.
    _validate_world(world)
    if not npcs:
        raise ValueError("npcs.json must define at least one NPC")
    if not quests:
        raise ValueError("quests.json must define at least one quest")
    if not items:
        raise ValueError("items.json must define at least one item")
    width = int(world.get("width", 0))
    height = int(world.get("height", 0))
    for npc in npcs.values():
        x = int(npc.get("x", -1))
        y = int(npc.get("y", -1))
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"NPC position out of bounds ({x},{y})")
        quest_id = int(npc.get("quest", 0))
        if quest_id not in quests:
            raise ValueError(f"NPC references missing quest {quest_id}")
    for quest in quests.values():
        req = quest.get("requirements") if isinstance(quest.get("requirements"), dict) else {}
        item_id = int(req.get("item", 0)) if req else 0
        if item_id and item_id not in items:
            raise ValueError(f"Quest references missing item {item_id}")


def load_definitions(
    world_path: Path,
    npcs_path: Path,
    quests_path: Path,
    items_path: Path,
) -> Definitions:
    world = _load_json(world_path)
    npcs = _index_defs(_load_json(npcs_path), "npcs")
    quests = _index_defs(_load_json(quests_path), "quests")
    items = _index_defs(_load_json(items_path), "items")
    _validate_refs(world, npcs, quests, items)
    return Definitions(world=world, npcs=npcs, quests=quests, items=items)
