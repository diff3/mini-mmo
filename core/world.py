#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Manage world terrain, walkability, and growth in core logic.

This module owns map inspection and mutation helpers for core rules.
It does not perform networking, rendering, or persistence.
It is used by the server to validate movement and advance growth.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

from core.config import CONFIG
from core.state import PlayerState, WorldState

WORLD_CFG = CONFIG["WORLD"]
QUEST_CFG = CONFIG["QUEST"]
TILES = CONFIG["TILES"]
TILE_IDS = CONFIG["TILE_IDS"]

def _extract_properties(tile: Dict[str, object]) -> Dict[str, object]:
    """Return only rule-relevant tile properties from a tile definition."""
    # Strip render metadata so core rules stay independent of presentation.
    return {key: value for key, value in tile.items() if key not in {"name", "category", "render"}}


TILE_PROPS: Dict[int, Dict[str, object]] = {tile_id: _extract_properties(tile) for tile_id, tile in TILES.items()}

GROUND_TILE_ID = TILE_IDS["ground"]
GRASS_TILE_ID = TILE_IDS["grass"]
TILLED_TILE_ID = TILE_IDS["tilled_soil"]
GROWING_TILE_ID = TILE_IDS["growing_crop"]
GROWN_TILE_ID = TILE_IDS["grown_crop"]
TREE_TILE_ID = TILE_IDS["tree"]
SAPLING_TILE_ID = TILE_IDS["sapling"]
WATER_TILE_ID = TILE_IDS["water"]
BRIDGE_TILE_ID = TILE_IDS["bridge"]
STONE_TILE_ID = TILE_IDS["stone"]
MOUNTAIN_TILE_ID = TILE_IDS["mountain"]
WALL_TILE_ID = TILE_IDS["wall"]
CHEST_TILE_ID = TILE_IDS["chest"]


