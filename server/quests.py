#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Orchestrate quest state transitions for the server.

This module owns server-side quest evaluation and delta generation.
It does not perform networking or persist state to disk.
It is called by server orchestration when quest-relevant events occur.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from core import quests as core_quests
from core.state import PlayerState
from server import delta as delta_proto
from server.definitions import Definitions


@dataclass
class QuestUpdate:
    """Container for quest-related delta and chat outputs.

    This is a stateless result bundle created per quest evaluation.
    It is consumed by server orchestration to emit deltas and logs.
    """
    broadcast: List[Dict[str, object]] = field(default_factory=list)
    direct: List[Dict[str, object]] = field(default_factory=list)
    events: List[str] = field(default_factory=list)


@dataclass
class QuestService:
    """Quest evaluation service bound to server definitions.

    This is stateful with cached quest chaining data for a server run.
    It is created at server startup and reused for all sessions.
    """
    definitions: Definitions
    quest_prev: Dict[int, int] = field(init=False)
    start_quest_id: Optional[int] = field(init=False)

    def __post_init__(self) -> None:
        """Initialize quest chain lookup tables after construction."""
        self.quest_prev = self._build_quest_prev_map()
        self.start_quest_id = self._find_start_quest_id()

    def initial_quests(self) -> Dict[int, str]:
        """Return initial quest state mapping for new players."""
        return {self.start_quest_id: "available"} if self.start_quest_id else {}

    def primary_quest(self, player: PlayerState) -> tuple[Optional[int], str]:
        """Return the highest-priority quest id and its state for a player."""
        for state in ("active", "ready", "available"):
            candidates = [qid for qid, qstate in player.quests.items() if qstate == state]
            if candidates:
                quest_id = min(candidates)
                return quest_id, core_quests.get_quest_state(player, quest_id)
        return None, "available"

    def active_quest_id(self, player: PlayerState) -> Optional[int]:
        """Return the active/ready quest id with smallest numeric id."""
        active_ids = [qid for qid, state in player.quests.items() if state in {"active", "ready"}]
        return min(active_ids) if active_ids else None

    def snapshot_deltas(self, player_id: int, player: PlayerState) -> List[Dict[str, object]]:
        """Build quest-related deltas for a full snapshot.

        Inputs: player_id (int), player (PlayerState).
        Outputs: list of delta ops.
        Side effects: none.
        """
        quest_id, quest_state = self.primary_quest(player)
        changes: List[Dict[str, object]] = []
        for qid in sorted(player.quests):
            if qid == quest_id:
                continue
            changes.append(delta_proto.op_quest_set(player_id, qid, player.quests[qid]))
        if quest_id is not None:
            changes.append(delta_proto.op_quest_set(player_id, quest_id, quest_state))
        return changes

    def adjacent_npc(self, player: PlayerState) -> Optional[Dict[str, object]]:
        """Return the NPC definition adjacent to the player, if any."""
        for npc_id in sorted(self.definitions.npcs):
            npc = self.definitions.npcs[npc_id]
            try:
                nx = int(npc.get("x", -1))
                ny = int(npc.get("y", -1))
            except (TypeError, ValueError):
                continue
            if abs(player.x - nx) + abs(player.y - ny) <= 1:
                return npc
        return None

    def aggregate_chest_counts(self, inventories: Iterable[Dict[int, int]]) -> Dict[int, int]:
        """Aggregate item counts across all chest inventories."""
        counts: Dict[int, int] = {}
        for chest in inventories:
            for item_id, amount in chest.items():
                counts[item_id] = counts.get(item_id, 0) + int(amount)
        return counts

    def on_action_complete(
        self,
        player_id: int,
        player: PlayerState,
        action_name: str,
        chest_counts: Dict[int, int],
    ) -> QuestUpdate:
        """Evaluate quest readiness after an action completes.

        Inputs: player_id, player, action_name, chest_counts.
        Outputs: QuestUpdate with any deltas and logs.
        Side effects: may mutate player quest state.
        """
        update = QuestUpdate()
        quest_id = self.active_quest_id(player)
        if quest_id:
            quest_def = self.definitions.quests.get(quest_id, {})
            if core_quests.maybe_set_quest_ready(
                player,
                quest_id,
                quest_def,
                chest_counts,
                action_name=action_name,
            ):
                update.events.append(f"[EVENT] {player.name} quest ready")
                update.broadcast.append(
                    delta_proto.op_quest_set(
                        player_id,
                        quest_id,
                        core_quests.get_quest_state(player, quest_id),
                    )
                )
        return update

    def on_chest_update(
        self,
        player_id: int,
        player: PlayerState,
        chest_counts: Dict[int, int],
    ) -> QuestUpdate:
        """Evaluate quest readiness after a chest inventory changes.

        Inputs: player_id, player, chest_counts.
        Outputs: QuestUpdate with any deltas.
        Side effects: may mutate player quest state.
        """
        update = QuestUpdate()
        quest_id = self.active_quest_id(player)
        if quest_id:
            quest_def = self.definitions.quests.get(quest_id, {})
            if core_quests.maybe_set_quest_ready(player, quest_id, quest_def, chest_counts):
                update.broadcast.append(
                    delta_proto.op_quest_set(
                        player_id,
                        quest_id,
                        core_quests.get_quest_state(player, quest_id),
                    )
                )
        return update

    def on_npc_interaction(
        self,
        player_id: int,
        player: PlayerState,
        npc: Dict[str, object],
        chest_counts: Dict[int, int],
    ) -> QuestUpdate:
        """Handle NPC interaction for quest accept/complete flow.

        Inputs: player_id, player, npc definition, chest_counts.
        Outputs: QuestUpdate with deltas and chat messages.
        Side effects: may mutate player quest state and inventory.
        """
        update = QuestUpdate()
        message = str(npc.get("message", "")).strip()
        npc_id = int(npc.get("id", 0))
        if npc_id == 8000 and core_quests.get_quest_state(player, 9001) == "done":
            message = "Great work! You should go talk to NPC2 on the other side."
        if npc_id == 8001 and core_quests.get_quest_state(player, 9002) == "done":
            message = "Well done! You have completed the game."
        if message:
            npc_name = str(npc.get("name", "NPC")).strip() or "NPC"
            update.direct.append(delta_proto.op_chat(npc_name, message))

        quests_list = npc.get("quests")
        if not isinstance(quests_list, list):
            quest_id = int(npc.get("quest", 0))
            quests_list = [quest_id] if quest_id else []

        for quest_id in quests_list:
            quest_id = int(quest_id)
            if quest_id <= 0 or quest_id not in self.definitions.quests:
                continue
            if not self._is_quest_unlocked(player, quest_id):
                continue
            quest_def = self.definitions.quests[quest_id]
            quest_text = self._quest_text(quest_def)
            state = core_quests.get_quest_state(player, quest_id)
            if state == "available":
                core_quests.set_quest_state(player, quest_id, "active")
                update.events.append(f"[EVENT] {player.name} accepted quest {quest_id}")
                update.broadcast.append(delta_proto.op_quest_set(player_id, quest_id, "active"))
                if quest_text:
                    update.direct.append(delta_proto.op_chat("SERVER", f"Quest accepted: {quest_text}"))
                if core_quests.maybe_set_quest_ready(player, quest_id, quest_def, chest_counts):
                    update.events.append(f"[EVENT] {player.name} quest ready")
                    update.broadcast.append(
                        delta_proto.op_quest_set(
                            player_id,
                            quest_id,
                            core_quests.get_quest_state(player, quest_id),
                        )
                    )
                break
            if state == "active":
                if core_quests.maybe_set_quest_ready(player, quest_id, quest_def, chest_counts):
                    update.events.append(f"[EVENT] {player.name} quest ready")
                    update.broadcast.append(
                        delta_proto.op_quest_set(
                            player_id,
                            quest_id,
                            core_quests.get_quest_state(player, quest_id),
                        )
                    )
                break
            if state == "ready":
                quest_result = core_quests.complete_quest(player, quest_id, quest_def, chest_counts)
                if quest_result.changed:
                    update.events.append(f"[EVENT] {player.name} completed quest {quest_id}")
                    if quest_text:
                        update.direct.append(delta_proto.op_chat("SERVER", f"Quest completed: {quest_text}"))
                    update.broadcast.append(
                        delta_proto.op_quest_set(
                            player_id,
                            quest_id,
                            core_quests.get_quest_state(player, quest_id),
                        )
                    )
                    for delta in quest_result.item_deltas:
                        if delta.delta > 0:
                            update.broadcast.append(delta_proto.op_inv_add(player_id, delta.item, delta.delta))
                        else:
                            update.broadcast.append(delta_proto.op_inv_del(player_id, delta.item, -delta.delta))
                    next_id = int(quest_def.get("next_quest_id", 0) or 0)
                    if next_id and next_id in self.definitions.quests:
                        core_quests.set_quest_state(player, next_id, "available")
                        update.broadcast.append(delta_proto.op_quest_set(player_id, next_id, "available"))
                        next_text = self._quest_text(self.definitions.quests[next_id])
                        if next_text:
                            update.direct.append(delta_proto.op_chat("SERVER", f"New quest: {next_text}"))
                break
        return update

    def _build_quest_prev_map(self) -> Dict[int, int]:
        """Build a reverse lookup for quest chaining (next -> previous)."""
        prev_map: Dict[int, int] = {}
        for quest_id, quest in self.definitions.quests.items():
            next_id = int(quest.get("next_quest_id", 0) or 0)
            if next_id:
                prev_map[next_id] = quest_id
        return prev_map

    def _find_start_quest_id(self) -> Optional[int]:
        """Find the first quest id in the chain, if any."""
        quest_ids = set(self.definitions.quests)
        chained = set(self.quest_prev)
        roots = sorted(quest_ids - chained)
        return roots[0] if roots else None

    def _is_quest_unlocked(self, player: PlayerState, quest_id: int) -> bool:
        """Return True if the quest is unlocked for the player."""
        prev_id = self.quest_prev.get(quest_id)
        if not prev_id:
            return True
        return core_quests.get_quest_state(player, prev_id) == "done"

    def _quest_text(self, quest_def: Dict[str, object]) -> str:
        """Return the display text for a quest definition."""
        text = quest_def.get("text") or quest_def.get("description") or quest_def.get("name") or ""
        return str(text).strip()
