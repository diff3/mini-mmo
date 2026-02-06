#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Encode server protocol messages and delta operations.

This module owns construction of outbound protocol payloads.
It does not perform networking or mutate game state.
It is used by the server to serialize authoritative updates.
"""

from __future__ import annotations

from typing import Dict, List

# Numeric opcodes keep the wire format compact and versionable.
OP_WORLD_DEF = 1000
OP_NPC_DEF = 1100
OP_QUEST_DEF = 1200
OP_ITEM_DEF = 1300
OP_SNAPSHOT = 2000
OP_DELTA = 3000


def build_world_def(width: int, height: int, tiles: List[List[int]]) -> Dict[str, object]:
    """Build a WORLD_DEF message payload.

    Inputs: width/height (int), tiles (2D tile id list).
    Outputs: dict payload.
    Side effects: none.
    """
    return {"op": OP_WORLD_DEF, "width": width, "height": height, "tiles": tiles}


def build_npc_def(npcs: List[Dict[str, object]]) -> Dict[str, object]:
    """Build an NPC_DEF message payload.

    Inputs: npcs (list of npc definition dicts).
    Outputs: dict payload.
    Side effects: none.
    """
    return {"op": OP_NPC_DEF, "npcs": npcs}


def build_quest_def(quests: List[Dict[str, object]]) -> Dict[str, object]:
    """Build a QUEST_DEF message payload.

    Inputs: quests (list of quest definition dicts).
    Outputs: dict payload.
    Side effects: none.
    """
    return {"op": OP_QUEST_DEF, "quests": quests}


def build_item_def(items: List[Dict[str, object]]) -> Dict[str, object]:
    """Build an ITEM_DEF message payload.

    Inputs: items (list of item definition dicts).
    Outputs: dict payload.
    Side effects: none.
    """
    return {"op": OP_ITEM_DEF, "items": items}


def op_player_join(
    player_id: int,
    name: str,
    color: str,
    x: int,
    y: int,
    busy: bool,
    quest: str,
) -> Dict[str, object]:
    """Encode a PLAYER_JOIN delta operation.

    Inputs: player_id, name, color, x, y, busy, quest.
    Outputs: dict delta op.
    Side effects: none.
    """
    return {
        "op": "PLAYER_JOIN",
        "id": player_id,
        "name": name,
        "color": color,
        "x": x,
        "y": y,
        "busy": busy,
        "quest": quest,
    }


def op_player_leave(player_id: int) -> Dict[str, object]:
    """Encode a PLAYER_LEAVE delta operation.

    Inputs: player_id (int).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "PLAYER_LEAVE", "id": player_id}


def op_player_pos(player_id: int, x: int, y: int) -> Dict[str, object]:
    """Encode a PLAYER_POS delta operation.

    Inputs: player_id, x, y (int).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "PLAYER_POS", "id": player_id, "x": x, "y": y}


def op_player_busy(player_id: int, busy: bool) -> Dict[str, object]:
    """Encode a PLAYER_BUSY delta operation.

    Inputs: player_id (int), busy (bool).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "PLAYER_BUSY", "id": player_id, "busy": busy}


def op_tile_set(x: int, y: int, tile_id: int) -> Dict[str, object]:
    """Encode a TILE_SET delta operation.

    Inputs: x, y, tile_id (int).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "TILE_SET", "x": x, "y": y, "tile": tile_id}


def op_inv_set(player_id: int, items: Dict[int, int]) -> Dict[str, object]:
    """Encode an INV_SET delta operation.

    Inputs: player_id (int), items (item_id->count).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "INV_SET", "id": player_id, "items": items}


def op_inv_add(player_id: int, item_id: int, amount: int) -> Dict[str, object]:
    """Encode an INV_ADD delta operation.

    Inputs: player_id, item_id, amount (int).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "INV_ADD", "id": player_id, "item": item_id, "n": amount}


def op_inv_del(player_id: int, item_id: int, amount: int) -> Dict[str, object]:
    """Encode an INV_DEL delta operation.

    Inputs: player_id, item_id, amount (int).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "INV_DEL", "id": player_id, "item": item_id, "n": amount}


def op_quest_set(player_id: int, quest_id: str, state: str) -> Dict[str, object]:
    """Encode a QUEST_SET delta operation.

    Inputs: player_id (int), quest_id (int), state (str).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "QUEST_SET", "id": player_id, "quest": quest_id, "state": state}


def op_chat(sender: str, text: str) -> Dict[str, object]:
    """Encode a CHAT delta operation.

    Inputs: sender (str), text (str).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "CHAT", "from": sender, "text": text}


def op_chest_open(x: int, y: int, items: Dict[int, int]) -> Dict[str, object]:
    """Encode a CHEST_OPEN delta operation.

    Inputs: x, y (int), items (item_id->count).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "CHEST_OPEN", "x": x, "y": y, "items": items}


def op_chest_set(x: int, y: int, items: Dict[int, int]) -> Dict[str, object]:
    """Encode a CHEST_SET delta operation.

    Inputs: x, y (int), items (item_id->count).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "CHEST_SET", "x": x, "y": y, "items": items}


def op_dog_pos(x: int, y: int) -> Dict[str, object]:
    """Encode a DOG_POS delta operation.

    Inputs: x, y (int).
    Outputs: dict delta op.
    Side effects: none.
    """
    return {"op": "DOG_POS", "x": x, "y": y}


def build_delta(tick: int, changes: List[Dict[str, object]]) -> Dict[str, object]:
    """Build a DELTA message payload.

    Inputs: tick (int), changes (list of delta ops).
    Outputs: dict payload.
    Side effects: none.
    """
    return {"op": OP_DELTA, "tick": tick, "changes": changes}


def build_snapshot(
    tick: int,
    map_grid: List[List[int]],
    players: List[Dict[str, object]],
    self_id: int,
    changes: List[Dict[str, object]],
) -> Dict[str, object]:
    """Build a SNAPSHOT message payload.

    Inputs: tick, map_grid, players, self_id, changes.
    Outputs: dict payload.
    Side effects: none.
    """
    return {
        "op": OP_SNAPSHOT,
        "tick": tick,
        "map": map_grid,
        "players": players,
        "self": self_id,
        "changes": changes,
    }
