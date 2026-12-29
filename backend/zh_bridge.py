# -*- coding: utf-8 -*-
"""
zh_bridge.py — 台灣繁體中文詞庫橋接器
唯讀抽取《星際公民AI翻譯》LIVE 繁中主庫，建立輕量快取 data/zh_lookup.json，
並提供執行期雙語與台灣繁中名詞解析。嚴禁寫入或異動原始主庫檔案。
"""
import json
import re
from pathlib import Path
from typing import Dict, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG_PATH = PROJECT_ROOT.parent / "星際公民AI翻譯" / "頻道主庫" / "LIVE" / "繁中主庫.json"
LOOKUP_CACHE_PATH = PROJECT_ROOT / "data" / "zh_lookup.json"

_TAG_RE = re.compile(r"</?EM\d+>", re.IGNORECASE)
_BRACKET_EN_RE = re.compile(r"\s*\[([A-Za-z0-9][^\[\]]*)\]\s*$")
_HAS_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

BUILTIN_MANUFACTURERS: Dict[str, str] = {
    "RSI": "羅伯茨太空工業",
    "AEGS": "聖盾動力",
    "DRAK": "德雷克星際",
    "CRUS": "十字軍工業",
    "ANVL": "鐵砧航太",
    "ORIG": "起源躍動",
    "MISC": "武藏工業與星航",
    "ARGO": "南船座宇航",
    "MIRA": "未來",
    "MIRAI": "未來",
    "GAMA": "蓋塔克",
    "CNOU": "聯合外域",
    "ESPR": "埃斯佩里亞",
    "BANU": "巴努",
    "VNCL": "萬杜爾",
    "XIAN": "西安",
    "TUMB": "翻滾者",
    "GRIN": "灰貓工業",
    "KRIG": "克魯格星際",
    "ATLS": "阿特拉斯",
}

BUILTIN_EN_TERMS: Dict[str, str] = {
    "stanton": "斯坦頓星系",
    "stanton system": "斯坦頓星系",
    "pyro": "派羅星系",
    "pyro system": "派羅星系",
    "nyx": "尼克斯星系",
    "nyx system": "尼克斯星系",
    "hurston": "赫斯頓",
    "crusader": "十字軍星",
    "arccorp": "弧光星",
    "microtech": "微科星",
    "new babbage": "新巴貝奇",
    "port tressler": "特雷斯勒空間站",
    "everus harbor": "埃弗勒斯空間站",
    "baijini point": "白濟尼空間站",
    "seraphim station": "熾天使空間站",
    "orison": "奧里森",
    "area18": "18 區",
    "lorville": "羅威爾",
    "grim hex": "六角魔窟",
    "pyro i": "派羅一號",
    "pyro ii": "派羅二號",
    "pyro iii": "派羅三號",
    "pyro iv": "派羅四號",
    "pyro v": "派羅五號",
    "pyro vi": "派羅六號",
    "bloom": "綻放星",
    "monox": "莫諾克斯",
    "terminous": "終點星",
    "terminus": "終點星",
    "nyx i": "尼克斯一號",
    "levski": "萊夫斯基",
    "delamar": "德拉馬爾",
    "armistice zone": "停火區",
    "uee": "地球聯合帝國",
    "headhunters": "獵頭幫",
    "citizens for prosperity": "繁榮公民",
    "xenothreat": "異種威脅",
    "hurston dynamics": "赫斯頓動力",
    "crusader security": "十字軍特勤",
    "blacjac": "黑傑克",
    "microtech security": "微科星安保",
}


def clean_zh_text(raw_zh: str, fallback_en: str = "") -> Tuple[str, str]:
    """清理 <EM> 標籤與雙語換行／尾綴，回傳 (繁中主名稱, 英文副標)。"""
    if not raw_zh:
        return ("", fallback_en.strip())
    s = _TAG_RE.sub("", raw_zh).replace("\\r\\n", "\n").replace("\\n", "\n").strip()
    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    zh_part = s
    en_part = fallback_en.strip()

    if len(lines) >= 2 and _HAS_CJK_RE.search(lines[0]) and not _HAS_CJK_RE.search(lines[-1]):
        zh_part = lines[0]
        if not en_part:
            en_part = lines[-1]
    else:
        zh_part = " ".join(lines)

    m = _BRACKET_EN_RE.search(zh_part)
    if m and _HAS_CJK_RE.search(zh_part[:m.start()]):
        if not en_part:
            en_part = m.group(1).strip()
        zh_part = zh_part[:m.start()].strip()

    return (zh_part, en_part)


def _should_extract(key: str, en_text: str) -> bool:
    kl = key.lower()
    if kl.startswith(("vehicle_name", "manufacturer_", "rr_", "stanton", "pyro", "nyx")):
        return True
    if kl.endswith("_repui_name"):
        return True
    if "title" in kl and len(en_text) <= 90:
        return True
    if kl.startswith("item_name") and len(en_text) <= 100:
        return True
    if any(tok in kl for tok in ("loc_", "location_", "planet_", "moon_", "station_", "outpost_", "city_", "jurisdiction_")) and len(en_text) <= 80:
        return True
    return False


