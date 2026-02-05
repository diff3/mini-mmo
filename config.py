CONFIG = {
    "WORLD": {
        "width": 40,
        "height": 15,
        "terrain": {  # Updated terrain symbols.
            "ground": ".",
            "grass": "\"",
            "tilled": "~",
            "growing": ":",
            "grown": "|",
            "tree": "T",
            "water": "≈",
            "bridge": "=",
            "stone": "o",
            "mountain": "^",
            "wall": "#",
            "chest": "C",
        },
        "terrain_props": {
            "ground": {"walkable": True},
            "grass": {"walkable": True},
            "tilled": {"walkable": True},
            "growing": {"walkable": True},
            "grown": {"walkable": True},
            "tree": {"walkable": False},
            "water": {"walkable": False},
            "bridge": {"walkable": True},
            "stone": {"walkable": False},
            "mountain": {"walkable": False},
            "wall": {"walkable": False},
            "chest": {"walkable": True},
        },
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
    "TIMING": {
        "tick_hz": 20,
        "heartbeat_interval_s": 3.0,
        "action_durations": {
            "tile": 1,
            "plant": 1,
            "harvest": 1,
            "chop": 2,
            "plant_tree": 2,  # Added plant_tree duration.
        },
        "crop_growth_heartbeats": 3,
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
        "id": "wheat_quest",
        "description": "Bring 1 wheat to the farmer.",
        "required_item": "wheat",
        "required_amount": 1,
        "npc_pos": (2, 2),
    },
    "ITEMS": {
        "WHEAT": "wheat",
        "WOOD": "wood",
    },
    "INVENTORY": {
        "items": {
            "wheat": {
                "symbol": "",
            },
            "wood": {
                "symbol": "",
            },
        },
        "wood_item": "wood",
    },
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
            "plant_tree": "plant tree",  # Added plant_tree label.
        },
        "move_hint": "WASD/arrows to move",
    },
}
