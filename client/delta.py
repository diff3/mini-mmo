#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Apply server snapshots and deltas to the client-side state cache.

This module owns translation from protocol messages to cached render state.
It does not implement game rules or make authoritative decisions.
It sits in the client layer and interprets server updates for rendering.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from client.state import ClientState, PlayerInfo


def coerce_inventory(raw: object) -> Dict[int, int]:
    """Normalize a raw inventory payload into an item-count dictionary."""
    # Protocol change: inventory uses numeric item IDs.
    if not isinstance(raw, dict):
        return {}
    inventory: Dict[int, int] = {}
    for key, value in raw.items():
        try:
            item_id = int(key)
        except (TypeError, ValueError):
            continue
        try:
            amount = int(value)
        except (TypeError, ValueError):
            amount = 0
        if amount > 0:
            inventory[item_id] = amount
    return inventory


def coerce_map_grid(raw: object) -> List[List[int]]:
    """Normalize a raw tile grid payload into an integer grid."""
    # Protocol change: map payload uses numeric tile IDs.
    if not isinstance(raw, list):
        return []
    grid: List[List[int]] = []
    for row in raw:
        if not isinstance(row, list):
            continue
        converted_row: List[int] = []
        for tile in row:
            try:
                converted_row.append(int(tile))
            except (TypeError, ValueError):
                converted_row.append(0)
        grid.append(converted_row)
    return grid


def _apply_inventory_set(state: ClientState, player_id: int, items: Dict[int, int]) -> None:
    """Replace a player's inventory cache with the provided items."""
    # Keep per-player cache and local HUD inventory in sync without extra lookups.
    if player_id in state.players:
        state.players[player_id].inventory = dict(items)
    if state.local_player_id == player_id:
        state.inventory = dict(items)


def _apply_inventory_delta(state: ClientState, player_id: int, item_id: int, delta: int) -> None:
    """Apply a single inventory delta to cached player and HUD inventories."""
    target = state.players.get(player_id)
    if target:
        new_amount = max(0, target.inventory.get(item_id, 0) + delta)
        if new_amount <= 0:
            target.inventory.pop(item_id, None)
        else:
            target.inventory[item_id] = new_amount
    if state.local_player_id == player_id:
        new_amount = max(0, state.inventory.get(item_id, 0) + delta)
        if new_amount <= 0:
            state.inventory.pop(item_id, None)
        else:
            state.inventory[item_id] = new_amount


def _format_chat(sender: str, text: str) -> str:
    """Format chat lines for display without embedding protocol details."""
    return f"* {text}" if sender == "SERVER" else f"{sender}: {text}"


