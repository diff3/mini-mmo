#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate and complete player actions within the core rules.

This module owns action gating, start checks, and completion effects.
It does not perform networking, rendering, or persistence.
It is used by the server to apply authoritative action outcomes.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from core.config import CONFIG
from core.player import add_item, has_item, remove_item
from core.state import ItemDelta, PlayerState, WorldState
from core.world import (
    GROUND_TILE_ID,
    GROWN_TILE_ID,
    GROWING_TILE_ID,
    SAPLING_TILE_ID,
    TILLED_TILE_ID,
    TREE_TILE_ID,
    WATER_TILE_ID,
    BRIDGE_TILE_ID,
    adjacent_choppable_pos,
    adjacent_tile_pos,
    can_plant_tree,
    get_tile,
    is_choppable,
    is_mineable,
    set_tile,
)

TIMING_CFG = CONFIG["TIMING"]
ITEM_IDS = CONFIG["ITEM_IDS"]
ACTIONS_CFG = CONFIG["ACTIONS"]
RESOURCES_CFG = CONFIG["RESOURCES"]

ACTION_DURATIONS: Dict[str, int] = TIMING_CFG["action_durations"]
# Use numeric IDs to keep core logic independent of rendering strings.
CROP_GROWTH = int(TIMING_CFG["crop_growth_heartbeats"])
TREE_GROWTH = int(TIMING_CFG["tree_growth_heartbeats"])
WOOD_ITEM_ID = int(ITEM_IDS["wood"])
WHEAT_ITEM_ID = int(ITEM_IDS["wheat"])
SAPLING_ITEM_ID = int(ITEM_IDS["sapling"])
STONE_ITEM_ID = int(ITEM_IDS["stone"])


@dataclass
class ActionStartResult:
    """Result payload for action start validation.

    This is a stateless data container returned by start_action().
    It is created per request and consumed by server orchestration.
    """
    ok: bool
    message: Optional[str] = None
    action_pos: Optional[Tuple[int, int]] = None
    changed: bool = False
    tile_changes: List[Tuple[int, int, int]] = field(default_factory=list)


@dataclass
class ActionCompleteResult:
    """Result payload for action completion effects.

    This is a stateless data container returned by complete_action().
    It is created per completion and consumed by server delta encoding.
    """
    changed: bool = False
    item_deltas: List[ItemDelta] = field(default_factory=list)
    quest_ready: bool = False
    tree_removed_pos: Optional[Tuple[int, int]] = None
    tile_changes: List[Tuple[int, int, int]] = field(default_factory=list)


def action_order() -> List[str]:
    """Return configured action ordering for UI/menu presentation.

    Inputs: none.
    Outputs: list of action names.
    Side effects: none.
    """
    # Preserve config-defined ordering for UI/menu consistency.
    return list(ACTIONS_CFG["order"])


def action_duration(action_name: str) -> Optional[int]:
    """Return the configured duration for an action name.

    Inputs: action_name (str).
    Outputs: duration in heartbeats or None if unknown.
    Side effects: none.
    """
    return ACTION_DURATIONS.get(action_name)


def _is_adjacent_choppable(map_grid: List[List[int]], x: int, y: int) -> bool:
    """Check for any adjacent choppable tile in a raw map grid."""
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
    """Always show the base tiling action in the menu."""
    return True


def _is_action_visible_plant(_: List[List[int]], __: Optional[PlayerState], ___: Dict[int, int]) -> bool:
    """Always show the plant action in the menu."""
    return True


def _is_action_visible_harvest(_: List[List[int]], __: Optional[PlayerState], ___: Dict[int, int]) -> bool:
    """Always show the harvest action in the menu."""
    return True


def _is_action_visible_chop(
    map_grid: List[List[int]],
    player: Optional[PlayerState],
    _: Dict[int, int],
) -> bool:
    """Show chop when the player is adjacent to a choppable tile."""
    return bool(player and _is_adjacent_choppable(map_grid, player.x, player.y))


