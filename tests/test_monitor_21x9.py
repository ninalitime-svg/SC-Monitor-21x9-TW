# -*- coding: utf-8 -*-
"""
test_monitor_21x9.py — 《星際公民》桌機第二螢幕 21:9 純顯示版單元測試。
驗證共用 Pro 版模型路徑、著陸評等 4 級繁中判定、航程統計累計與歸零、
純唯讀伺服器安全性（無 /api/action）、以及零系統 Emoji / 零常見簡體字。
"""
import json
import re
import socket
import struct
import sys
import unittest
from pathlib import Path

from aiohttp.test_utils import AioHTTPTestCase

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import app as monitor_app

from backend.gamelog_tracker import GameLogLoadoutTracker
from backend.paths import (
    get_shared_models_dir,
    get_shared_p4k_index_path,
    is_using_shared_models,
)
from backend.server import MonitorServer
from backend.session_tracker import SessionAnalyticsTracker, classify_landing
from backend.telemetry_manager import _clean_float, frame_to_snapshot
from backend.zh_bridge import ZhBridge
from sc.game.telemetry.v1 import api_pb2, types_pb2

EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF]")
COMMON_SIMP_CHARS = set("体国发开关门飞舰护电达经网连线设检译载")


class TestSharedPaths(unittest.TestCase):
    def test_shared_pro_models_detected(self):
        self.assertTrue(is_using_shared_models())
        models_dir = get_shared_models_dir()
        self.assertTrue(models_dir.is_dir())
        self.assertIn("星際公民駕駛艙副屏_Pro", str(models_dir))
        idx = get_shared_p4k_index_path()
        self.assertTrue(str(idx).endswith("p4k_mesh_index.json"))


