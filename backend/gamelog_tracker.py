# -*- coding: utf-8 -*-
"""
gamelog_tracker.py — 增量唯讀追蹤本機《星際公民》Game.log 的即時裝備、武器槽位與事件流。
零額外檔案 I/O，與裝備追蹤在同一輪讀取內同步擷取繁中換裝／交戰事件佇列。
"""
import re
import time
from collections import deque
from pathlib import Path
from typing import Deque, Dict, List, Optional

from backend.game_config import inspect_game_telemetry_setup
from backend.zh_bridge import ZhBridge

ATT_RE = re.compile(
    r"<AttachmentReceived>.*?Attachment\[([^,]+),\s*([^,]+),\s*(\d+)\].*?Status\[([^\]]+)\].*?Port\[([^\]]+)\]"
)
EQUIP_RE = re.compile(r"<EquipItem>.*?Class\[([^\]]+)\].*?Port\[([^\]]+)\]")
STORE_RE = re.compile(r"<StoreItem>.*?store\s+'[^']+'\s+\[(\d+)\].*?Class\[([^\]]+)\]")
INV_MOVE_RE = re.compile(
    r"<Add Inventory Management Move>.*?Type\[([^\]]+)\].*?ItemClass\[([^\]]*)\].*?StoredEntity\[([^\]]*)\].*?LocallyDetached\[([^\]]+)\]"
)
DEATH_RE = re.compile(r"<Actor Death>\s+CActor::Kill:\s*'([^']+)'\s+\[\d+\]\s+.*?killed by\s+'([^']+)'")
VEH_DESTROY_RE = re.compile(r"<Vehicle Destruction>.*?CVehicle::OnAdvanceDestroyLevel:.*?Vehicle\s+'([^']+)'")

_SUB_ATTACH_PORTS = {
    "magazine_attach",
    "barrel_attach",
    "underbarrel_attach",
    "optics_attach",
    "module_attach",
    "canister_attach",
    "battery_attach",
}

_TRACKED_PORTS = {
    "weapon_attach_hand_right",
    "wep_stocked_1",
    "wep_stocked_2",
    "wep_stocked_3",
    "wep_stocked_4",
    "wep_primary",
    "wep_secondary",
    "wep_sidearm",
    "utility_attach_1",
    "utility_attach_2",
    "utility_attach_3",
    "gadget_attach",
    "mining_gadget_attach",
    "Armor_Helmet",
    "Armor_Undersuit",
    "Armor_Torso",
    "Armor_Arms",
    "Armor_Legs",
    "backpack",
}


