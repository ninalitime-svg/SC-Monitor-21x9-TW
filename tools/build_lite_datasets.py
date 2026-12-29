# -*- coding: utf-8 -*-
"""
build_lite_datasets.py — 產出《星際公民》桌機第二螢幕 21:9 專用的兩份精簡台灣繁中速查檔：
1. data/ship_specs.json：自 Erkul LIVE CDN 精煉全艦隊飛船／載具規格（貨倉 SCU、護盾／量子／發電機尺寸、SCM／NAV 極速、船員）。
2. data/planet_mining.json：自本機 SCMDB 採礦資料集精煉各星系星球／衛星／小行星帶常見高價礦物速查（對齊台灣繁中詞庫）。

合計體積 < 150 KB，啟動時一次常駐記憶體、零網路請求、日後可直接隨「完全版開源一鍵安裝包」發佈。
"""
import concurrent.futures
import json
import re
import sys
import urllib.request
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.zh_bridge import ZhBridge, clean_zh_text

ERKUL_CDN = "https://cdn.erkul.games"
ERKUL_UA = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "*/*",
    "Referer": "https://erkul.games/",
}

LOCAL_ERKUL_CANDIDATES = [
    PROJECT_ROOT.parent / "星際公民AI翻譯" / "頻道主庫" / "LIVE" / "data" / "erkul_data.json",
    PROJECT_ROOT.parent / "星際公民AI翻譯" / "data" / "erkul_data.json",
]

LOCAL_SCMDB_CANDIDATES = [
    PROJECT_ROOT.parent / "星際公民AI翻譯" / "頻道主庫" / "LIVE" / "data" / "scmdb_mining_data.json",
    PROJECT_ROOT.parent / "星際公民AI翻譯" / "data" / "scmdb_mining_data.json",
]

# 常見高價值礦物優先權重（越高越優先顯示於副屏礦物小抄）
ORE_VALUE_RANK: Dict[str, int] = {
    "quantainium": 100,
    "stileron": 96,
    "riccite": 95,
    "savrilium": 94,
    "lindinium": 93,
    "janalite": 92,
    "carinite": 90,
    "taranite": 88,
    "bexalite": 87,
    "gold": 84,
    "hadanite": 83,
    "borase": 80,
    "laranite": 78,
    "agricium": 76,
    "feynmaline": 74,
    "aphorite": 72,
    "beryl": 70,
    "hephaestanite": 68,
    "glacosite": 66,
    "aslarite": 64,
    "beradon": 62,
    "dolivine": 60,
    "torite": 58,
    "ouratite": 56,
    "titanium": 52,
    "tungsten": 50,
    "tin": 48,
    "ice": 46,
    "copper": 44,
    "corundum": 42,
    "iron": 40,
    "quartz": 38,
    "silicon": 36,
    "aluminium": 34,
    "inertmaterial": 1,
}

# 台灣繁中礦物保底譯名（對齊本機 LIVE 繁中主庫正式定名；建置時會優先直接讀取主庫）
ORE_ZH_FALLBACK: Dict[str, str] = {
    "quantainium": "量子物質",
    "stileron": "稀鈦鐵",
    "riccite": "愈金",
    "savrilium": "薩維裡金屬",
    "lindinium": "林登金",
    "janalite": "迦納石",
    "carinite": "科力晶",
    "taranite": "塔蘭導電石",
    "bexalite": "貝沙電氣石",
    "gold": "黃金",
    "hadanite": "哈丹水晶",
    "borase": "硼砂",
    "laranite": "藍晶石",
    "agricium": "艾格瑞金屬",
    "feynmaline": "熵瞬晶",
    "aphorite": "紫鈉水晶",
    "beryl": "綠柱石",
    "hephaestanite": "火神石",
    "glacosite": "冰磧棉",
    "aslarite": "阿斯萊晶體",
    "beradon": "冰藍珀",
    "dolivine": "暗橄欖石",
    "torite": "托瑞特金屬",
    "ouratite": "尤拉特烴",
    "titanium": "鈦",
    "tungsten": "鎢",
    "tin": "錫",
    "ice": "冰",
    "copper": "銅",
    "corundum": "剛玉",
    "iron": "鐵",
    "quartz": "石英",
    "silicon": "矽",
    "aluminium": "鋁",
    "aluminum": "鋁",
}

