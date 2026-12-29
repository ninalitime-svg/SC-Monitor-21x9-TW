# -*- coding: utf-8 -*-
"""
telemetry_manager.py — CIG 官方 gRPC 遙測服務非同步連線管理與資料標準化。
負責連線 127.0.0.1:2942 (或自訂位址)、Bearer 口令驗證、指數退避重連、
5 秒 STALE 逾時判定、TriggerGameAction 觸發，以及將 proto 幀轉為繁中駕駛艙快照。
"""
import asyncio
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import grpc

GEN_DIR = Path(__file__).resolve().parent / "gen"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc, types_pb2  # noqa: E402

from backend.game_config import inspect_game_telemetry_setup, validate_passphrase  # noqa: E402
from backend.zh_bridge import ZhBridge, clean_zh_text  # noqa: E402

STALE_TIMEOUT_SEC = 5.0

DEPLOYMENT_STATE_ZH = {
    types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED: "收起",
    types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYING: "展開中",
    types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED: "已展開",
    types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTING: "收起中",
}

VEHICLE_TYPE_ZH = {
    types_pb2.VEHICLE_TYPE_SPACESHIP: "太空飛船",
    types_pb2.VEHICLE_TYPE_GROUND: "地面載具",
    types_pb2.VEHICLE_TYPE_GRAVLEV: "反重力載具",
    types_pb2.VEHICLE_TYPE_BOAT: "水上載具",
}

MASTER_MODE_ZH = {
    types_pb2.VEHICLE_MASTER_MODE_NAVIGATION: "導航 (NAV)",
    types_pb2.VEHICLE_MASTER_MODE_SCM: "戰鬥 (SCM)",
    types_pb2.VEHICLE_MASTER_MODE_STEALTH: "匿蹤 (STEALTH)",
}

ANNUNCIATOR_STATE_CODE = {
    types_pb2.VehicleAnnunciator.ANNUNCIATOR_STATE_NOMINAL: "nominal",
    types_pb2.VehicleAnnunciator.ANNUNCIATOR_STATE_OFF: "off",
    types_pb2.VehicleAnnunciator.ANNUNCIATOR_STATE_MINOR_FLASHING: "minor_flashing",
    types_pb2.VehicleAnnunciator.ANNUNCIATOR_STATE_MINOR_ON: "minor_on",
    types_pb2.VehicleAnnunciator.ANNUNCIATOR_STATE_MAJOR_FLASHING: "major_flashing",
    types_pb2.VehicleAnnunciator.ANNUNCIATOR_STATE_MAJOR_ON: "major_on",
}

LOCOMOTION_ZH = {
    types_pb2.ACTOR_LOCOMOTION_STATE_ON_FOOT: "步行",
    types_pb2.ACTOR_LOCOMOTION_STATE_EVA: "太空漫步 (EVA)",
    types_pb2.ACTOR_LOCOMOTION_STATE_SEATED: "已入座",
}

CREW_ROLE_ZH = {
    types_pb2.ACTOR_CREW_ROLE_PILOT: "駕駛員",
    types_pb2.ACTOR_CREW_ROLE_GUNNER: "砲手",
    types_pb2.ACTOR_CREW_ROLE_CREW: "船員",
}

OPERATOR_MODE_ZH = {
    types_pb2.ACTOR_OPERATOR_MODE_INACTIVE: "未啟用",
    types_pb2.ACTOR_OPERATOR_MODE_FLIGHT: "飛行",
    types_pb2.ACTOR_OPERATOR_MODE_COMBAT: "戰鬥",
    types_pb2.ACTOR_OPERATOR_MODE_TURRET: "砲塔",
    types_pb2.ACTOR_OPERATOR_MODE_MISSILE: "飛彈",
    types_pb2.ACTOR_OPERATOR_MODE_SCANNING: "掃描",
    types_pb2.ACTOR_OPERATOR_MODE_MINING: "採礦",
    types_pb2.ACTOR_OPERATOR_MODE_QUANTUM_NAVIGATION: "量子導航",
    types_pb2.ACTOR_OPERATOR_MODE_REFUEL: "空中加油",
    types_pb2.ACTOR_OPERATOR_MODE_SALVAGE: "打撈回收",
}

QT_STATE_ZH = {
    types_pb2.QUANTUM_TRAVEL_STATE_OFF: "關閉",
    types_pb2.QUANTUM_TRAVEL_STATE_IDLE: "待機",
    types_pb2.QUANTUM_TRAVEL_STATE_ALIGNING: "校準目標中",
    types_pb2.QUANTUM_TRAVEL_STATE_TRAVELING: "量子航行中",
    types_pb2.QUANTUM_TRAVEL_STATE_COOLDOWN: "冷卻中",
}

