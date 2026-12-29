# -*- coding: utf-8 -*-
"""
session_tracker.py — 純記憶體航程統計、著陸評等與即時事件流引擎。
完全不進行磁碟 I/O，不修改遊戲檔案，專為 21:9 桌機第二螢幕純顯示版提供衍生監控指標。
"""
import time
from collections import deque
from typing import Deque, Dict, List, Optional

MAX_TICKER_EVENTS = 60
MAX_TIMELINE_EVENTS = 120
ALERT_STATES = {"minor_flashing", "minor_on", "major_flashing", "major_on"}
INTOX_ZH = ("清醒", "輕微", "中毒", "過量")


def classify_landing(vertical_speed_abs: float) -> dict:
    """依據觸地瞬間垂直下降速率 (m/s) 判定繁體中文著陸評等。"""
    v = round(max(0.0, float(vertical_speed_abs)), 2)
    if v < 0.8:
        return {"grade_code": "butter", "grade_zh": "絲滑著陸", "stars": 5, "vspeed_mps": v}
    if v < 2.0:
        return {"grade_code": "smooth", "grade_zh": "平穩著陸", "stars": 4, "vspeed_mps": v}
    if v < 4.5:
        return {"grade_code": "firm", "grade_zh": "重著陸", "stars": 3, "vspeed_mps": v}
    return {"grade_code": "hard", "grade_zh": "硬著陸", "stars": 2, "vspeed_mps": v}


def _fmt_duration(seconds: float) -> str:
    sec = max(0, int(seconds))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _now_hhmmss(ts: Optional[float] = None) -> str:
    return time.strftime("%H:%M:%S", time.localtime(ts if ts is not None else time.time()))


