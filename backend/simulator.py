# -*- coding: utf-8 -*-
"""
simulator.py — 20Hz 高擬真純顯示模擬遙測器（21:9 桌機第二螢幕版）。
與 LIVE 欄位完全一致，並內建：
- 每 30 秒循環展示 4 艘飛船：回收者 -> 鐵甲突襲艦 -> 蓋塔克 休恩（同步觸發左下角 SCMDB 尼克斯一號礦物自動彈出視窗） -> RSI 極光 Mk I MR
- 100 秒全特效展示循環：
  0-16s 常態巡航(SCM) -> 16-26s 交戰紅警(飛彈鎖定+前盾閃紅) -> 26-34s 匿蹤(STL+無法地帶+低量子燃料)
  -> 34-46s 校準 QD(NAV 倒數卡) -> 46-64s 量子躍遷(光速流線) -> 64-82s 進場降落儀 -> 82-100s 觸地評等與復位。
步戰同步展示：正常 -> 極寒(-68°C) -> 高輻射/低飽食口渴 -> 重傷倒地待機 -> 恢復健康。
"""
import asyncio
import math
import time
from typing import Any, Callable, Optional

from backend.zh_bridge import ZhBridge


SHOWCASE_SHIPS = [
    {
        "name_zh": "聖盾 回收者",
        "name_en": "Aegis Reclaimer",
        "class_name": "AEGS_Reclaimer",
        "manufacturer_zh": "聖盾動力",
        "manufacturer_en": "Aegis Dynamics",
    },
    {
        "name_zh": "德雷克 鐵甲 突襲",
        "name_en": "Drake Ironclad Assault",
        "class_name": "DRAK_Ironclad_Assault",
        "manufacturer_zh": "德雷克星際",
        "manufacturer_en": "Drake Interplanetary",
    },
    {
        "name_zh": "蓋塔克 休恩",
        "name_en": "Gatac Hyun",
        "class_name": "GAMA_Hyun",
        "manufacturer_zh": "蓋塔克製造",
        "manufacturer_en": "Gatac Manufacture",
    },
    {
        "name_zh": "RSI 極光 Mk I MR",
        "name_en": "RSI Aurora Mk I MR",
        "class_name": "RSI_Aurora_GS_MR",
        "manufacturer_zh": "羅伯茨太空工業",
        "manufacturer_en": "Roberts Space Industries",
    },
]