def apply_changes(state: ClientState, changes: List[Dict[str, object]]) -> List[str]:
    """Apply ordered delta operations and return any chat lines to display.

    Inputs: state (ClientState), changes (list of delta op dicts).
    Outputs: list of formatted chat strings.
    Side effects: mutates state in place.
    """
    # Apply server-authoritative deltas to the client cache that drives rendering.
    chat_lines: List[str] = []
    for change in changes:
        op = str(change.get("op", "")).upper()
        if op == "PLAYER_JOIN":
            player_id = int(change.get("id", 0))
            if player_id in state.players:
                continue
            player = PlayerInfo(
                player_id=player_id,
                name=str(change.get("name", "")),
                x=int(change.get("x", 0)),
                y=int(change.get("y", 0)),
                color=str(change.get("color", "")),
                busy=bool(change.get("busy", False)),
                quest=str(change.get("quest", "available")),
            )
            state.players[player_id] = player
            if state.local_player_id != player_id:
                chat_lines.append(f"* Player joined: {player.name}")
        elif op == "PLAYER_LEAVE":
            player_id = int(change.get("id", 0))
            player = state.players.pop(player_id, None)
            if player and state.local_player_id != player_id:
                chat_lines.append(f"* Player left: {player.name}")
        elif op == "PLAYER_POS":
            player_id = int(change.get("id", 0))
            player = state.players.get(player_id)
            if player:
                player.x = int(change.get("x", player.x))
                player.y = int(change.get("y", player.y))
        elif op == "PLAYER_BUSY":
            player_id = int(change.get("id", 0))
            player = state.players.get(player_id)
            if player:
                player.busy = bool(change.get("busy", False))
        elif op == "TILE_SET":
            x = int(change.get("x", 0))
            y = int(change.get("y", 0))
            tile_id = int(change.get("tile", 0))
            if 0 <= y < len(state.map_grid):
                row = state.map_grid[y]
                if 0 <= x < len(row):
                    row[x] = tile_id
        elif op == "INV_SET":
            player_id = int(change.get("id", 0))
            items = coerce_inventory(change.get("items"))
            _apply_inventory_set(state, player_id, items)
        elif op == "INV_ADD":
            player_id = int(change.get("id", 0))
            item_id = int(change.get("item", 0))
            amount = int(change.get("n", 0))
            if amount:
                _apply_inventory_delta(state, player_id, item_id, amount)
        elif op == "INV_DEL":
            player_id = int(change.get("id", 0))
            item_id = int(change.get("item", 0))
            amount = int(change.get("n", 0))
            if amount:
                _apply_inventory_delta(state, player_id, item_id, -amount)
        elif op == "QUEST_SET":
            player_id = int(change.get("id", 0))
            quest_id = int(change.get("quest", 0))
            state_value = str(change.get("state", "available"))
            player = state.players.get(player_id)
            if player:
                player.quest = state_value
            if state.local_player_id == player_id:
                state.quest_status = state_value
                if quest_id:
                    state.primary_quest_id = quest_id
                    state.quest_states[quest_id] = state_value
        elif op == "CHAT":
            sender = str(change.get("from", "SERVER"))
            text = str(change.get("text", ""))
            if text:
                chat_lines.append(_format_chat(sender, text))
        elif op == "CHEST_OPEN":
            x = int(change.get("x", 0))
            y = int(change.get("y", 0))
            state.chest_pos = (x, y)
            state.chest_inventory = coerce_inventory(change.get("items"))
        elif op == "CHEST_SET":
            x = int(change.get("x", 0))
            y = int(change.get("y", 0))
            if state.chest_pos == (x, y):
                state.chest_inventory = coerce_inventory(change.get("items"))
        elif op == "DOG_POS":
            x = int(change.get("x", 0))
            y = int(change.get("y", 0))
            state.dog_pos = (x, y)
    return chat_lines


def apply_snapshot(state: ClientState, payload: Dict[str, object]) -> List[str]:
    """Apply a full snapshot and return any chat lines from trailing deltas.

    Inputs: state (ClientState), payload (snapshot dict).
    Outputs: list of formatted chat strings.
    Side effects: replaces large portions of state in place.
    """
    # Protocol change: SNAPSHOT replaces full-state messages.
    map_grid = coerce_map_grid(payload.get("map"))
    players_raw = payload.get("players")
    players: Dict[int, PlayerInfo] = {}
    if isinstance(players_raw, list):
        for item in players_raw:
            if not isinstance(item, dict):
                continue
            player_id = int(item.get("id", 0))
            player = PlayerInfo(
                player_id=player_id,
                name=str(item.get("name", "")),
                x=int(item.get("x", 0)),
                y=int(item.get("y", 0)),
                color=str(item.get("color", "")),
                busy=bool(item.get("busy", False)),
                quest=str(item.get("quest", "available")),
                inventory=coerce_inventory(item.get("inventory")),
            )
            players[player_id] = player
    state.map_grid = map_grid
    state.players = players
    state.local_player_id = int(payload.get("self", 0)) or None
    if state.local_player_id and state.local_player_id in state.players:
        local_player = state.players[state.local_player_id]
        state.local_name = local_player.name
        state.local_color = local_player.color
        state.quest_status = local_player.quest
        state.inventory = dict(local_player.inventory)
    state.logged_in = True
    state.chest_pos = None
    state.chest_inventory = {}
    state.dog_pos = None
    state.quest_states = {}
    # Apply any trailing deltas so the snapshot is immediately consistent with the latest tick.
    changes = payload.get("changes") if isinstance(payload.get("changes"), list) else []
    return apply_changes(state, changes)


def apply_delta(state: ClientState, payload: Dict[str, object]) -> List[str]:
    """Apply a delta message and return any chat lines from its changes.

    Inputs: state (ClientState), payload (delta dict).
    Outputs: list of formatted chat strings.
    Side effects: mutates state in place.
    """
    # Protocol change: DELTA applies ordered changes only.
    changes = payload.get("changes") if isinstance(payload.get("changes"), list) else []
    return apply_changes(state, changes)