GAME_STATE_ZH = {
    types_pb2.GAME_STATE_FRONT_END: "主選單",
    types_pb2.GAME_STATE_LOADING: "載入中",
    types_pb2.GAME_STATE_IN_GAME: "遊戲內",
}

GAME_EVENT_ZH = {
    types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_SPAWN: ("角色生成", "info"),
    types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_DEAD: ("角色陣亡", "danger"),
    types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_ENTER_SEAT: ("進入座位", "info"),
    types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_LEAVE_SEAT: ("離開座位", "info"),
    types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_RESPAWN: ("角色重生", "info"),
    types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_DOWNED: ("角色重傷倒地", "warning"),
}

ACTION_STATUS_ZH = {
    api_pb2.TRIGGER_GAME_ACTION_STATUS_OK: "指令已送出執行",
    api_pb2.TRIGGER_GAME_ACTION_STATUS_UNKNOWN_ACTION: "遊戲不認識此動作代碼",
    api_pb2.TRIGGER_GAME_ACTION_STATUS_MAP_INACTIVE: "目前狀態／座位無法執行此操作",
    api_pb2.TRIGGER_GAME_ACTION_STATUS_RATE_LIMITED: "觸發過於頻繁，請稍候再試",
    api_pb2.TRIGGER_GAME_ACTION_STATUS_FAILED: "動作觸發失敗",
    api_pb2.TRIGGER_GAME_ACTION_STATUS_HOLD_NOT_ALLOWED: "此動作不支援長按蓄力",
    api_pb2.TRIGGER_GAME_ACTION_STATUS_FILTERED: "遊戲選單或過場期間暫時阻擋操作",
}


def _clean_float(val: Any, max_abs: float = 1e7, digits: int = 1) -> Optional[float]:
    """過濾 NaN/Inf 與遊戲深空哨兵值（如 FLT_MAX 3.4028235e+38）。"""
    try:
        v = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or abs(v) >= max_abs:
        return None
    return round(v, digits)


def _avail_dict(av: types_pb2.Availability) -> dict:
    return {"enabled": bool(av.enabled), "active": bool(av.active)}


def _gauge_dict(g: types_pb2.Gauge) -> dict:
    cur = float(g.current)
    mx = float(g.max) if g.max else 1.0
    ratio = max(0.0, min(1.0, cur / mx)) if mx > 0 else 0.0
    return {"current": round(cur, 3), "max": round(mx, 3), "ratio": round(ratio, 4)}


class ContractLatch:
    """
    依 CIG 官方 contract.rs 規範鎖存追蹤中的合約資訊：
    遊戲只會在 revision 變更的第一幀傳送 ContractDetails，後續幀僅帶 revision（details 留空）。
    本鎖存器會持續保留該筆合約明細，直到 revision 歸零或無合約為止。
    """

    def __init__(self) -> None:
        self.current: Optional[dict] = None

    def clear(self) -> None:
        self.current = None

    def absorb(self, frame: api_pb2.TelemetryStreamResponse, zh_bridge: ZhBridge) -> Optional[dict]:
        if not frame.HasField("actor") or not frame.actor.HasField("state"):
            self.clear()
            return None
        st = frame.actor.state
        if not st.HasField("tracked_contract") or int(st.tracked_contract.revision) == 0:
            self.clear()
            return None

        tc = st.tracked_contract
        rev = int(tc.revision)
        if tc.HasField("details"):
            cd = tc.details
            rt = zh_bridge.resolve("", cd.title)
            rg = zh_bridge.resolve("", cd.giver_name)
            obj_raw = cd.current_objective.text if cd.HasField("current_objective") else ""
            obj_clean, _ = clean_zh_text(obj_raw, obj_raw) if obj_raw else ("", "")
            self.current = {
                "revision": rev,
                "details_revision": rev,
                "pending": False,
                "contract_id": cd.contract_id,
                "title_zh": rt["zh"],
                "title_en": rt["en"],
                "giver_zh": rg["zh"],
                "giver_en": rg["en"],
                "current_objective": obj_clean or obj_raw,
                "current_objective_zh": obj_clean or obj_raw,
                "objectives_completed": int(cd.objectives_completed),
                "objectives_total": int(cd.objectives_total),
                "ends_at_unix_ms": int(cd.ends_at_unix_ms) if cd.HasField("ends_at_unix_ms") else None,
            }
            return dict(self.current)

        # 未帶 details 的後續增量幀：沿用已鎖存的合約內容
        if self.current is not None and self.current.get("details_revision", 0) != 0:
            self.current["revision"] = rev
            self.current["pending"] = self.current["details_revision"] != rev
            return dict(self.current)

        self.current = {
            "revision": rev,
            "details_revision": 0,
            "pending": True,
            "contract_id": "",
            "title_zh": "同步合約資訊中...",
            "title_en": "",
            "giver_zh": "--",
            "giver_en": "",
            "current_objective": "等待遊戲傳送合約明細...",
            "current_objective_zh": "等待遊戲傳送合約明細...",
            "objectives_completed": 0,
            "objectives_total": 0,
            "ends_at_unix_ms": None,
        }
        return dict(self.current)