class TestSessionAnalytics(unittest.TestCase):
    def test_landing_grades(self):
        g1 = classify_landing(0.4)
        self.assertEqual(g1["grade_code"], "butter")
        self.assertEqual(g1["grade_zh"], "絲滑著陸")
        self.assertEqual(g1["stars"], 5)

        g2 = classify_landing(1.2)
        self.assertEqual(g2["grade_code"], "smooth")
        self.assertEqual(g2["grade_zh"], "平穩著陸")

        g3 = classify_landing(3.1)
        self.assertEqual(g3["grade_code"], "firm")
        self.assertEqual(g3["grade_zh"], "重著陸")

        g4 = classify_landing(5.8)
        self.assertEqual(g4["grade_code"], "hard")
        self.assertEqual(g4["grade_zh"], "硬著陸")

    def _base_snap(self, landed=False, spd=100.0, alt=50.0, vs=-0.5, g=1.2, hit="nominal", misl="nominal", qt=2, decoy=20, noise=10, arm=True):
        return {
            "actor": {
                "state": {
                    "location": {
                        "path_display": "尼克斯星系 › 列夫斯基",
                        "armistice_zone": arm,
                    }
                }
            },
            "vehicle": {
                "class_name": "RSI_Polaris",
                "name_zh": "RSI 北極星",
                "annunciators": {"hit": hit, "misl": misl},
                "flight": {
                    "state": {"is_landed": landed},
                    "instruments": {
                        "speed_mps": spd,
                        "radar_altitude": alt,
                        "vertical_speed": vs,
                        "g_meter": {"current": g, "max": g},
                    },
                },
                "quantum_travel": {"state_code": qt, "destination": {"zh": "尼克斯一號"}},
            },
            "weapons": {"decoy": decoy, "noise": noise},
            "events": [],
        }

    def test_landing_and_session_counters(self):
        tr = SessionAnalyticsTracker()
        tr.process_snapshot(self._base_snap(landed=False, spd=200.0, alt=120.0, vs=-0.5, g=2.8, decoy=20, noise=10), now_ts=10.0)
        tr.process_snapshot(self._base_snap(landed=False, spd=260.0, alt=80.0, vs=-0.48, g=3.2, decoy=20, noise=10), now_ts=11.5)
        tr.process_snapshot(self._base_snap(landed=False, spd=320.0, alt=40.0, vs=-0.45, g=4.1, hit="minor_flashing", misl="major_flashing", qt=4, decoy=18, noise=9, arm=False), now_ts=13.0)
        res = tr.process_snapshot(self._base_snap(landed=True, spd=0.0, alt=0.0, vs=-0.42, g=1.0, qt=2, decoy=18, noise=9, arm=False), now_ts=14.0)

        sess = res["session"]
        self.assertGreaterEqual(sess["flight_seconds"], 3.0)
        self.assertEqual(sess["top_speed_mps"], 320.0)
        self.assertEqual(sess["peak_g"], 4.1)
        self.assertEqual(sess["landings"], 1)
        self.assertEqual(sess["hits_taken"], 1)
        self.assertEqual(sess["missile_locks"], 1)
        self.assertEqual(sess["decoy_used"], 2)
        self.assertEqual(sess["noise_used"], 1)
        self.assertEqual(sess["quantum_jumps"], 1)
        self.assertEqual(res["landing"]["last"]["grade_zh"], "絲滑著陸")
        self.assertEqual(res["landing"]["best"]["grade_zh"], "絲滑著陸")

        # 驗證事件跑馬燈包含離場／告警／著陸
        texts = " ".join(e["text"] for e in res["ticker_events"])
        self.assertIn("自由交戰", texts)
        self.assertIn("絲滑著陸", texts)

        # 重置歸零
        tr.reset()
        after = tr.process_snapshot(self._base_snap(landed=True, spd=0.0, alt=0.0, vs=0.0, g=1.0), now_ts=20.0)
        self.assertEqual(after["session"]["landings"], 0)
        self.assertEqual(after["session"]["hits_taken"], 0)
        self.assertEqual(after["session"]["kills"], 0)
        self.assertEqual(after["session"]["uec_delta"], 0)
        self.assertIsNone(after["landing"]["last"])

    def test_uec_delta_kills_and_contracts_tracking(self):
        tr = SessionAnalyticsTracker()
        s1 = self._base_snap(landed=False, spd=120.0, alt=50.0)
        s1["actor"]["state"]["player_name"] = "Pilot_TW"
        s1["actor"]["state"]["uec_balance"] = 1000000
        s1["actor"]["state"]["tracked_contract"] = {
            "title_zh": "列夫斯基清剿",
            "objectives_completed": 1,
            "objectives_total": 2,
        }
        r1 = tr.process_snapshot(s1, now_ts=10.0)
        self.assertEqual(r1["session"]["uec_delta"], 0)
        self.assertEqual(r1["session"]["kills"], 0)
        self.assertEqual(r1["session"]["contracts_completed"], 0)

        s2 = self._base_snap(landed=False, spd=120.0, alt=50.0)
        s2["actor"]["state"]["player_name"] = "Pilot_TW"
        s2["actor"]["state"]["uec_balance"] = 1250000
        s2["actor"]["state"]["tracked_contract"] = {
            "title_zh": "列夫斯基清剿",
            "objectives_completed": 2,
            "objectives_total": 2,
        }
        evs = [
            {"category": "交戰", "text": "陣亡紀錄：Pirate_01（擊倒者：Pilot_TW）", "level": "danger", "kind": "actor_death", "victim": "Pirate_01", "killer": "Pilot_TW"},
            {"category": "交戰", "text": "陣亡紀錄：Other_NPC（擊倒者：OtherPlayer）", "level": "danger", "kind": "actor_death", "victim": "Other_NPC", "killer": "OtherPlayer"},
        ]
        r2 = tr.process_snapshot(s2, log_events=evs, now_ts=12.0)
        self.assertEqual(r2["session"]["uec_delta"], 250000)
        self.assertEqual(r2["session"]["kills"], 1)
        self.assertEqual(r2["session"]["contracts_completed"], 1)
        self.assertTrue(any(e.get("kind") == "kill" for e in r2.get("timeline_events", [])))

        # 驗證模擬示範資料內含豐富戰況時間軸事件
        tr.seed_demo_data()
        demo = tr.process_snapshot(s1, now_ts=15.0)
        demo_kinds = {e.get("kind") for e in demo.get("timeline_events", [])}
        self.assertTrue({"quantum", "missile", "hit", "kill", "landing"}.issubset(demo_kinds))

    def test_pilot_events_and_no_spam(self):
        tr = SessionAnalyticsTracker()
        s1 = self._base_snap(landed=True, spd=0.0, alt=0.0)
        s1["actor"]["state"].update({"locomotion_zh": "步行", "crime_stat": 0, "uec_balance": 100000})
        s1["actor"]["vitals"] = {
            "health": {"ratio": 0.95},
            "oxygen": {"ratio": 0.95},
            "hunger": {"ratio": 0.80},
            "thirst": {"ratio": 0.80},
            "is_downed": False,
            "is_dead": False,
            "intoxication_level": 0,
        }
        s1["actor"]["environment"] = {
            "breathable_atmosphere": True,
            "external_temperature": 22.0,
            "ambient_radiation_rate": 0.0,
        }
        tr.process_snapshot(s1, now_ts=10.0)

        # 觸發多種人物狀態切換
        s2 = self._base_snap(landed=True, spd=0.0, alt=0.0)
        s2["actor"]["state"].update({"locomotion_zh": "太空漫步 (EVA)", "crime_stat": 2, "uec_balance": 120000})
        s2["actor"]["vitals"] = {
            "health": {"ratio": 0.28},
            "oxygen": {"ratio": 0.25},
            "hunger": {"ratio": 0.15},
            "thirst": {"ratio": 0.12},
            "is_downed": True,
            "is_dead": False,
            "intoxication_level": 2,
        }
        s2["actor"]["environment"] = {
            "breathable_atmosphere": False,
            "external_temperature": -68.4,
            "ambient_radiation_rate": 1.4,
        }
        r2 = tr.process_snapshot(s2, now_ts=12.0)
        cats = {e["category"] for e in r2["ticker_events"]}
        self.assertTrue({"狀態", "治安", "財務", "生理", "環境", "醫療"}.issubset(cats))
        cnt_after_trigger = len(r2["ticker_events"])

        # 重複相同狀態不得洗頻
        r3 = tr.process_snapshot(s2, now_ts=13.0)
        self.assertEqual(len(r3["ticker_events"]), cnt_after_trigger)

    def test_simulator_100s_full_effects_cycle(self):
        from backend.simulator import TelemetrySimulator
        import datetime
        sim = TelemetrySimulator(ZhBridge())
        f_red_misl = sim._build_frame(18.0)
        self.assertEqual(f_red_misl["vehicle"]["annunciators"]["misl"], "major_flashing")
        f_red_hit = sim._build_frame(25.0)
        self.assertEqual(f_red_hit["vehicle"]["annunciators"]["hit"], "minor_flashing")
        self.assertLess(f_red_hit["vehicle"]["shields"]["front"], 0.30)
        f_cold = sim._build_frame(28.0)
        self.assertLess(f_cold["actor"]["environment"]["external_temperature"], -50.0)
        self.assertEqual(f_cold["vehicle"]["master_mode"]["mode_code"], 3)
        self.assertLess(f_cold["vehicle"]["flight"]["instruments"]["quantum_fuel"], 0.15)
        self.assertEqual(f_cold["actor"]["state"]["location"]["jurisdiction"]["zh"], "無法地帶")
        f_qt_cal = sim._build_frame(40.0)
        self.assertEqual(f_qt_cal["vehicle"]["quantum_travel"]["state_code"], 3)
        self.assertGreater(f_qt_cal["actor"]["environment"]["ambient_radiation_rate"], 0.5)
        f_down = sim._build_frame(50.0)
        self.assertTrue(f_down["actor"]["vitals"]["is_downed"])
        self.assertEqual(f_down["vehicle"]["quantum_travel"]["state_code"], 4)
        f_app = sim._build_frame(78.0)
        self.assertLess(f_app["vehicle"]["flight"]["instruments"]["radar_altitude"], 200.0)
        self.assertTrue(f_app["vehicle"]["flight"]["state"]["gear_deployed"])
        f_land = sim._build_frame(86.0)
        self.assertTrue(f_land["vehicle"]["flight"]["state"]["is_landed"])
        univ_year = datetime.datetime.fromtimestamp(
            f_land["game"]["debug"]["universe_time_unix_ms"] / 1000.0, tz=datetime.timezone.utc
        ).year
        self.assertGreaterEqual(univ_year, 2950)

        # 驗證未連線模擬模式每 30 秒循環 4 艘飛船，且第 60~90 秒休恩時段位於尼克斯一號以觸發左下角 SCMDB 礦物視窗
        expected_order = [
            "AEGS_Reclaimer",
            "DRAK_Ironclad_Assault",
            "GAMA_Hyun",
            "RSI_Aurora_GS_MR",
        ]
        got_order = [sim._build_frame(i * 30.0 + 5.0)["vehicle"]["class_name"] for i in range(4)]
        self.assertEqual(got_order, expected_order)
        self.assertEqual(sim._build_frame(125.0)["vehicle"]["class_name"], "AEGS_Reclaimer")
        hyun_loc = sim._build_frame(65.0)["actor"]["state"]["location"]["path_display"]
        self.assertTrue("尼克斯一號" in hyun_loc or "Nyx I" in hyun_loc, f"休恩展示期間地點應命中尼克斯一號：{hyun_loc}")

        ships_dir = get_shared_models_dir() / "ships"
        for fn in ("aegs_reclaimer.glb", "drak_ironclad_assault.glb", "gama_hyun.glb", "rsi_aurora_gs_mr.glb"):
            self.assertTrue((ships_dir / fn).is_file(), f"缺少展示飛船模型：{fn}")

    def test_gamelog_drain_events(self):
        zb = ZhBridge()
        gt = GameLogLoadoutTracker(zb)
        gt._absorb_lines(
            "<EquipItem> Class[gmni_lmg_ballistic_01] Port[wep_primary]\n"
            "<Actor Death> CActor::Kill: 'Pirate_01' [123] killed by 'Pilot_TW'\n",
            emit_events=True,
        )
        evs = gt.drain_events()
        self.assertGreaterEqual(len(evs), 2)
        self.assertEqual(gt.drain_events(), [])