def build_lookup_cache(
    catalog_path: Path = DEFAULT_CATALOG_PATH,
    cache_path: Path = LOOKUP_CACHE_PATH,
) -> dict:
    """唯讀解析 LIVE 繁中主庫並寫入輕量快取 data/zh_lookup.json。"""
    if not catalog_path.is_file():
        raise FileNotFoundError(f"找不到繁中主庫：{catalog_path}")

    with catalog_path.open("r", encoding="utf-8-sig") as f:
        raw_catalog = json.load(f)

    entries = raw_catalog.get("entries", {})
    by_key: Dict[str, Dict[str, str]] = {}
    by_en: Dict[str, Dict[str, str]] = {}

    for key, item in entries.items():
        if not isinstance(item, dict):
            continue
        en_raw = (item.get("english") or "").strip()
        zh_raw = (item.get("text") or "").strip()
        if not zh_raw or not _HAS_CJK_RE.search(zh_raw):
            continue
        if not _should_extract(key, en_raw):
            continue
        zh_clean, en_clean = clean_zh_text(zh_raw, en_raw)
        if not zh_clean:
            continue
        rec = {"zh": zh_clean, "en": en_clean}
        by_key[key.lower()] = rec
        if en_clean and en_clean.lower() not in by_en:
            by_en[en_clean.lower()] = rec

    payload = {
        "source_build": raw_catalog.get("build") or raw_catalog.get("game_build") or "LIVE",
        "key_count": len(by_key),
        "en_count": len(by_en),
        "by_key": by_key,
        "by_en": by_en,
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


class ZhBridge:
    """執行期台灣繁中名詞解析器。"""

    def __init__(self, cache_path: Path = LOOKUP_CACHE_PATH, catalog_path: Path = DEFAULT_CATALOG_PATH):
        self.cache_path = cache_path
        self.catalog_path = catalog_path
        self.by_key: Dict[str, Dict[str, str]] = {}
        self.by_en: Dict[str, Dict[str, str]] = {}
        self._item_token_index: Dict[str, list] = {}
        self.source_build: str = ""
        self.load()

    def _build_item_token_index(self) -> None:
        idx: Dict[str, list] = {}
        ignore = {"item", "name", "armor", "light", "medium", "heavy", "01", "02", "03", "04", "05"}
        for k in self.by_key:
            if not k.startswith("item_name"):
                continue
            body = k[10:] if k.startswith("item_name_") else k[9:]
            toks = [t for t in body.split("_") if t and t not in ignore and not t.isdigit()]
            if not toks:
                continue
            brand = toks[0]
            idx.setdefault(brand, []).append((set(toks), k))
        self._item_token_index = idx

    def load(self) -> None:
        if not self.cache_path.is_file() and self.catalog_path.is_file():
            try:
                build_lookup_cache(self.catalog_path, self.cache_path)
            except Exception:
                pass
        if self.cache_path.is_file():
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            self.by_key = data.get("by_key", {})
            self.by_en = data.get("by_en", {})
            self.source_build = str(data.get("source_build", ""))
            self._build_item_token_index()

    def refresh(self) -> dict:
        refreshed_from_catalog = False
        if self.catalog_path.is_file():
            build_lookup_cache(self.catalog_path, self.cache_path)
            refreshed_from_catalog = True
        self.load()
        return {
            "source_build": self.source_build,
            "key_count": len(self.by_key),
            "en_count": len(self.by_en),
            "refreshed_from_catalog": refreshed_from_catalog,
        }

    def reload(self) -> dict:
        """安全重載繁中詞庫：本機有翻譯主庫時重新抽取，否則直接重載隨附的 data/zh_lookup.json。"""
        return self.refresh()

    def resolve(self, raw_id: str = "", raw_display: str = "") -> Dict[str, str]:
        """解析任何遊戲鍵值或英文顯示名稱為 {zh, en}。"""
        raw_id = (raw_id or "").strip().lstrip("@")
        raw_display = (raw_display or "").strip()

        if raw_display and _HAS_CJK_RE.search(raw_display):
            zh, en = clean_zh_text(raw_display)
            if not en and raw_id.lower() in self.by_key:
                en = self.by_key[raw_id.lower()].get("en", "")
            return {"zh": zh, "en": en}

        if raw_id:
            hit = self.by_key.get(raw_id.lower())
            if hit:
                return {"zh": hit["zh"], "en": raw_display or hit.get("en", "")}

        if raw_display:
            low = raw_display.lower()
            hit = self.by_en.get(low)
            if hit:
                return {"zh": hit["zh"], "en": raw_display}
            if low in BUILTIN_EN_TERMS:
                return {"zh": BUILTIN_EN_TERMS[low], "en": raw_display}

        if raw_id and raw_id.upper() in BUILTIN_MANUFACTURERS:
            return {"zh": BUILTIN_MANUFACTURERS[raw_id.upper()], "en": raw_display or raw_id}
        if raw_display and raw_display.upper() in BUILTIN_MANUFACTURERS:
            return {"zh": BUILTIN_MANUFACTURERS[raw_display.upper()], "en": raw_display}

        fallback = raw_display or raw_id
        return {"zh": fallback, "en": fallback}

    def resolve_manufacturer(self, code_or_name: str) -> Dict[str, str]:
        s = (code_or_name or "").strip()
        if not s:
            return {"zh": "", "en": ""}
        if s.upper() in BUILTIN_MANUFACTURERS:
            return {"zh": BUILTIN_MANUFACTURERS[s.upper()], "en": s.upper()}
        return self.resolve("", s)

    def resolve_vehicle(self, name: str = "", class_name: str = "", manufacturer: str = "") -> Dict[str, str]:
        """針對載具名稱嘗試多種主庫鍵值（class_name、製造商+名稱、英文全名）。"""
        for cand_key in (
            f"vehicle_name{class_name}" if class_name else "",
            f"vehicle_name{manufacturer}_{name}".replace(" ", "_") if (manufacturer and name) else "",
        ):
            if cand_key and cand_key.lower() in self.by_key:
                hit = self.by_key[cand_key.lower()]
                return {"zh": hit["zh"], "en": name or hit.get("en", "")}
        if manufacturer and name and not name.upper().startswith(manufacturer.upper()):
            combo = f"{manufacturer} {name}".lower()
            if combo in self.by_en:
                hit = self.by_en[combo]
                return {"zh": hit["zh"], "en": name}
        return self.resolve(class_name, name)

    def resolve_item_class(self, item_class: str) -> Dict[str, str]:
        """依個人護甲／頭盔／背包／武器／艦載武器 class_name 精準對照繁中主庫，含實體尾碼、英數塗裝與跨詞元回退。"""
        raw = (item_class or "").strip()
        if not raw:
            return {"zh": "--", "en": "--"}
        # 剝離尾端 8 位以上實體編號（如 KLWE_LaserRepeater_S4_1015034980687 -> klwe_laserrepeater_s4）
        cls = re.sub(r"_\d{8,}$", "", raw).lower()
        pretty = re.sub(r"(_\d{2}){2,3}$", "", re.sub(r"_\d{8,}$", "", raw))
        pretty = re.sub(r"^m_", "", pretty, flags=re.I).replace("_", " ").strip() or raw

        for prefix in ("item_name_", "item_name"):
            hit = self.by_key.get(f"{prefix}{cls}")
            if hit:
                return {"zh": hit["zh"], "en": hit.get("en") or pretty}

        # 剝離附掛/商店/英數塗裝後綴
        segs = cls.split("_")
        for drop in (1, 2):
            if len(segs) - drop >= 3:
                cand = "_".join(segs[:-drop])
                for prefix in ("item_name_", "item_name"):
                    hit = self.by_key.get(f"{prefix}{cand}")
                    if hit:
                        return {"zh": hit["zh"], "en": hit.get("en") or pretty}

        # 同品牌＋同部位詞元交集比對（處理如 rsi_deckcrew_armor_light_helmet_01_01_ruso -> item_name_rsi_deckcrew_light_helmet_01_ruso）
        ignore = {"armor", "light", "medium", "heavy", "01", "02", "03", "04", "05"}
        part_kws = {"helmet", "undersuit", "core", "torso", "arms", "arm", "legs", "leg", "backpack"}
        q_toks = [t for t in segs if t and t not in ignore and not t.isdigit()]
        if q_toks and q_toks[0] in self._item_token_index:
            q_set = set(q_toks)
            q_parts = q_set & part_kws
            best_k = None
            best_score = 0
            for k_set, k_name in self._item_token_index[q_toks[0]]:
                if q_parts and not (q_parts & k_set):
                    continue
                inter = len(q_set & k_set)
                if inter >= max(2, len(q_set) - 1):
                    sc = inter * 10 - abs(len(k_set) - len(q_set))
                    if sc > best_score:
                        best_score = sc
                        best_k = k_name
            if best_k:
                hit = self.by_key[best_k]
                return {"zh": hit["zh"], "en": hit.get("en") or pretty}

        # 色號變體回退（如 clda_env_heavy_backpack_01_01_01 -> clda_env_heavy_backpack_01）
        if len(segs) >= 4 and segs[-1].isdigit() and segs[-2].isdigit():
            base = "_".join(segs[:-2])
            for prefix in ("item_name_", "item_name"):
                hit = self.by_key.get(f"{prefix}{base}")
                if hit:
                    return {"zh": hit["zh"], "en": hit.get("en") or pretty}
            for prefix in ("item_name_", "item_name"):
                look_pfx = f"{prefix}{base}_"
                for k, hit in self.by_key.items():
                    if k.startswith(look_pfx):
                        zh_parts = hit["zh"].split()
                        base_zh = " ".join(zh_parts[:-1]) if len(zh_parts) >= 2 and len(zh_parts[-1]) <= 6 else hit["zh"]
                        return {"zh": base_zh, "en": pretty}

        return self.resolve("", pretty)


if __name__ == "__main__":
    info = build_lookup_cache()
    print(f"Built zh_lookup.json: keys={info['key_count']}, en={info['en_count']}")