class ActorLifeTracker:
    """追蹤角色倒地（重傷垂危）與陣亡事件狀態，並於重生或回血後自動清除。"""

    def __init__(self) -> None:
        self.is_downed: bool = False
        self.is_dead: bool = False

    def clear(self) -> None:
        self.is_downed = False
        self.is_dead = False

    def absorb(self, frame: api_pb2.TelemetryStreamResponse) -> Tuple[bool, bool]:
        if frame.HasField("events"):
            for ev in frame.events.events:
                if ev.type == types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_DOWNED:
                    self.is_downed = True
                    self.is_dead = False
                elif ev.type == types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_DEAD:
                    self.is_dead = True
                    self.is_downed = False
                elif ev.type in (
                    types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_SPAWN,
                    types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_RESPAWN,
                ):
                    self.is_downed = False
                    self.is_dead = False
        if frame.HasField("actor") and frame.actor.HasField("vitals"):
            hp = float(frame.actor.vitals.health.current)
            mx = float(frame.actor.vitals.health.max) or 100.0
            if hp <= 0:
                self.is_dead = True
                self.is_downed = False
            elif self.is_dead and hp / mx > 0.10:
                self.is_dead = False
            elif self.is_downed and hp / mx > 0.35:
                self.is_downed = False
        return (self.is_downed, self.is_dead)


