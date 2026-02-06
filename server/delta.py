"""Delta message encoder for the server protocol."""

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
    return {"op": OP_WORLD_DEF, "width": width, "height": height, "tiles": tiles}


def build_npc_def(npcs: List[Dict[str, object]]) -> Dict[str, object]:
    return {"op": OP_NPC_DEF, "npcs": npcs}


def build_quest_def(quests: List[Dict[str, object]]) -> Dict[str, object]:
    return {"op": OP_QUEST_DEF, "quests": quests}


def build_item_def(items: List[Dict[str, object]]) -> Dict[str, object]:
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


def op_chest_open(x: int, y: int, items: Dict[int, int]) -> Dict[str, object]:
    return {"op": "CHEST_OPEN", "x": x, "y": y, "items": items}


def op_chest_set(x: int, y: int, items: Dict[int, int]) -> Dict[str, object]:
    return {"op": "CHEST_SET", "x": x, "y": y, "items": items}


def op_dog_pos(x: int, y: int) -> Dict[str, object]:
    return {"op": "DOG_POS", "x": x, "y": y}


def build_delta(tick: int, changes: List[Dict[str, object]]) -> Dict[str, object]:
    return {"op": OP_DELTA, "tick": tick, "changes": changes}


def build_snapshot(
    tick: int,
    map_grid: List[List[int]],
    players: List[Dict[str, object]],
    self_id: int,
    changes: List[Dict[str, object]],
) -> Dict[str, object]:
    return {
        "op": OP_SNAPSHOT,
        "tick": tick,
        "map": map_grid,
        "players": players,
        "self": self_id,
        "changes": changes,
    }
