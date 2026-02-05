"""Delta message encoder for the server protocol."""

from __future__ import annotations

from typing import Dict, List


def op_player_join(
    player_id: int,
    name: str,
    color: str,
    x: int,
    y: int,
    busy: bool,
    quest: str,
) -> Dict[str, object]:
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
    return {"op": "PLAYER_LEAVE", "id": player_id}


def op_player_pos(player_id: int, x: int, y: int) -> Dict[str, object]:
    return {"op": "PLAYER_POS", "id": player_id, "x": x, "y": y}


def op_player_busy(player_id: int, busy: bool) -> Dict[str, object]:
    return {"op": "PLAYER_BUSY", "id": player_id, "busy": busy}


def op_tile_set(x: int, y: int, tile_id: int) -> Dict[str, object]:
    return {"op": "TILE_SET", "x": x, "y": y, "tile": tile_id}


def op_inv_set(player_id: int, items: Dict[int, int]) -> Dict[str, object]:
    return {"op": "INV_SET", "id": player_id, "items": items}


def op_inv_add(player_id: int, item_id: int, amount: int) -> Dict[str, object]:
    return {"op": "INV_ADD", "id": player_id, "item": item_id, "n": amount}


def op_inv_del(player_id: int, item_id: int, amount: int) -> Dict[str, object]:
    return {"op": "INV_DEL", "id": player_id, "item": item_id, "n": amount}


def op_quest_set(player_id: int, quest_id: str, state: str) -> Dict[str, object]:
    return {"op": "QUEST_SET", "id": player_id, "quest": quest_id, "state": state}


def op_chat(sender: str, text: str) -> Dict[str, object]:
    return {"op": "CHAT", "from": sender, "text": text}


def build_delta(tick: int, changes: List[Dict[str, object]]) -> Dict[str, object]:
    return {"type": "DELTA", "tick": tick, "changes": changes}


def build_snapshot(
    tick: int,
    map_grid: List[List[int]],
    players: List[Dict[str, object]],
    self_id: int,
    changes: List[Dict[str, object]],
) -> Dict[str, object]:
    return {
        "type": "SNAPSHOT",
        "tick": tick,
        "map": map_grid,
        "players": players,
        "self": self_id,
        "changes": changes,
    }