def _is_action_visible_mine(
    map_grid: List[List[int]],
    player: Optional[PlayerState],
    _: Dict[int, int],
) -> bool:
    """Show mine when the player is adjacent to a mineable tile."""
    if not player:
        return False
    height = len(map_grid)
    width = len(map_grid[0]) if height else 0
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        nx, ny = player.x + dx, player.y + dy
        if 0 <= nx < width and 0 <= ny < height:
            if is_mineable(map_grid[ny][nx]):
                return True
    return False


def _is_action_visible_plant_tree(
    map_grid: List[List[int]],
    player: Optional[PlayerState],
    inventory: Dict[int, int],
) -> bool:
    """Show plant tree when player has saplings and stands on valid ground."""
    if not player:
        return False
    if 0 <= player.y < len(map_grid):
        row = map_grid[player.y]
        if 0 <= player.x < len(row):
            tile_id = row[player.x]
            has_sapling = inventory.get(SAPLING_ITEM_ID, 0) >= 1
            return has_sapling and can_plant_tree(tile_id)
    return False


def _is_action_visible_build_bridge(
    map_grid: List[List[int]],
    player: Optional[PlayerState],
    inventory: Dict[int, int],
) -> bool:
    """Show build bridge when adjacent to water and holding enough wood."""
    if not player:
        return False
    if inventory.get(WOOD_ITEM_ID, 0) < 2:
        return False
    height = len(map_grid)
    width = len(map_grid[0]) if height else 0
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        nx, ny = player.x + dx, player.y + dy
        if 0 <= nx < width and 0 <= ny < height:
            if map_grid[ny][nx] == WATER_TILE_ID:
                return True
    return False


VISIBILITY_CHECKS = {
    "tile": _is_action_visible_tile,
    "plant": _is_action_visible_plant,
    "harvest": _is_action_visible_harvest,
    "chop": _is_action_visible_chop,
    "plant_tree": _is_action_visible_plant_tree,
    "mine_stone": _is_action_visible_mine,
    "build_bridge": _is_action_visible_build_bridge,
}


def available_actions(
    map_grid: List[List[int]],
    player: Optional[PlayerState],
    inventory: Dict[int, int],
) -> List[str]:
    """Return the list of actions currently visible to the player.

    Inputs: map_grid, player, inventory.
    Outputs: list of action names.
    Side effects: none.
    """
    # Gate actions via explicit visibility checks to keep menu and rules aligned.
    actions: List[str] = []
    for action in action_order():
        checker = VISIBILITY_CHECKS.get(action)
        if checker and checker(map_grid, player, inventory):
            actions.append(action)
    return actions


def _start_tile(world: WorldState, player: PlayerState) -> ActionStartResult:
    """Validate and start a tile action at the player's position."""
    tile_id = get_tile(world, player.x, player.y)
    if tile_id != GROUND_TILE_ID:
        return ActionStartResult(ok=False, message="Cannot tile here")
    return ActionStartResult(ok=True, action_pos=(player.x, player.y))


def _start_plant(world: WorldState, player: PlayerState) -> ActionStartResult:
    """Validate and start a plant action on tilled soil."""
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
    """Validate and start a harvest action on a grown crop."""
    tile_id = get_tile(world, player.x, player.y)
    if tile_id != GROWN_TILE_ID:
        return ActionStartResult(ok=False, message="Nothing to harvest")
    return ActionStartResult(ok=True, action_pos=(player.x, player.y))


def _start_plant_tree(world: WorldState, player: PlayerState) -> ActionStartResult:
    """Validate and start a plant-tree action on valid ground."""
    tile_id = get_tile(world, player.x, player.y)
    if not can_plant_tree(tile_id):
        return ActionStartResult(ok=False, message="Cannot plant tree here")
    if not has_item(player, SAPLING_ITEM_ID, 1):
        return ActionStartResult(ok=False, message="Need a sapling to plant a tree")
    return ActionStartResult(ok=True, action_pos=(player.x, player.y))