ROLE_ZH_MAP: Dict[str, str] = {
    "light fighter": "輕型戰機",
    "medium fighter": "中型戰機",
    "heavy fighter": "重型戰機",
    "snub fighter": "艦載艇",
    "interceptor": "攔截機",
    "stealth fighter": "匿蹤戰機",
    "stealth bomber": "匿蹤轟炸機",
    "heavy bomber": "重型轟炸機",
    "bomber": "轟炸機",
    "gunship": "砲艇",
    "heavy gunship": "重型砲艇",
    "corvette": "護衛艦",
    "frigate": "巡防艦",
    "destroyer": "驅逐艦",
    "light freight": "輕型貨船",
    "medium freight": "中型貨船",
    "heavy freight": "重型貨船",
    "cargo": "貨運船",
    "exploration": "探索艦",
    "pathfinder": "開拓艦",
    "expedition": "遠征艦",
    "prospecting and mining": "採礦船",
    "heavy mining": "重型採礦船",
    "light salvage": "輕型打撈船",
    "heavy salvage": "重型打撈船",
    "medical": "醫療艦",
    "dropship": "空降運兵船",
    "racing": "競速船",
    "touring": "巡遊艦",
    "luxury": "豪華遊艇",
    "interdiction": "攔截阻絕艦",
    "data": "情報資料艦",
    "refueling": "空中加油艦",
    "combat": "地面戰車",
    "transport": "人員運輸車",
    "recon": "偵察載具",
    "starter": "入門多用途船",
    "multi-role": "多用途艦",
}

LOC_ZH_FALLBACK: Dict[str, str] = {
    "nyx i": "尼克斯一號",
    "glaciem ring": "冰川環帶",
    "keeger belt": "基格小行星帶",
    "hurston": "赫斯頓",
    "arial": "艾瑞爾",
    "aberdeen": "阿伯丁",
    "magda": "瑪格達",
    "ita": "依塔",
    "crusader": "十字軍星",
    "cellin": "賽琳",
    "daymar": "戴瑪爾",
    "yela": "耶拉",
    "yela asteroid belt": "耶拉環帶",
    "arccorp": "弧光星",
    "lyria": "莉瑞雅",
    "wala": "瓦菈",
    "microtech": "微科星",
    "calliope": "卡利俄珀",
    "clio": "克利俄",
    "euterpe": "歐忒耳佩",
    "aaron halo": "亞倫環",
    "pyro i": "派羅一號",
    "pyro ii (monox)": "派羅二號（歿氧星）",
    "pyro iii (bloom)": "派羅三號（盛放星）",
    "pyro iv": "派羅四號",
    "pyro v-a (ignis)": "派羅五號-a（伊格尼斯）",
    "pyro v-b (vatra)": "派羅五號-b（瓦塔拉）",
    "pyro v-c (adir)": "派羅五號-c（阿迪爾）",
    "pyro v-d (fairo)": "派羅五號-d（法伊羅）",
    "pyro v-e (fuego)": "派羅五號-e（弗果）",
    "pyro v-f (vuur)": "派羅五號-f（伏爾）",
    "pyro vi (terminus)": "派羅六號（端點星）",
    "akiro cluster": "阿克羅團",
}

LOCAL_LIVE_DB_CANDIDATES = [
    PROJECT_ROOT.parent / "星際公民AI翻譯" / "頻道主庫" / "LIVE" / "繁中主庫.json",
]


def _strip_bilingual_suffix(text: str) -> str:
    """剝除主庫礦物譯名尾端附加的雙語英文或換行英文，僅保留純中文名稱。"""
    s = str(text or "").replace("\\n", "\n").splitlines()[0].strip()
    s = re.sub(r"\s*[\(（][A-Za-z0-9 ._\-/]+[\)）]\s*$", "", s).strip()
    s = re.sub(r"\s*[A-Za-z][A-Za-z0-9 ._\-/]*$", "", s).strip()
    return s


