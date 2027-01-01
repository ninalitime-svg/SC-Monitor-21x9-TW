# -*- coding: utf-8 -*-
"""
server.py — 星際公民《桌機第二螢幕 21:9 純顯示版》aiohttp HTTP + WebSocket 伺服器。
完全唯讀架構：
1. 徹底移除 TriggerGameAction / POST /api/action / 平板控制授權切換等操控端點
2. 自動共用同層「星際公民駕駛艙副屏_Pro」已抽取的 .glb 3D 模型與索引
3. 整合 SessionAnalyticsTracker 提供繁中著陸評等、航程統計與即時事件跑馬燈
"""
import asyncio
import io
import json
import socket
from pathlib import Path
from typing import Dict, List, Optional, Set

import qrcode
import qrcode.image.svg
from aiohttp import WSMsgType, web

from backend.game_config import enable_user_cfg_telemetry, inspect_game_telemetry_setup
from backend.gamelog_tracker import GameLogLoadoutTracker
from backend.paths import (
    get_data_dir,
    get_frontend_dir,
    get_shared_custom_models_dir,
    get_shared_models_dir,
    is_using_shared_models,
)
from backend.session_tracker import SessionAnalyticsTracker
from backend.simulator import TelemetrySimulator
from backend.telemetry_manager import TelemetryManager
from backend.zh_bridge import ZhBridge
from tools.p4k_to_glb import (
    extract_pilot_armor_by_class,
    extract_pilot_base,
    extract_ship_by_class,
    resolve_p4k_path,
)

FRONTEND_DIR = get_frontend_dir()
CONFIG_PATH = get_data_dir() / "config.json"


def _is_loopback(remote: str) -> bool:
    return remote in ("127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1")


