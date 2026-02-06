#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Translate raw key presses into input intents for the client.

This module owns key-to-intent mapping used by the client UI.
It does not execute gameplay logic or mutate authoritative state.
It sits between input devices and higher-level intent handling.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Set


@dataclass
class InputIntent:
    """Lightweight input intent with optional payload data.

    This is a stateless data carrier used by client loops and tools.
    Instances are created per keypress and discarded after handling.
    """
    type: str
    payload: Optional[Dict[str, object]] = None


def map_key_to_intent(
    key: int,
    ui_key_sets: Dict[str, Set[int]],
    move_key_sets: Dict[str, Set[int]],
) -> Optional[InputIntent]:
    """Map a keycode to a high-level intent object.

    Inputs: key (int keycode), ui_key_sets/move_key_sets (bindings).
    Outputs: InputIntent or None when no mapping is found.
    Side effects: none.
    """
    # Translate raw keys into intent objects to keep input bindings decoupled from game logic.
    if key in ui_key_sets["escape"]:
        return InputIntent(type="ESCAPE")
    if key in ui_key_sets["menu"]:
        return InputIntent(type="TOGGLE_MENU")
    if key in ui_key_sets["journal"]:
        return InputIntent(type="TOGGLE_JOURNAL")
    if key in ui_key_sets["inventory"]:
        return InputIntent(type="TOGGLE_INVENTORY")
    if key in ui_key_sets["interact"]:
        return InputIntent(type="INTERACT")
    if key in (10, 13):
        return InputIntent(type="ENTER")
    if key in (8, 127):
        return InputIntent(type="BACKSPACE")
    if key in move_key_sets["up"]:
        return InputIntent(type="MOVE", payload={"dx": 0, "dy": -1})
    if key in move_key_sets["down"]:
        return InputIntent(type="MOVE", payload={"dx": 0, "dy": 1})
    if key in move_key_sets["left"]:
        return InputIntent(type="MOVE", payload={"dx": -1, "dy": 0})
    if key in move_key_sets["right"]:
        return InputIntent(type="MOVE", payload={"dx": 1, "dy": 0})
    # Bug fix: evaluate movement keys before generic character input to allow WASD.
    if 32 <= key <= 126:
        return InputIntent(type="CHAR", payload={"ch": chr(key)})
    return None
