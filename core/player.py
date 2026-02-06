#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Provide core inventory helpers for player state.

This module owns small inventory mutations used by core rules.
It does not perform networking or persistence.
It is used by action and quest logic to adjust player items.
"""

from __future__ import annotations

from typing import Optional

from core.state import PlayerState


def has_item(player: PlayerState, item: int, amount: int) -> bool:
    """Return True if the player has at least the requested amount.

    Inputs: player (PlayerState), item (int id), amount (int).
    Outputs: bool.
    Side effects: none.
    """
    return player.inventory.get(item, 0) >= amount


def add_item(player: PlayerState, item: int, amount: int) -> Optional[int]:
    """Add items to a player's inventory and return the new total.

    Inputs: player (PlayerState), item (int id), amount (int).
    Outputs: new total or None if no change.
    Side effects: mutates player.inventory.
    """
    # Return None on no-op so callers can avoid emitting redundant inventory deltas.
    if amount <= 0:
        return None
    prev = player.inventory.get(item, 0)
    new_total = prev + amount
    player.inventory[item] = new_total
    return new_total if new_total != prev else None


def remove_item(player: PlayerState, item: int, amount: int) -> Optional[int]:
    """Remove items from a player's inventory and return the new total.

    Inputs: player (PlayerState), item (int id), amount (int).
    Outputs: new total or None if no change.
    Side effects: mutates player.inventory.
    """
    # Return None on no-op so callers can avoid emitting redundant inventory deltas.
    if amount <= 0:
        return None
    prev = player.inventory.get(item, 0)
    if prev <= 0:
        return None
    new_total = max(0, prev - amount)
    if new_total <= 0:
        player.inventory.pop(item, None)
    else:
        player.inventory[item] = new_total
    return new_total if new_total != prev else None