def _start_chop(world: WorldState, player: PlayerState) -> ActionStartResult:
    """Validate and start a chop action on an adjacent tree."""
    tree_pos = adjacent_choppable_pos(world, player.x, player.y)
    if not tree_pos:
        return ActionStartResult(ok=False, message="No adjacent tree")
    return ActionStartResult(ok=True, action_pos=tree_pos)


def _start_mine_stone(world: WorldState, player: PlayerState) -> ActionStartResult:
    """Validate and start a mine action on adjacent stone."""
    stone_pos = None
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        nx, ny = player.x + dx, player.y + dy
        if 0 <= nx < world.width and 0 <= ny < world.height:
            if is_mineable(get_tile(world, nx, ny)):
                stone_pos = (nx, ny)
                break
    if not stone_pos:
        return ActionStartResult(ok=False, message="No adjacent stone")
    return ActionStartResult(ok=True, action_pos=stone_pos)


def _start_build_bridge(world: WorldState, player: PlayerState) -> ActionStartResult:
    """Validate and start a build-bridge action on adjacent water."""
    if not has_item(player, WOOD_ITEM_ID, 2):
        return ActionStartResult(ok=False, message="Need 2 wood to build a bridge")
    water_pos = adjacent_tile_pos(world, player.x, player.y, WATER_TILE_ID)
    if not water_pos:
        return ActionStartResult(ok=False, message="No adjacent water")
    return ActionStartResult(ok=True, action_pos=water_pos)


START_HANDLERS = {
    "tile": _start_tile,
    "plant": _start_plant,
    "harvest": _start_harvest,
    "plant_tree": _start_plant_tree,
    "chop": _start_chop,
    "mine_stone": _start_mine_stone,
    "build_bridge": _start_build_bridge,
}


def start_action(world: WorldState, player: PlayerState, action: str) -> ActionStartResult:
    """Validate an action start and return a start result.

    Inputs: world (WorldState), player (PlayerState), action (str).
    Outputs: ActionStartResult.
    Side effects: may mutate the world for immediate start effects.
    """
    if action not in ACTION_DURATIONS:
        return ActionStartResult(ok=False, message="Unknown action")
    handler = START_HANDLERS.get(action)
    if not handler:
        return ActionStartResult(ok=False, message="Unknown action")
    return handler(world, player)


