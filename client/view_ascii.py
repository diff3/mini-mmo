#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render the client view using curses and ASCII symbols.

This module owns the ASCII presentation layer for the client.
It does not interpret game rules or handle networking.
It consumes cached client state and renders it to the terminal.
"""

from __future__ import annotations

import curses
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from core.config import CONFIG
from client.state import PlayerInfo

WORLD_CFG = CONFIG["WORLD"]
PLAYER_CFG = CONFIG["PLAYER"]
TILES = CONFIG["TILES"]

ALLOWED_COLORS = set(PLAYER_CFG["colors"])
NPC_SYMBOLS = WORLD_CFG["npc_symbols"]
PLAYER_SYMBOLS = WORLD_CFG["player_symbols"]
TILE_RENDER = {tile_id: tile.get("render", {}).get("ascii", "?") for tile_id, tile in TILES.items()}
# Responsibility change: view maps numeric tile IDs to ASCII symbols.
DEFAULT_TILE_CHAR = "?"


@dataclass
class ViewState:
    """Render-ready snapshot of client state for the ASCII view.

    This is a stateless data bundle created per frame.
    It is owned by the caller and passed into AsciiView.render().
    """
    map_grid: List[List[int]]
    map_width: int
    players: Dict[int, PlayerInfo]
    npc_markers: List[Tuple[int, int, str]]
    dog_pos: Optional[Tuple[int, int]]
    local_name: str
    quest_status: str
    status_line: str
    info_lines: List[str]
    prompt_line: str


def _safe_addstr(win: "curses._CursesWindow", y: int, x: int, text: str, attr: int = 0) -> None:
    """Write a string to a curses window without raising bounds errors."""
    # Guard against curses bounds errors to keep rendering resilient on resize.
    height, width = win.getmaxyx()
    if y < 0 or x < 0 or y >= height or x >= width:
        return
    if not text:
        return
    avail = width - x
    if avail <= 0:
        return
    try:
        win.addstr(y, x, text[:avail], attr)
    except curses.error:
        pass


def _safe_addch(win: "curses._CursesWindow", y: int, x: int, ch: str, attr: int = 0) -> None:
    """Write a single character to a curses window without raising errors."""
    # Guard against curses bounds errors to keep rendering resilient on resize.
    height, width = win.getmaxyx()
    if y < 0 or x < 0 or y >= height or x >= width:
        return
    try:
        win.addch(y, x, ch, attr)
    except curses.error:
        pass


def _init_colors() -> Dict[str, int]:
    """Initialize curses color pairs for configured player colors."""
    pairs: Dict[str, int] = {}
    if not curses.has_colors():
        return pairs
    curses.start_color()
    try:
        curses.use_default_colors()
    except curses.error:
        pass

    color_map: Dict[str, int] = {}
    for name in ALLOWED_COLORS:
        const_name = f"COLOR_{name.upper()}"
        if hasattr(curses, const_name):
            color_map[name] = getattr(curses, const_name)
    pair_id = 1
    for name, color in color_map.items():
        if name not in ALLOWED_COLORS:
            continue
        try:
            curses.init_pair(pair_id, color, -1)
            pairs[name] = pair_id
            pair_id += 1
        except curses.error:
            pass
    return pairs


class AsciiView:
    """ASCII renderer for the client.

    This is a stateful view bound to a curses window.
    It is created once per client run and reused for each frame.
    """

    def __init__(self, stdscr: "curses._CursesWindow") -> None:
        """Initialize the view with a curses window and color pairs.

        Inputs: stdscr (curses window).
        Outputs: None.
        Side effects: initializes curses color state.
        """
        self.stdscr = stdscr
        self.color_pairs = _init_colors()

    def render(self, view_state: ViewState) -> None:
        """Render a single frame from the provided view state.

        Inputs: view_state (ViewState snapshot).
        Outputs: None.
        Side effects: writes to the curses window.
        """
        height, width = self.stdscr.getmaxyx()
        map_grid = view_state.map_grid
        # Use the provided map width but fall back to data-driven width for editor reuse.
        map_width = view_state.map_width or (len(map_grid[0]) if map_grid else 0)
        info_x = map_width + 2
        info_width = max(0, width - info_x)
        input_y = height - 1

        self.stdscr.erase()
        map_height = min(len(map_grid), height)
        if not map_grid:
            _safe_addstr(self.stdscr, 0, 0, "Loading map...")
        for y in range(map_height):
            row = map_grid[y]
            row_text = "".join(TILE_RENDER.get(tile_id, DEFAULT_TILE_CHAR) for tile_id in row[:map_width])
            _safe_addstr(self.stdscr, y, 0, row_text)

        for qx, qy, symbol in view_state.npc_markers:
            if 0 <= qy < map_height and 0 <= qx < map_width:
                _safe_addch(self.stdscr, qy, qx, symbol)

        for player in view_state.players.values():
            if 0 <= player.y < map_height and 0 <= player.x < map_width:
                pair = self.color_pairs.get(player.color, 0)
                attr = curses.color_pair(pair) if pair else 0
                ch = PLAYER_SYMBOLS["busy"] if player.busy else PLAYER_SYMBOLS["idle"]
                _safe_addch(self.stdscr, player.y, player.x, ch, attr)
        if view_state.dog_pos:
            dx, dy = view_state.dog_pos
            if 0 <= dy < map_height and 0 <= dx < map_width:
                _safe_addch(self.stdscr, dy, dx, "d")

        if info_width > 0:
            _safe_addstr(self.stdscr, 0, info_x, " " * info_width)
            _safe_addstr(self.stdscr, 0, info_x, view_state.status_line)
        log_y = 1
        log_height = max(0, height - 2)
        for i, line in enumerate(view_state.info_lines[:log_height]):
            _safe_addstr(self.stdscr, log_y + i, info_x, line)

        if info_width > 0:
            _safe_addstr(self.stdscr, input_y, info_x, " " * info_width)
        _safe_addstr(self.stdscr, input_y, info_x, view_state.prompt_line)

        self.stdscr.refresh()