def _load_live_ore_zh_map() -> Dict[str, str]:
    """優先自本機 LIVE 繁中主庫讀取 items_commodities_* / mineabletype_primary_* / hud_mining_fps_rock_name_* 正式譯名。"""
    out: Dict[str, str] = {}
    for cand in LOCAL_LIVE_DB_CANDIDATES:
        if not cand.is_file():
            continue
        try:
            raw = json.loads(cand.read_text(encoding="utf-8"))
            entries = raw.get("entries") or {}
            # 依優先順序掃描：mineabletype_primary_ > items_commodities_ > hud_mining_fps_rock_name_
            for prefix in ("hud_mining_fps_rock_name_", "items_commodities_", "mineabletype_primary_"):
                for k, v in entries.items():
                    kl = str(k).lower()
                    if not kl.startswith(prefix) or not isinstance(v, dict):
                        continue
                    en = str(v.get("english") or "").strip().lower()
                    zh_raw = str(v.get("text") or "").strip()
                    if not en or not zh_raw or any(tag in en for tag in ("(raw)", "(ore)", "(gem)", "(crystal)")):
                        continue
                    zh_clean = _strip_bilingual_suffix(zh_raw)
                    if zh_clean and re.search(r"[\u4e00-\u9fff]", zh_clean) and not re.search(r"[A-Za-z]", zh_clean):
                        out[en] = zh_clean
            break
        except Exception:
            continue
    return out


_LIVE_ORE_ZH_CACHE: Optional[Dict[str, str]] = None