class TestReadOnlyServer(AioHTTPTestCase):
    async def get_application(self):
        self.srv = MonitorServer(port=0)
        return self.srv.build_app()

    async def test_status_and_no_action_endpoint(self):
        resp = await self.client.request("GET", "/api/status")
        self.assertEqual(resp.status, 200)
        data = await resp.json()
        self.assertTrue(data["read_only"])
        self.assertTrue(data["shared_models"])

        resp_act = await self.client.request("POST", "/api/action", json={"action_name": "v_lights"})
        self.assertIn(resp_act.status, (404, 405))

        resp_perm = await self.client.request("POST", "/api/device-permission", json={"allow_control": True})
        self.assertIn(resp_perm.status, (404, 405))

        resp_idx = await self.client.request("GET", "/")
        self.assertEqual(resp_idx.status, 200)
        html = await resp_idx.text()
        self.assertIn("艦船飛行", html)
        self.assertIn("步戰模式", html)
        self.assertIn("fixedToolbar", html)
        self.assertIn("fSwoopPurple", html)
        self.assertIn("pSwoopPurple", html)
        self.assertIn("fTopPurpleBar", html)
        self.assertIn("fTopAmberBar", html)
        self.assertIn("sceneLayerA", html)
        self.assertIn("sceneLayerB", html)
        self.assertIn("cvPlanet3D", html)
        self.assertIn("cvFlightOsc", html)
        self.assertIn("btnFontDec", html)
        self.assertIn("btnFontInc", html)
        self.assertIn("btnNextScene", html)
        self.assertIn("btnLanQr", html)
        self.assertIn("lanModal", html)
        self.assertIn("starmapNavOverlay", html)
        self.assertIn("cvStarmapNav", html)
        self.assertIn("smEtaBig", html)
        self.assertIn("miningPlanetOverlay", html)
        self.assertIn("mpTitle", html)
        self.assertIn("mpPrimaryList", html)
        self.assertIn("mpSecondaryRow", html)
        self.assertIn("flightKeybindBox", html)
        self.assertIn("pilotKeybindBox", html)
        self.assertIn("landingCard", html)
        self.assertIn("eqUtility1", html)
        self.assertIn("eqUtility2", html)
        self.assertIn("bg-holo-ship", html)
        self.assertIn("bg-holo-pilot", html)
        self.assertIn("f-scenic-window-spacer", html)
        self.assertIn("p-scenic-window-spacer", html)
        self.assertIn("pt-right-badges", html)
        self.assertIn("fxEdgeAura", html)
        self.assertIn("fxAlertBanner", html)
        self.assertIn("fxQtWarp", html)
        self.assertIn("approachMeter", html)
        self.assertIn("landingToast", html)
        self.assertIn("shipSpecStrip", html)
        self.assertIn("planetMiningChip", html)
        self.assertIn("pilotUecDelta", html)
        self.assertIn("stKills", html)
        self.assertIn("stContracts", html)
        # A~K 新增元素檢查
        for el_id in (
            "tbUniverseClock",
            "fxZoneBanner",
            "ringHydrogenBox",
            "hydEtaVal",
            "ringQuantumBox",
            "qtWarnVal",
            "cvTimeline10m",
            "qtCountdownCard",
            "fContractCard",
            "pContractCard",
            "pPerfDiagBadge",
            "pilotDownedOverlay",
        ):
            self.assertIn(el_id, html, f"缺少介面元素 {el_id}")

        # 防止重複 id（如誤把步戰倒地遮罩插進艦船頁）
        from collections import Counter
        all_ids = re.findall(r'\bid="([^"]+)"', html)
        dup_ids = {k: v for k, v in Counter(all_ids).items() if v > 1}
        self.assertEqual(dup_ids, {}, f"index.html 出現重複 ID：{dup_ids}")
        flight_block = html.split('id="viewPilot"', 1)[0]
        self.assertNotIn("pilotDownedOverlay", flight_block)
        self.assertNotIn("pilotStatusTicker", html)
        self.assertNotIn("SC-STARDECK-PLUGIN", html)
        self.assertNotIn("f-radar-ring-svg", html)
        self.assertNotIn("pilot-circle-svg", html)
        self.assertNotIn("pilot-leader-svg", html)

        resp_ref = await self.client.request("GET", "/api/reference-data")
        self.assertEqual(resp_ref.status, 200)
        ref_data = await resp_ref.json()

        resp_lan = await self.client.request("GET", "/api/lan-info")
        self.assertEqual(resp_lan.status, 200)
        lan_data = await resp_lan.json()
        self.assertTrue(lan_data["read_only"])
        self.assertIn("<svg", lan_data["qr_svg"])
        self.assertIsInstance(lan_data["endpoints"], list)

        resp_sm_js = await self.client.request("GET", "/js/starmap_nav.js")
        self.assertEqual(resp_sm_js.status, 200)
        self.assertIn("StarmapNavOverlay", await resp_sm_js.text())

        fw_bat = PROJECT_ROOT / "一鍵放行防火牆_8955.bat"
        self.assertTrue(fw_bat.is_file())
        self.assertIn("8955", fw_bat.read_text(encoding="utf-8"))
        ships_map = (ref_data.get("ship_specs") or {}).get("ships") or {}
        self.assertGreaterEqual(len(ships_map), 180)
        self.assertEqual(ships_map.get("rsi_constellation_taurus_gs", {}).get("c"), 174)
        self.assertEqual(ships_map.get("anvl_paladin", {}).get("sh"), "S3")
        mine_locs = (ref_data.get("planet_mining") or {}).get("locations") or []
        self.assertGreaterEqual(len(mine_locs), 25)
        self.assertTrue(any(loc.get("en") == "Nyx I" for loc in mine_locs))
        self.assertTrue(any(loc.get("ship_detail") for loc in mine_locs))
        sample_det = next(loc["ship_detail"][0] for loc in mine_locs if loc.get("ship_detail"))
        self.assertTrue({"n", "p", "t"}.issubset(sample_det.keys()))

        resp_app_js = await self.client.request("GET", "/js/monitor_app.js")
        self.assertEqual(resp_app_js.status, 200)
        app_js_txt = await resp_app_js.text()
        self.assertIn("gama_hyun", app_js_txt)
        self.assertIn("drak_golem_ox", app_js_txt)
        self.assertIn("isDownOrDead", app_js_txt)

        resp_zeus_js = await self.client.request("GET", "/js/zeus_stage3d.js")
        self.assertEqual(resp_zeus_js.status, 200)
        self.assertIn("skipMats", await resp_zeus_js.text())

        resp_zh = await self.client.request("POST", "/api/zh/refresh")
        self.assertEqual(resp_zh.status, 200)
        zh_j = await resp_zh.json()
        self.assertTrue(zh_j["ok"])
        self.assertGreater(zh_j["key_count"], 100)

        # 確保核心開源程式碼不含個人電腦路徑或個人玩家 ID
        for rel in ("backend/zh_bridge.py", "backend/simulator.py", "backend/session_tracker.py"):
            src_txt = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("Users\\User", src_txt, f"{rel} 不得含個人本機路徑")
            self.assertNotIn("moontime", src_txt, f"{rel} 不得含個人遊戲 ID")

        # 確認兩份精簡速查檔合計 < 150 KB
        total_ref_bytes = (
            (PROJECT_ROOT / "data" / "ship_specs.json").stat().st_size
            + (PROJECT_ROOT / "data" / "planet_mining.json").stat().st_size
        )
        self.assertLess(total_ref_bytes, 150 * 1024)

        resp_css = await self.client.request("GET", "/css/monitor.css")
        self.assertEqual(resp_css.status, 200)
        css_txt = await resp_css.text()
        self.assertIn("repeat(5, minmax(0, 1fr))", css_txt)
        self.assertIn("justify-content: flex-end;", css_txt)
        self.assertIn(".pt-right-badges", css_txt)
        self.assertIn('body[data-fx="red-alert"]', css_txt)
        self.assertIn('body[data-mode="stealth"]', css_txt)
        self.assertIn('.pilot-downed-overlay', css_txt)
        self.assertIn('.qt-countdown-card', css_txt)

        resp_pilot_js = await self.client.request("GET", "/js/pilot_stage3d.js")
        self.assertEqual(resp_pilot_js.status, 200)
        pilot_js_txt = await resp_pilot_js.text()
        self.assertIn("applyNaturalStandPose", pilot_js_txt)
        self.assertIn("setDownedState", pilot_js_txt)
        self.assertIn("deformPilotPose", pilot_js_txt)
        self.assertNotIn("buildRudeHandSilhouette", pilot_js_txt)

        # 驗證 10 張座標場景背景圖存在且每張輕量 (< 350 KB)
        scenes_dir = PROJECT_ROOT / "frontend" / "assets" / "scenes"
        expected_scenes = [
            "flight_space.jpg", "flight_station.jpg", "flight_planet_air.jpg",
            "flight_surface.jpg", "flight_hangar.jpg",
            "pilot_city.jpg", "pilot_station.jpg", "pilot_shop.jpg",
            "pilot_eva.jpg", "pilot_outpost.jpg",
        ]
        for fname in expected_scenes:
            fp = scenes_dir / fname
            self.assertTrue(fp.is_file(), f"缺少場景圖：{fname}")
            self.assertLess(fp.stat().st_size, 350 * 1024, f"場景圖過大：{fname}")

        # 驗證舊偏好會自動正規化為單一精裝版型 "unified"
        self.assertEqual(self.srv._normalize_style("cyber"), "unified")
        self.assertEqual(self.srv._normalize_style("bulkhead"), "unified")
        self.assertEqual(self.srv._normalize_style("lcars"), "unified")
        cfg_path = PROJECT_ROOT / "data" / "config.json"
        orig_cfg = cfg_path.read_text(encoding="utf-8") if cfg_path.is_file() else None
        try:
            resp_pref = await self.client.request("POST", "/api/preferences", json={"style": "cyber"})
            self.assertEqual(resp_pref.status, 200)
            pref_data = await resp_pref.json()
            self.assertEqual(pref_data["preferences"]["style"], "unified")
        finally:
            if orig_cfg is not None:
                cfg_path.write_text(orig_cfg, encoding="utf-8")