def frame_to_snapshot(
    frame: api_pb2.TelemetryStreamResponse,
    zh_bridge: ZhBridge,
    contract_latch: Optional[ContractLatch] = None,
    life_tracker: Optional[ActorLifeTracker] = None,
) -> dict:
    """將官方 TelemetryStreamResponse 轉換為標準化繁中 JSON 快照。"""
    snap: Dict[str, Any] = {
        "timestamp_ms": int(time.time() * 1000),
        "header": {
            "sequence": int(frame.header.sequence) if frame.HasField("header") else 0,
            "game_time_unix_ms": int(frame.header.game_time_unix_ms) if frame.HasField("header") else 0,
        },
        "game": None,
        "actor": None,
        "vehicle": None,
        "weapons": None,
        "turret": None,
        "force_feedback": None,
        "events": [],
    }

    if frame.HasField("game"):
        g = frame.game
        dbg = None
        if g.HasField("debug"):
            d = g.debug
            dbg = {
                "fps": round(d.fps, 1),
                "frame_time_ms": round(d.frame_time_ms, 2),
                "main_thread_ms": round(d.main_thread_ms, 2),
                "render_thread_ms": round(d.render_thread_ms, 2),
                "gpu_ms": round(d.gpu_ms, 2) if d.HasField("gpu_ms") else None,
                "vram": {
                    "used_mb": int(d.vram.used_mb),
                    "budget_mb": int(d.vram.budget_mb),
                } if d.HasField("vram") else None,
                "network": {
                    "ping_ms": round(d.network.ping_ms, 1),
                    "packet_loss_percent": round(d.network.packet_loss_percent, 2),
                    "bps_in": int(d.network.bits_per_second_in),
                    "bps_out": int(d.network.bits_per_second_out),
                } if d.HasField("network") else None,
                "server": {
                    "fps": round(d.server.fps, 1),
                    "min_frame_time_ms": round(d.server.min_frame_time_ms, 2),
                    "max_frame_time_ms": round(d.server.max_frame_time_ms, 2),
                    "hitch_count": int(d.server.hitch_count),
                } if d.HasField("server") else None,
                "universe_time_unix_ms": int(d.universe_time_unix_ms),
                "shard_id": d.shard_id if d.HasField("shard_id") else None,
                "shard_name": d.shard_name if d.HasField("shard_name") else None,
            }
        snap["game"] = {
            "state_code": int(g.state),
            "state_zh": GAME_STATE_ZH.get(g.state, "未知"),
            "menu_open": bool(g.menu_open),
            "game_mode": g.game_mode,
            "debug": dbg,
        }

    if frame.HasField("actor"):
        a = frame.actor
        is_downed, is_dead = life_tracker.absorb(frame) if life_tracker is not None else (False, False)
        vitals = None
        if a.HasField("vitals"):
            v = a.vitals
            if v.health.current <= 0:
                is_dead = True
            vitals = {
                "health": _gauge_dict(v.health),
                "oxygen": _gauge_dict(v.oxygen),
                "hunger": _gauge_dict(v.hunger),
                "thirst": _gauge_dict(v.thirst),
                "body_temperature": _gauge_dict(v.body_temperature),
                "heart_rate": round(v.heart_rate, 1),
                "gravity": round(v.gravity, 2),
                "pressure": round(v.pressure, 2),
                "intoxication_level": int(v.intoxication_level),
                "is_downed": is_downed,
                "is_dead": is_dead,
            }
        env = None
        if a.HasField("environment"):
            e = a.environment
            env = {
                "external_temperature": round(e.external_temperature, 1),
                "ambient_radiation_rate": round(e.ambient_radiation_rate, 3),
                "breathable_atmosphere": bool(e.breathable_atmosphere),
            }
        st = a.state
        loc_dict = None
        if st.HasField("location"):
            hier = []
            for ln in st.location.hierarchy:
                resolved = zh_bridge.resolve(ln.id, ln.display_name)
                hier.append({"id": ln.id, "zh": resolved["zh"], "en": resolved["en"]})
            jur = None
            if st.location.HasField("jurisdiction"):
                j = st.location.jurisdiction
                rj = zh_bridge.resolve(j.id, j.display_name)
                jur = {"id": j.id, "zh": rj["zh"], "en": rj["en"]}
            loc_dict = {
                "hierarchy": hier,
                "path_display": " › ".join(h["zh"] for h in hier if h.get("zh")),
                "local": hier[-1] if hier else None,
                "system": hier[0] if hier else None,
                "jurisdiction": jur,
                "armistice_zone": bool(st.location.armistice_zone),
            }
        if contract_latch is not None:
            contract_dict = contract_latch.absorb(frame, zh_bridge)
        else:
            contract_dict = None
            if st.HasField("tracked_contract") and st.tracked_contract.HasField("details"):
                cd = st.tracked_contract.details
                rt = zh_bridge.resolve("", cd.title)
                rg = zh_bridge.resolve("", cd.giver_name)
                obj_raw = cd.current_objective.text if cd.HasField("current_objective") else ""
                obj_clean, _ = clean_zh_text(obj_raw, obj_raw) if obj_raw else ("", "")
                contract_dict = {
                    "revision": int(st.tracked_contract.revision),
                    "details_revision": int(st.tracked_contract.revision),
                    "pending": False,
                    "contract_id": cd.contract_id,
                    "title_zh": rt["zh"],
                    "title_en": rt["en"],
                    "giver_zh": rg["zh"],
                    "giver_en": rg["en"],
                    "current_objective": obj_clean or obj_raw,
                    "current_objective_zh": obj_clean or obj_raw,
                    "objectives_completed": int(cd.objectives_completed),
                    "objectives_total": int(cd.objectives_total),
                    "ends_at_unix_ms": int(cd.ends_at_unix_ms) if cd.HasField("ends_at_unix_ms") else None,
                }
        snap["actor"] = {
            "vitals": vitals,
            "environment": env,
            "state": {
                "locomotion_code": int(st.locomotion),
                "locomotion_zh": LOCOMOTION_ZH.get(st.locomotion, "未知"),
                "crew_role_code": int(st.crew_role),
                "crew_role_zh": CREW_ROLE_ZH.get(st.crew_role, "無"),
                "seat_name": st.seat_name,
                "uec_balance": int(st.uec_balance),
                "operator_mode_code": int(st.operator_mode) if st.HasField("operator_mode") else 0,
                "operator_mode_zh": OPERATOR_MODE_ZH.get(st.operator_mode, "未啟用") if st.HasField("operator_mode") else "未啟用",
                "crime_stat": int(st.crime_stat),
                "player_name": st.player_name,
                "location": loc_dict,
                "tracked_contract": contract_dict,
            },
        }

    if frame.HasField("vehicle") and frame.vehicle.HasField("state"):
        vs = frame.vehicle.state
        v_res = zh_bridge.resolve_vehicle(vs.name, vs.class_name, vs.manufacturer)
        m_res = zh_bridge.resolve_manufacturer(vs.manufacturer)

        doors_d = None
        if vs.HasField("doors"):
            doors_d = {
                "open": "開啟" if vs.doors.open_state == types_pb2.VehicleDoorState.DOOR_OPEN_STATE_OPENED else (
                    "關閉" if vs.doors.open_state == types_pb2.VehicleDoorState.DOOR_OPEN_STATE_CLOSED else "未知"
                ),
                "is_open": vs.doors.open_state == types_pb2.VehicleDoorState.DOOR_OPEN_STATE_OPENED,
                "lock": "已上鎖" if vs.doors.lock_state == types_pb2.VehicleDoorState.DOOR_LOCK_STATE_LOCKED else (
                    "已解鎖" if vs.doors.lock_state == types_pb2.VehicleDoorState.DOOR_LOCK_STATE_UNLOCKED else "未知"
                ),
                "is_locked": vs.doors.lock_state == types_pb2.VehicleDoorState.DOOR_LOCK_STATE_LOCKED,
            }

        ann_d = None
        if vs.HasField("annunciators"):
            an = vs.annunciators
            ann_d = {
                "pwr": ANNUNCIATOR_STATE_CODE.get(an.pwr, "off"),
                "wpn": ANNUNCIATOR_STATE_CODE.get(an.wpn, "off"),
                "thr": ANNUNCIATOR_STATE_CODE.get(an.thr, "off"),
                "shld": ANNUNCIATOR_STATE_CODE.get(an.shld, "off"),
                "cool": ANNUNCIATOR_STATE_CODE.get(an.cool, "off"),
                "qdrv": ANNUNCIATOR_STATE_CODE.get(an.qdrv, "off"),
                "radr": ANNUNCIATOR_STATE_CODE.get(an.radr, "off"),
                "prox": ANNUNCIATOR_STATE_CODE.get(an.prox, "off"),
                "hit": ANNUNCIATOR_STATE_CODE.get(an.hit, "off"),
                "misl": ANNUNCIATOR_STATE_CODE.get(an.misl, "off"),
            }

        flight_d = None
        if vs.HasField("flight"):
            fl = vs.flight
            fs = fl.state
            fset = fl.settings
            fi = fl.instruments
            flight_d = {
                "state": {
                    "is_landed": bool(fs.is_landed),
                    "gear": DEPLOYMENT_STATE_ZH.get(fs.gear, "無") if fs.HasField("gear") else None,
                    "gear_zh": DEPLOYMENT_STATE_ZH.get(fs.gear, "無") if fs.HasField("gear") else None,
                    "gear_code": int(fs.gear) if fs.HasField("gear") else 0,
                    "gear_deployed": fs.gear in (
                        types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED,
                        types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYING,
                    ) if fs.HasField("gear") else None,
                    "vtol": DEPLOYMENT_STATE_ZH.get(fs.vtol, "無") if fs.HasField("vtol") else None,
                    "vtol_zh": DEPLOYMENT_STATE_ZH.get(fs.vtol, "無") if fs.HasField("vtol") else None,
                    "vtol_code": int(fs.vtol) if fs.HasField("vtol") else 0,
                    "vtol_deployed": fs.vtol in (
                        types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED,
                        types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYING,
                    ) if fs.HasField("vtol") else None,
                    "transformation": DEPLOYMENT_STATE_ZH.get(fs.transformation, "無") if fs.HasField("transformation") else None,
                    "transformation_zh": DEPLOYMENT_STATE_ZH.get(fs.transformation, "無") if fs.HasField("transformation") else None,
                    "transformation_code": int(fs.transformation) if fs.HasField("transformation") else 0,
                    "transformation_deployed": fs.transformation in (
                        types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED,
                        types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYING,
                    ) if fs.HasField("transformation") else None,
                },
                "settings": {
                    "ifcs_coupled": _avail_dict(fset.ifcs_coupled),
                    "ifcs_esp": _avail_dict(fset.ifcs_esp),
                    "ifcs_gravity_compensation": _avail_dict(fset.ifcs_gravity_compensation),
                    "ifcs_g_safe": _avail_dict(fset.ifcs_g_safe),
                    "ifcs_cruise_mode": _avail_dict(fset.ifcs_cruise_mode),
                    "ifcs_spacebreak_enables_boost": bool(fset.ifcs_spacebreak_enables_boost),
                    "ifcs_speed_limiter": _avail_dict(fset.ifcs_speed_limiter),
                    "ifcs_proximity_assist": _avail_dict(fset.ifcs_proximity_assist),
                    "ifcs_proximity_assist_landing": _avail_dict(fset.ifcs_proximity_assist_landing),
                    "ifcs_stability": _avail_dict(fset.ifcs_stability),
                    "ifcs_core": _avail_dict(fset.ifcs_core),
                    "ifcs_wind_compensation": _avail_dict(fset.ifcs_wind_compensation),
                    "ifcs_g_safe_disabled_by_boost": bool(fset.ifcs_g_safe_disabled_by_boost),
                    "ifcs_command_behaviour": _avail_dict(fset.ifcs_command_behaviour),
                    "advanced_hud_enabled_scm": bool(fset.advanced_hud_enabled_scm),
                    "advanced_hud_enabled_nav": bool(fset.advanced_hud_enabled_nav),
                    "advanced_hud_labels": bool(fset.advanced_hud_labels),
                    "course_prediction": bool(fset.course_prediction),
                    "flight_light_amplification": bool(fset.flight_light_amplification),
                },
                "instruments": {
                    "speed_mps": _clean_float(fi.speed, max_abs=1e6, digits=1) or 0.0,
                    "speed_kmh": round((_clean_float(fi.speed, max_abs=1e6, digits=1) or 0.0) * 3.6, 0),
                    "hydrogen_fuel": _clean_float(fi.hydrogen_fuel, max_abs=10.0, digits=4) or 0.0,
                    "quantum_fuel": _clean_float(fi.quantum_fuel, max_abs=10.0, digits=4) if fi.HasField("quantum_fuel") else None,
                    "g_meter": _gauge_dict(fi.g_meter) if fi.HasField("g_meter") else None,
                    "boost": {
                        "engaged": bool(fi.boost.engaged),
                        "output": _clean_float(fi.boost.output, max_abs=10.0, digits=4) or 0.0,
                        "reserves": _clean_float(fi.boost.reserves, max_abs=10.0, digits=4) or 0.0,
                        "critical": bool(fi.boost.critical),
                    },
                    "altitude": _clean_float(fi.altitude, max_abs=1e8, digits=1) if fi.HasField("altitude") else None,
                    "radar_altitude": _clean_float(fi.radar_altitude, max_abs=1e7, digits=1),
                    "vertical_speed": _clean_float(fi.vertical_speed_indicator, max_abs=1e5, digits=1) or 0.0,
                    "atmospheric_density": _clean_float(fi.atmospheric_density, max_abs=1e4, digits=3) or 0.0,
                    "heading": _clean_float(fi.heading, max_abs=1000.0, digits=1) or 0.0,
                },
            }

        power_d = None
        if vs.HasField("power"):
            pw = vs.power
            power_d = {
                "powerplants": bool(pw.powerplants),
                "engines": bool(pw.engines),
                "weapons": bool(pw.weapons),
                "coolers": bool(pw.coolers),
                "life_support": bool(pw.life_support),
                "gravity_generators": bool(pw.gravity_generators),
                "sensors": bool(pw.sensors),
                "shield_generators": bool(pw.shield_generators),
                "shield_emitters": bool(pw.shield_emitters),
            }

        shields_d = None
        if vs.HasField("shields"):
            faces = [round(float(x), 4) for x in vs.shields.faces]
            shields_d = {
                "level": round(float(vs.shields.level), 4),
                "faces": faces,
                "front": faces[0] if len(faces) > 0 else None,
                "back": faces[1] if len(faces) > 1 else None,
                "left": faces[2] if len(faces) > 2 else None,
                "right": faces[3] if len(faces) > 3 else None,
            }

        mm_d = None
        if vs.HasField("master_mode"):
            mm_d = {
                "mode_code": int(vs.master_mode.mode),
                "mode_zh": MASTER_MODE_ZH.get(vs.master_mode.mode, "未知"),
                "spooled": bool(vs.master_mode.spooled),
            }

        qt_d = None
        if vs.HasField("quantum_travel"):
            qt = vs.quantum_travel
            dest = None
            if qt.HasField("destination"):
                rd = zh_bridge.resolve(qt.destination.id, qt.destination.display_name)
                dest = {"id": qt.destination.id, "zh": rd["zh"], "en": rd["en"]}
            qt_d = {
                "state_code": int(qt.state),
                "state_zh": QT_STATE_ZH.get(qt.state, "關閉"),
                "spool_ratio": round(qt.spool_ratio, 4),
                "calibration_ratio": round(qt.calibration_ratio, 4),
                "destination": dest,
                "eta_seconds": round(qt.eta_seconds, 1) if qt.HasField("eta_seconds") else None,
                "remaining_distance_m": round(qt.remaining_distance_m, 1) if qt.HasField("remaining_distance_m") else None,
            }

        snap["vehicle"] = {
            "name_zh": v_res["zh"],
            "name_en": v_res["en"],
            "class_name": vs.class_name,
            "manufacturer_zh": m_res["zh"],
            "manufacturer_en": m_res["en"],
            "type_zh": VEHICLE_TYPE_ZH.get(vs.type, "載具"),
            "lights_enabled": bool(vs.lights_enabled),
            "doors": doors_d,
            "annunciators": ann_d,
            "flight": flight_d,
            "power": power_d,
            "shields": shields_d,
            "health": round(vs.health, 4) if vs.HasField("health") else None,
            "master_mode": mm_d,
            "quantum_travel": qt_d,
        }

    if frame.HasField("weapons"):
        wp = frame.weapons
        ws = wp.settings
        decoy = sum(c.amount for c in wp.countermeasures if c.type == types_pb2.Countermeasures.COUNTERMEASURE_TYPE_DECOY)
        noise = sum(c.amount for c in wp.countermeasures if c.type == types_pb2.Countermeasures.COUNTERMEASURE_TYPE_NOISE)
        wlist = []
        for w in wp.weapons:
            rw = zh_bridge.resolve("", w.name)
            if not any("\u4e00" <= ch <= "\u9fff" for ch in rw["zh"]):
                rw = zh_bridge.resolve_item_class(w.name)
            wlist.append({
                "name_zh": rw["zh"],
                "name_en": rw["en"],
                "is_powered": bool(w.is_powered),
                "ready_to_fire": bool(w.ready_to_fire),
                "contained_in_preset": bool(w.contained_in_preset),
            })
        snap["weapons"] = {
            "preset_index": int(wp.preset_index),
            "preset_name": wp.preset_name,
            "weapons": wlist,
            "decoy": int(decoy),
            "noise": int(noise),
            "settings": {
                "fallback_convergence_distance": bool(ws.fallback_convergence_distance),
                "magnified_ui": bool(ws.magnified_ui),
                "precision_lines": bool(ws.precision_lines),
                "staggered_fire": bool(ws.staggered_fire),
                "use_lag_pips": bool(ws.use_lag_pips),
                "use_single_pips": bool(ws.use_single_pips),
                "use_fading_pips": bool(ws.use_fading_pips),
                "gimbals_locked": bool(ws.gimbals_locked),
            },
        }

    if frame.HasField("turret"):
        snap["turret"] = {"light_amplification": bool(frame.turret.light_amplification)}

    if frame.HasField("force_feedback"):
        ffb = frame.force_feedback
        snap["force_feedback"] = {
            "angular": {
                "x": {"resistance": round(ffb.angular.x.resistance, 3), "damping": round(ffb.angular.x.damping, 3)},
                "y": {"resistance": round(ffb.angular.y.resistance, 3), "damping": round(ffb.angular.y.damping, 3)},
                "z": {"resistance": round(ffb.angular.z.resistance, 3), "damping": round(ffb.angular.z.damping, 3)},
            },
            "linear": {
                "x": {"resistance": round(ffb.linear.x.resistance, 3), "damping": round(ffb.linear.x.damping, 3)},
                "y": {"resistance": round(ffb.linear.y.resistance, 3), "damping": round(ffb.linear.y.damping, 3)},
                "z": {"resistance": round(ffb.linear.z.resistance, 3), "damping": round(ffb.linear.z.damping, 3)},
            },
            "gunfire": round(ffb.gunfire, 3),
            "stick_shaker": round(ffb.stick_shaker, 3),
        }

    if frame.HasField("events"):
        for ev in frame.events.events:
            label, level = GAME_EVENT_ZH.get(ev.type, ("遊戲事件", "info"))
            snap["events"].append({"type": int(ev.type), "label_zh": label, "level": level})

    return snap


