#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Define numeric IDs and data-driven configuration for core rules.

This module owns static configuration data used by core, server, and client.
It does not implement logic or mutate runtime state.
It serves as the primary source of truth for IDs and rule constants.
"""

TILES = {
    1000: {
        "name": "ground",
        "category": "terrain",
        "walkable": True,
        "plant_tree": True,
        "render": {"ascii": "."},
    },
    1010: {
        "name": "grass",
        "category": "terrain",
        "walkable": True,
        "plant_tree": True,
        "render": {"ascii": "\""},
    },
    1100: {
        "name": "tilled_soil",
        "category": "soil",
        "walkable": True,
        "render": {"ascii": "~"},
    },
    1110: {
        "name": "growing_crop",
        "category": "crop",
        "walkable": True,
        "render": {"ascii": ":"},
    },
    1120: {
        "name": "grown_crop",
        "category": "crop",
        "walkable": True,
        "render": {"ascii": "|"},
    },
    1200: {
        "name": "tree",
        "category": "tree",
        "walkable": False,
        "choppable": True,
        "render": {"ascii": "T"},
    },
    1210: {
        "name": "sapling",
        "category": "tree",
        "walkable": True,
        "render": {"ascii": "t"},
    },
    2000: {
        "name": "water",
        "category": "water",
        "walkable": False,
        "render": {"ascii": "≈"},
    },
    2100: {
        "name": "bridge",
        "category": "structure",
        "walkable": True,
        "render": {"ascii": "="},
    },
    3000: {
        "name": "stone",
        "category": "rock",
        "walkable": False,
        "mineable": True,
        "render": {"ascii": "o"},
    },
    3100: {
        "name": "mountain",
        "category": "rock",
        "walkable": False,
        "render": {"ascii": "^"},
    },
    4000: {
        "name": "wall",
        "category": "structure",
        "walkable": False,
        "render": {"ascii": "#"},
    },
    5000: {
        "name": "chest",
        "category": "container",
        "walkable": False,
        "render": {"ascii": "C"},
    },
}

# Name-to-ID maps keep numeric IDs stable across systems and JSON files.
TILE_IDS = {tile["name"]: tile_id for tile_id, tile in TILES.items()}

ITEMS = {
    5100: {
        "name": "wheat",
        "category": "crop",
        "render": {"ascii": "*"},
    },
    5200: {
        "name": "wood",
        "category": "material",
        "render": {"ascii": "w"},
    },
    5300: {
        "name": "sapling",
        "category": "material",
        "render": {"ascii": "s"},
    },
    5400: {
        "name": "stone",
        "category": "material",
        "render": {"ascii": "o"},
    },
}

ITEM_IDS = {item["name"]: item_id for item_id, item in ITEMS.items()}

CONFIG = {
    "WORLD": {
        "width": 40,
        "height": 15,
        "tiles": TILES,
        "npc_symbols": {
            "available": "!",
            "active": "N",
            "ready": "?",
            "done": "N",
        },
        "player_symbols": {
            "idle": "P",
            "busy": "W",
        },
    },
    "TILES": TILES,
    "TILE_IDS": TILE_IDS,
    "ITEMS": ITEMS,
    "ITEM_IDS": ITEM_IDS,
    "TIMING": {
        "tick_hz": 20,
        "heartbeat_interval_s": 3.0,
        "action_durations": {
            "tile": 1,
            "plant": 1,
            "harvest": 1,
            "chop": 2,
            "plant_tree": 2,
            "mine_stone": 2,
            "build_bridge": 2,
        },
        "crop_growth_heartbeats": 3,
        "tree_growth_heartbeats": 4,
    },
    "RESOURCES": {
        "chop_wood_min": 1,
        "chop_wood_max": 2,
        "chop_sapling_max": 2,
        "mine_stone_min": 1,
        "mine_stone_max": 2,
    },
    "PLAYER": {
        "colors": ["red", "green", "yellow", "blue", "cyan", "magenta", "white"],
        "default_color": "white",
        "move_keys": {
            "up": ["w", "W", "KEY_UP"],
            "down": ["s", "S", "KEY_DOWN"],
            "left": ["a", "A", "KEY_LEFT"],
            "right": ["d", "D", "KEY_RIGHT"],
        },
    },
    "QUEST": {
        "id": 9000,
        "description": "Bring 1 wheat to the farmer.",
        "required_item": ITEM_IDS["wheat"],
        "required_amount": 1,
        "npc_pos": (2, 2),
    },
    "ACTIONS": {
        "order": ["tile", "plant", "harvest", "chop", "plant_tree", "mine_stone", "build_bridge"],
        "ids": {
            "tile": 7100,
            "plant": 7110,
            "harvest": 7120,
            "chop": 7130,
            "plant_tree": 7140,
            "mine_stone": 7150,
            "build_bridge": 7160,
        },
        "menu_keys": {
            "tile": "1",
            "plant": "2",
            "harvest": "3",
            "chop": "4",
            "plant_tree": "5",
            "mine_stone": "6",
            "build_bridge": "7",
        },
    },
    "ACTION_IDS": {},
    "ACTION_NAMES": {},
    "UI": {
        "keys": {
            "menu": "M",
            "interact": "E",
            "journal": "J",
            "inventory": "I",
            "escape": "Esc",
        },
        "menu_labels": {
            "tile": "tile",
            "plant": "plant seed",
            "harvest": "harvest",
            "chop": "chop tree",
            "plant_tree": "plant tree",
            "mine_stone": "mine stone",
            "build_bridge": "build bridge",
        },
        "move_hint": "WASD/arrows to move",
    },
}

CONFIG["ACTION_IDS"] = dict(CONFIG["ACTIONS"]["ids"])
# Reverse lookup enables compact action IDs on the wire.
CONFIG["ACTION_NAMES"] = {action_id: name for name, action_id in CONFIG["ACTION_IDS"].items()}
