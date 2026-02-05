"""Standalone terminal quest editor for quests and NPCs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DATA_DIR = Path("data")
QUESTS_PATH = DATA_DIR / "quests.json"
NPCS_PATH = DATA_DIR / "npcs.json"
ITEMS_PATH = DATA_DIR / "items.json"


def _read_json(path: Path) -> Dict[str, object]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, payload: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)


def _coerce_int(value: object, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _load_items() -> Dict[int, Dict[str, object]]:
    data = _read_json(ITEMS_PATH)
    items = data.get("items")
    if not isinstance(items, list):
        return {}
    result: Dict[int, Dict[str, object]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        item_id = _coerce_int(item.get("id"))
        if item_id <= 0:
            continue
        result[item_id] = dict(item)
    return result


def _load_quests() -> Dict[int, Dict[str, object]]:
    data = _read_json(QUESTS_PATH)
    quests = data.get("quests")
    if not isinstance(quests, list):
        return {}
    result: Dict[int, Dict[str, object]] = {}
    for quest in quests:
        if not isinstance(quest, dict):
            continue
        quest_id = _coerce_int(quest.get("id"))
        if quest_id <= 0:
            continue
        if "text" not in quest:
            text = str(quest.get("description") or quest.get("name") or "")
            quest["text"] = text
        if "requirements" not in quest:
            req = quest.get("requirements")
            if isinstance(req, dict) and "item" in req:
                item_id = _coerce_int(req.get("item"))
                amount = _coerce_int(req.get("amount"), 1)
                quest["requirements"] = {"items": {str(item_id): amount}} if item_id > 0 else {}
            else:
                quest["requirements"] = {}
        if "rewards" not in quest:
            quest["rewards"] = {"xp": 0, "gp": 0}
        result[quest_id] = {
            "id": quest_id,
            "text": str(quest.get("text", "")),
            "requirements": quest.get("requirements", {}),
            "rewards": quest.get("rewards", {}),
        }
    return result


def _load_npcs() -> Dict[int, Dict[str, object]]:
    data = _read_json(NPCS_PATH)
    npcs = data.get("npcs")
    if not isinstance(npcs, list):
        return {}
    result: Dict[int, Dict[str, object]] = {}
    for npc in npcs:
        if not isinstance(npc, dict):
            continue
        npc_id = _coerce_int(npc.get("id"))
        if npc_id <= 0:
            continue
        quests = npc.get("quests")
        if not isinstance(quests, list):
            quest_id = _coerce_int(npc.get("quest"))
            quests = [quest_id] if quest_id > 0 else []
        result[npc_id] = {
            "id": npc_id,
            "name": str(npc.get("name", "")),
            "quests": [q for q in (_coerce_int(q) for q in quests) if q > 0],
        }
    return result


def _serialize_quests(quests: Dict[int, Dict[str, object]]) -> Dict[str, object]:
    ordered = [quests[qid] for qid in sorted(quests)]
    return {"quests": ordered}


def _serialize_npcs(npcs: Dict[int, Dict[str, object]]) -> Dict[str, object]:
    ordered = [npcs[nid] for nid in sorted(npcs)]
    return {"npcs": ordered}


def _validate(
    quests: Dict[int, Dict[str, object]],
    npcs: Dict[int, Dict[str, object]],
    items: Dict[int, Dict[str, object]],
) -> List[str]:
    errors: List[str] = []
    quest_ids = set(quests)
    npc_ids = set(npcs)
    item_ids = set(items)
    for quest_id, quest in quests.items():
        req = quest.get("requirements") if isinstance(quest.get("requirements"), dict) else {}
        items_req = req.get("items") if isinstance(req.get("items"), dict) else {}
        for item_id in items_req:
            iid = _coerce_int(item_id)
            if iid not in item_ids:
                errors.append(f"Quest {quest_id} references missing item {iid}")
    for npc_id, npc in npcs.items():
        quests_list = npc.get("quests") if isinstance(npc.get("quests"), list) else []
        for quest_id in quests_list:
            qid = _coerce_int(quest_id)
            if qid not in quest_ids:
                errors.append(f"NPC {npc_id} references missing quest {qid}")
    for quest_id, quest in quests.items():
        text = str(quest.get("text", "")).strip()
        if not text:
            errors.append(f"Quest {quest_id} has empty text")
        rewards = quest.get("rewards") if isinstance(quest.get("rewards"), dict) else {}
        xp = _coerce_int(rewards.get("xp"))
        gp = _coerce_int(rewards.get("gp"))
        if xp < 0 or gp < 0:
            errors.append(f"Quest {quest_id} has negative rewards")
    for npc_id, npc in npcs.items():
        name = str(npc.get("name", "")).strip()
        if not name:
            errors.append(f"NPC {npc_id} has empty name")
    if len(npcs) != len(npc_ids):
        errors.append("Duplicate NPC IDs detected")
    if len(quests) != len(quest_ids):
        errors.append("Duplicate quest IDs detected")
    return errors


def _prompt_int(prompt: str, default: Optional[int] = None) -> Optional[int]:
    raw = input(prompt).strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return None


def _prompt_text(prompt: str, default: str = "") -> str:
    raw = input(prompt).rstrip("\n")
    return raw if raw else default


def _pick_quest(quests: Dict[int, Dict[str, object]]) -> Optional[int]:
    if not quests:
        print("No quests available.")
        return None
    print("Quest IDs:", ", ".join(str(qid) for qid in sorted(quests)))
    return _prompt_int("Quest ID: ")


def _pick_npc(npcs: Dict[int, Dict[str, object]]) -> Optional[int]:
    if not npcs:
        print("No NPCs available.")
        return None
    print("NPC IDs:", ", ".join(str(nid) for nid in sorted(npcs)))
    return _prompt_int("NPC ID: ")


def _show_quest(
    quest: Dict[str, object],
    quests: Dict[int, Dict[str, object]],
    npcs: Dict[int, Dict[str, object]],
    items: Dict[int, Dict[str, object]],
) -> None:
    quest_id = int(quest.get("id", 0))
    text = str(quest.get("text", ""))
    req = quest.get("requirements") if isinstance(quest.get("requirements"), dict) else {}
    items_req = req.get("items") if isinstance(req.get("items"), dict) else {}
    rewards = quest.get("rewards") if isinstance(quest.get("rewards"), dict) else {}
    linked_npcs = [npc_id for npc_id, npc in npcs.items() if quest_id in npc.get("quests", [])]
    print("\nQUEST EDITOR\n")
    print(f"Quest ID:        {quest_id}")
    print(f"Quest Text:      {text}")
    print("\nRequirements:")
    if items_req:
        for item_id, count in items_req.items():
            iid = _coerce_int(item_id)
            name = str(items.get(iid, {}).get("name", "unknown"))
            print(f"  Item {iid} ({name}): {count}")
    else:
        print("  (none)")
    print("\nRewards:")
    print(f"  XP: {int(rewards.get('xp', 0))}")
    print(f"  GP: {int(rewards.get('gp', 0))}")
    print("\nLinked NPCs:")
    if linked_npcs:
        for npc_id in sorted(linked_npcs):
            name = str(npcs.get(npc_id, {}).get("name", ""))
            print(f"  {npc_id} ({name})")
    else:
        print("  (none)")
    print("\nCommands:")
    print("[S] Save   [V] Validate   [N] New Quest   [A] Attach NPC   [D] Detach NPC   [Q] Quit")
    print("[E] Edit Text   [R] Edit Requirements   [W] Edit Rewards   [P] Pick Quest   [C] New NPC")


def _ensure_quest(quests: Dict[int, Dict[str, object]], quest_id: int) -> Dict[str, object]:
    if quest_id not in quests:
        quests[quest_id] = {
            "id": quest_id,
            "text": "",
            "requirements": {},
            "rewards": {"xp": 0, "gp": 0},
        }
    return quests[quest_id]


def _edit_requirements(quest: Dict[str, object]) -> None:
    req = quest.get("requirements")
    if not isinstance(req, dict):
        req = {}
    items_req = req.get("items")
    if not isinstance(items_req, dict):
        items_req = {}
    print("Enter item ID (blank to stop).")
    while True:
        item_id = _prompt_int("Item ID: ")
        if item_id is None:
            break
        if item_id <= 0:
            continue
        count = _prompt_int("Count: ", 1)
        if count is None or count <= 0:
            items_req.pop(str(item_id), None)
        else:
            items_req[str(item_id)] = int(count)
    if items_req:
        req["items"] = items_req
        quest["requirements"] = req
    else:
        quest["requirements"] = {}


def _edit_rewards(quest: Dict[str, object]) -> None:
    rewards = quest.get("rewards")
    if not isinstance(rewards, dict):
        rewards = {"xp": 0, "gp": 0}
    xp = _prompt_int(f"XP ({rewards.get('xp', 0)}): ", _coerce_int(rewards.get("xp")))
    gp = _prompt_int(f"GP ({rewards.get('gp', 0)}): ", _coerce_int(rewards.get("gp")))
    rewards["xp"] = max(0, xp or 0)
    rewards["gp"] = max(0, gp or 0)
    quest["rewards"] = rewards


def _attach_npc(quest_id: int, npcs: Dict[int, Dict[str, object]]) -> None:
    npc_id = _prompt_int("Attach to NPC ID (blank to list): ")
    if npc_id is None:
        npc_id = _pick_npc(npcs)
    if npc_id is None:
        return
    npc = npcs.get(npc_id)
    if not npc:
        name = _prompt_text("NPC name: ")
        npc = {"id": npc_id, "name": name, "quests": []}
        npcs[npc_id] = npc
    quests_list = npc.get("quests")
    if not isinstance(quests_list, list):
        quests_list = []
    if quest_id not in quests_list:
        quests_list.append(quest_id)
    npc["quests"] = quests_list


def _detach_npc(quest_id: int, npcs: Dict[int, Dict[str, object]]) -> None:
    linked = [nid for nid, npc in npcs.items() if quest_id in npc.get("quests", [])]
    if not linked:
        print("No linked NPCs.")
        return
    print("Linked NPCs:", ", ".join(str(nid) for nid in linked))
    npc_id = _prompt_int("Detach from NPC ID: ")
    if npc_id is None:
        return
    npc = npcs.get(npc_id)
    if not npc:
        return
    quests_list = npc.get("quests")
    if isinstance(quests_list, list) and quest_id in quests_list:
        quests_list.remove(quest_id)
        npc["quests"] = quests_list


def _create_npc(npcs: Dict[int, Dict[str, object]]) -> None:
    npc_id = _prompt_int("New NPC ID: ")
    if npc_id is None or npc_id <= 0:
        return
    if npc_id in npcs:
        print("NPC ID already exists.")
        return
    name = _prompt_text("NPC name: ")
    npcs[npc_id] = {"id": npc_id, "name": name, "quests": []}


def main() -> None:
    items = _load_items()
    quests = _load_quests()
    npcs = _load_npcs()

    current_id = next(iter(sorted(quests))) if quests else None
    if current_id is None:
        new_id = _prompt_int("New quest ID: ")
        if new_id is None or new_id <= 0:
            print("Quest ID required.")
            return
        current_id = new_id
        _ensure_quest(quests, current_id)

    while True:
        quest = _ensure_quest(quests, int(current_id))
        _show_quest(quest, quests, npcs, items)
        cmd = input("> ").strip().lower()
        if not cmd:
            continue
        if cmd == "q":
            return
        if cmd == "s":
            errors = _validate(quests, npcs, items)
            if errors:
                print("Validation failed:")
                for err in errors:
                    print(f"- {err}")
                continue
            _write_json(QUESTS_PATH, _serialize_quests(quests))
            _write_json(NPCS_PATH, _serialize_npcs(npcs))
            print("Saved.")
            continue
        if cmd == "v":
            errors = _validate(quests, npcs, items)
            if errors:
                print("Validation failed:")
                for err in errors:
                    print(f"- {err}")
            else:
                print("Validation OK.")
            continue
        if cmd == "n":
            new_id = _prompt_int("New quest ID: ")
            if new_id is None or new_id <= 0:
                continue
            if new_id in quests:
                print("Quest ID already exists.")
                continue
            current_id = new_id
            _ensure_quest(quests, current_id)
            continue
        if cmd == "p":
            picked = _pick_quest(quests)
            if picked and picked in quests:
                current_id = picked
            continue
        if cmd == "e":
            quest["text"] = _prompt_text("Quest text: ", str(quest.get("text", "")))
            continue
        if cmd == "r":
            _edit_requirements(quest)
            continue
        if cmd == "w":
            _edit_rewards(quest)
            continue
        if cmd == "a":
            _attach_npc(int(current_id), npcs)
            continue
        if cmd == "d":
            _detach_npc(int(current_id), npcs)
            continue
        if cmd == "c":
            _create_npc(npcs)
            continue


if __name__ == "__main__":
    main()
