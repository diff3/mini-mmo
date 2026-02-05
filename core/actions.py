"""Core action validation and completion logic."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from core.config import CONFIG
from core.player import add_item, has_item, remove_item
from core.quests import maybe_set_quest_ready
from core.state import ItemDelta, PlayerState, WorldState
from core.world import (
    GROUND_TILE_ID,
    GROWN_TILE_ID,
    GROWING_TILE_ID,
    TILLED_TILE_ID,
    TREE_TILE_ID,
    adjacent_choppable_pos,
    can_plant_tree,
    get_tile,
    is_choppable,
    set_tile,
)

TIMING_CFG = CONFIG["TIMING"]
ITEM_IDS = CONFIG["ITEM_IDS"]
ACTIONS_CFG = CONFIG["ACTIONS"]

ACTION_DURATIONS: Dict[str, int] = TIMING_CFG["action_durations"]
# Use numeric IDs to keep core logic independent of rendering strings.
CROP_GROWTH = int(TIMING_CFG["crop_growth_heartbeats"])
WOOD_ITEM_ID = int(ITEM_IDS["wood"])
WHEAT_ITEM_ID = int(ITEM_IDS["wheat"])


@dataclass
class ActionStartResult:
    ok: bool
    message: Optional[str] = None
    action_pos: Optional[Tuple[int, int]] = None
    changed: bool = False
    tile_changes: List[Tuple[int, int, int]] = field(default_factory=list)


@dataclass
class ActionCompleteResult:
    changed: bool = False
    item_deltas: List[ItemDelta] = field(default_factory=list)
    quest_ready: bool = False
    tree_removed_pos: Optional[Tuple[int, int]] = None
    tile_changes: List[Tuple[int, int, int]] = field(default_factory=list)


def action_order() -> List[str]:
    # Preserve config-defined ordering for UI/menu consistency.
    return list(ACTIONS_CFG["order"])


def action_duration(action_name: str) -> Optional[int]:
    return ACTION_DURATIONS.get(action_name)


def _is_adjacent_choppable(map_grid: List[List[int]], x: int, y: int) -> bool:
    if not map_grid:
        return False
    height = len(map_grid)
    width = len(map_grid[0]) if height else 0
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < width and 0 <= ny < height:
            if is_choppable(map_grid[ny][nx]):
                return True
    return False


def _is_action_visible_tile(_: List[List[int]], __: Optional[PlayerState], ___: Dict[int, int]) -> bool:
    return True


def _is_action_visible_plant(_: List[List[int]], __: Optional[PlayerState], ___: Dict[int, int]) -> bool:
    return True


def _is_action_visible_harvest(_: List[List[int]], __: Optional[PlayerState], ___: Dict[int, int]) -> bool:
    return True


def _is_action_visible_chop(
    map_grid: List[List[int]],
    player: Optional[PlayerState],
    _: Dict[int, int],
) -> bool:
    return bool(player and _is_adjacent_choppable(map_grid, player.x, player.y))


def _is_action_visible_plant_tree(
    map_grid: List[List[int]],
    player: Optional[PlayerState],
    inventory: Dict[int, int],
) -> bool:
    if not player:
        return False
    if 0 <= player.y < len(map_grid):
        row = map_grid[player.y]
        if 0 <= player.x < len(row):
            tile_id = row[player.x]
            has_wood = inventory.get(WOOD_ITEM_ID, 0) >= 1
            return has_wood and can_plant_tree(tile_id)
    return False


VISIBILITY_CHECKS = {
    "tile": _is_action_visible_tile,
    "plant": _is_action_visible_plant,
    "harvest": _is_action_visible_harvest,
    "chop": _is_action_visible_chop,
    "plant_tree": _is_action_visible_plant_tree,
}


def available_actions(
    map_grid: List[List[int]],
    player: Optional[PlayerState],
    inventory: Dict[int, int],
) -> List[str]:
    # Gate actions via explicit visibility checks to keep menu and rules aligned.
    actions: List[str] = []
    for action in action_order():
        checker = VISIBILITY_CHECKS.get(action)
        if checker and checker(map_grid, player, inventory):
            actions.append(action)
    return actions


def _start_tile(world: WorldState, player: PlayerState) -> ActionStartResult:
    tile_id = get_tile(world, player.x, player.y)
    if tile_id != GROUND_TILE_ID:
        return ActionStartResult(ok=False, message="Cannot tile here")
    return ActionStartResult(ok=True, action_pos=(player.x, player.y))


def _start_plant(world: WorldState, player: PlayerState) -> ActionStartResult:
    tile_id = get_tile(world, player.x, player.y)
    if tile_id != TILLED_TILE_ID:
        return ActionStartResult(ok=False, message="Must plant on tilled soil")
    # Mutate immediately so other systems observe the planted crop during the action.
    set_tile(world, player.x, player.y, GROWING_TILE_ID)
    return ActionStartResult(
        ok=True,
        action_pos=(player.x, player.y),
        changed=True,
        tile_changes=[(player.x, player.y, GROWING_TILE_ID)],
    )


def _start_harvest(world: WorldState, player: PlayerState) -> ActionStartResult:
    tile_id = get_tile(world, player.x, player.y)
    if tile_id != GROWN_TILE_ID:
        return ActionStartResult(ok=False, message="Nothing to harvest")
    return ActionStartResult(ok=True, action_pos=(player.x, player.y))


def _start_plant_tree(world: WorldState, player: PlayerState) -> ActionStartResult:
    tile_id = get_tile(world, player.x, player.y)
    if not can_plant_tree(tile_id):
        return ActionStartResult(ok=False, message="Cannot plant tree here")
    if not has_item(player, WOOD_ITEM_ID, 1):
        return ActionStartResult(ok=False, message="Need wood to plant a tree")
    return ActionStartResult(ok=True, action_pos=(player.x, player.y))


def _start_chop(world: WorldState, player: PlayerState) -> ActionStartResult:
    tree_pos = adjacent_choppable_pos(world, player.x, player.y)
    if not tree_pos:
        return ActionStartResult(ok=False, message="No adjacent tree")
    return ActionStartResult(ok=True, action_pos=tree_pos)


START_HANDLERS = {
    "tile": _start_tile,
    "plant": _start_plant,
    "harvest": _start_harvest,
    "plant_tree": _start_plant_tree,
    "chop": _start_chop,
}


def start_action(world: WorldState, player: PlayerState, action: str) -> ActionStartResult:
    if action not in ACTION_DURATIONS:
        return ActionStartResult(ok=False, message="Unknown action")
    handler = START_HANDLERS.get(action)
    if not handler:
        return ActionStartResult(ok=False, message="Unknown action")
    return handler(world, player)


def _complete_tile(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    ax, ay = player.action_pos
    if get_tile(world, ax, ay) == GROUND_TILE_ID:
        set_tile(world, ax, ay, TILLED_TILE_ID)
        result.changed = True
        result.tile_changes.append((ax, ay, TILLED_TILE_ID))


def _complete_plant(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    ax, ay = player.action_pos
    tile_id = get_tile(world, ax, ay)
    if tile_id in {GROWING_TILE_ID, TILLED_TILE_ID}:
        extra_growth = max(0, CROP_GROWTH - ACTION_DURATIONS["plant"])
        # Track remaining growth so crops can mature over heartbeats.
        if extra_growth > 0:
            world.growing_crops[(ax, ay)] = extra_growth
        else:
            set_tile(world, ax, ay, GROWN_TILE_ID)
            result.tile_changes.append((ax, ay, GROWN_TILE_ID))
        result.changed = True


def _complete_harvest(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    ax, ay = player.action_pos
    if get_tile(world, ax, ay) == GROWN_TILE_ID:
        set_tile(world, ax, ay, TILLED_TILE_ID)
        world.growing_crops.pop((ax, ay), None)
        result.tile_changes.append((ax, ay, TILLED_TILE_ID))
        new_total = add_item(player, WHEAT_ITEM_ID, 1)
        if new_total is not None:
            result.item_deltas.append(ItemDelta(item=WHEAT_ITEM_ID, delta=1, total=new_total))
        result.quest_ready = maybe_set_quest_ready(player)
        result.changed = True


def _complete_plant_tree(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    ax, ay = player.action_pos
    if can_plant_tree(get_tile(world, ax, ay)):
        set_tile(world, ax, ay, TREE_TILE_ID)
        result.tile_changes.append((ax, ay, TREE_TILE_ID))
        new_total = remove_item(player, WOOD_ITEM_ID, 1)
        if new_total is not None:
            result.item_deltas.append(ItemDelta(item=WOOD_ITEM_ID, delta=-1, total=new_total))
        result.changed = True


def _complete_chop(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    ax, ay = player.action_pos
    if is_choppable(get_tile(world, ax, ay)):
        set_tile(world, ax, ay, GROUND_TILE_ID)
        result.tile_changes.append((ax, ay, GROUND_TILE_ID))
        new_total = add_item(player, WOOD_ITEM_ID, 1)
        if new_total is not None:
            result.item_deltas.append(ItemDelta(item=WOOD_ITEM_ID, delta=1, total=new_total))
        result.tree_removed_pos = (ax, ay)
        result.changed = True
    result.changed = True


COMPLETE_HANDLERS = {
    "tile": _complete_tile,
    "plant": _complete_plant,
    "harvest": _complete_harvest,
    "plant_tree": _complete_plant_tree,
    "chop": _complete_chop,
}


def complete_action(world: WorldState, player: PlayerState) -> ActionCompleteResult:
    if not player.action or not player.action_pos:
        return ActionCompleteResult()
    result = ActionCompleteResult()
    handler = COMPLETE_HANDLERS.get(player.action)
    if handler:
        handler(world, player, result)
    return result
