#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Define core state containers for the game world and players.

This module owns pure data structures shared across core and server logic.
It does not perform networking, rendering, or persistence.
It is the canonical schema for in-memory game state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class ItemDelta:
    """Inventory delta describing a single item change.

    This is a stateless data container created by core logic.
    It is consumed by server code to emit inventory updates.
    """
    item: int
    delta: int
    total: int


@dataclass
class PlayerState:
    """Authoritative player state used by core rules.

    This is stateful and owned by the server during a session.
    It is mutated by core logic in response to actions and quests.
    """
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
    """Authoritative world state containing terrain and growth tracking.

    This is stateful and owned by the server during a session.
    It is mutated by core world and action logic.
    """
    # Store authoritative world data so server logic can mutate without side effects.
    width: int
    height: int
    map_grid: List[List[int]]
    quest_pos: Tuple[int, int]
    growing_crops: Dict[Tuple[int, int], int] = field(default_factory=dict)
    growing_trees: Dict[Tuple[int, int], int] = field(default_factory=dict)