class TestLiveAlignmentAndTaurusGlb(unittest.TestCase):
    def test_clean_float_filters_flt_max_and_nan(self):
        self.assertIsNone(_clean_float(3.4028234663852886e+38, max_abs=1e7))
        self.assertIsNone(_clean_float(float("inf"), max_abs=1e7))
        self.assertIsNone(_clean_float(float("nan"), max_abs=1e7))
        self.assertEqual(_clean_float(1842.36, max_abs=1e7, digits=1), 1842.4)

    def test_frame_to_snapshot_alignment(self):
        zb = ZhBridge()
        frame = api_pb2.TelemetryStreamResponse()
        loc = frame.actor.state.location
        h1 = loc.hierarchy.add()
        h1.id = "Nyx"
        h1.display_name = "Nyx"
        h2 = loc.hierarchy.add()
        h2.id = "Levski"
        h2.display_name = "Levski"
        tc = frame.actor.state.tracked_contract
        tc.revision = 1
        tc.details.title = "Test Contract"
        tc.details.current_objective.text = "Clear outpost"
        tc.details.objectives_completed = 1
        tc.details.objectives_total = 3
        fs = frame.vehicle.state.flight.state
        fs.gear = types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED
        fs.vtol = types_pb2.VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED
        frame.vehicle.state.flight.instruments.radar_altitude = 3.4028235e+38

        snap = frame_to_snapshot(frame, zb)
        self.assertTrue(snap["actor"]["state"]["location"]["path_display"])
        self.assertEqual(snap["vehicle"]["flight"]["state"]["gear_zh"], "已展開")
        self.assertEqual(snap["vehicle"]["flight"]["state"]["vtol_zh"], "收起")
        self.assertIsNone(snap["vehicle"]["flight"]["instruments"]["radar_altitude"])
        self.assertEqual(snap["actor"]["state"]["tracked_contract"]["current_objective_zh"], "Clear outpost")

    def test_rebuilt_taurus_glb_size_and_bbox(self):
        glb = get_shared_models_dir() / "ships" / "rsi_constellation_taurus_gs.glb"
        self.assertTrue(glb.is_file())
        self.assertLess(glb.stat().st_size, 5 * 1024 * 1024)
        b = glb.read_bytes()
        jlen, = struct.unpack_from("<I", b, 12)
        j = json.loads(b[20:20 + jlen])
        acc = j["accessors"][0]
        span = [acc["max"][i] - acc["min"][i] for i in range(3)]
        self.assertGreater(max(span), 30.0)
        self.assertGreater(sorted(span)[1], 10.0)


