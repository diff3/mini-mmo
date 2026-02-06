#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Load and save player records for the server.

This module owns JSON persistence for player state snapshots.
It does not implement gameplay rules or networking.
It is used by the server to restore and save player data.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Optional

from core.state import PlayerState


def load_player_store(path: Path) -> Dict[str, Dict[str, object]]:
    """Load the raw player store from disk.

    Inputs: path (Path).
    Outputs: dict mapping player names to record dicts.
    Side effects: reads from disk.
    """
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_player_store(path: Path, store: Dict[str, Dict[str, object]]) -> None:
    """Write the player store to disk.

    Inputs: path (Path), store (dict of player records).
    Outputs: None.
    Side effects: writes to disk.
    """
    try:
        with path.open("w", encoding="utf-8") as handle:
            json.dump(store, handle)
    except OSError:
        return


def load_player_record(path: Path, name: str) -> Optional[Dict[str, object]]:
    """Load a single player record by name.

    Inputs: path (Path), name (str).
    Outputs: record dict or None if missing/invalid.
    Side effects: reads from disk.
    """
    record = load_player_store(path).get(name)
    return record if isinstance(record, dict) else None


def coerce_inventory(raw: object) -> Dict[int, int]:
    """Normalize a raw inventory object into int->int mapping."""
    # Responsibility change: inventory keys are numeric IDs stored as strings in JSON.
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


def coerce_quests(raw: object) -> Dict[int, str]:
    """Normalize a raw quest mapping into int->state strings."""
    # Normalize quest IDs from JSON strings to ints for in-memory lookups.
    if not isinstance(raw, dict):
        return {}
    quests: Dict[int, str] = {}
    for key, value in raw.items():
        try:
            quest_id = int(key)
        except (TypeError, ValueError):
            continue
        quests[quest_id] = str(value) if value is not None else "available"
    return quests


def coerce_actions(raw: object) -> Dict[str, int]:
    """Normalize a raw actions-done mapping into string->int counts."""
    if not isinstance(raw, dict):
        return {}
    actions: Dict[str, int] = {}
    for key, value in raw.items():
        name = str(key).strip()
        if not name:
            continue
        try:
            count = int(value)
        except (TypeError, ValueError):
            count = 0
        if count > 0:
            actions[name] = count
    return actions


def save_player_record(path: Path, player: PlayerState) -> None:
    """Persist a player's state to the store.

    Inputs: path (Path), player (PlayerState).
    Outputs: None.
    Side effects: writes to disk.
    """
    # Persist with string keys to keep JSON portable and stable across reloads.
    store = load_player_store(path)
    store[player.name] = {
        "color": player.color,
        "x": player.x,
        "y": player.y,
        "inventory": {str(item_id): count for item_id, count in player.inventory.items()},
        "quests": {str(quest_id): state for quest_id, state in player.quests.items()},
        "actions": dict(player.actions_done),
    }
    write_player_store(path, store)
