#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Hold client-side state used for rendering and input feedback.

This module owns data containers for the client cache only.
It does not apply game rules or perform networking.
It is consumed by the client UI and delta application layers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class PlayerInfo:
    """Snapshot of a player's visible state for rendering.

    This is a stateful record mirrored from server updates.
    It is owned by ClientState and updated by delta application.
    """
    player_id: int
    name: str
    x: int
    y: int
    color: str
    busy: bool = False
    quest: str = "available"
    inventory: Dict[int, int] = field(default_factory=dict)


@dataclass
class ClientState:
    """Client-side cache of server state for rendering and UI logic.

    This is stateful and long-lived for the client session lifecycle.
    It is mutated by delta/snapshot application, not by game rules.
    """
    # Cached client-side view of server state for rendering without mutation by game logic.
    map_grid: List[List[int]] = field(default_factory=list)
    players: Dict[int, PlayerInfo] = field(default_factory=dict)
    chat: List[str] = field(default_factory=list)
    connected: bool = False
    logged_in: bool = False
    local_player_id: Optional[int] = None
    local_name: str = ""
    local_color: str = ""
    quest_status: str = "available"
    world_def: Dict[str, object] = field(default_factory=dict)
    npc_defs: Dict[int, Dict[str, object]] = field(default_factory=dict)
    quest_defs: Dict[int, Dict[str, object]] = field(default_factory=dict)
    item_defs: Dict[int, Dict[str, object]] = field(default_factory=dict)
    primary_quest_id: Optional[int] = None
    quest_states: Dict[int, str] = field(default_factory=dict)
    inventory: Dict[int, int] = field(default_factory=dict)
    chest_pos: Optional[Tuple[int, int]] = None
    chest_inventory: Dict[int, int] = field(default_factory=dict)
    dog_pos: Optional[Tuple[int, int]] = None
