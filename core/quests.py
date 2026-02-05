"""Core quest logic for the single quest."""

from __future__ import annotations

from core.config import CONFIG
from dataclasses import dataclass, field
from typing import List

from core.player import has_item, remove_item
from core.state import ItemDelta, PlayerState

QUEST_CFG = CONFIG["QUEST"]
QUEST_ID = int(QUEST_CFG["id"])
QUEST_ITEM = int(QUEST_CFG["required_item"])
QUEST_AMOUNT = int(QUEST_CFG["required_amount"])


def get_quest_state(player: PlayerState) -> str:
    return player.quests.get(QUEST_ID, "available")


def set_quest_state(player: PlayerState, state: str) -> None:
    player.quests[QUEST_ID] = state


def maybe_set_quest_ready(player: PlayerState) -> bool:
    # Keep readiness derived from inventory to avoid duplicated progress state.
    if get_quest_state(player) != "active":
        return False
    if not has_item(player, QUEST_ITEM, QUEST_AMOUNT):
        return False
    set_quest_state(player, "ready")
    return True


@dataclass
class QuestResult:
    changed: bool = False
    item_deltas: List[ItemDelta] = field(default_factory=list)


def apply_quest_interaction(player: PlayerState) -> QuestResult:
    state = get_quest_state(player)
    if state == "available":
        set_quest_state(player, "active")
        maybe_set_quest_ready(player)
        return QuestResult(changed=True)
    if state == "ready":
        if not has_item(player, QUEST_ITEM, QUEST_AMOUNT):
            return QuestResult(changed=False)
        new_total = remove_item(player, QUEST_ITEM, QUEST_AMOUNT)
        result = QuestResult(changed=True)
        if new_total is not None:
            result.item_deltas.append(ItemDelta(item=QUEST_ITEM, delta=-QUEST_AMOUNT, total=new_total))
        set_quest_state(player, "done")
        return result
    return QuestResult(changed=False)