class SessionAnalyticsTracker:
    """追蹤本趟航程統計、著陸評等與最新繁中即時事件跑馬燈。"""

    def __init__(self) -> None:
        self._event_seq: int = 0
        self.ticker_events: Deque[dict] = deque(maxlen=MAX_TICKER_EVENTS)
        self.timeline_events: Deque[dict] = deque(maxlen=MAX_TIMELINE_EVENTS)
        self.reset()

    def reset(self) -> None:
        self._last_ts: Optional[float] = None
        self.flight_seconds: float = 0.0
        self.top_speed_mps: float = 0.0
        self.peak_g: float = 0.0
        self.landings: int = 0
        self.takeoffs: int = 0
        self.hits_taken: int = 0
        self.missile_locks: int = 0
        self.decoy_used: int = 0
        self.noise_used: int = 0
        self.quantum_jumps: int = 0
        self.kills: int = 0
        self.contracts_completed: int = 0
        self.uec_start: Optional[int] = None
        self.uec_delta: int = 0
        self.landing_seq: int = 0
        self.last_landing: Optional[dict] = None
        self.best_landing: Optional[dict] = None

        self._prev_landed: Optional[bool] = None
        self._airborne_sec: float = 0.0
        self._airborne_alt_seen: bool = False
        self._recent_vspeeds: Deque[tuple[float, float]] = deque(maxlen=20)
        self._prev_hit_active: bool = False
        self._prev_misl_active: bool = False
        self._prev_qt_state: Optional[int] = None
        self._prev_ship_class: str = ""
        self._prev_decoy: Optional[int] = None
        self._prev_noise: Optional[int] = None
        self._prev_loc_key: str = ""
        self._prev_armistice: Optional[bool] = None
        self._prev_event_sig: str = ""
        self._prev_contract_sig: str = ""
        self._prev_contract_done: bool = False
        self._prev_locomotion: str = ""
        self._prev_crime: Optional[int] = None
        self._prev_uec: Optional[int] = None
        self._prev_downed: bool = False
        self._prev_hp_low: bool = False
        self._prev_ox_low: bool = False
        self._prev_hunger_low: bool = False
        self._prev_thirst_low: bool = False
        self._prev_breath_ok: Optional[bool] = None
        self._prev_env_temp_flag: str = ""
        self._prev_rad_high: bool = False
        self._prev_intox_lv: Optional[int] = None
        self.ticker_events.clear()
        self.timeline_events.clear()

    def _push_timeline(self, kind: str, label: str, ts: Optional[float] = None) -> None:
        t = ts if ts is not None else time.time()
        self.timeline_events.append({
            "ts_ms": int(t * 1000),
            "kind": kind,  # hit | missile | kill | landing | quantum
            "label": label,
        })

    def push_event(self, category: str, text: str, level: str = "info", ts: Optional[float] = None) -> dict:
        if not text:
            return {}
        t = ts if ts is not None else time.time()
        self._event_seq += 1
        ev = {
            "id": self._event_seq,
            "ts_ms": int(t * 1000),
            "time_str": _now_hhmmss(t),
            "category": category,
            "text": text,
            "level": level,
        }
        self.ticker_events.appendleft(ev)
        return ev

    def seed_demo_data(self) -> None:
        """預置示範著陸評等與繁中事件流，讓離線模擬模式一啟動就能檢視完整介面。"""
        self.reset()
        demo_l = classify_landing(0.42)
        demo_l["time_str"] = _now_hhmmss()
        self.last_landing = demo_l
        self.best_landing = dict(demo_l)
        self.landings = 4
        self.takeoffs = 4
        self.flight_seconds = 2725.0
        self.top_speed_mps = 1184.0
        self.peak_g = 7.4
        self.hits_taken = 6
        self.missile_locks = 2
        self.decoy_used = 8
        self.noise_used = 1
        self.quantum_jumps = 3
        self.kills = 7
        self.contracts_completed = 2
        self.uec_start = 626525603
        self.uec_delta = 485000
        self.landing_seq = 1
        now = time.time()
        self.push_event("系統", "遙測監控就緒，離線模擬預覽已啟動", "info", now - 480)
        self.push_event("航行", "進入 尼克斯星系 › 列夫斯基", "info", now - 420)
        self.push_event("裝備", "裝備 裁決 輕機槍", "info", now - 360)
        self.push_event("裝備", "穿戴 ADP 重型胸甲", "info", now - 335)
        self.push_event("狀態", "行動切換：步行 → 太空漫步 (EVA)", "info", now - 300)
        self.push_event("環境", "進入極寒環境（-68.4°C）", "warning", now - 270)
        self.push_event("交戰", "陣亡紀錄：Pirate_01（擊倒者：Pilot_TW）", "danger", now - 260)
        self.push_event("財務", "aUEC 入帳 +45,000", "success", now - 250)
        self.push_event("區域", "進入安全區", "success", now - 240)
        self.push_event("著陸", "絲滑著陸（0.42 m/s）— 刷新本趟最佳紀錄", "success", now - 45)
        self._push_timeline("quantum", "量子躍遷 → 尼克斯一號", now - 480)
        self._push_timeline("missile", "偵測到飛彈鎖定", now - 330)
        self._push_timeline("hit", "艦體受到攻擊", now - 315)
        self._push_timeline("kill", "擊殺目標 Pirate_01", now - 260)
        self._push_timeline("quantum", "量子躍遷 → 列夫斯基", now - 150)
        self._push_timeline("landing", "絲滑著陸 0.42 m/s", now - 45)

    def process_snapshot(self, snap: dict, log_events: Optional[List[dict]] = None, now_ts: Optional[float] = None) -> dict:
        ts = now_ts if now_ts is not None else time.time()
        dt = 0.0
        if self._last_ts is not None:
            dt = max(0.0, min(ts - self._last_ts, 2.0))
        self._last_ts = ts

        actor = snap.get("actor") or {}
        actor_state = actor.get("state") or {}
        loc = actor_state.get("location") or {}
        vehicle = snap.get("vehicle") or {}
        flight = vehicle.get("flight") or {}
        f_state = flight.get("state") or {}
        inst = flight.get("instruments") or {}
        ann = vehicle.get("annunciators") or {}
        qt = vehicle.get("quantum_travel") or {}
        weapons = snap.get("weapons") or {}

        # 地點與安全區變化事件（相容 path_display 與 hierarchy 陣列）
        loc_display = loc.get("path_display") or ""
        if not loc_display and isinstance(loc.get("hierarchy"), list):
            loc_display = " › ".join(str(h.get("zh") or h.get("en") or "") for h in loc["hierarchy"] if isinstance(h, dict) and (h.get("zh") or h.get("en")))
        if loc_display and loc_display != self._prev_loc_key:
            if self._prev_loc_key != "":
                self.push_event("航行", f"進入 {loc_display}", "info", ts)
            else:
                self.push_event("航行", f"目前位置：{loc_display}", "info", ts)
            self._prev_loc_key = loc_display

        if "armistice_zone" in loc and loc.get("armistice_zone") is not None:
            arm = bool(loc.get("armistice_zone"))
            if self._prev_armistice is not None and arm != self._prev_armistice:
                if arm:
                    self.push_event("區域", "進入安全區（武器鎖定）", "success", ts)
                else:
                    self.push_event("區域", "離開安全區・自由交戰", "warning", ts)
            self._prev_armistice = arm

        # 載具與飛行數據
        ship_cls = str(vehicle.get("class_name") or "").strip()
        ship_name = str(vehicle.get("name_zh") or ship_cls).strip()
        if ship_cls and ship_cls != self._prev_ship_class:
            if self._prev_ship_class != "":
                self.push_event("艦船", f"切換艦船：{ship_name}", "info", ts)
            else:
                self.push_event("艦船", f"登艦 {ship_name}", "info", ts)
            self._prev_ship_class = ship_cls
            self._prev_decoy = None
            self._prev_noise = None
            self._prev_landed = None
            self._airborne_sec = 0.0
            self._airborne_alt_seen = False

        if ship_cls and inst:
            spd = float(inst.get("speed_mps") or 0.0)
            if spd > self.top_speed_mps:
                self.top_speed_mps = round(spd, 1)

            g_meter = inst.get("g_meter") or {}
            g_cur = abs(float(g_meter.get("current") or 0.0))
            g_max = abs(float(g_meter.get("max") or 0.0))
            self.peak_g = round(max(self.peak_g, g_cur, g_max), 2)

            is_landed = bool(f_state.get("is_landed", False))
            raw_ralt = inst.get("radar_altitude")
            radar_alt = float(raw_ralt) if (raw_ralt is not None and abs(float(raw_ralt)) < 1e7) else None
            vspeed = float(inst.get("vertical_speed") or 0.0)

            if not is_landed:
                self._airborne_sec += dt
                if radar_alt is not None and radar_alt > 5.0:
                    self._airborne_alt_seen = True
                self._recent_vspeeds.append((ts, abs(vspeed)))
                if spd > 1.0:
                    self.flight_seconds += dt
            elif self._prev_landed is False:
                if self._airborne_sec >= 2.0 or self._airborne_alt_seen:
                    # 若觸地當幀垂直速已歸零，取前 0.5 秒內最大下降速率
                    cand_v = abs(vspeed)
                    recent = [v for t_v, v in self._recent_vspeeds if (ts - t_v) <= 0.5]
                    if cand_v < 0.05 and recent:
                        cand_v = max(recent)
                    graded = classify_landing(cand_v)
                    graded["time_str"] = _now_hhmmss(ts)
                    self.last_landing = graded
                    self.landings += 1
                    self.landing_seq += 1
                    is_best = False
                    if self.best_landing is None or graded["vspeed_mps"] < self.best_landing["vspeed_mps"]:
                        self.best_landing = dict(graded)
                        is_best = True
                    lv = "success" if graded["grade_code"] in ("butter", "smooth") else ("warning" if graded["grade_code"] == "firm" else "danger")
                    suffix = "（本趟最佳）" if is_best else ""
                    self.push_event("著陸", f"{graded['grade_zh']}（{graded['vspeed_mps']:.2f} m/s）{suffix}", lv, ts)
                    self._push_timeline("landing", f"{graded['grade_zh']} {graded['vspeed_mps']:.2f} m/s", ts)
                self._airborne_sec = 0.0
                self._airborne_alt_seen = False
                self._recent_vspeeds.clear()

            if self._prev_landed is True and not is_landed:
                self.takeoffs += 1
                self.push_event("起飛", f"{ship_name} 離地升空", "info", ts)
            self._prev_landed = is_landed

        # 告警上升緣（受擊 / 飛彈鎖定）
        hit_active = str(ann.get("hit") or "") in ALERT_STATES
        if hit_active and not self._prev_hit_active:
            self.hits_taken += 1
            self.push_event("警示", "艦體受到攻擊！", "danger", ts)
            self._push_timeline("hit", "艦體受到攻擊", ts)
        self._prev_hit_active = hit_active

        misl_active = str(ann.get("misl") or "") in ALERT_STATES
        if misl_active and not self._prev_misl_active:
            self.missile_locks += 1
            self.push_event("警示", "偵測到飛彈鎖定！", "danger", ts)
            self._push_timeline("missile", "偵測到飛彈鎖定", ts)
        self._prev_misl_active = misl_active

        # 反制消耗（同艘艦船內下降累計）
        if ship_cls and weapons:
            d_cur = weapons.get("decoy")
            n_cur = weapons.get("noise")
            if isinstance(d_cur, (int, float)):
                d_val = int(d_cur)
                if self._prev_decoy is not None and d_val < self._prev_decoy:
                    self.decoy_used += (self._prev_decoy - d_val)
                self._prev_decoy = d_val
            if isinstance(n_cur, (int, float)):
                n_val = int(n_cur)
                if self._prev_noise is not None and n_val < self._prev_noise:
                    self.noise_used += (self._prev_noise - n_val)
                self._prev_noise = n_val

        # 量子躍遷上升緣與抵達
        qt_code = qt.get("state_code")
        if qt_code is not None:
            qt_int = int(qt_code)
            if qt_int == 4 and self._prev_qt_state != 4:
                self.quantum_jumps += 1
                dest = (qt.get("destination") or {}).get("zh") or "目標地點"
                self.push_event("躍遷", f"量子躍遷啟動 → {dest}", "info", ts)
                self._push_timeline("quantum", f"量子躍遷 → {dest}", ts)
            elif self._prev_qt_state == 4 and qt_int in (2, 5):
                self.push_event("躍遷", "量子躍遷抵達，引擎冷卻中", "success", ts)
            self._prev_qt_state = qt_int

        # aUEC 本趟淨收支追蹤與財務事件
        raw_uec = actor_state.get("uec_balance")
        if isinstance(raw_uec, (int, float)) and int(raw_uec) > 0:
            cur_uec = int(raw_uec)
            if self.uec_start is None:
                self.uec_start = cur_uec
            self.uec_delta = cur_uec - self.uec_start
            if self._prev_uec is not None and cur_uec != self._prev_uec:
                diff = cur_uec - self._prev_uec
                if diff > 0:
                    self.push_event("財務", f"aUEC 入帳 +{diff:,}", "success", ts)
                else:
                    self.push_event("財務", f"aUEC 支出 {diff:,}", "warning", ts)
            self._prev_uec = cur_uec

        # 人物行動狀態、犯罪等級、生理與環境警報（邊緣觸發，避免 20Hz 洗頻）
        loco_zh = str(actor_state.get("locomotion_zh") or "").strip()
        if loco_zh:
            if self._prev_locomotion and loco_zh != self._prev_locomotion:
                self.push_event("狀態", f"行動切換：{self._prev_locomotion} → {loco_zh}", "info", ts)
            self._prev_locomotion = loco_zh

        raw_crime = actor_state.get("crime_stat")
        if raw_crime is not None:
            crime_lv = max(0, int(raw_crime))
            if self._prev_crime is not None and crime_lv != self._prev_crime:
                if crime_lv > self._prev_crime:
                    self.push_event("治安", f"犯罪等級上升至 {crime_lv} 星", "warning", ts)
                elif crime_lv == 0:
                    self.push_event("治安", "犯罪等級已清除", "success", ts)
                else:
                    self.push_event("治安", f"犯罪等級降至 {crime_lv} 星", "info", ts)
            self._prev_crime = crime_lv

        vitals = actor.get("vitals") or {}
        if vitals:
            is_downed = bool(vitals.get("is_downed"))
            if is_downed and not self._prev_downed:
                self.push_event("生理", "重傷倒地，等待救援！", "danger", ts)
            elif self._prev_downed and not is_downed and not bool(vitals.get("is_dead")):
                self.push_event("生理", "已脫離倒地狀態，生命穩定", "success", ts)
            self._prev_downed = is_downed

            hp_r = (vitals.get("health") or {}).get("ratio")
            if isinstance(hp_r, (int, float)):
                hp_low = hp_r < 0.35
                if hp_low and not self._prev_hp_low and not is_downed:
                    self.push_event("生理", f"生命值偏低（{round(hp_r * 100)}%）", "danger", ts)
                self._prev_hp_low = hp_low

            ox_r = (vitals.get("oxygen") or {}).get("ratio")
            if isinstance(ox_r, (int, float)):
                ox_low = ox_r < 0.35
                if ox_low and not self._prev_ox_low:
                    self.push_event("生理", f"血氧濃度過低（{round(ox_r * 100)}%）", "danger", ts)
                self._prev_ox_low = ox_low

            hg_r = (vitals.get("hunger") or {}).get("ratio")
            if isinstance(hg_r, (int, float)):
                hg_low = hg_r < 0.20
                if hg_low and not self._prev_hunger_low:
                    self.push_event("生理", f"飽食度過低（{round(hg_r * 100)}%），建議補充食物", "warning", ts)
                self._prev_hunger_low = hg_low

            th_r = (vitals.get("thirst") or {}).get("ratio")
            if isinstance(th_r, (int, float)):
                th_low = th_r < 0.20
                if th_low and not self._prev_thirst_low:
                    self.push_event("生理", f"水分不足（{round(th_r * 100)}%），建議補充飲水", "warning", ts)
                self._prev_thirst_low = th_low

            raw_intox = vitals.get("intoxication_level")
            if raw_intox is not None:
                intox_lv = max(0, min(3, int(raw_intox)))
                if self._prev_intox_lv is not None and intox_lv != self._prev_intox_lv:
                    lvl = "warning" if intox_lv >= 2 else ("info" if intox_lv == 1 else "success")
                    self.push_event("醫療", f"藥物狀態變更：{INTOX_ZH[intox_lv]}", lvl, ts)
                self._prev_intox_lv = intox_lv

        env = actor.get("environment") or {}
        if env:
            if "breathable_atmosphere" in env and env.get("breathable_atmosphere") is not None:
                b_ok = bool(env.get("breathable_atmosphere"))
                if self._prev_breath_ok is not None and b_ok != self._prev_breath_ok:
                    if b_ok:
                        self.push_event("環境", "已進入適宜大氣環境", "success", ts)
                    else:
                        self.push_event("環境", "進入不可呼吸大氣（請確認頭盔）", "warning", ts)
                self._prev_breath_ok = b_ok

            raw_t = env.get("external_temperature")
            if isinstance(raw_t, (int, float)):
                t_flag = "cold" if raw_t < -50.0 else ("hot" if raw_t > 65.0 else "")
                if t_flag and t_flag != self._prev_env_temp_flag:
                    if t_flag == "cold":
                        self.push_event("環境", f"進入極寒環境（{raw_t:.1f}°C）", "warning", ts)
                    else:
                        self.push_event("環境", f"進入高溫環境（{raw_t:.1f}°C）", "warning", ts)
                self._prev_env_temp_flag = t_flag

            raw_rad = env.get("ambient_radiation_rate")
            if isinstance(raw_rad, (int, float)):
                rad_high = raw_rad > 0.5
                if rad_high and not self._prev_rad_high:
                    self.push_event("環境", f"環境輻射偏高（{raw_rad:.2f}）", "warning", ts)
                self._prev_rad_high = rad_high

        # 追蹤合約完成累計
        tc = actor_state.get("tracked_contract") or {}
        tc_title = str(tc.get("title_zh") or tc.get("title_en") or "").strip()
        if tc_title:
            tc_done = int(tc.get("objectives_completed") or 0)
            tc_tot = int(tc.get("objectives_total") or 0)
            is_done_now = tc_tot > 0 and tc_done >= tc_tot
            if tc_title != self._prev_contract_sig:
                self._prev_contract_sig = tc_title
                self._prev_contract_done = is_done_now
            elif is_done_now and not self._prev_contract_done:
                self._prev_contract_done = True
                self.contracts_completed += 1
                self.push_event("合約", f"完成合約：{tc_title}", "success", ts)
        else:
            self._prev_contract_sig = ""
            self._prev_contract_done = False

        # 官方離散事件
        for ev in snap.get("events") or []:
            if isinstance(ev, dict):
                label = str(ev.get("label_zh") or "").strip()
                if label:
                    self.push_event("事件", label, str(ev.get("level") or "info"), ts)

        # Game.log 增量事件（含本趟擊殺戰報統計）
        player_name = str(actor_state.get("player_name") or "").strip().lower()
        for lev in log_events or []:
            if isinstance(lev, dict) and lev.get("text"):
                if lev.get("kind") == "actor_death":
                    killer = str(lev.get("killer") or "").strip().lower()
                    victim = str(lev.get("victim") or "").strip().lower()
                    if killer and killer != victim and (not player_name or killer == player_name):
                        self.kills += 1
                        self._push_timeline("kill", f"擊殺 {lev.get('victim') or '目標'}", ts)
                self.push_event(
                    str(lev.get("category") or "日誌"),
                    str(lev.get("text")),
                    str(lev.get("level") or "info"),
                    ts,
                )

        return {
            "landing": {
                "last": dict(self.last_landing) if self.last_landing else None,
                "best": dict(self.best_landing) if self.best_landing else None,
                "seq": self.landing_seq,
            },
            "session": {
                "flight_seconds": round(self.flight_seconds, 1),
                "flight_time_str": _fmt_duration(self.flight_seconds),
                "top_speed_mps": round(self.top_speed_mps, 1),
                "top_speed_kmh": round(self.top_speed_mps * 3.6, 0),
                "peak_g": round(self.peak_g, 2),
                "landings": self.landings,
                "takeoffs": self.takeoffs,
                "hits_taken": self.hits_taken,
                "missile_locks": self.missile_locks,
                "decoy_used": self.decoy_used,
                "noise_used": self.noise_used,
                "quantum_jumps": self.quantum_jumps,
                "kills": self.kills,
                "contracts_completed": self.contracts_completed,
                "uec_start": self.uec_start,
                "uec_delta": self.uec_delta,
            },
            "ticker_events": list(self.ticker_events),
            "timeline_events": list(self.timeline_events),
        }