def _complete_tile(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    """Apply tile action completion effects."""
    ax, ay = player.action_pos
    if get_tile(world, ax, ay) == GROUND_TILE_ID:
        set_tile(world, ax, ay, TILLED_TILE_ID)
        result.changed = True
        result.tile_changes.append((ax, ay, TILLED_TILE_ID))


def _complete_plant(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    """Apply plant action completion effects and growth tracking."""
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
    """Apply harvest action completion effects and item rewards."""
    ax, ay = player.action_pos
    if get_tile(world, ax, ay) == GROWN_TILE_ID:
        set_tile(world, ax, ay, TILLED_TILE_ID)
        world.growing_crops.pop((ax, ay), None)
        result.tile_changes.append((ax, ay, TILLED_TILE_ID))
        new_total = add_item(player, WHEAT_ITEM_ID, 1)
        if new_total is not None:
            result.item_deltas.append(ItemDelta(item=WHEAT_ITEM_ID, delta=1, total=new_total))
        result.changed = True


def _complete_plant_tree(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    """Apply plant-tree completion effects and consume saplings."""
    ax, ay = player.action_pos
    if can_plant_tree(get_tile(world, ax, ay)):
        set_tile(world, ax, ay, SAPLING_TILE_ID)
        world.growing_trees[(ax, ay)] = TREE_GROWTH
        result.tile_changes.append((ax, ay, SAPLING_TILE_ID))
        new_total = remove_item(player, SAPLING_ITEM_ID, 1)
        if new_total is not None:
            result.item_deltas.append(ItemDelta(item=SAPLING_ITEM_ID, delta=-1, total=new_total))
        result.changed = True


def _complete_chop(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    """Apply chop completion effects and drop wood/saplings."""
    ax, ay = player.action_pos
    if is_choppable(get_tile(world, ax, ay)):
        set_tile(world, ax, ay, GROUND_TILE_ID)
        result.tile_changes.append((ax, ay, GROUND_TILE_ID))
        wood_min = int(RESOURCES_CFG["chop_wood_min"])
        wood_max = int(RESOURCES_CFG["chop_wood_max"])
        sapling_max = int(RESOURCES_CFG["chop_sapling_max"])
        wood_drop = max(0, wood_min)
        if wood_max > wood_min:
            wood_drop = random.randint(wood_min, wood_max)
        if wood_drop:
            new_total = add_item(player, WOOD_ITEM_ID, wood_drop)
            if new_total is not None:
                result.item_deltas.append(ItemDelta(item=WOOD_ITEM_ID, delta=wood_drop, total=new_total))
        sapling_drop = random.randint(0, max(0, sapling_max))
        if sapling_drop:
            new_total = add_item(player, SAPLING_ITEM_ID, sapling_drop)
            if new_total is not None:
                result.item_deltas.append(ItemDelta(item=SAPLING_ITEM_ID, delta=sapling_drop, total=new_total))
        result.tree_removed_pos = (ax, ay)
        result.changed = True
    result.changed = True


def _complete_mine_stone(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    """Apply mine completion effects and drop stone."""
    ax, ay = player.action_pos
    if is_mineable(get_tile(world, ax, ay)):
        set_tile(world, ax, ay, GROUND_TILE_ID)
        result.tile_changes.append((ax, ay, GROUND_TILE_ID))
        stone_min = int(RESOURCES_CFG["mine_stone_min"])
        stone_max = int(RESOURCES_CFG["mine_stone_max"])
        stone_drop = max(0, stone_min)
        if stone_max > stone_min:
            stone_drop = random.randint(stone_min, stone_max)
        if stone_drop:
            new_total = add_item(player, STONE_ITEM_ID, stone_drop)
            if new_total is not None:
                result.item_deltas.append(ItemDelta(item=STONE_ITEM_ID, delta=stone_drop, total=new_total))
        result.changed = True


def _complete_build_bridge(world: WorldState, player: PlayerState, result: ActionCompleteResult) -> None:
    """Apply build-bridge completion effects and consume wood."""
    ax, ay = player.action_pos
    if get_tile(world, ax, ay) == WATER_TILE_ID:
        set_tile(world, ax, ay, BRIDGE_TILE_ID)
        result.tile_changes.append((ax, ay, BRIDGE_TILE_ID))
        new_total = remove_item(player, WOOD_ITEM_ID, 2)
        if new_total is not None:
            result.item_deltas.append(ItemDelta(item=WOOD_ITEM_ID, delta=-2, total=new_total))
        result.changed = True


COMPLETE_HANDLERS = {
    "tile": _complete_tile,
    "plant": _complete_plant,
    "harvest": _complete_harvest,
    "plant_tree": _complete_plant_tree,
    "chop": _complete_chop,
    "mine_stone": _complete_mine_stone,
    "build_bridge": _complete_build_bridge,
}


def complete_action(world: WorldState, player: PlayerState) -> ActionCompleteResult:
    """Apply completion effects for the player's current action.

    Inputs: world (WorldState), player (PlayerState).
    Outputs: ActionCompleteResult.
    Side effects: mutates world and player inventory/state.
    """
    if not player.action or not player.action_pos:
        return ActionCompleteResult()
    result = ActionCompleteResult()
    handler = COMPLETE_HANDLERS.get(player.action)
    if handler:
        handler(world, player, result)
    return result