class TestPortFallback(unittest.TestCase):
    def test_find_free_port_skips_occupied_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen(1)
            busy_port = occupied.getsockname()[1]
            chosen = monitor_app.find_free_port(busy_port)
            self.assertNotEqual(chosen, busy_port)
            self.assertGreater(chosen, busy_port)


class TestTraditionalChineseAndNoEmoji(unittest.TestCase):
    def test_no_emoji_or_common_simplified(self):
        targets = [
            PROJECT_ROOT / "app.py",
            PROJECT_ROOT / "backend" / "paths.py",
            PROJECT_ROOT / "backend" / "session_tracker.py",
            PROJECT_ROOT / "backend" / "gamelog_tracker.py",
            PROJECT_ROOT / "backend" / "simulator.py",
            PROJECT_ROOT / "backend" / "server.py",
            PROJECT_ROOT / "frontend" / "index.html",
            PROJECT_ROOT / "frontend" / "css" / "monitor.css",
            PROJECT_ROOT / "frontend" / "js" / "waveforms.js",
            PROJECT_ROOT / "frontend" / "js" / "planet_orb.js",
            PROJECT_ROOT / "frontend" / "js" / "starmap_nav.js",
            PROJECT_ROOT / "frontend" / "js" / "pilot_stage3d.js",
            PROJECT_ROOT / "frontend" / "js" / "monitor_app.js",
            PROJECT_ROOT / "tools" / "build_lite_datasets.py",
            PROJECT_ROOT / "data" / "ship_specs.json",
            PROJECT_ROOT / "data" / "planet_mining.json",
        ]
        for p in targets:
            txt = p.read_text(encoding="utf-8")
            self.assertIsNone(EMOJI_RE.search(txt), f"發現系統 Emoji 於 {p.name}")
            bad = sorted(ch for ch in COMMON_SIMP_CHARS if ch in txt)
            self.assertEqual(bad, [], f"發現常見簡體字 {bad} 於 {p.name}")


if __name__ == "__main__":
    unittest.main()