def _fetch_erkul_bin(rel_path: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(f"{ERKUL_CDN}/{rel_path}", headers=ERKUL_UA)
    raw = urllib.request.urlopen(req, timeout=timeout).read()
    return json.loads(zlib.decompress(raw, -15))


def _fmt_slots(sizes: List[int]) -> str:
    if not sizes:
        return ""
    cnt = Counter(sizes)
    parts = []
    for sz in sorted(cnt.keys(), reverse=True):
        c = cnt[sz]
        parts.append(f"S{sz}x{c}" if c > 1 else f"S{sz}")
    return "+".join(parts)


def _load_comp_uuid_sizes() -> Dict[str, int]:
    """從本機 erkul_data.json 建立組件 UUID -> 實際尺寸(S1~S4) 對照表，修正 min=0/max=9 通用掛點。"""
    out: Dict[str, int] = {}
    for cand in LOCAL_ERKUL_CANDIDATES:
        if not cand.is_file():
            continue
        try:
            raw = json.loads(cand.read_text(encoding="utf-8"))
            fams = raw.get("families") or {}
            for fam_key in ("shields", "quantumdrives", "powerplants", "coolers"):
                for item in fams.get(fam_key) or []:
                    if not isinstance(item, dict):
                        continue
                    uid = str(item.get("ref") or item.get("uuid") or item.get("id") or "").strip().lower()
                    sz = int(item.get("size") or 0)
                    if uid and 1 <= sz <= 4:
                        out[uid] = sz
            if out:
                break
        except Exception:
            continue
    return out


def _extract_ship_record(sh: dict, uuid_sizes: Dict[str, int]) -> Optional[Tuple[str, dict]]:
    cls = str(sh.get("className") or "").strip()
    if not cls:
        return None
    veh = sh.get("vehicle") or {}
    pre = sh.get("precomputed") or {}
    fl = pre.get("flight") or {}
    hp = pre.get("hp") or {}

    slot_def_uuid: Dict[str, str] = {}
    for sl in sh.get("slots") or []:
        if not isinstance(sl, dict):
            continue
        pn = str(sl.get("portName") or "").strip().lower()
        d_obj = sl.get("default")
        if pn and isinstance(d_obj, dict) and d_obj.get("uuid"):
            slot_def_uuid[pn] = str(d_obj["uuid"]).strip().lower()

    shields: List[int] = []
    qds: List[int] = []
    pws: List[int] = []
    for h in veh.get("hardpoints") or []:
        if not isinstance(h, dict):
            continue
        pname = str(h.get("name") or "").strip().lower()
        max_sz = int(h.get("maxSize") or 0)
        min_sz = int(h.get("minSize") or 0)
        # 優先查預設安裝組件的實際尺寸，其次採用合理的 maxSize (1~4)
        sz = uuid_sizes.get(slot_def_uuid.get(pname, ""), 0)
        if sz <= 0:
            if 1 <= max_sz <= 4:
                sz = max_sz
            elif 1 <= min_sz <= 4:
                sz = min_sz
        if sz <= 0:
            continue
        types = {str(a.get("type") or "") for a in (h.get("accepts") or []) if isinstance(a, dict)}
        if "Shield" in types:
            shields.append(sz)
        elif "QuantumDrive" in types:
            qds.append(sz)
        elif "PowerPlant" in types:
            pws.append(sz)

    role_en = str(veh.get("role") or "").strip()
    role_zh = ROLE_ZH_MAP.get(role_en.lower(), role_en)
    role_clean = clean_zh_text(role_zh)[0] if role_zh else ""
    cargo = int(round(float(pre.get("cargo") or 0)))
    scm = int(round(float(fl.get("scmSpeed") or 0)))
    nav = int(round(float(fl.get("maxSpeed") or 0)))
    crew = int(veh.get("crewSize") or 1)
    hull_hp = int(round(float(hp.get("vital") or hp.get("total") or 0)))

    rec = {
        "c": cargo,                # 貨倉 SCU
        "sh": _fmt_slots(shields), # 護盾尺寸
        "qd": _fmt_slots(qds),     # 量子引擎尺寸
        "pw": _fmt_slots(pws),     # 發電機尺寸
        "scm": scm,                # SCM 巡航速 m/s
        "nav": nav,                # NAV 極速 m/s
        "cr": crew,                # 建議船員
        "hp": hull_hp,             # 核心耐久
        "r": role_clean,
    }
    return cls.lower(), rec


def build_ship_specs(out_path: Path) -> dict:
    uuid_sizes = _load_comp_uuid_sizes()
    cat = _fetch_erkul_bin("LIVE/catalog.bin")
    ver = str(cat.get("dataVersion") or "LIVE")
    groups = cat.get("groups") or []
    blob_paths: List[str] = []
    for g in groups:
        if g.get("kind") in ("ships", "groundvehicles") and g.get("indexPath"):
            idx = _fetch_erkul_bin("LIVE/" + g["indexPath"])
            for b in idx.get("blobs") or []:
                if b.get("path"):
                    blob_paths.append(b["path"])

    ships_map: Dict[str, dict] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        futs = [pool.submit(_fetch_erkul_bin, "LIVE/" + p) for p in blob_paths]
        for fut in concurrent.futures.as_completed(futs):
            try:
                sh = fut.result()
                res = _extract_ship_record(sh, uuid_sizes)
                if res:
                    k, rec = res
                    ships_map[k] = rec
            except Exception:
                continue

    payload = {
        "source": "Erkul.games LIVE CDN",
        "version": ver,
        "count": len(ships_map),
        "ships": dict(sorted(ships_map.items())),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return payload


def _ore_base_name(raw_name: str) -> str:
    s = re.sub(r"\s*\((?:Ore|Raw|Gem|Crystal|Mineable)\)\s*$", "", str(raw_name or "").strip(), flags=re.I)
    return s.strip()


def _lookup_zh_en(en_text: str, zh_bridge: ZhBridge) -> str:
    ent = zh_bridge.by_en.get(en_text.strip().lower())
    if isinstance(ent, dict) and ent.get("zh"):
        return clean_zh_text(str(ent["zh"]))[0]
    return ""


def _resolve_ore_zh(base_en: str, zh_bridge: ZhBridge) -> str:
    global _LIVE_ORE_ZH_CACHE
    if _LIVE_ORE_ZH_CACHE is None:
        _LIVE_ORE_ZH_CACHE = _load_live_ore_zh_map()
    low = base_en.lower().strip()
    if low in _LIVE_ORE_ZH_CACHE:
        return _LIVE_ORE_ZH_CACHE[low]
    if low == "aluminium" and "aluminum" in _LIVE_ORE_ZH_CACHE:
        return _LIVE_ORE_ZH_CACHE["aluminum"]
    if low in ORE_ZH_FALLBACK:
        return ORE_ZH_FALLBACK[low]
    zh_cand = _lookup_zh_en(base_en, zh_bridge)
    if zh_cand and len(zh_cand) <= 8 and not re.search(r"[A-Za-z]", zh_cand):
        return zh_cand
    return base_en


def _resolve_loc_zh(loc_en: str, zh_bridge: ZhBridge) -> str:
    low = loc_en.lower().strip()
    if low in LOC_ZH_FALLBACK:
        return LOC_ZH_FALLBACK[low]
    zh_cand = _lookup_zh_en(loc_en, zh_bridge)
    if zh_cand and len(zh_cand) <= 16:
        return zh_cand
    return loc_en


def _ore_tier(low_name: str) -> str:
    rank = ORE_VALUE_RANK.get(low_name, 30)
    if rank >= 85:
        return "top"
    if rank >= 68:
        return "high"
    return "std"


def _extract_location_ores(
    comp_ids_with_weight: List[Tuple[str, float, str]],
    compositions: Dict[str, dict],
    zh_bridge: ZhBridge,
) -> Tuple[List[str], List[str], List[dict], List[dict]]:
    ship_scores: Dict[str, float] = defaultdict(float)
    fps_scores: Dict[str, float] = defaultdict(float)
    ship_weights: Dict[str, float] = defaultdict(float)
    fps_weights: Dict[str, float] = defaultdict(float)

    for cid, weight, grp_name in comp_ids_with_weight:
        comp = compositions.get(cid)
        if not isinstance(comp, dict):
            continue
        is_fps = "fps" in grp_name.lower() or "ground" in grp_name.lower()
        target_scores = fps_scores if is_fps else ship_scores
        target_weights = fps_weights if is_fps else ship_weights
        for part in comp.get("parts") or []:
            ename = _ore_base_name(part.get("elementName") or "")
            low = ename.lower()
            if not low or "inert" in low:
                continue
            rank = ORE_VALUE_RANK.get(low, 30)
            prob = float(part.get("probability") or 0.5)
            w = max(0.0, float(weight) * prob)
            target_scores[low] = max(target_scores[low], rank + min(12.0, w * 10.0))
            target_weights[low] += w

    def _top_names(score_map: Dict[str, float], limit: int) -> List[str]:
        ordered = sorted(score_map.items(), key=lambda kv: (-kv[1], kv[0]))
        out: List[str] = []
        for low, _ in ordered:
            zh = _resolve_ore_zh(low.title(), zh_bridge)
            if zh and zh not in out:
                out.append(zh)
            if len(out) >= limit:
                break
        return out

    def _top_details(score_map: Dict[str, float], weight_map: Dict[str, float], limit: int) -> List[dict]:
        ordered = sorted(score_map.items(), key=lambda kv: (-kv[1], kv[0]))
        picked: List[Tuple[str, str, float]] = []
        seen: set = set()
        for low, _ in ordered:
            zh = _resolve_ore_zh(low.title(), zh_bridge)
            if zh and zh not in seen:
                seen.add(zh)
                picked.append((low, zh, max(0.001, weight_map.get(low, 0.0))))
            if len(picked) >= limit:
                break
        total_w = sum(x[2] for x in picked) or 1.0
        out: List[dict] = []
        for low, zh, w in picked:
            pct = max(1, min(99, int(round((w / total_w) * 100))))
            out.append({"n": zh, "p": pct, "t": _ore_tier(low)})
        return out

    return (
        _top_names(ship_scores, 5),
        _top_names(fps_scores, 3),
        _top_details(ship_scores, ship_weights, 6),
        _top_details(fps_scores, fps_weights, 4),
    )


def build_planet_mining(out_path: Path, scmdb_path: Optional[Path] = None) -> dict:
    src = scmdb_path
    if src is None:
        for cand in LOCAL_SCMDB_CANDIDATES:
            if cand.is_file():
                src = cand
                break
    if src is None or not src.is_file():
        raise FileNotFoundError("找不到本機 scmdb_mining_data.json")

    raw = json.loads(src.read_text(encoding="utf-8"))
    zh_bridge = ZhBridge()
    comps = raw.get("compositions") or {}
    loc_entries: List[dict] = []

    for loc in raw.get("locations") or []:
        name_en = str(loc.get("locationName") or "").strip()
        sys_en = str(loc.get("system") or "").strip()
        ltype = str(loc.get("locationType") or "").strip()
        if not name_en or ltype in ("event", "special", "cluster", "lagrange"):
            continue
        pairs: List[Tuple[str, float, str]] = []
        for grp in loc.get("groups") or []:
            gname = str(grp.get("groupName") or "")
            gprob = float(grp.get("groupProbability") or 0.5)
            for dep in grp.get("deposits") or []:
                cid = str(dep.get("compositionGuid") or "")
                rprob = float(dep.get("relativeProbability") or 0.5)
                if cid:
                    pairs.append((cid, gprob * rprob, gname))
        ship_ores, fps_ores, ship_detail, fps_detail = _extract_location_ores(pairs, comps, zh_bridge)
        if not ship_ores and not fps_ores:
            continue
        zh_name = _resolve_loc_zh(name_en, zh_bridge)
        # 建立中英文比對別名，方便依遙測座標路徑比對
        aliases = {name_en.lower(), zh_name.lower()}
        # 去掉括號內副名，如 "Pyro II (Monox)" -> "pyro ii", "monox"
        m = re.match(r"^(.+?)\s*\((.+?)\)$", name_en)
        if m:
            aliases.add(m.group(1).strip().lower())
            aliases.add(m.group(2).strip().lower())
        loc_entries.append({
            "en": name_en,
            "zh": zh_name,
            "sys": sys_en,
            "type": ltype,
            "aliases": sorted(a for a in aliases if len(a) >= 2),
            "ship": ship_ores,
            "fps": fps_ores,
            "ship_detail": ship_detail,
            "fps_detail": fps_detail,
        })

    for tloc in raw.get("terrainLocations") or []:
        name_en = str(tloc.get("locationName") or "").strip()
        sys_en = str(tloc.get("system") or "").strip()
        if not name_en:
            continue
        pairs = []
        for layer in tloc.get("terrainLayers") or []:
            for dep in layer.get("deposits") or []:
                cid = str(dep.get("compositionGuid") or "")
                dens = float(dep.get("density") or 0.2)
                gname = str(dep.get("miningGroup") or "SpaceShip_Mineables")
                if cid:
                    pairs.append((cid, dens, gname))
        ship_ores, fps_ores, ship_detail, fps_detail = _extract_location_ores(pairs, comps, zh_bridge)
        if not ship_ores and not fps_ores:
            continue
        zh_name = _resolve_loc_zh(name_en, zh_bridge)
        aliases = {name_en.lower(), zh_name.lower(), str(tloc.get("planet") or "").lower()}
        if name_en.lower() == "nyx i":
            aliases.update({"nyx1", "尼克斯一號", "列夫斯基", "levski"})
        loc_entries.append({
            "en": name_en,
            "zh": zh_name,
            "sys": sys_en,
            "type": "planet",
            "aliases": sorted(a for a in aliases if len(a) >= 2),
            "ship": ship_ores,
            "fps": fps_ores,
            "ship_detail": ship_detail,
            "fps_detail": fps_detail,
        })

    payload = {
        "source": "SCMDB Mining Dataset",
        "version": str(raw.get("version") or "LIVE"),
        "count": len(loc_entries),
        "locations": loc_entries,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return payload


def main() -> None:
    data_dir = PROJECT_ROOT / "data"
    ship_out = data_dir / "ship_specs.json"
    mine_out = data_dir / "planet_mining.json"

    ships = build_ship_specs(ship_out)
    mining = build_planet_mining(mine_out)
    print(f"[ship_specs] {ships['version']} -> {ships['count']} 艘 ({ship_out.stat().st_size / 1024:.1f} KB)")
    print(f"[planet_mining] {mining['version']} -> {mining['count']} 處 ({mine_out.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
