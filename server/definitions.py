#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Load and validate static definition files for the server.

This module owns JSON loading and cross-file validation of definitions.
It does not run networking or mutate game state.
It supplies validated definitions to server orchestration at startup.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from core.config import CONFIG

TILES = CONFIG["TILES"]
ACTIONS = CONFIG["ACTIONS"]["order"]


@dataclass(frozen=True)
class Definitions:
    """Immutable container for loaded world/NPC/quest/item definitions.

    This is stateless and created once during server startup.
    It is passed to server subsystems for read-only lookups.
    """
    world: Dict[str, object]
    npcs: Dict[int, Dict[str, object]]
    quests: Dict[int, Dict[str, object]]
    items: Dict[int, Dict[str, object]]


def _load_json(path: Path) -> Dict[str, object]:
    """Load a JSON object from disk and validate its top-level type."""
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def _validate_world(world: Dict[str, object]) -> None:
    """Validate world dimensions and tile IDs for consistency."""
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
    """Index a definition list by numeric id for fast lookup."""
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
    """Validate cross-file references between world, NPCs, quests, and items."""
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
        quests_list = npc.get("quests")
        if not isinstance(quests_list, list):
            quest_id = int(npc.get("quest", 0))
            quests_list = [quest_id] if quest_id else []
        for quest_id in quests_list:
            qid = int(quest_id)
            if qid and qid not in quests:
                raise ValueError(f"NPC references missing quest {qid}")
    for quest in quests.values():
        req = quest.get("requirements") if isinstance(quest.get("requirements"), dict) else {}
        inventory_req = req.get("inventory")
        chest_req = req.get("chest")
        if not isinstance(inventory_req, dict) and "item" in req:
            item_id = int(req.get("item", 0))
            amount = int(req.get("amount", 0))
            inventory_req = {item_id: amount} if item_id and amount else {}
        for req_map in (inventory_req, chest_req):
            if not isinstance(req_map, dict):
                continue
            for item_id in req_map:
                iid = int(item_id)
                if iid and iid not in items:
                    raise ValueError(f"Quest references missing item {iid}")
        action_req = req.get("action")
        if isinstance(action_req, str) and action_req not in ACTIONS:
            raise ValueError(f"Quest references unknown action {action_req}")
        next_id = int(quest.get("next_quest_id", 0) or 0)
        if next_id and next_id not in quests:
            raise ValueError(f"Quest references missing next_quest_id {next_id}")


def load_definitions(
    world_path: Path,
    npcs_path: Path,
    quests_path: Path,
    items_path: Path,
) -> Definitions:
    """Load and validate all static definition files.

    Inputs: world_path/npcs_path/quests_path/items_path (Path).
    Outputs: Definitions containing validated data.
    Side effects: reads JSON files from disk.
    """
    world = _load_json(world_path)
    npcs = _index_defs(_load_json(npcs_path), "npcs")
    quests = _index_defs(_load_json(quests_path), "quests")
    items = _index_defs(_load_json(items_path), "items")
    _validate_refs(world, npcs, quests, items)
    return Definitions(world=world, npcs=npcs, quests=quests, items=items)
