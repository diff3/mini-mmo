#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Define quest state transitions and requirement checks.

This module owns quest state logic and requirement evaluation.
It does not perform networking, persistence, or rendering.
It is used by server orchestration to update quest state safely.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.player import has_item, remove_item
from core.state import ItemDelta, PlayerState


def get_quest_state(player: PlayerState, quest_id: int) -> str:
    """Return the current quest state for a player.

    Inputs: player (PlayerState), quest_id (int).
    Outputs: quest state string.
    Side effects: none.
    """
    return player.quests.get(quest_id, "available")


def set_quest_state(player: PlayerState, quest_id: int, state: str) -> None:
    """Set the quest state for a player.

    Inputs: player (PlayerState), quest_id (int), state (str).
    Outputs: None.
    Side effects: mutates player.quests.
    """
    player.quests[quest_id] = state


def _coerce_requirements(req: Dict[str, object], key: str) -> Dict[int, int]:
    """Extract an item requirement mapping from a quest definition."""
    raw = req.get(key)
    if not isinstance(raw, dict):
        return {}
    result: Dict[int, int] = {}
    for item_id, amount in raw.items():
        try:
            iid = int(item_id)
            amt = int(amount)
        except (TypeError, ValueError):
            continue
        if iid > 0 and amt > 0:
            result[iid] = amt
    return result


def get_inventory_requirements(quest_def: Dict[str, object]) -> Dict[int, int]:
    """Return inventory item requirements for a quest definition."""
    req = quest_def.get("requirements") if isinstance(quest_def.get("requirements"), dict) else {}
    return _coerce_requirements(req, "inventory")


def get_chest_requirements(quest_def: Dict[str, object]) -> Dict[int, int]:
    """Return chest item requirements for a quest definition."""
    req = quest_def.get("requirements") if isinstance(quest_def.get("requirements"), dict) else {}
    return _coerce_requirements(req, "chest")


def get_action_requirement(quest_def: Dict[str, object]) -> Optional[str]:
    """Return an action requirement name from a quest definition, if any."""
    req = quest_def.get("requirements") if isinstance(quest_def.get("requirements"), dict) else {}
    action = req.get("action")
    if isinstance(action, str):
        action = action.strip()
    return action or None


def requirements_met(
    player: PlayerState,
    quest_def: Dict[str, object],
    chest_counts: Dict[int, int],
    action_name: Optional[str] = None,
    ignore_action: bool = False,
) -> bool:
    """Evaluate whether all quest requirements are satisfied.

    Inputs: player, quest_def, chest_counts, action_name, ignore_action.
    Outputs: bool indicating readiness.
    Side effects: none.
    """
    for item_id, count in get_inventory_requirements(quest_def).items():
        if not has_item(player, item_id, count):
            return False
    for item_id, count in get_chest_requirements(quest_def).items():
        if chest_counts.get(item_id, 0) < count:
            return False
    action_req = get_action_requirement(quest_def)
    if action_req and not ignore_action:
        if player.actions_done.get(action_req, 0) > 0:
            return True
        return action_name == action_req
    return True


def maybe_set_quest_ready(
    player: PlayerState,
    quest_id: int,
    quest_def: Dict[str, object],
    chest_counts: Dict[int, int],
    action_name: Optional[str] = None,
) -> bool:
    """Transition an active quest to ready if requirements are met.

    Inputs: player, quest_id, quest_def, chest_counts, action_name.
    Outputs: True if quest state changed to ready.
    Side effects: mutates player.quests.
    """
    # Keep readiness derived from requirements to avoid duplicated progress state.
    if get_quest_state(player, quest_id) != "active":
        return False
    if not requirements_met(player, quest_def, chest_counts, action_name=action_name):
        return False
    set_quest_state(player, quest_id, "ready")
    return True


@dataclass
class QuestResult:
    """Result payload for quest completion.

    This is a stateless data container created per completion check.
    It is consumed by server orchestration to emit inventory deltas.
    """
    changed: bool = False
    item_deltas: List[ItemDelta] = field(default_factory=list)


def complete_quest(
    player: PlayerState,
    quest_id: int,
    quest_def: Dict[str, object],
    chest_counts: Dict[int, int],
) -> QuestResult:
    """Complete a ready quest and apply required item removals.

    Inputs: player, quest_id, quest_def, chest_counts.
    Outputs: QuestResult with inventory deltas.
    Side effects: mutates player state and inventory.
    """
    if get_quest_state(player, quest_id) != "ready":
        return QuestResult(changed=False)
    if not requirements_met(player, quest_def, chest_counts, ignore_action=True):
        return QuestResult(changed=False)
    result = QuestResult(changed=True)
    for item_id, count in get_inventory_requirements(quest_def).items():
        new_total = remove_item(player, item_id, count)
        if new_total is not None:
            result.item_deltas.append(ItemDelta(item=item_id, delta=-count, total=new_total))
    set_quest_state(player, quest_id, "done")
    return result
