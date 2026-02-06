"""Core data structures for world and player state."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class ItemDelta:
    item: int
    delta: int
    total: int


@dataclass
class PlayerState:
    name: str
    color: str
    x: int
    y: int
    action: Optional[str] = None
    action_remaining: int = 0
    action_pos: Optional[Tuple[int, int]] = None
    inventory: Dict[int, int] = field(default_factory=dict)
    quests: Dict[int, str] = field(default_factory=dict)
    actions_done: Dict[str, int] = field(default_factory=dict)


@dataclass
class WorldState:
    # Store authoritative world data so server logic can mutate without side effects.
    width: int
    height: int
    map_grid: List[List[int]]
    quest_pos: Tuple[int, int]
    growing_crops: Dict[Tuple[int, int], int] = field(default_factory=dict)
    growing_trees: Dict[Tuple[int, int], int] = field(default_factory=dict)