class TelemetrySimulator:
    """20Hz 模擬遙測資料產生器（純唯讀顯示用）。"""

    def __init__(self, zh_bridge: ZhBridge, on_snapshot: Optional[Callable[[dict], Any]] = None):
        self.zh_bridge = zh_bridge
        self.on_snapshot = on_snapshot
        self.running: bool = False
        self._task: Optional[asyncio.Task] = None
        self._seq: int = 0
        self._t0: float = 0.0

    async def start(self) -> None:
        await self.stop()
        self.running = True
        self._t0 = time.time()
        self._seq = 0
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self.running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    def _build_frame(self, elapsed: float) -> dict:
        self._seq += 1
        now_s = time.time()
        cycle = elapsed % 100.0
        loop_idx = int(elapsed // 100.0)
        is_landed = False
        gear_code, gear_zh = 1, "收起"
        dest = {"id": "Levski", "zh": "列夫斯基", "en": "Levski"}
        jurisdiction = {"id": "UEE", "zh": "聯合地球帝國", "en": "UEE"}
        armistice = False

        # 四向護盾預設健康值（交戰段會動態壓低前盾）
        f_sh = round(0.86 + 0.12 * math.sin(elapsed * 0.35), 3)
        b_sh = round(0.96 + 0.03 * math.cos(elapsed * 0.2), 3)
        l_sh = round(0.92 + 0.06 * math.sin(elapsed * 0.28 + 1.0), 3)
        r_sh = round(0.93 + 0.05 * math.cos(elapsed * 0.31 + 0.5), 3)

        if cycle < 16.0:
            # 階段 1：SCM 常態軌道巡航（藍青主題）
            qt_state, qt_zh = 2, "待機"
            qt_spool, qt_cal = 0.0, 0.0
            qt_eta, qt_dist = None, None
            master_code, master_zh = 2, "戰鬥 (SCM)"
            spd_mps = 240.0 + 135.0 * math.sin(elapsed * 0.45) + 24.0 * math.cos(elapsed * 1.1)
            radar_alt = 2400.0 + 600.0 * math.sin(elapsed * 0.28)
            sea_alt = radar_alt + 620.0
            vspeed = 18.0 * math.cos(elapsed * 0.28)
            g_cur = 1.65 + 1.1 * math.sin(elapsed * 0.9)
            boost_engaged = spd_mps > 345.0
            boost_res = 0.82 + 0.14 * math.cos(elapsed * 0.2)
            atm_density = 0.04
            hit_st, misl_st, prox_st = "nominal", "nominal", "nominal"
        elif cycle < 26.0:
            # 階段 2：交戰紅警演示（飛彈鎖定 → 中彈前盾跌破 25% 閃紅）
            qt_state, qt_zh = 2, "待機"
            qt_spool, qt_cal = 0.0, 0.0
            qt_eta, qt_dist = None, None
            master_code, master_zh = 2, "戰鬥 (SCM)"
            spd_mps = 310.0 + 95.0 * math.sin(elapsed * 1.3)
            radar_alt = 1850.0 + 250.0 * math.sin(elapsed * 0.6)
            sea_alt = radar_alt + 620.0
            vspeed = 24.0 * math.cos(elapsed * 0.7)
            g_cur = 3.2 + 1.8 * abs(math.sin(elapsed * 1.5))
            boost_engaged = True
            boost_res = 0.56 + 0.12 * math.cos(elapsed * 0.8)
            atm_density = 0.05
            prox_st = "nominal"
            if cycle < 20.0:
                misl_st, hit_st = "major_flashing", "nominal"
                f_sh = 0.64
            else:
                p_hit = (cycle - 20.0) / 6.0
                misl_st, hit_st = "nominal", "minor_flashing"
                f_sh = round(max(0.18, 0.62 - p_hit * 0.44), 3)
                l_sh = round(max(0.28, 0.82 - p_hit * 0.35), 3)
        elif cycle < 34.0:
            # 階段 3：STL 匿蹤模式（暗綠主題＋無法地帶管轄區切換）
            qt_state, qt_zh = 2, "待機"
            qt_spool, qt_cal = 0.0, 0.0
            qt_eta, qt_dist = None, None
            master_code, master_zh = 3, "匿蹤 (STEALTH)"
            jurisdiction = {"id": "Unclaimed", "zh": "無法地帶", "en": "Unclaimed"}
            spd_mps = 145.0 + 25.0 * math.sin(elapsed * 0.4)
            radar_alt = 1400.0 + 180.0 * math.sin(elapsed * 0.3)
            sea_alt = radar_alt + 520.0
            vspeed = 4.0 * math.cos(elapsed * 0.3)
            g_cur = 1.08 + 0.2 * math.sin(elapsed * 0.6)
            boost_engaged = False
            boost_res = 0.88
            atm_density = 0.02
            hit_st, misl_st, prox_st = "nominal", "nominal", "nominal"
        elif cycle < 46.0:
            # 階段 4：NAV 亮紫主題＋校準 QD（倒數大卡顯示）
            p = (cycle - 34.0) / 12.0
            qt_state, qt_zh = 3, "校準目標中"
            qt_spool = round(min(1.0, p * 1.15), 3)
            qt_cal = round(min(1.0, max(0.0, (p - 0.08) / 0.92)), 3)
            qt_eta, qt_dist = None, 2.4e9
            master_code, master_zh = 1, "導航 (NAV)"
            spd_mps = 120.0 - 40.0 * p
            radar_alt = None
            sea_alt = None
            vspeed = 0.0
            g_cur = 1.0 + 0.2 * math.sin(elapsed * 0.8)
            boost_engaged = False
            boost_res = 0.96
            atm_density = 0.0
            hit_st, misl_st, prox_st = "nominal", "nominal", "nominal"
        elif cycle < 64.0:
            # 階段 5：量子躍遷飛向星球（倒數大卡＋星際光速流線）
            p = (cycle - 46.0) / 18.0
            qt_state, qt_zh = 4, "量子航行中"
            qt_spool, qt_cal = 1.0, 1.0
            qt_eta = round(max(0.0, (1.0 - p) * 18.0), 1)
            qt_dist = round(max(0.0, (1.0 - p) * 2.4e9), 1)
            master_code, master_zh = 1, "導航 (NAV)"
            spd_mps = 980.0 + 60.0 * math.sin(elapsed * 0.7)
            radar_alt = None
            sea_alt = None
            vspeed = 0.0
            g_cur = 1.05 + 0.12 * math.sin(elapsed * 0.8)
            boost_engaged = False
            boost_res = 0.99
            atm_density = 0.0
            hit_st, misl_st, prox_st = "nominal", "nominal", "nominal"
        elif cycle < 82.0:
            # 階段 6：進場下降大氣層（高度 < 200m 顯示精準降落儀）
            p = (cycle - 64.0) / 18.0
            qt_state, qt_zh = 5 if p < 0.25 else 2, "冷卻中" if p < 0.25 else "待機"
            qt_spool, qt_cal = 0.0, 0.0
            qt_eta, qt_dist = None, None
            master_code, master_zh = 2, "戰鬥 (SCM)"
            spd_mps = 260.0 * (1.0 - p * 0.92)
            radar_alt = max(12.0, 5600.0 * ((1.0 - p) ** 2.3))
            sea_alt = radar_alt + 240.0
            vspeed = -max(0.45, 16.0 * (1.0 - p * 0.95))
            g_cur = 1.15 + 0.4 * math.sin(elapsed * 1.1)
            boost_engaged = False
            boost_res = 0.92
            atm_density = round(min(1.20, 0.05 + 1.15 * p), 3)
            gear_code, gear_zh = (3, "已展開") if p > 0.55 else (1, "收起")
            hit_st, misl_st = "nominal", "nominal"
            prox_st = "minor_on" if radar_alt < 350.0 else "nominal"
        else:
            # 階段 7：觸地著陸完成（彈出著陸評等徽章＋切回 UEE 安全區）
            is_landed = True
            armistice = True
            gear_code, gear_zh = 3, "已展開"
            qt_state, qt_zh = 2, "待機"
            qt_spool, qt_cal = 0.0, 0.0
            qt_eta, qt_dist = None, None
            master_code, master_zh = 2, "戰鬥 (SCM)"
            spd_mps = 0.0
            radar_alt = 0.0
            sea_alt = 240.0
            vspeed = 0.0
            g_cur = 1.0
            boost_engaged = False
            boost_res = 1.0
            atm_density = 1.18
            hit_st, misl_st, prox_st = "nominal", "nominal", "nominal"

        spd_mps = round(max(0.0, spd_mps), 1)
        g_cur = round(max(0.4, g_cur), 2)
        if radar_alt is not None:
            radar_alt = round(max(0.0, radar_alt), 1)
        if sea_alt is not None:
            sea_alt = round(max(0.0, sea_alt), 1)
        heading = round((elapsed * 14.0 + 18.0 * math.sin(elapsed * 0.25)) % 360.0, 1)
        # 氫燃料緩慢消耗以展示續航預估，量子燃料於 STL/QD 校準前段展示低電量警示 (12%)
        h_fuel = round(max(0.28, 0.94 - cycle * 0.0014), 4)
        q_fuel = 0.12 if (28.0 <= cycle < 37.0) else round(max(0.32, 0.78 - (elapsed % 900.0) * 0.0004), 4)
        sh_lvl = round((f_sh + b_sh + l_sh + r_sh) / 4.0, 3)

        # 步戰狀態輪播（極寒 -> 高輻射/飢渴警示 -> 重傷倒地待機 -> 恢復健康）
        is_downed = 46.0 <= cycle < 54.0
        hp_val = 24.0 if is_downed else (32.0 if (40.0 <= cycle < 46.0) else 98.0)
        ox_val = 62.0 if (34.0 <= cycle < 46.0) else 100.0
        hunger_val = round(max(18.0, 86.0 - cycle * 0.55), 1) if cycle < 54.0 else 86.0
        thirst_val = round(max(14.0, 79.0 - cycle * 0.62), 1) if cycle < 54.0 else 79.0
        ext_temp = -68.4 if (22.0 <= cycle < 34.0) else round(-36.5 + 2.2 * math.sin(elapsed * 0.1), 1)
        rad_rate = 1.42 if (34.0 <= cycle < 46.0) else 0.0
        breath_ok = not (34.0 <= cycle < 46.0)
        hr = 112.0 if is_downed else round(68.0 + 8.0 * math.sin(elapsed * 0.3), 0)

        # 效能卡頓判讀演示（多數時間流暢，偶爾展示伺服器或 GPU 高負載）
        if 18.0 <= cycle < 26.0:
            cli_fps = round(42.0 + 4.0 * math.sin(elapsed * 1.1), 1)
            srv_fps = round(27.6 + 0.8 * math.sin(elapsed * 0.5), 1)
            gpu_ratio = 0.90
            pkt_loss = 0.0
            hitch = 0
        elif 66.0 <= cycle < 74.0:
            cli_fps = round(68.0 + 4.0 * math.sin(elapsed * 0.6), 1)
            srv_fps = round(14.5 + 1.5 * math.sin(elapsed * 0.7), 1)
            gpu_ratio = 0.68
            pkt_loss = 0.0
            hitch = 3
        elif 38.0 <= cycle < 44.0:
            cli_fps = round(70.0 + 3.0 * math.sin(elapsed * 0.6), 1)
            srv_fps = round(28.5 + 0.9 * math.sin(elapsed * 0.33), 1)
            gpu_ratio = 0.65
            pkt_loss = 2.8
            hitch = 0
        else:
            cli_fps = round(72.0 + 6.0 * math.sin(elapsed * 0.65) + 2.0 * math.cos(elapsed * 1.4), 1)
            srv_fps = round(28.8 + 1.4 * math.sin(elapsed * 0.33), 1)
            gpu_ratio = 0.74
            pkt_loss = 0.0
            hitch = 0
        frame_ms = round(1000.0 / max(15.0, cli_fps), 1)
        ping_ms = round(37.0 + 7.0 * math.sin(elapsed * 0.45), 1)
        vram_used = int(round(9150 + 460 * math.sin(elapsed * 0.18)))

        gunfire = round(max(0.0, math.sin(elapsed * 3.8)) * 0.68, 3) if (16.0 <= cycle < 26.0) else 0.0
        stick_shaker = round(min(1.0, max(0.0, (g_cur - 2.3) * 0.75)), 3)

        # 合約時限警示演示（一般 -> <5 分鐘琥珀 -> <1 分鐘紅閃 -> 重置）
        if cycle < 55.0:
            eta_left = 1080 - cycle * 3.0
        elif cycle < 72.0:
            eta_left = 240 - (cycle - 55.0) * 6.0
        elif cycle < 86.0:
            eta_left = max(12.0, 52.0 - (cycle - 72.0) * 2.8)
        else:
            eta_left = 1620.0

        contract_obj = {
            "revision": 1,
            "details_revision": 1,
            "pending": False,
            "title_zh": "列夫斯基哨站清剿合約",
            "title_en": "Levski Outpost Sweep",
            "giver_zh": "尼克斯維安局",
            "current_objective": "清除區域敵對威脅並回收加密晶體",
            "current_objective_zh": "清除區域敵對威脅並回收加密晶體",
            "objectives_completed": 2,
            "objectives_total": 3,
            "ends_at_unix_ms": int((now_s + eta_left) * 1000),
        }

        # 星際公民遊戲內宇宙年份 = 現實年份 + 930 年
        univ_ms = int((now_s + 930 * 365.2425 * 86400) * 1000)
        sim_uec = 627010603 + loop_idx * 45000 + (45000 if is_landed else 0)
        ship_info = SHOWCASE_SHIPS[int(elapsed // 30.0) % len(SHOWCASE_SHIPS)]

        return {
            "header": {
                "sequence": self._seq,
                "game_time_unix_ms": int(time.time() * 1000),
            },
            "game": {
                "state_code": 3,
                "state_zh": "遊戲內",
                "menu_open": False,
                "game_mode": "SC_Default",
                "debug": {
                    "fps": cli_fps,
                    "frame_time_ms": frame_ms,
                    "main_thread_ms": round(frame_ms * 0.58, 1),
                    "render_thread_ms": round(frame_ms * 0.42, 1),
                    "gpu_ms": round(frame_ms * gpu_ratio, 1),
                    "vram": {"used_mb": vram_used, "budget_mb": 12288},
                    "network": {
                        "ping_ms": ping_ms,
                        "packet_loss_percent": pkt_loss,
                        "bps_in": int(420000 + 85000 * math.sin(elapsed * 0.8)),
                        "bps_out": int(68000 + 12000 * math.cos(elapsed * 0.9)),
                    },
                    "server": {
                        "fps": srv_fps,
                        "min_frame_time_ms": round(1000.0 / 31.5, 1),
                        "max_frame_time_ms": round(1000.0 / max(10.0, srv_fps - 4.0), 1),
                        "hitch_count": hitch,
                    },
                    "universe_time_unix_ms": univ_ms,
                    "shard_name": "us-east-shard-042",
                },
            },
            "actor": {
                "vitals": {
                    "health": {"current": hp_val, "max": 100.0, "ratio": round(hp_val / 100.0, 3)},
                    "oxygen": {"current": ox_val, "max": 100.0, "ratio": round(ox_val / 100.0, 3)},
                    "hunger": {"current": hunger_val, "max": 100.0, "ratio": round(hunger_val / 100.0, 3)},
                    "thirst": {"current": thirst_val, "max": 100.0, "ratio": round(thirst_val / 100.0, 3)},
                    "body_temperature": {"current": 36.6, "max": 40.0, "ratio": 0.915},
                    "heart_rate": hr,
                    "gravity": 1.0,
                    "pressure": 1.0,
                    "intoxication_level": 0,
                    "is_downed": is_downed,
                    "is_dead": False,
                    "life_state": "downed" if is_downed else "normal",
                },
                "environment": {
                    "external_temperature": ext_temp,
                    "ambient_radiation_rate": rad_rate,
                    "breathable_atmosphere": breath_ok,
                },
                "state": {
                    "locomotion_code": 3,
                    "locomotion_zh": "已入座",
                    "crew_role_code": 1,
                    "crew_role_zh": "駕駛員",
                    "seat_name": "駕駛座",
                    "uec_balance": sim_uec,
                    "operator_mode_code": 8 if qt_state in (3, 4) else 2,
                    "operator_mode_zh": "量子導航" if qt_state in (3, 4) else "飛行",
                    "crime_stat": 3,
                    "player_name": "Pilot_TW",
                    "location": {
                        "hierarchy": [
                            {"id": "Nyx", "zh": "尼克斯星系", "en": "Nyx"},
                            {"id": "Nyx1", "zh": "尼克斯一號", "en": "Nyx I"},
                            {"id": "Levski", "zh": "列夫斯基", "en": "Levski"},
                        ],
                        "path_display": "尼克斯星系 › 尼克斯一號 › 列夫斯基",
                        "jurisdiction": jurisdiction,
                        "armistice_zone": armistice,
                    },
                    "tracked_contract": contract_obj,
                },
            },
            "vehicle": {
                "name_zh": ship_info["name_zh"],
                "name_en": ship_info["name_en"],
                "class_name": ship_info["class_name"],
                "manufacturer_zh": ship_info["manufacturer_zh"],
                "manufacturer_en": ship_info["manufacturer_en"],
                "type_zh": "太空飛船",
                "lights_enabled": True,
                "doors": {
                    "open": "關閉",
                    "is_open": False,
                    "lock": "已上鎖",
                    "is_locked": True,
                },
                "annunciators": {
                    "pwr": "nominal",
                    "wpn": "nominal",
                    "thr": "nominal",
                    "shld": "nominal",
                    "cool": "nominal",
                    "qdrv": "nominal",
                    "radr": "nominal",
                    "prox": prox_st,
                    "hit": hit_st,
                    "misl": misl_st,
                },
                "flight": {
                    "state": {
                        "is_landed": is_landed,
                        "gear": gear_zh,
                        "gear_zh": gear_zh,
                        "gear_code": gear_code,
                        "gear_deployed": gear_code == 3,
                        "vtol": "收起",
                        "vtol_zh": "收起",
                        "vtol_code": 1,
                        "vtol_deployed": False,
                        "transformation": "無",
                        "transformation_zh": "無",
                        "transformation_code": 0,
                        "transformation_deployed": None,
                    },
                    "settings": {
                        "ifcs_coupled": {"enabled": True, "active": True},
                        "ifcs_esp": {"enabled": True, "active": True},
                        "ifcs_gravity_compensation": {"enabled": True, "active": True},
                        "ifcs_g_safe": {"enabled": True, "active": True},
                        "ifcs_cruise_mode": {"enabled": True, "active": qt_state == 4},
                        "ifcs_spacebreak_enables_boost": False,
                        "ifcs_speed_limiter": {"enabled": True, "active": True},
                        "ifcs_proximity_assist": {"enabled": True, "active": True},
                        "ifcs_proximity_assist_landing": {"enabled": True, "active": True},
                        "ifcs_stability": {"enabled": True, "active": True},
                        "ifcs_core": {"enabled": True, "active": True},
                        "ifcs_wind_compensation": {"enabled": True, "active": atm_density > 0.05},
                        "ifcs_g_safe_disabled_by_boost": boost_engaged,
                        "ifcs_command_behaviour": {"enabled": True, "active": True},
                        "advanced_hud_enabled_scm": True,
                        "advanced_hud_enabled_nav": True,
                        "advanced_hud_labels": True,
                        "course_prediction": True,
                        "flight_light_amplification": False,
                    },
                    "instruments": {
                        "speed_mps": spd_mps,
                        "speed_kmh": round(spd_mps * 3.6, 0),
                        "hydrogen_fuel": h_fuel,
                        "quantum_fuel": q_fuel,
                        "g_meter": {"current": g_cur, "max": 5.0, "ratio": min(1.0, g_cur / 6.0)},
                        "boost": {
                            "engaged": boost_engaged,
                            "output": 0.90 if boost_engaged else 0.0,
                            "reserves": round(boost_res, 3),
                            "critical": boost_res < 0.15,
                        },
                        "altitude": sea_alt,
                        "radar_altitude": radar_alt,
                        "vertical_speed": round(vspeed, 2),
                        "atmospheric_density": atm_density,
                        "heading": heading,
                    },
                },
                "power": {
                    "powerplants": True,
                    "engines": True,
                    "weapons": True,
                    "coolers": True,
                    "life_support": True,
                    "gravity_generators": True,
                    "sensors": True,
                    "shield_generators": True,
                    "shield_emitters": True,
                },
                "shields": {
                    "level": sh_lvl,
                    "faces": [f_sh, b_sh, l_sh, r_sh],
                    "front": f_sh,
                    "back": b_sh,
                    "left": l_sh,
                    "right": r_sh,
                },
                "health": 0.98,
                "master_mode": {"mode_code": master_code, "mode_zh": master_zh, "spooled": True},
                "quantum_travel": {
                    "state_code": qt_state,
                    "state_zh": qt_zh,
                    "spool_ratio": qt_spool,
                    "calibration_ratio": qt_cal,
                    "destination": dest if qt_state in (3, 4) else None,
                    "eta_seconds": qt_eta,
                    "remaining_distance_m": qt_dist,
                },
            },
            "weapons": {
                "preset_index": 0,
                "preset_name": "全部艦砲 (ALL)",
                "decoy": 48,
                "noise": 5,
                "weapons": [
                    {"name_zh": "CF-557 凱默 雷射連發砲", "name_en": "CF-557 Galdereen", "is_powered": True, "ready_to_fire": qt_state != 4, "contained_in_preset": True},
                    {"name_zh": "CF-557 凱默 雷射連發砲", "name_en": "CF-557 Galdereen", "is_powered": True, "ready_to_fire": qt_state != 4, "contained_in_preset": True},
                    {"name_zh": "CF-557 凱默 雷射連發砲", "name_en": "CF-557 Galdereen", "is_powered": True, "ready_to_fire": qt_state != 4, "contained_in_preset": True},
                    {"name_zh": "CF-557 凱默 雷射連發砲", "name_en": "CF-557 Galdereen", "is_powered": True, "ready_to_fire": qt_state != 4, "contained_in_preset": True},
                ],
                "settings": {
                    "fallback_convergence_distance": False,
                    "magnified_ui": False,
                    "precision_lines": True,
                    "staggered_fire": False,
                    "use_lag_pips": False,
                    "use_single_pips": False,
                    "use_fading_pips": True,
                    "gimbals_locked": False,
                },
            },
            "turret": {"light_amplification": False},
            "force_feedback": {
                "angular": {
                    "x": {"resistance": round(0.18 + 0.14 * abs(math.sin(elapsed * 0.7)), 3), "damping": 0.42},
                    "y": {"resistance": round(0.22 + 0.11 * abs(math.cos(elapsed * 0.6)), 3), "damping": 0.36},
                    "z": {"resistance": round(0.14 + 0.09 * abs(math.sin(elapsed * 0.5)), 3), "damping": 0.28},
                },
                "linear": {
                    "x": {"resistance": 0.12, "damping": 0.35},
                    "y": {"resistance": round(0.26 + 0.2 * abs(math.sin(elapsed * 0.3)), 3), "damping": 0.45},
                    "z": {"resistance": 0.19, "damping": 0.31},
                },
                "gunfire": gunfire,
                "stick_shaker": stick_shaker,
            },
            "loadout": {
                "in_hand": {"class_name": "none", "name_zh": "空手", "name_en": "Empty"},
                "primary": {"class_name": "gmni_lmg_ballistic_01", "name_zh": "裁決 輕機槍", "name_en": "FS-9 LMG"},
                "secondary": {"class_name": "behr_rifle_ballistic_01", "name_zh": "P4-AR 突擊步槍", "name_en": "P4-AR Rifle"},
                "sidearm": {"class_name": "curelife_medgun", "name_zh": "醫護寶 醫療槍", "name_en": "ParaMed Medical Device"},
                "utility_1": {"class_name": "grin_multitool_01", "name_zh": "焦焰 多功能工具", "name_en": "Pyro RYT Multi-Tool"},
                "utility_2": {"class_name": "mining_gadget_sabir", "name_zh": "薩比爾 採礦輔助模組", "name_en": "Sabir Mining Gadget"},
                "armor": {
                    "helmet": {"class_name": "rsi_armor_heavy_helmet_01_01_01", "name_zh": "ADP 重型頭盔", "name_en": "ADP Heavy Helmet"},
                    "undersuit": {"class_name": "rsi_undersuit_01_01_01", "name_zh": "奧德賽 II 基礎服", "name_en": "Odyssey II Undersuit"},
                    "core": {"class_name": "rsi_armor_heavy_core_01_01_01", "name_zh": "ADP 重型胸甲", "name_en": "ADP Heavy Core"},
                    "arms": {"class_name": "rsi_armor_heavy_arms_01_01_01", "name_zh": "莫羅佐夫 臂甲", "name_en": "Morozov Arms"},
                    "legs": {"class_name": "rsi_armor_heavy_legs_01_01_01", "name_zh": "ADP 重型腿甲", "name_en": "ADP Heavy Legs"},
                    "backpack": {"class_name": "rsi_utility_heavy_backpack_01_01_01", "name_zh": "阿登 戰術背包", "name_en": "Arden Backpack"},
                },
            },
            "events": [],
        }

    async def _loop(self) -> None:
        while self.running:
            elapsed = time.time() - self._t0
            snap = self._build_frame(elapsed)
            if self.on_snapshot:
                res = self.on_snapshot(snap)
                if asyncio.iscoroutine(res):
                    await res
            await asyncio.sleep(0.05)  # 20Hz
