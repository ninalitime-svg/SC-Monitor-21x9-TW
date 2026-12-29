# -*- coding: utf-8 -*-
"""
paths.py — 桌機第二螢幕 21:9 純顯示版路徑解析層。
自動偵測同層的「星際公民駕駛艙副屏_Pro」目錄：
- 若存在，直接共用其 frontend/models、custom_models 與 data/p4k_mesh_index.json，
  免去重複解包並節省硬碟空間。
- 若不存在，自動退回使用本專案內建目錄。
"""
import sys
from pathlib import Path


def get_app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    d = get_app_root() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_frontend_dir() -> Path:
    return get_app_root() / "frontend"


def get_pro_sibling_root() -> Path | None:
    cand = get_app_root().parent / "星際公民駕駛艙副屏_Pro"
    if cand.is_dir() and (cand / "frontend" / "models").is_dir():
        return cand
    return None


def is_using_shared_models() -> bool:
    return get_pro_sibling_root() is not None


def get_shared_models_dir() -> Path:
    pro = get_pro_sibling_root()
    if pro is not None:
        return pro / "frontend" / "models"
    d = get_frontend_dir() / "models"
    (d / "ships").mkdir(parents=True, exist_ok=True)
    (d / "pilot" / "armor").mkdir(parents=True, exist_ok=True)
    return d


def get_shared_custom_models_dir() -> Path:
    pro = get_pro_sibling_root()
    if pro is not None:
        d = pro / "custom_models"
        d.mkdir(parents=True, exist_ok=True)
        return d
    d = get_app_root() / "custom_models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_shared_p4k_index_path() -> Path:
    pro = get_pro_sibling_root()
    if pro is not None:
        idx = pro / "data" / "p4k_mesh_index.json"
        if idx.is_file() or (pro / "data").is_dir():
            return idx
    return get_data_dir() / "p4k_mesh_index.json"
