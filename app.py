# -*- coding: utf-8 -*-
"""
app.py — 《星際公民》桌機第二螢幕 21:9 純顯示版主入口
預設監聽 8955 埠（與 Pro 觸控版 8954 錯開，可同時開啟互不衝突）。
"""
import argparse
import asyncio
import json
import socket
import urllib.request
import webbrowser
from aiohttp import web

from backend.game_config import inspect_game_telemetry_setup
from backend.paths import get_shared_models_dir, is_using_shared_models
from backend.server import MonitorServer, get_lan_ipv4_list


def _is_tcp_listening(host: str, port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _is_existing_monitor(port: int, timeout: float = 0.4) -> bool:
    """檢查指定本機埠號是否已有本 21:9 純顯示副屏服務運行中。"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            return bool(isinstance(data, dict) and data.get("read_only") is True)
    except Exception:
        return False


def find_free_port(preferred: int = 8955) -> int:
    for p in range(preferred, preferred + 20):
        if _is_tcp_listening("127.0.0.1", p, timeout=0.15):
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return preferred


async def run_server(port: int, open_browser: bool, auto_sim: bool) -> None:
    srv = MonitorServer(port=port)
    app = srv.build_app()
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    local_url = f"http://127.0.0.1:{port}"
    lan_ips = sorted(get_lan_ipv4_list(), key=lambda ip: (0 if ip.startswith("192.168.137.") else 1))
    print("=" * 64)
    print("  星際公民 桌機第二螢幕 21:9 純顯示版（純唯讀監控台）")
    print("=" * 64)
    print(f"  本機瀏覽器網址：{local_url}")
    if lan_ips:
        for ip in lan_ips:
            tag = "（Windows 行動熱點，優先推薦）" if ip.startswith("192.168.137.") else "（區網 Wi-Fi／乙太網路）"
            print(f"  手機／平板網址：http://{ip}:{port} {tag}")
    else:
        print("  手機／平板網址：目前未偵測到區網 IP")
    print("  區網連線提示：可點網頁上方「手機／平板 QR」掃碼；連不上請以系統管理員執行 一鍵放行防火牆_8955.bat")
    print(f"  3D 模型快取：{'共用 Pro 版快取' if is_using_shared_models() else '本機獨立快取'} ({get_shared_models_dir()})")
    print("  模式說明：純顯示唯讀（無遙測按鈕控制）｜獨立埠號不影響 Pro 版 8954")
    print("  結束程式請直接關閉此視窗或按 Ctrl+C")
    print("=" * 64)

    if auto_sim:
        await srv.start_sim()
    else:
        setup = inspect_game_telemetry_setup()
        game_port = int(setup.get("custom_port") or 2942)
        if _is_tcp_listening("127.0.0.1", game_port):
            print(f"  偵測到本機《星際公民》遙測已開啟 (127.0.0.1:{game_port})，自動連線 LIVE...")
            await srv.start_live()
        else:
            print("  尚未偵測到《星際公民》遙測，先行啟動 21:9 模擬預覽")
            await srv.start_sim()

    if open_browser:
        webbrowser.open(local_url)

    try:
        while True:
            await asyncio.sleep(3600)
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    finally:
        await runner.cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="星際公民 桌機第二螢幕 21:9 純顯示版")
    parser.add_argument("--port", type=int, default=8955, help="HTTP/WebSocket 監聽埠號 (預設 8955)")
    parser.add_argument("--no-browser", action="store_true", help="啟動時不自動開啟瀏覽器")
    parser.add_argument("--sim", action="store_true", help="啟動時自動進入模擬遙測預覽")
    args = parser.parse_args()

    if _is_existing_monitor(args.port):
        url = f"http://127.0.0.1:{args.port}"
        print(f"  偵測到 21:9 桌機副屏服務已在 {url} 運行中，直接為您開啟網頁！")
        if not args.no_browser:
            webbrowser.open(url)
        return

    port = find_free_port(args.port)
    try:
        asyncio.run(run_server(port=port, open_browser=not args.no_browser, auto_sim=args.sim))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