class GameLogLoadoutTracker:
    """低負擔增量讀取 Game.log，維護玩家即時穿戴裝備與近期繁中事件佇列。"""

    def __init__(self, zh_bridge: ZhBridge, log_path: Optional[Path] = None):
        self.zh_bridge = zh_bridge
        self._explicit_path = log_path
        self.log_path: Optional[Path] = log_path
        self.offset: int = 0
        self.entities: Dict[str, dict] = {}
        self.ports: Dict[str, dict] = {}
        self._last_poll_ts: float = 0.0
        self._cached_payload: Optional[dict] = None
        self._pending_events: Deque[dict] = deque(maxlen=40)
        self._last_event_ts: Dict[str, float] = {}

    def _queue_event(
        self,
        category: str,
        text: str,
        level: str = "info",
        dedup_key: str = "",
        extra: Optional[dict] = None,
    ) -> None:
        now = time.time()
        key = dedup_key or f"{category}:{text}"
        if (now - self._last_event_ts.get(key, 0.0)) < 2.5:
            return
        self._last_event_ts[key] = now
        ev = {"category": category, "text": text, "level": level}
        if isinstance(extra, dict):
            ev.update(extra)
        self._pending_events.append(ev)

    def drain_events(self) -> List[dict]:
        """取出並清空待處理的 Game.log 繁中事件佇列。"""
        if not self._pending_events:
            return []
        out = list(self._pending_events)
        self._pending_events.clear()
        return out

    def set_game_root(self, game_root: str) -> None:
        """手動設定《星際公民》頻道目錄以追蹤對應的 Game.log。"""
        root_str = (game_root or "").strip()
        if not root_str:
            return
        cand = Path(root_str) / "Game.log"
        if cand != self.log_path:
            self.log_path = cand if cand.is_file() else None
            self._offset = 0
            self._partial = ""

    def _resolve_log_path(self) -> Optional[Path]:
        if self._explicit_path is not None:
            return self._explicit_path if self._explicit_path.is_file() else None
        if self.log_path and self.log_path.is_file():
            return self.log_path
        setup = inspect_game_telemetry_setup()
        root = setup.get("game_root")
        if root:
            cand = Path(root) / "Game.log"
            if cand.is_file():
                self.log_path = cand
                return cand
        return None

    def _item_obj(self, cls: Optional[str]) -> Optional[dict]:
        if not cls:
            return None
        res = self.zh_bridge.resolve_item_class(cls)
        return {"class_name": cls, "name_zh": res["zh"], "name_en": res["en"]}

    def clear_hand(self) -> None:
        """立即清空雙手手持狀態。"""
        self.ports.pop("weapon_attach_hand_right", None)
        self.ports.pop("weapon_attach_hand_left", None)
        self._cached_payload = None

    def _clear_hand_if_matching(self, cls_name: str = "", ent_id: str = "") -> None:
        hand = self.ports.get("weapon_attach_hand_right")
        if not hand:
            return
        h_ent = hand.get("entity_id", "")
        h_cls = hand.get("class_name", "")
        if (ent_id and h_ent == ent_id) or (cls_name and h_cls == cls_name and (not ent_id or not h_ent)):
            self.ports.pop("weapon_attach_hand_right", None)

    def _absorb_lines(self, text: str, emit_events: bool = True) -> None:
        for ln in text.splitlines():
            if emit_events and "<Actor Death>" in ln:
                md = DEATH_RE.search(ln)
                if md:
                    victim = md.group(1).strip()
                    killer = md.group(2).strip()
                    self._queue_event(
                        "交戰",
                        f"陣亡紀錄：{victim}（擊倒者：{killer}）",
                        "danger",
                        extra={"kind": "actor_death", "victim": victim, "killer": killer},
                    )
                else:
                    self._queue_event("交戰", "偵測到目標陣亡紀錄", "danger")
                continue

            if emit_events and "<Vehicle Destruction>" in ln:
                mv = VEH_DESTROY_RE.search(ln)
                if mv:
                    veh = mv.group(1).strip()
                    self._queue_event("交戰", f"載具摧毀紀錄：{veh}", "warning")
                else:
                    self._queue_event("交戰", "偵測到載具摧毀紀錄", "warning")
                continue

            if "<EquipItem>" in ln:
                m_eq = EQUIP_RE.search(ln)
                if m_eq:
                    cls_name = m_eq.group(1).strip()
                    leaf_port = m_eq.group(2).strip().split(":")[-1]
                    if cls_name and cls_name != "Default":
                        if leaf_port in _TRACKED_PORTS:
                            self.ports[leaf_port] = {"entity_id": "", "class_name": cls_name, "port": leaf_port}
                            if leaf_port != "weapon_attach_hand_right" and leaf_port not in _SUB_ATTACH_PORTS:
                                self._clear_hand_if_matching(cls_name=cls_name)
                            if emit_events:
                                zh_name = self.zh_bridge.resolve_item_class(cls_name)["zh"]
                                self._queue_event("裝備", f"裝備 {zh_name}", "info", dedup_key=f"eq:{cls_name}")
                        elif leaf_port == "helmethook_attach" and "helmet" in cls_name.lower():
                            if not self.ports.get("Armor_Helmet"):
                                self.ports["Armor_Helmet"] = {"entity_id": "", "class_name": cls_name, "port": "Armor_Helmet"}
                continue

            if "<StoreItem>" in ln:
                m_st = STORE_RE.search(ln)
                if m_st:
                    ent_id = m_st.group(1).strip()
                    cls_name = m_st.group(2).strip()
                    prev = self.entities.pop(ent_id, None)
                    if prev:
                        old_port = prev.get("port")
                        if old_port and self.ports.get(old_port, {}).get("entity_id") == ent_id:
                            self.ports.pop(old_port, None)
                    for p_key in list(self.ports.keys()):
                        rec = self.ports[p_key]
                        if rec.get("class_name") == cls_name and rec.get("entity_id") in ("", ent_id):
                            self.ports.pop(p_key, None)
                    self._clear_hand_if_matching(cls_name=cls_name, ent_id=ent_id)
                continue

            if "<Add Inventory Management Move>" in ln:
                m_mv = INV_MOVE_RE.search(ln)
                if m_mv:
                    mv_type = m_mv.group(1).strip()
                    cls_name = m_mv.group(2).strip()
                    stored_ent = m_mv.group(3).strip()
                    locally_det = m_mv.group(4).strip().lower()
                    if mv_type in ("Drop", "Store") or locally_det == "yes":
                        ent_id = ""
                        if stored_ent and stored_ent != "NULL":
                            m_eid = re.search(r"_(\d+)$", stored_ent)
                            if m_eid:
                                ent_id = m_eid.group(1)
                        if ent_id:
                            prev = self.entities.pop(ent_id, None)
                            if prev:
                                old_port = prev.get("port")
                                if old_port and self.ports.get(old_port, {}).get("entity_id") == ent_id:
                                    self.ports.pop(old_port, None)
                        self._clear_hand_if_matching(cls_name=cls_name, ent_id=ent_id)
                continue

            if "<AttachmentReceived>" not in ln:
                continue
            m = ATT_RE.search(ln)
            if not m:
                continue
            att_name = m.group(1).strip()
            cls_name = m.group(2).strip()
            ent_id = m.group(3).strip()
            status = m.group(4).strip().lower()
            port = m.group(5).strip()

            if status == "local" or cls_name == "Default" or att_name.startswith("Inventory_LocalAttach_Item"):
                continue

            if port == "Body_ItemPort":
                self.ports.clear()
                self.entities.clear()
                continue

            prev = self.entities.get(ent_id)
            if prev and prev.get("port") != port:
                old_port = prev.get("port")
                if old_port and self.ports.get(old_port, {}).get("entity_id") == ent_id:
                    self.ports.pop(old_port, None)

            if port != "weapon_attach_hand_right" and port not in _SUB_ATTACH_PORTS:
                self._clear_hand_if_matching(cls_name=cls_name, ent_id=ent_id)

            rec = {"entity_id": ent_id, "class_name": cls_name, "port": port}
            self.entities[ent_id] = rec
            self.ports[port] = rec

    def _build_payload(self) -> dict:
        def pick(*port_names: str) -> Optional[dict]:
            for pn in port_names:
                rec = self.ports.get(pn)
                if rec:
                    return self._item_obj(rec["class_name"])
            return None

        return {
            "in_hand": pick("weapon_attach_hand_right"),
            "primary": pick("wep_stocked_1", "wep_stocked_3", "wep_primary"),
            "secondary": pick("wep_stocked_2", "wep_stocked_4", "wep_secondary"),
            "sidearm": pick("wep_sidearm"),
            "utility_1": pick("utility_attach_1"),
            "utility_2": pick("utility_attach_2", "utility_attach_3", "gadget_attach", "mining_gadget_attach"),
            "armor": {
                "helmet": pick("Armor_Helmet"),
                "undersuit": pick("Armor_Undersuit"),
                "core": pick("Armor_Torso"),
                "arms": pick("Armor_Arms"),
                "legs": pick("Armor_Legs"),
                "backpack": pick("backpack"),
            },
        }

    def poll(self, now_ts: Optional[float] = None) -> dict:
        now = now_ts if now_ts is not None else time.time()
        if self._cached_payload is not None and (now - self._last_poll_ts) < 0.15:
            return self._cached_payload
        self._last_poll_ts = now

        lp = self._resolve_log_path()
        if lp is None:
            self._cached_payload = self._build_payload()
            return self._cached_payload

        try:
            sz = lp.stat().st_size
            first_read = self.offset == 0
            if sz < self.offset:
                self.offset = 0
                self.entities.clear()
                self.ports.clear()
                first_read = True
            if sz > self.offset:
                with open(lp, "rb") as f:
                    f.seek(self.offset)
                    chunk = f.read(sz - self.offset)
                self.offset = sz
                self._absorb_lines(chunk.decode("utf-8", errors="ignore"), emit_events=not first_read)
        except Exception:
            pass

        self._cached_payload = self._build_payload()
        return self._cached_payload