def build_world() -> WorldState:
    """Build a deterministic starter world using config defaults.

    Inputs: none.
    Outputs: WorldState.
    Side effects: none.
    """
    # Deterministic layout keeps testing and persistence predictable.
    width = int(WORLD_CFG["width"])
    height = int(WORLD_CFG["height"])
    grid = [[GROUND_TILE_ID for _ in range(width)] for _ in range(height)]
    for y in range(1, min(height, 5)):
        for x in range(1, width - 1):
            if (x + y) % 2 == 0:
                grid[y][x] = GRASS_TILE_ID
    river_y = max(1, height // 2)
    for x in range(width):
        grid[river_y][x] = WATER_TILE_ID
    for x in {width // 3, (2 * width) // 3}:
        if 0 <= x < width:
            grid[river_y][x] = BRIDGE_TILE_ID
    for y in range(1, min(height, 4)):
        for x in range(max(0, width - 7), width - 1):
            if y != river_y:
                grid[y][x] = STONE_TILE_ID
    for y in range(max(1, height - 5), height - 1):
        for x in range(max(0, width - 8), width - 1):
            if y != river_y:
                grid[y][x] = MOUNTAIN_TILE_ID
    wall_top = max(1, height - 5)
    wall_bottom = min(height - 2, wall_top + 3)
    wall_left = 2
    wall_right = min(width - 2, wall_left + 5)
    for x in range(wall_left, wall_right + 1):
        for y in (wall_top, wall_bottom):
            if y != river_y:
                grid[y][x] = WALL_TILE_ID
    for y in range(wall_top, wall_bottom + 1):
        for x in (wall_left, wall_right):
            if y != river_y:
                grid[y][x] = WALL_TILE_ID
    chest_x = min(width - 2, wall_left + 1)
    chest_y = min(height - 2, wall_top + 1)
    if chest_y != river_y:
        grid[chest_y][chest_x] = CHEST_TILE_ID
    trees = [
        (4, 2), (5, 2), (6, 3),
        (width - 6, 3), (width - 7, 4), (width - 5, 4),
        (width - 10, height - 4), (width - 9, height - 4),
        (8, height - 3), (9, height - 3), (10, height - 4),
    ]
    for x, y in trees:
        if 0 <= x < width and 0 <= y < height:
            if grid[y][x] not in (WATER_TILE_ID, BRIDGE_TILE_ID, WALL_TILE_ID):
                grid[y][x] = TREE_TILE_ID
    farm_y = river_y + 2 if river_y + 2 < height else max(1, river_y - 2)
    farm_x = min(width - 4, max(2, width // 2 - 2))
    if farm_y != river_y:
        grid[farm_y][farm_x] = TILLED_TILE_ID
        grid[farm_y][farm_x + 1] = GROWING_TILE_ID
        grid[farm_y][farm_x + 2] = GROWN_TILE_ID
    quest_pos = tuple(QUEST_CFG["npc_pos"])
    return WorldState(
        width=width,
        height=height,
        map_grid=grid,
        quest_pos=quest_pos,
    )


def build_world_from_map(map_grid: List[List[int]], quest_pos: Tuple[int, int]) -> WorldState:
    """Construct a WorldState from an explicit map grid.

    Inputs: map_grid (tile ids), quest_pos (npc position).
    Outputs: WorldState.
    Side effects: none.
    """
    height = len(map_grid)
    width = len(map_grid[0]) if height else 0
    return WorldState(
        width=width,
        height=height,
        map_grid=map_grid,
        quest_pos=quest_pos,
    )


def get_tile(world: WorldState, x: int, y: int) -> int:
    """Return the tile ID at a world coordinate.

    Inputs: world (WorldState), x/y (int).
    Outputs: tile id (int).
    Side effects: none.
    """
    return world.map_grid[y][x]


def set_tile(world: WorldState, x: int, y: int, tile_id: int) -> int:
    """Set a tile ID and return the previous tile value.

    Inputs: world (WorldState), x/y (int), tile_id (int).
    Outputs: previous tile id (int).
    Side effects: mutates world.map_grid.
    """
    old = world.map_grid[y][x]
    if old == tile_id:
        return old
    world.map_grid[y][x] = tile_id
    return old


def is_walkable(world: WorldState, x: int, y: int) -> bool:
    """Return True if the tile at x,y is walkable for movement."""
    if not (0 <= x < world.width and 0 <= y < world.height):
        return False
    tile_id = world.map_grid[y][x]
    return bool(TILE_PROPS.get(tile_id, {}).get("walkable", False))


def is_choppable(tile_id: int) -> bool:
    """Return True if the tile id is marked choppable."""
    return bool(TILE_PROPS.get(tile_id, {}).get("choppable", False))


def is_mineable(tile_id: int) -> bool:
    """Return True if the tile id is marked mineable."""
    return bool(TILE_PROPS.get(tile_id, {}).get("mineable", False))


def can_plant_tree(tile_id: int) -> bool:
    """Return True if the tile id allows tree planting."""
    return bool(TILE_PROPS.get(tile_id, {}).get("plant_tree", False))


def is_blocked(
    world: WorldState,
    x: int,
    y: int,
    players: Iterable[PlayerState],
    ignore: Optional[PlayerState] = None,
) -> bool:
    """Return True if a position is blocked by terrain or players.

    Inputs: world, x/y, players iterable, optional ignore player.
    Outputs: bool.
    Side effects: none.
    """
    if not is_walkable(world, x, y):
        return True
    # Reserve the quest NPC tile so interaction happens from adjacency.
    if (x, y) == world.quest_pos:
        return True
    for player in players:
        if player is ignore:
            continue
        if player.x == x and player.y == y:
            return True
    return False


def find_spawn(world: WorldState, players: Iterable[PlayerState]) -> Tuple[int, int]:
    """Find the first walkable spawn position not blocked by players."""
    for y in range(world.height):
        for x in range(world.width):
            if not is_blocked(world, x, y, players):
                return x, y
    return 0, 0


def is_adjacent_to_quest(world: WorldState, x: int, y: int) -> bool:
    """Return True if a position is adjacent to the quest NPC."""
    qx, qy = world.quest_pos
    return abs(x - qx) + abs(y - qy) == 1


def adjacent_choppable_pos(world: WorldState, x: int, y: int) -> Optional[Tuple[int, int]]:
    """Return an adjacent choppable tile position if one exists."""
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < world.width and 0 <= ny < world.height:
            tile_id = world.map_grid[ny][nx]
            if is_choppable(tile_id):
                return nx, ny
    return None


def adjacent_tile_pos(world: WorldState, x: int, y: int, tile_id: int) -> Optional[Tuple[int, int]]:
    """Return an adjacent position matching the requested tile id."""
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < world.width and 0 <= ny < world.height:
            if world.map_grid[ny][nx] == tile_id:
                return nx, ny
    return None


def advance_growth(world: WorldState) -> List[Tuple[int, int, int]]:
    """Advance crop/tree growth timers and return tile changes.

    Inputs: world (WorldState).
    Outputs: list of (x, y, tile_id) changes.
    Side effects: mutates growth trackers and map grid.
    """
    changes: List[Tuple[int, int, int]] = []
    for (gx, gy), remaining in list(world.growing_crops.items()):
        remaining -= 1
        if remaining <= 0:
            if get_tile(world, gx, gy) == GROWING_TILE_ID:
                set_tile(world, gx, gy, GROWN_TILE_ID)
                changes.append((gx, gy, GROWN_TILE_ID))
            world.growing_crops.pop((gx, gy), None)
        else:
            world.growing_crops[(gx, gy)] = remaining
    for (gx, gy), remaining in list(world.growing_trees.items()):
        remaining -= 1
        if remaining <= 0:
            if get_tile(world, gx, gy) == SAPLING_TILE_ID:
                set_tile(world, gx, gy, TREE_TILE_ID)
                changes.append((gx, gy, TREE_TILE_ID))
            world.growing_trees.pop((gx, gy), None)
        else:
            world.growing_trees[(gx, gy)] = remaining
    return changes