class TelemetryManager:
    """管理 CIG 官方 gRPC 連線生命週期、重連與動作觸發。"""

    def __init__(self, zh_bridge: ZhBridge, on_snapshot: Optional[Callable[[dict], Any]] = None):
        self.zh_bridge = zh_bridge
        self.on_snapshot = on_snapshot
        self.addr: str = "127.0.0.1:2942"
        self.passphrase: Optional[str] = None
        self.status: str = "offline"  # offline | connecting | connected | stale | auth_error
        self.status_message: str = "尚未連線至遊戲遙測服務"
        self.last_frame_ts: float = 0.0
        self.latest_snapshot: Optional[dict] = None
        self.contract_latch = ContractLatch()
        self.life_tracker = ActorLifeTracker()
        self.available_actions: List[dict] = []
        self._task: Optional[asyncio.Task] = None
        self._stale_task: Optional[asyncio.Task] = None
        self._channel: Optional[grpc.aio.Channel] = None
        self._stub: Optional[api_pb2_grpc.GameTelemetryServiceStub] = None
        self._stop_flag = False
        self._load_official_actions_fallback()

    def _load_official_actions_fallback(self) -> None:
        p = Path(__file__).resolve().parent.parent / "data" / "official_actions.json"
        if p.is_file():
            try:
                self.available_actions = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass

    def _metadata(self) -> list:
        if self.passphrase:
            return [("authorization", f"Bearer {self.passphrase}")]
        return []

    async def start(self, addr: str, passphrase: str = "") -> None:
        await self.stop()
        self.addr = addr.strip() or "127.0.0.1:2942"
        self.passphrase = validate_passphrase(passphrase) if passphrase else None
        self._stop_flag = False
        self.status = "connecting"
        self.status_message = f"正在連線 {self.addr}..."
        self._task = asyncio.create_task(self._run_loop())
        self._stale_task = asyncio.create_task(self._stale_watchdog())

    async def stop(self) -> None:
        self._stop_flag = True
        for t in (self._task, self._stale_task):
            if t and not t.done():
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass
        self._task = None
        self._stale_task = None
        if self._channel is not None:
            try:
                await self._channel.close()
            except Exception:
                pass
            self._channel = None
        self._stub = None
        self.contract_latch.clear()
        self.life_tracker.clear()
        self.status = "offline"
        self.status_message = "已中斷遙測連線"

    async def _stale_watchdog(self) -> None:
        while not self._stop_flag:
            await asyncio.sleep(1.0)
            if self.status == "connected" and self.last_frame_ts > 0:
                if time.time() - self.last_frame_ts > STALE_TIMEOUT_SEC:
                    self.status = "stale"
                    self.status_message = "超過 5 秒未收到新遙測資料（STALE）"

    async def _run_loop(self) -> None:
        backoff = 1.0
        while not self._stop_flag:
            channel = None
            try:
                target = self.addr.replace("http://", "").replace("https://", "")
                channel = grpc.aio.insecure_channel(target)
                stub = api_pb2_grpc.GameTelemetryServiceStub(channel)
                self._channel = channel
                self._stub = stub
                self.status = "connecting"
                self.status_message = f"正在連線 {target}..."

                # 嘗試查詢可用動作清單（同時驗證口令與通道）
                try:
                    act_resp = await stub.ListTriggerableActions(
                        api_pb2.ListTriggerableActionsRequest(),
                        metadata=self._metadata(),
                        timeout=4.0,
                    )
                    self.available_actions = [
                        {
                            "action_name": a.action_name,
                            "category": a.category,
                            "holdable": bool(a.holdable),
                        }
                        for a in act_resp.actions
                    ]
                except grpc.aio.AioRpcError as err:
                    if err.code() in (grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.RESOURCE_EXHAUSTED):
                        raise

                self.contract_latch.clear()
                self.life_tracker.clear()
                stream = stub.TelemetryStream(
                    api_pb2.TelemetryStreamRequest(),
                    metadata=self._metadata(),
                )
                async for frame in stream:
                    if self._stop_flag:
                        break
                    backoff = 1.0
                    self.last_frame_ts = time.time()
                    self.status = "connected"
                    self.status_message = f"已連線 {target} (20Hz)"
                    snap = frame_to_snapshot(frame, self.zh_bridge, self.contract_latch, self.life_tracker)
                    self.latest_snapshot = snap
                    if self.on_snapshot:
                        res = self.on_snapshot(snap)
                        if asyncio.iscoroutine(res):
                            await res

                if not self._stop_flag:
                    self.status = "offline"
                    self.status_message = "遙測串流已結束，準備重新連線..."

            except asyncio.CancelledError:
                break
            except grpc.aio.AioRpcError as err:
                code = err.code()
                if code == grpc.StatusCode.UNAUTHENTICATED:
                    self.status = "auth_error"
                    self.status_message = "訪問口令錯誤或遊戲已更新口令（請至遊戲內 選項 > 通訊 確認）"
                    # 自動嘗試從本機遊戲設定重讀一次新口令
                    setup = inspect_game_telemetry_setup()
                    if setup.get("passphrase_detected") and setup["passphrase_value"] != (self.passphrase or ""):
                        self.passphrase = setup["passphrase_value"]
                    backoff = 3.0
                elif code == grpc.StatusCode.RESOURCE_EXHAUSTED:
                    self.status = "auth_error"
                    self.status_message = "口令嘗試次數過多，遊戲暫時限流 1 秒後重試"
                    backoff = 1.5
                else:
                    self.status = "offline"
                    self.status_message = "離線：等待遊戲啟動或開啟遙測設定"
                    backoff = min(5.0, backoff * 1.5)
            except Exception as exc:
                self.status = "offline"
                self.status_message = f"連線異常：{exc}"
                backoff = min(5.0, backoff * 1.5)
            finally:
                if channel is not None:
                    try:
                        await channel.close()
                    except Exception:
                        pass
                self._channel = None
                self._stub = None

            if not self._stop_flag:
                await asyncio.sleep(backoff)

    async def trigger_action(self, action_name: str, hold_ms: int = 0) -> dict:
        if self._stub is None or self.status not in ("connected", "stale"):
            return {"ok": False, "status": "OFFLINE", "message": "目前未連線至遊戲遙測服務"}
        req = api_pb2.TriggerGameActionRequest(action_name=action_name)
        if hold_ms and hold_ms > 0:
            req.hold_ms = min(10000, int(hold_ms))
        try:
            resp = await self._stub.TriggerGameAction(req, metadata=self._metadata(), timeout=3.0)
            if (
                hold_ms
                and hold_ms > 0
                and resp.status == api_pb2.TRIGGER_GAME_ACTION_STATUS_HOLD_NOT_ALLOWED
            ):
                resp = await self._stub.TriggerGameAction(
                    api_pb2.TriggerGameActionRequest(action_name=action_name),
                    metadata=self._metadata(),
                    timeout=3.0,
                )
            ok = resp.status == api_pb2.TRIGGER_GAME_ACTION_STATUS_OK
            msg = ACTION_STATUS_ZH.get(resp.status, resp.message or "未知回應")
            return {"ok": ok, "status": int(resp.status), "message": msg}
        except grpc.aio.AioRpcError as err:
            return {"ok": False, "status": err.code().name, "message": f"gRPC 錯誤：{err.details() or err.code().name}"}
        except Exception as exc:
            return {"ok": False, "status": "ERROR", "message": f"執行失敗：{exc}"}
