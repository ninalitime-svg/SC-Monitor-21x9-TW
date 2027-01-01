# -*- coding: utf-8 -*-
"""
game_config.py — 自動偵測《星際公民》安裝目錄、讀取遙測口令與 USER.cfg 遙測開關。
"""
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional

DEFAULT_GAME_ROOTS: List[Path] = [
    Path(r"D:\Program Files\RSI\StarCitizen\LIVE"),
    Path(r"D:\Program Files\RSI\StarCitizen\PTU"),
    Path(r"C:\Program Files\Roberts Space Industries\StarCitizen\LIVE"),
    Path(r"C:\Program Files\Roberts Space Industries\StarCitizen\PTU"),
    Path(r"C:\Program Files\RSI\StarCitizen\LIVE"),
    Path(r"C:\Program Files\RSI\StarCitizen\PTU"),
    Path(r"D:\Roberts Space Industries\StarCitizen\LIVE"),
    Path(r"D:\Roberts Space Industries\StarCitizen\PTU"),
    Path(r"D:\Games\Roberts Space Industries\StarCitizen\LIVE"),
    Path(r"D:\Games\Roberts Space Industries\StarCitizen\PTU"),
    Path(r"D:\Games\RSI\StarCitizen\LIVE"),
    Path(r"D:\Games\RSI\StarCitizen\PTU"),
    Path(r"D:\StarCitizen\LIVE"),
    Path(r"E:\Program Files\RSI\StarCitizen\LIVE"),
    Path(r"E:\Program Files\RSI\StarCitizen\PTU"),
    Path(r"E:\Roberts Space Industries\StarCitizen\LIVE"),
    Path(r"E:\Games\Roberts Space Industries\StarCitizen\LIVE"),
    Path(r"E:\Games\RSI\StarCitizen\LIVE"),
    Path(r"E:\StarCitizen\LIVE"),
    Path(r"F:\Program Files\RSI\StarCitizen\LIVE"),
    Path(r"F:\Roberts Space Industries\StarCitizen\LIVE"),
    Path(r"F:\Games\Roberts Space Industries\StarCitizen\LIVE"),
    Path(r"F:\StarCitizen\LIVE"),
    Path(r"G:\Program Files\RSI\StarCitizen\LIVE"),
    Path(r"G:\Roberts Space Industries\StarCitizen\LIVE"),
    Path(r"G:\Games\Roberts Space Industries\StarCitizen\LIVE"),
    Path(r"G:\StarCitizen\LIVE"),
    Path(r"C:\Games\Roberts Space Industries\StarCitizen\LIVE"),
]

TELEMETRY_CFG_KEYS: Dict[str, str] = {
    "server.game.telemetry.enabled": "1",
    "server.game.telemetry.trigger.actions.enabled": "1",
    "server.game.telemetry.debug.displayinfo": "1",
}

PASSPHRASE_MAX_LEN = 128


def validate_passphrase(raw: str) -> Optional[str]:
    """依 CIG 官方規則驗證口令：去除前後空白、僅限 ASCII 0x20..0x7E、長度 <= 128。"""
    s = (raw or "").strip()
    if not s:
        return None
    if len(s) > PASSPHRASE_MAX_LEN:
        raise ValueError(f"訪問口令長度不可超過 {PASSPHRASE_MAX_LEN} 字元")
    if any(ord(ch) < 0x20 or ord(ch) > 0x7E for ch in s):
        raise ValueError("訪問口令只能包含標準英文與半形符號字元")
    return s


def detect_running_game_root() -> Optional[Path]:
    """若《星際公民》正在執行，嘗試從進程路徑反查遊戲安裝目錄（支援任意自訂磁碟／資料夾）。"""
    if os.name != "nt":
        return None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-Process StarCitizen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Path",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3,
            creationflags=creationflags,
        )
        exe_str = (proc.stdout or "").strip()
        if exe_str:
            exe_path = Path(exe_str)
            # 通常位於 <LIVE|PTU>\Bin64\StarCitizen.exe
            if exe_path.parent.name.lower() == "bin64":
                root = exe_path.parent.parent
                if root.is_dir():
                    return root
    except Exception:
        pass
    return None


def find_game_installs() -> List[Dict[str, str]]:
    """搜尋本機已安裝的 Star Citizen 頻道目錄（支援 SC_GAME_ROOT、執行中進程與常見路徑）。"""
    found: List[Dict[str, str]] = []
    seen = set()
    candidates: List[Path] = []
    env_root = os.environ.get("SC_GAME_ROOT", "").strip()
    if env_root:
        candidates.append(Path(env_root))
    running_root = detect_running_game_root()
    if running_root is not None:
        candidates.append(running_root)
    candidates.extend(DEFAULT_GAME_ROOTS)
    for root in candidates:
        if root.is_dir() and str(root).lower() not in seen:
            seen.add(str(root).lower())
            found.append({"channel": root.name, "path": str(root)})
    return found