def get_lan_ipv4_list() -> List[str]:
    """取得本機所有可用的區域網路 IPv4 位址。"""
    ips: List[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        try:
            s.connect(("8.8.8.8", 80))
            primary = s.getsockname()[0]
            if primary and not primary.startswith("127."):
                ips.append(primary)
        finally:
            s.close()
    except Exception:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips


def make_qr_svg(url: str) -> str:
    """產生乾淨可嵌入網頁的 SVG QR Code。"""
    factory = qrcode.image.svg.SvgPathImage
    img = qrcode.make(url, image_factory=factory, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")


class MonitorServer:
    """純顯示唯讀 21:9 副螢幕伺服核心（預設埠號 8955）。"""

    def __init__(self, port: int = 8955):
        self.port = port
        self.zh_bridge = ZhBridge()
        self.loadout_tracker = GameLogLoadoutTracker(self.zh_bridge)
        self.session_tracker = SessionAnalyticsTracker()
        self._extract_locks: Dict[str, asyncio.Lock] = {}
        self._preextracted_armor: Set[str] = set()
        self.telemetry = TelemetryManager(self.zh_bridge, on_snapshot=self._handle_snapshot)
        self.simulator = TelemetrySimulator(self.zh_bridge, on_snapshot=self._handle_snapshot)
        self.mode: str = "idle"  # idle | live | sim
        self.clients: Set[web.WebSocketResponse] = set()
        self.preferences: dict = {
            "telemetry_addr": "127.0.0.1:2942",
            "game_root": "",
            "style": "unified",  # 單一精裝 21:9 版型
            "show_keybinds": True,
            "auto_follow": True,
            "speed_unit": "mps",  # mps | kmh
            "font_scale": 100,  # 80 ~ 140
        }
        self._last_snapshot: Optional[dict] = None
        self._ref_data: dict = self._load_reference_data()
        self._load_config()

    def _get_preferred_game_root(self) -> str:
        return str(self.preferences.get("game_root") or "").strip()

    def _load_reference_data(self) -> dict:
        data_dir = get_data_dir()
        out = {"ship_specs": {}, "planet_mining": {}}
        for key, fname in (("ship_specs", "ship_specs.json"), ("planet_mining", "planet_mining.json")):
            fp = data_dir / fname
            if fp.is_file():
                try:
                    out[key] = json.loads(fp.read_text(encoding="utf-8"))
                except Exception:
                    out[key] = {}
        return out

    def _normalize_style(self, raw: object) -> str:
        return "unified"

    def _load_config(self) -> None:
        if CONFIG_PATH.is_file():
            try:
                cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                self.preferences.update(cfg.get("preferences", {}))
                if self.preferences.get("game_root"):
                    self.loadout_tracker.set_game_root(self.preferences["game_root"])
            except Exception:
                pass
        self.preferences["style"] = self._normalize_style(self.preferences.get("style"))

    def _save_config(self) -> None:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(
            json.dumps({"preferences": self.preferences}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    async def _preextract_armor(self, item_cls: str) -> None:
        lock = self._extract_locks.setdefault(f"armor:{item_cls.lower()}", asyncio.Lock())
        try:
            async with lock:
                await asyncio.to_thread(extract_pilot_armor_by_class, item_cls)
        except Exception:
            pass

    async def _preextract_pilot_base(self) -> None:
        lock = self._extract_locks.setdefault("pilot:base", asyncio.Lock())
        try:
            async with lock:
                await asyncio.to_thread(extract_pilot_base)
        except Exception:
            pass

    async def _on_startup(self, app: web.Application) -> None:
        pilot_glb = get_shared_models_dir() / "pilot" / "pilot_base.glb"
        if not pilot_glb.is_file() and resolve_p4k_path().is_file():
            asyncio.create_task(self._preextract_pilot_base())

    async def _handle_snapshot(self, snap: dict) -> None:
        log_events: List[dict] = []
        if self.mode == "live" and "loadout" not in snap:
            actor_state = (snap.get("actor") or {}).get("state") or {}
            events = snap.get("events") or []
            if actor_state.get("locomotion_code") == 3 or any(
                ev.get("type") in (1, 2, 3, 5) for ev in events if isinstance(ev, dict)
            ):
                self.loadout_tracker.clear_hand()
            loadout = self.loadout_tracker.poll()
            log_events = self.loadout_tracker.drain_events()
            snap["loadout"] = loadout
            armor = loadout.get("armor") or {}
            for slot_obj in armor.values():
                cls = slot_obj.get("class_name") if isinstance(slot_obj, dict) else ""
                if cls and cls.lower() not in self._preextracted_armor:
                    self._preextracted_armor.add(cls.lower())
                    asyncio.create_task(self._preextract_armor(cls))

        snap["analytics"] = self.session_tracker.process_snapshot(snap, log_events)
        self._last_snapshot = snap

        payload = {
            "type": "telemetry",
            "mode": self.mode,
            "conn_status": "sim" if self.mode == "sim" else self.telemetry.status,
            "conn_message": "模擬遙測預覽中 (20Hz)" if self.mode == "sim" else self.telemetry.status_message,
            "snapshot": snap,
        }
        await self._broadcast(payload)

    async def _broadcast(self, payload: dict) -> None:
        if not self.clients:
            return
        raw = json.dumps(payload, ensure_ascii=False)
        dead: List[web.WebSocketResponse] = []
        for ws in list(self.clients):
            try:
                await ws.send_str(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def start_live(self, addr: str = "", passphrase: str = "") -> dict:
        await self.simulator.stop()
        setup = inspect_game_telemetry_setup(preferred_root=self._get_preferred_game_root() or None)
        use_addr = addr.strip() or self.preferences.get("telemetry_addr") or "127.0.0.1:2942"
        if not addr.strip() and setup.get("custom_port"):
            use_addr = f"127.0.0.1:{setup['custom_port']}"
        use_pass = passphrase.strip() if passphrase is not None else ""
        if not use_pass and setup.get("passphrase_detected"):
            use_pass = setup["passphrase_value"]

        self.preferences["telemetry_addr"] = use_addr
        self._save_config()

        self.mode = "live"
        self.session_tracker.reset()
        self.session_tracker.push_event("系統", f"正在連線遊戲遙測 {use_addr}", "info")
        await self.telemetry.start(use_addr, use_pass)
        return {"ok": True, "mode": "live", "addr": use_addr}

    async def start_sim(self) -> dict:
        await self.telemetry.stop()
        self.mode = "sim"
        self.session_tracker.seed_demo_data()
        await self.simulator.start()
        return {"ok": True, "mode": "sim"}

    async def stop_all(self) -> None:
        await self.telemetry.stop()
        await self.simulator.stop()
        self.mode = "idle"

    def build_app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/", self._http_index)
        app.router.add_static("/css", FRONTEND_DIR / "css")
        app.router.add_static("/js", FRONTEND_DIR / "js")
        app.router.add_static("/vendor", FRONTEND_DIR / "vendor")
        app.router.add_static("/assets", FRONTEND_DIR / "assets")
        models_dir = get_shared_models_dir()
        custom_dir = get_shared_custom_models_dir()
        models_dir.mkdir(parents=True, exist_ok=True)
        custom_dir.mkdir(parents=True, exist_ok=True)
        app.router.add_static("/models", models_dir)
        app.router.add_static("/custom_models", custom_dir)
        app.router.add_get("/ws", self._ws_handler)

        # 純顯示與系統設定端點（刻意不包含 /api/action 與遠端控制授權）
        app.router.add_get("/api/status", self._api_status)
        app.router.add_get("/api/lan-info", self._api_lan_info)
        app.router.add_get("/api/reference-data", self._api_reference_data)
        app.router.add_get("/api/models", self._api_models)
        app.router.add_get("/api/ship-model/{class_name}", self._api_ship_model)
        app.router.add_get("/api/pilot-armor-model/{item_class}", self._api_pilot_armor_model)
        app.router.add_post("/api/connect", self._api_connect)
        app.router.add_post("/api/simulate", self._api_simulate)
        app.router.add_post("/api/disconnect", self._api_disconnect)
        app.router.add_post("/api/reset-session", self._api_reset_session)
        app.router.add_post("/api/game-setup/enable", self._api_enable_game_cfg)
        app.router.add_post("/api/setup/browse-folder", self._api_setup_browse_folder)
        app.router.add_post("/api/setup/inspect", self._api_setup_inspect)
        app.router.add_post("/api/setup/save", self._api_setup_save)
        app.router.add_post("/api/zh/refresh", self._api_zh_refresh)
        app.router.add_post("/api/preferences", self._api_preferences)

        app.on_startup.append(self._on_startup)
        app.on_shutdown.append(self._on_shutdown)
        return app

    async def _on_shutdown(self, app: web.Application) -> None:
        await self.stop_all()
        for ws in list(self.clients):
            await ws.close()

    async def _http_index(self, request: web.Request) -> web.Response:
        return web.FileResponse(FRONTEND_DIR / "index.html")

    async def _api_reference_data(self, request: web.Request) -> web.Response:
        return web.json_response(self._ref_data)

    async def _api_models(self, request: web.Request) -> web.Response:
        models_dir = get_shared_models_dir()
        ships_dir = models_dir / "ships"
        custom_dir = get_shared_custom_models_dir()
        builtin = sorted(p.name for p in ships_dir.glob("*.glb")) if ships_dir.is_dir() else []
        custom = sorted(p.name for p in custom_dir.glob("*.glb")) if custom_dir.is_dir() else []
        pilot_base = (models_dir / "pilot" / "pilot_base.glb").is_file()
        return web.json_response({
            "shared_with_pro": is_using_shared_models(),
            "builtin_ships": builtin,
            "custom_models": custom,
            "pilot_base": pilot_base,
        })

    async def _api_ship_model(self, request: web.Request) -> web.Response:
        cls = request.match_info["class_name"]
        lock = self._extract_locks.setdefault(f"ship:{cls.lower()}", asyncio.Lock())
        async with lock:
            p = await asyncio.to_thread(extract_ship_by_class, cls)
        if p and p.is_file():
            rel = "/custom_models/" + p.name if p.parent.name == "custom_models" else "/models/ships/" + p.name
            mtime = int(p.stat().st_mtime)
            return web.json_response({"ok": True, "url": f"{rel}?m={mtime}", "class_name": cls})
        fallback = get_shared_models_dir() / "ships" / "rsi_zeus_es.glb"
        if fallback.is_file():
            return web.json_response({"ok": False, "url": "/models/ships/rsi_zeus_es.glb?v=3", "fallback": True})
        return web.json_response({"ok": False, "url": "", "fallback": True})

    async def _api_pilot_armor_model(self, request: web.Request) -> web.Response:
        item_cls = request.match_info["item_class"]
        if not item_cls or item_cls.lower() == "none":
            return web.json_response({"ok": False, "url": ""})
        lock = self._extract_locks.setdefault(f"armor:{item_cls.lower()}", asyncio.Lock())
        async with lock:
            p = await asyncio.to_thread(extract_pilot_armor_by_class, item_cls)
        if p and p.is_file():
            mtime = int(p.stat().st_mtime)
            return web.json_response({"ok": True, "url": f"/models/pilot/armor/{p.name}?m={mtime}", "item_class": item_cls})
        return web.json_response({"ok": False, "url": ""})

    async def _api_status(self, request: web.Request) -> web.Response:
        setup = inspect_game_telemetry_setup(preferred_root=self._get_preferred_game_root() or None)
        safe_setup = {k: v for k, v in setup.items() if k != "passphrase_value"}
        return web.json_response({
            "read_only": True,
            "mode": self.mode,
            "conn_status": "sim" if self.mode == "sim" else self.telemetry.status,
            "conn_message": "模擬遙測預覽中 (20Hz)" if self.mode == "sim" else self.telemetry.status_message,
            "addr": self.telemetry.addr,
            "shared_models": is_using_shared_models(),
            "models_dir": str(get_shared_models_dir()),
            "preferences": self.preferences,
            "game_setup": safe_setup,
            "zh_stats": {
                "source_build": self.zh_bridge.source_build,
                "key_count": len(self.zh_bridge.by_key),
            },
        })

    async def _api_lan_info(self, request: web.Request) -> web.Response:
        ips = get_lan_ipv4_list()
        # 若偵測到 Windows 行動熱點 (192.168.137.x)，排在最前面優先推薦
        ips_sorted = sorted(ips, key=lambda ip: (0 if ip.startswith("192.168.137.") else 1))
        endpoints = []
        for ip in ips_sorted:
            url = f"http://{ip}:{self.port}"
            is_hotspot = ip.startswith("192.168.137.")
            endpoints.append({
                "ip": ip,
                "url": url,
                "is_hotspot": is_hotspot,
                "label": "Windows 行動熱點（推薦繞過宿舍 Wi-Fi 隔離）" if is_hotspot else "區域網路 Wi-Fi / 乙太網路",
                "qr_svg": make_qr_svg(url),
            })
        urls = [ep["url"] for ep in endpoints]
        primary_url = urls[0] if urls else f"http://127.0.0.1:{self.port}"
        primary_qr = endpoints[0]["qr_svg"] if endpoints else make_qr_svg(primary_url)
        return web.json_response({
            "port": self.port,
            "read_only": True,
            "ips": ips_sorted,
            "urls": urls,
            "primary_url": primary_url,
            "qr_svg": primary_qr,
            "endpoints": endpoints,
        })

    async def _api_connect(self, request: web.Request) -> web.Response:
        if not _is_loopback(request.remote or ""):
            return web.json_response({"ok": False, "message": "僅限電腦本機操作"}, status=403)
        body = await request.json()
        addr = body.get("addr", "")
        passphrase = body.get("passphrase", "")
        try:
            res = await self.start_live(addr, passphrase)
            return web.json_response(res)
        except ValueError as exc:
            return web.json_response({"ok": False, "message": str(exc)}, status=400)

    async def _api_simulate(self, request: web.Request) -> web.Response:
        if not _is_loopback(request.remote or ""):
            return web.json_response({"ok": False, "message": "僅限電腦本機操作"}, status=403)
        res = await self.start_sim()
        return web.json_response(res)

    async def _api_disconnect(self, request: web.Request) -> web.Response:
        if not _is_loopback(request.remote or ""):
            return web.json_response({"ok": False, "message": "僅限電腦本機操作"}, status=403)
        await self.stop_all()
        await self._broadcast({
            "type": "status",
            "mode": "idle",
            "conn_status": "offline",
            "conn_message": "已中斷連線",
        })
        return web.json_response({"ok": True})

    async def _api_reset_session(self, request: web.Request) -> web.Response:
        if not _is_loopback(request.remote or ""):
            return web.json_response({"ok": False, "message": "僅限電腦本機操作"}, status=403)
        self.session_tracker.reset()
        self.session_tracker.push_event("系統", "本趟航程統計已重置歸零", "info")
        return web.json_response({"ok": True, "message": "本趟航程統計已歸零"})

    async def _api_enable_game_cfg(self, request: web.Request) -> web.Response:
        if not _is_loopback(request.remote or ""):
            return web.json_response({"ok": False, "message": "請於電腦本機執行遊戲設定修改"}, status=403)
        body = await request.json() if request.can_read_body else {}
        game_root = (body.get("game_root") or "").strip()
        if not game_root:
            setup = inspect_game_telemetry_setup(preferred_root=self._get_preferred_game_root() or None)
            game_root = setup.get("game_root", "")
        if not game_root:
            return web.json_response({"ok": False, "message": "未偵測到《星際公民》安裝目錄，請先點選「選擇遊戲目錄」"}, status=404)
        res = enable_user_cfg_telemetry(game_root)
        self.preferences["game_root"] = game_root
        self.loadout_tracker.set_game_root(game_root)
        self._save_config()
        return web.json_response({**res, "message": "已成功寫入 USER.cfg 並備份原檔為 USER.cfg.bak"})

    async def _api_setup_browse_folder(self, request: web.Request) -> web.Response:
        if not _is_loopback(request.remote or ""):
            return web.json_response({"ok": False, "message": "僅限電腦本機操作"}, status=403)

        def _pick() -> str:
            import subprocess
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$dlg = New-Object System.Windows.Forms.FolderBrowserDialog; "
                "$dlg.Description = '選擇《星際公民》LIVE 或 PTU 遊戲目錄'; "
                "$dlg.ShowNewFolderButton = $false; "
                "$top = New-Object System.Windows.Forms.Form; $top.TopMost = $true; "
                "if ($dlg.ShowDialog($top) -eq 'OK') { [Console]::Out.Write($dlg.SelectedPath) }; "
                "$top.Dispose()"
            )
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                creationflags=creationflags,
            )
            return (proc.stdout or "").strip()

        try:
            chosen = await asyncio.to_thread(_pick)
            if not chosen:
                return web.json_response({"ok": False, "cancelled": True, "path": ""})
            return web.json_response({"ok": True, "path": str(Path(chosen))})
        except Exception as exc:
            return web.json_response({"ok": False, "message": f"開啟資料夾視窗失敗：{exc}"}, status=500)

    async def _api_setup_inspect(self, request: web.Request) -> web.Response:
        if not _is_loopback(request.remote or ""):
            return web.json_response({"ok": False, "message": "僅限電腦本機查詢"}, status=403)
        body = await request.json() if request.can_read_body else {}
        game_root = (body.get("game_root") or "").strip()
        setup = inspect_game_telemetry_setup(preferred_root=game_root or None)
        safe_setup = {k: v for k, v in setup.items() if k != "passphrase_value"}
        return web.json_response({"ok": True, "game_setup": safe_setup})

    async def _api_setup_save(self, request: web.Request) -> web.Response:
        if not _is_loopback(request.remote or ""):
            return web.json_response({"ok": False, "message": "僅限電腦本機儲存設定"}, status=403)
        body = await request.json() if request.can_read_body else {}
        game_root = (body.get("game_root") or "").strip()
        if not game_root or not Path(game_root).is_dir():
            return web.json_response({"ok": False, "message": "選擇的目錄不存在"}, status=400)
        self.preferences["game_root"] = game_root
        self.loadout_tracker.set_game_root(game_root)
        self._save_config()
        setup = inspect_game_telemetry_setup(preferred_root=game_root)
        safe_setup = {k: v for k, v in setup.items() if k != "passphrase_value"}
        if not (get_shared_models_dir() / "pilot" / "pilot_base.glb").is_file() and (Path(game_root) / "Data.p4k").is_file():
            asyncio.create_task(self._preextract_pilot_base())
        return web.json_response({"ok": True, "game_setup": safe_setup})

    async def _api_zh_refresh(self, request: web.Request) -> web.Response:
        if not _is_loopback(request.remote or ""):
            return web.json_response({"ok": False, "message": "僅限電腦本機操作"}, status=403)
        info = self.zh_bridge.reload()
        return web.json_response({
            "ok": True,
            "source_build": info.get("source_build", self.zh_bridge.source_build),
            "key_count": info.get("key_count", len(self.zh_bridge.by_key)),
            "refreshed_from_catalog": bool(info.get("refreshed_from_catalog")),
        })

    async def _api_preferences(self, request: web.Request) -> web.Response:
        body = await request.json()
        for k in ("style", "show_keybinds", "auto_follow", "speed_unit", "telemetry_addr", "font_scale"):
            if k in body:
                if k == "style":
                    self.preferences[k] = self._normalize_style(body[k])
                elif k == "font_scale":
                    try:
                        self.preferences[k] = max(80, min(140, int(body[k])))
                    except (TypeError, ValueError):
                        pass
                else:
                    self.preferences[k] = body[k]
        self._save_config()
        return web.json_response({"ok": True, "preferences": self.preferences})

    async def _ws_handler(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=25.0)
        await ws.prepare(request)
        self.clients.add(ws)

        await ws.send_json({
            "type": "hello",
            "read_only": True,
            "mode": self.mode,
            "conn_status": "sim" if self.mode == "sim" else self.telemetry.status,
            "conn_message": "模擬遙測預覽中 (20Hz)" if self.mode == "sim" else self.telemetry.status_message,
            "preferences": self.preferences,
            "shared_models": is_using_shared_models(),
            "snapshot": self._last_snapshot,
        })

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    if msg.data == "ping":
                        await ws.send_str('{"type":"pong"}')
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            self.clients.discard(ws)
        return ws
