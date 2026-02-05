"""Core player helpers for inventory updates."""

from __future__ import annotations

from typing import Optional

from core.state import PlayerState


def has_item(player: PlayerState, item: int, amount: int) -> bool:
    return player.inventory.get(item, 0) >= amount


def add_item(player: PlayerState, item: int, amount: int) -> Optional[int]:
    # Return None on no-op so callers can avoid emitting redundant inventory deltas.
    if amount <= 0:
        return None
    prev = player.inventory.get(item, 0)
    new_total = prev + amount
    player.inventory[item] = new_total
    return new_total if new_total != prev else None


def remove_item(player: PlayerState, item: int, amount: int) -> Optional[int]:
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