def read_passphrase_from_root(channel_root: Path) -> Optional[str]:
    """從最新修改的 attributes.xml 讀取 GameTelemetryPassphrase（不記錄明文）。"""
    client_dir = channel_root / "USER" / "Client"
    if not client_dir.is_dir():
        return None
    candidates = sorted(
        client_dir.glob("*/Profiles/default/attributes.xml"),
        key=lambda p: p.stat().st_mtime if p.is_file() else 0,
        reverse=True,
    )
    for xml_path in candidates:
        try:
            tree = ET.parse(xml_path)
            for elem in tree.getroot().iter("Attr"):
                if elem.attrib.get("name") == "GameTelemetryPassphrase":
                    val = elem.attrib.get("value", "")
                    return validate_passphrase(val)
        except Exception:
            continue
    return None


def parse_user_cfg(cfg_path: Path) -> Dict[str, str]:
    """解析 USER.cfg 內的 key = value 設定（忽略註解）。"""
    result: Dict[str, str] = {}
    if not cfg_path.is_file():
        return result
    for line in cfg_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", ";", "--", "//")):
            continue
        if "=" in stripped:
            k, v = stripped.split("=", 1)
            result[k.strip().lower()] = v.strip()
    return result


def inspect_game_telemetry_setup(preferred_root: Optional[str] = None) -> dict:
    """檢查遊戲安裝路徑、USER.cfg 三個官方遙測開關與本機口令是否存在。"""
    installs = find_game_installs()
    root_path: Optional[Path] = None
    if preferred_root:
        p = Path(preferred_root)
        if p.is_dir():
            root_path = p
    if root_path is None and installs:
        root_path = Path(installs[0]["path"])

    if root_path is None:
        return {
            "found": False,
            "channel": "",
            "game_root": "",
            "installs": installs,
            "data_p4k_exists": False,
            "game_log_exists": False,
            "user_cfg_exists": False,
            "switches": {k: False for k in TELEMETRY_CFG_KEYS},
            "all_switches_enabled": False,
            "custom_port": None,
            "passphrase_detected": False,
            "passphrase_value": "",
        }

    cfg_path = root_path / "USER.cfg"
    parsed_cfg = parse_user_cfg(cfg_path)
    switches = {
        k: (parsed_cfg.get(k.lower(), "") == "1")
        for k in TELEMETRY_CFG_KEYS
    }
    port_raw = parsed_cfg.get("server.game.telemetry.port")
    custom_port: Optional[int] = None
    if port_raw and port_raw.isdigit():
        custom_port = int(port_raw)

    passphrase = read_passphrase_from_root(root_path)
    return {
        "found": True,
        "channel": root_path.name,
        "game_root": str(root_path),
        "installs": installs,
        "data_p4k_exists": (root_path / "Data.p4k").is_file(),
        "game_log_exists": (root_path / "Game.log").is_file(),
        "user_cfg_exists": cfg_path.is_file(),
        "switches": switches,
        "all_switches_enabled": all(switches.values()),
        "custom_port": custom_port,
        "passphrase_detected": bool(passphrase),
        "passphrase_value": passphrase or "",
    }


def enable_user_cfg_telemetry(game_root: str) -> dict:
    """
    安全更新指定遊戲目錄的 USER.cfg，啟用官方三個遙測參數。
    若原本已有 USER.cfg，先備份為 USER.cfg.bak，並保留其餘既有設定。
    """
    root_path = Path(game_root)
    if not root_path.is_dir():
        raise FileNotFoundError(f"找不到遊戲目錄：{game_root}")

    cfg_path = root_path / "USER.cfg"
    lines: List[str] = []
    backup_created = False
    if cfg_path.is_file():
        bak_path = root_path / "USER.cfg.bak"
        shutil.copy2(cfg_path, bak_path)
        backup_created = True
        lines = cfg_path.read_text(encoding="utf-8-sig", errors="replace").splitlines()

    remaining = dict(TELEMETRY_CFG_KEYS)
    out_lines: List[str] = []
    key_pattern = re.compile(r"^\s*([A-Za-z0-9_.]+)\s*=")

    for ln in lines:
        m = key_pattern.match(ln)
        if m:
            k_low = m.group(1).strip().lower()
            matched_key = next((rk for rk in list(remaining.keys()) if rk.lower() == k_low), None)
            if matched_key is not None:
                out_lines.append(f"{matched_key} = {remaining.pop(matched_key)}")
                continue
        out_lines.append(ln)

    if remaining:
        if out_lines and out_lines[-1].strip():
            out_lines.append("")
        out_lines.append("; Star Citizen Official Telemetry API (SC Cockpit TW)")
        for k, v in remaining.items():
            out_lines.append(f"{k} = {v}")

    cfg_path.write_text("\r\n".join(out_lines) + "\r\n", encoding="utf-8")
    return {
        "ok": True,
        "cfg_path": str(cfg_path),
        "backup_created": backup_created,
        "switches": {k: True for k in TELEMETRY_CFG_KEYS},
    }
