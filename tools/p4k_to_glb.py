# -*- coding: utf-8 -*-
"""
p4k_to_glb.py — 純 Python 《星際公民》Data.p4k → 標準 glTF 2.0 (.glb) 通用按需解包轉檔器
僅以唯讀模式開啟本機遊戲安裝目錄內的 Data.p4k，支援：
1. #ivo 0x900 .cgf + .cgfm / .cga + .cgam（全艦隊 Holoviewer 與輕量 LOD 外觀）
2. Wavefront .obj（部分 Holoviewer_Ships 艦船）
3. #ivo 0x900 單檔 .skinm（人物基底服、頭盔、護甲、背包，保留腳底 Y=0 原點）
"""
import argparse
import json
import math
import os
import re
import struct
import zlib
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import zstandard

from backend.game_config import inspect_game_telemetry_setup
from backend.paths import (
    get_shared_custom_models_dir,
    get_shared_models_dir,
    get_shared_p4k_index_path,
)

DEFAULT_P4K = Path(r"D:\Program Files\RSI\StarCitizen\LIVE\Data.p4k")


def resolve_p4k_path(p4k_path: Optional[Path] = None) -> Path:
    """動態偵測本機《星際公民》Data.p4k 路徑（支援手動設定 config.json、環境變數、執行中進程與常見磁碟）。"""
    if p4k_path is not None and Path(p4k_path).is_file():
        return Path(p4k_path)
    preferred_root: Optional[str] = None
    try:
        cfg_file = Path(__file__).resolve().parent.parent / "data" / "config.json"
        if cfg_file.is_file():
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            gr = str((cfg.get("preferences") or {}).get("game_root") or "").strip()
            if gr:
                preferred_root = gr
    except Exception:
        pass
    try:
        setup = inspect_game_telemetry_setup(preferred_root=preferred_root)
        root = setup.get("game_root")
        if root:
            cand = Path(root) / "Data.p4k"
            if cand.is_file():
                return cand
    except Exception:
        pass
    return Path(p4k_path) if p4k_path is not None else DEFAULT_P4K
PROJECT_ROOT = Path(__file__).resolve().parent.parent
_MODELS_DIR = get_shared_models_dir()
INDEX_PATH = get_shared_p4k_index_path()
SHIPS_DIR = _MODELS_DIR / "ships"
CUSTOM_DIR = get_shared_custom_models_dir()
PILOT_BASE_PATH = _MODELS_DIR / "pilot" / "pilot_base.glb"
PILOT_ARMOR_DIR = _MODELS_DIR / "pilot" / "armor"

SHIP_PRESETS = {
    "rsi_zeus_es": {
        "cgf": r"Data\Objects\Spaceships\Holoviewer_Ships\RSI\Zeus\rsi_zeus_mr.cgf",
        "cgfm": r"Data\Objects\Spaceships\Holoviewer_Ships\RSI\Zeus\rsi_zeus_mr.cgfm",
        "exclude_nodes": ("bounty_hunter", "dmg_", "_debris", "no_collide", "proxy"),
        "name": "RSI_Zeus_Mk_II_ES",
    }
}

EXCLUDE_NODE_KWS = ("dmg_", "_debris", "no_collide", "proxy", "collision", "shadow", "decal")


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (s or "").lower()).strip("_")


def build_or_load_index(p4k_path: Optional[Path] = None, force: bool = False) -> dict:
    """掃描 Data.p4k 中央目錄建立輕量級路徑索引並快取至 data/p4k_mesh_index.json。"""
    p4k_path = resolve_p4k_path(p4k_path)
    if not p4k_path.is_file():
        return {"holo_ships": [], "ext_ships": [], "pilot_armor": [], "pilot_backpacks": []}

    st = p4k_path.stat()
    if not force and INDEX_PATH.is_file():
        try:
            cached = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
            if (
                cached.get("p4k_size") == st.st_size
                and abs(cached.get("p4k_mtime", 0) - st.st_mtime) < 2.0
                and "pilot_backpacks" in cached
            ):
                return cached
        except Exception:
            pass

    holo_ships: List[str] = []
    ext_ships: List[str] = []
    pilot_armor: List[str] = []
    pilot_backpacks: List[str] = []

    with open(p4k_path, "rb") as f:
        f.seek(0, os.SEEK_END)
        sz = f.tell()
        tail_len = min(sz, 131072)
        f.seek(sz - tail_len)
        tail = f.read(tail_len)
        pos = tail.rfind(b"PK\x06\x06")
        if pos < 0:
            raise RuntimeError("找不到 Data.p4k Zip64 EOCD")
        _, cd_size, cd_offset = struct.unpack_from("<QQQ", tail, pos + 32)
        f.seek(cd_offset)
        rem = cd_size
        buf = b""
        while rem > 0:
            rn = min(32 * 1024 * 1024, rem)
            buf += f.read(rn)
            rem -= rn
            i = 0
            lim = len(buf) - 512 if rem > 0 else len(buf)
            while i + 46 <= lim:
                if buf[i : i + 4] != b"PK\x01\x02":
                    nxt = buf.find(b"PK\x01\x02", i + 1)
                    if nxt < 0:
                        i = len(buf)
                        break
                    i = nxt
                    continue
                nlen, elen, clen = struct.unpack_from("<HHH", buf, i + 28)
                end_e = i + 46 + nlen + elen + clen
                if end_e > len(buf):
                    break
                raw_name = buf[i + 46 : i + 46 + nlen]
                low = raw_name.lower().replace(b"/", b"\\")
                if b"objects\\spaceships\\holoviewer_ships\\" in low and low.endswith((b".cgf", b".cgfm", b".cga", b".cgam", b".obj")):
                    holo_ships.append(raw_name.decode("utf-8", "ignore"))
                elif (
                    (b"objects\\spaceships\\ships\\" in low or b"objects\\vehicles\\" in low)
                    and b"\\interior\\" not in low
                    and low.endswith((b".cga", b".cgam", b".cgf", b".cgfm"))
                ):
                    ext_ships.append(raw_name.decode("utf-8", "ignore"))
                elif b"objects\\characters\\human\\male_v7\\armor\\" in low and low.endswith(b".skinm") and b"_lod" not in low and b"_prop" not in low:
                    pilot_armor.append(raw_name.decode("utf-8", "ignore"))
                elif b"objects\\characters\\human\\backpack\\" in low and low.endswith((b".skinm", b".cga", b".cgam", b".cgf", b".cgfm")):
                    pilot_backpacks.append(raw_name.decode("utf-8", "ignore"))
                i = end_e
            buf = buf[i:]

    idx = {
        "p4k_size": st.st_size,
        "p4k_mtime": st.st_mtime,
        "holo_ships": sorted(holo_ships),
        "ext_ships": sorted(ext_ships),
        "pilot_armor": sorted(pilot_armor),
        "pilot_backpacks": sorted(pilot_backpacks),
    }
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
    return idx


def read_p4k_entries(p4k_path: Path, targets: Sequence[str]) -> Dict[str, bytes]:
    """從 150GB+ 的 Data.p4k 唯讀擷取指定路徑清單的解壓後位元組。"""
    target_map = {t.lower().replace("/", "\\"): t for t in targets}
    found_cdes: Dict[str, bytes] = {}
    out: Dict[str, bytes] = {}

    with open(p4k_path, "rb") as f:
        f.seek(0, os.SEEK_END)
        sz = f.tell()
        tail_len = min(sz, 131072)
        f.seek(sz - tail_len)
        tail = f.read(tail_len)
        pos = tail.rfind(b"PK\x06\x06")
        if pos < 0:
            raise RuntimeError("找不到 Data.p4k Zip64 EOCD 標記")
        _, cd_size, cd_offset = struct.unpack_from("<QQQ", tail, pos + 32)

        f.seek(cd_offset)
        rem = cd_size
        buf = b""
        while rem > 0 and len(found_cdes) < len(target_map):
            rn = min(32 * 1024 * 1024, rem)
            buf += f.read(rn)
            rem -= rn
            i = 0
            lim = len(buf) - 512 if rem > 0 else len(buf)
            while i + 46 <= lim:
                if buf[i : i + 4] != b"PK\x01\x02":
                    nxt = buf.find(b"PK\x01\x02", i + 1)
                    if nxt < 0:
                        i = len(buf)
                        break
                    i = nxt
                    continue
                nlen, elen, clen = struct.unpack_from("<HHH", buf, i + 28)
                end_e = i + 46 + nlen + elen + clen
                if end_e > len(buf):
                    break
                nm_norm = buf[i + 46 : i + 46 + nlen].decode("utf-8", "ignore").lower().replace("/", "\\")
                if nm_norm in target_map:
                    found_cdes[target_map[nm_norm]] = buf[i:end_e]
                i = end_e
            buf = buf[i:]

        dctx = zstandard.ZstdDecompressor()
        for orig_name, cde in found_cdes.items():
            method, = struct.unpack_from("<H", cde, 10)
            csz, usz = struct.unpack_from("<II", cde, 20)
            nlen, elen, clen = struct.unpack_from("<HHH", cde, 28)
            lhoff, = struct.unpack_from("<I", cde, 42)
            extra = cde[46 + nlen : 46 + nlen + elen]
            ep = 0
            while ep + 4 <= len(extra):
                eid, esz = struct.unpack_from("<HH", extra, ep)
                if eid == 1:
                    qp = ep + 4
                    if usz == 0xFFFFFFFF:
                        usz, = struct.unpack_from("<Q", extra, qp)
                        qp += 8
                    if csz == 0xFFFFFFFF:
                        csz, = struct.unpack_from("<Q", extra, qp)
                        qp += 8
                    if lhoff == 0xFFFFFFFF:
                        lhoff, = struct.unpack_from("<Q", extra, qp)
                        qp += 8
                    break
                ep += 4 + esz

            f.seek(lhoff)
            lh = f.read(30)
            ln, le = struct.unpack_from("<HH", lh, 26)
            f.seek(lhoff + 30 + ln + le)
            raw = f.read(csz)
            if method == 0:
                out[orig_name] = raw
            elif method == 100:
                out[orig_name] = dctx.decompress(raw, max_output_size=max(usz, 64 * 1024 * 1024))
            elif method == 8:
                out[orig_name] = zlib.decompress(raw, -15)
            else:
                raise RuntimeError(f"不支援的壓縮格式 method={method}: {orig_name}")

    missing = [t for t in targets if t not in out]
    if missing:
        raise FileNotFoundError(f"在 Data.p4k 找不到指定模型檔：{missing}")
    return out


def parse_cgf_nodes(cgf_bytes: bytes) -> List[Tuple[str, Tuple[float, ...]]]:
    """解析 #ivo 0x900 .cgf/.cga 內的 ChunkNodeMeshCombo_900，回傳 [(node_name, bone_to_world_12f), ...]。"""
    sig, ver, nchunks, tbl_off = struct.unpack_from("<4sIII", cgf_bytes, 0)
    if sig != b"#ivo":
        raise ValueError(f"非 #ivo 檔案標頭: {sig!r}")
    for c in range(nchunks):
        ctype, cver, coff = struct.unpack_from("<IIQ", cgf_bytes, tbl_off + c * 16)
        next_off = (
            struct.unpack_from("<IIQ", cgf_bytes, tbl_off + (c + 1) * 16)[2]
            if c + 1 < nchunks
            else len(cgf_bytes)
        )
        if ctype == 0x70697FDA:
            b = cgf_bytes[coff:next_off]
            _, nnodes, _, unk2, nsubs, str_sz, _, _ = struct.unpack_from("<8i", b, 0)
            np = 64
            mats = []
            for _ in range(nnodes):
                b2w = struct.unpack_from("<12f", b, np + 0)
                mats.append(b2w)
                np += 208
            sp = 64 + nnodes * 208 + unk2 * 2 + nsubs * 2
            names = [s.decode("utf-8", "ignore") for s in b[sp : sp + str_sz].split(b"\x00") if s]
            return [(names[i] if i < len(names) else f"node_{i}", mats[i]) for i in range(nnodes)]
    return []


def parse_cgfm_mesh(cgfm_bytes: bytes) -> Tuple[List[dict], List[Tuple[float, float, float]], List[int]]:
    """解析 #ivo 0x900 .cgfm/.cgam/.skinm 內的 ChunkIvoSkinMesh_900。"""
    sig, ver, nchunks, tbl_off = struct.unpack_from("<4sIII", cgfm_bytes, 0)
    if sig != b"#ivo":
        raise ValueError(f"非 #ivo 檔案標頭: {sig!r}")

    for c in range(nchunks):
        ctype, cver, coff = struct.unpack_from("<IIQ", cgfm_bytes, tbl_off + c * 16)
        next_off = (
            struct.unpack_from("<IIQ", cgfm_bytes, tbl_off + (c + 1) * 16)[2]
            if c + 1 < nchunks
            else len(cgfm_bytes)
        )
        if ctype in (0xB8757777, 0xB875B2D9):
            b = cgfm_bytes[coff:next_off]
            p = 4
            mesh_flags, nverts, nidx, nsub, _ = struct.unpack_from("<4Ii", b, p)
            p += 20
            p += 24
            sbb_min = struct.unpack_from("<3f", b, p)
            sbb_max = struct.unpack_from("<3f", b, p + 12)
            p += 28
            p += 92

            subsets = []
            for _ in range(nsub):
                mat_id, node_idx, f_idx, num_idx, f_v, _, num_v = struct.unpack_from("<HH5i", b, p)
                subsets.append(
                    {
                        "mat_id": mat_id,
                        "node_idx": node_idx,
                        "first_idx": f_idx,
                        "num_idx": num_idx,
                        "first_vert": f_v,
                        "num_vert": num_v,
                    }
                )
                p += 48

            s_mid = [(sbb_min[k] + sbb_max[k]) * 0.5 for k in range(3)]
            s_ext = [abs(sbb_max[k] - sbb_min[k]) * 0.5 for k in range(3)]

            indices: List[int] = []
            positions: List[Tuple[float, float, float]] = []
            # 部分 .skinm 檔案在 subsets 後會有額外資料，若 p 未對準 IVOINDICES 則自動定位
            idx_sig = struct.pack("<I", 0xEECDC168)
            if p + 8 <= len(b) and struct.unpack_from("<I", b, p)[0] != 0xEECDC168:
                found_p = b.find(idx_sig, p)
                while found_p >= 0 and found_p + 8 <= len(b):
                    cand_bpe = struct.unpack_from("<I", b, found_p + 4)[0]
                    if cand_bpe in (2, 4):
                        p = found_p
                        break
                    found_p = b.find(idx_sig, found_p + 4)
            while p + 8 <= len(b):
                stype, bpe = struct.unpack_from("<II", b, p)
                p += 8
                if stype == 0xEECDC168 and not indices:
                    fmt = f"<{nidx}H" if bpe == 2 else f"<{nidx}I"
                    indices = list(struct.unpack_from(fmt, b, p))
                    p += nidx * bpe
                elif stype in (0x91329AE9, 0xB3A70D5E) and not positions:
                    if bpe == 16:
                        scale_xyz = s_ext if ((mesh_flags & 1) or max(s_ext) > 1.0) else (1.0, 1.0, 1.0)
                        for vi in range(nverts):
                            sx, sy, sz = struct.unpack_from("<3h", b, p + vi * 16)
                            positions.append(
                                (
                                    s_mid[0] + (sx / 32767.0) * scale_xyz[0],
                                    s_mid[1] + (sy / 32767.0) * scale_xyz[1],
                                    s_mid[2] + (sz / 32767.0) * scale_xyz[2],
                                )
                            )
                    elif bpe == 20:
                        for vi in range(nverts):
                            positions.append(struct.unpack_from("<3f", b, p + vi * 20))
                    else:
                        raise RuntimeError(f"未支援的 IVOVERTSUVS bpe={bpe}")
                    p += nverts * bpe
                else:
                    p += nverts * bpe
                p = (p + 7) // 8 * 8

            if not indices or not positions:
                raise RuntimeError("未能從幾何檔解出完整頂點與索引")
            return subsets, positions, indices

    raise RuntimeError("找不到 IvoSkinMesh 資料塊")


def parse_obj_mesh(obj_bytes: bytes) -> Tuple[List[Tuple[float, float, float]], List[int]]:
    """解析 Wavefront .obj 幾何並三角化。"""
    pos: List[Tuple[float, float, float]] = []
    idx: List[int] = []
    for raw_ln in obj_bytes.decode("utf-8", "ignore").splitlines():
        ln = raw_ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split()
        if parts[0] == "v" and len(parts) >= 4:
            pos.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif parts[0] == "f" and len(parts) >= 4:
            f_vi = []
            for tok in parts[1:]:
                vi = int(tok.split("/")[0])
                f_vi.append(vi - 1 if vi > 0 else len(pos) + vi)
            for k in range(1, len(f_vi) - 1):
                idx.extend([f_vi[0], f_vi[k], f_vi[k + 1]])
    return pos, idx


def compute_smooth_normals(
    positions: List[Tuple[float, float, float]],
    indices: List[int],
    center_ref: Tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> List[Tuple[float, float, float]]:
    """以位置焊接計算平滑法線，消除 UV 接縫造成的 Fresnel 光影斷裂。"""
    weld_acc: Dict[Tuple[int, int, int], List[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    keys = [(round(p[0] * 1000), round(p[1] * 1000), round(p[2] * 1000)) for p in positions]

    for t in range(0, len(indices), 3):
        i0, i1, i2 = indices[t], indices[t + 1], indices[t + 2]
        p0, p1, p2 = positions[i0], positions[i1], positions[i2]
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        for vi in (i0, i1, i2):
            acc = weld_acc[keys[vi]]
            acc[0] += nx
            acc[1] += ny
            acc[2] += nz

    out_norm: List[Tuple[float, float, float]] = []
    dot_sum = 0.0
    cx, cy, cz = center_ref
    for vi, p in enumerate(positions):
        ax, ay, az = weld_acc[keys[vi]]
        ln = math.sqrt(ax * ax + ay * ay + az * az)
        if ln > 1e-12:
            nx, ny, nz = ax / ln, ay / ln, az / ln
        else:
            nx, ny, nz = 0.0, 1.0, 0.0
        dot_sum += nx * (p[0] - cx) + ny * (p[1] - cy) + nz * (p[2] - cz)
        out_norm.append((nx, ny, nz))

    if dot_sum < 0.0:
        out_norm = [(-n[0], -n[1], -n[2]) for n in out_norm]
    return out_norm


def assemble_and_smooth(
    nodes: List[Tuple[str, Tuple[float, ...]]],
    subsets: List[dict],
    local_pos: List[Tuple[float, float, float]],
    raw_indices: List[int],
    exclude_keywords: Sequence[str],
    keep_y_origin: bool = False,
    cry_z_up_to_yup: bool = False,
) -> Tuple[List[Tuple[float, float, float]], List[Tuple[float, float, float]], List[int]]:
    """依節點矩陣組裝模型、濾除無關節點、正規化軸向與中心，並計算焊接平滑法線。"""
    remap: Dict[int, int] = {}
    out_pos: List[Tuple[float, float, float]] = []
    out_idx: List[int] = []

    for sub in subsets:
        nidx = sub["node_idx"]
        nname, b2w = (
            nodes[nidx]
            if (nodes and nidx < len(nodes))
            else (f"node_{nidx}", (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0))
        )
        low = nname.lower()
        if any(kw in low for kw in exclude_keywords):
            continue

        m00, m01, m02, tx, m10, m11, m12, ty, m20, m21, m22, tz = b2w
        f_i = sub["first_idx"]
        cnt_i = sub["num_idx"]
        fv = sub.get("first_vert", 0)
        nv = sub.get("num_vert", 0)
        sub_slice = raw_indices[f_i : f_i + cnt_i]
        vert_base = 0
        if sub_slice and nv > 0:
            min_i = min(sub_slice)
            max_i = max(sub_slice)
            if min_i < fv or max_i >= fv + nv:
                vert_base = fv - min_i
        n_lpos = len(local_pos)

        for t in range(f_i, f_i + cnt_i, 3):
            if t + 2 >= len(raw_indices):
                break
            tri = (raw_indices[t] + vert_base, raw_indices[t + 1] + vert_base, raw_indices[t + 2] + vert_base)
            if tri[0] == tri[1] or tri[1] == tri[2] or tri[0] == tri[2]:
                continue
            if any(vi < 0 or vi >= n_lpos for vi in tri):
                continue
            for old_vi in tri:
                if old_vi not in remap:
                    lx, ly, lz = local_pos[old_vi]
                    wx = m00 * lx + m01 * ly + m02 * lz + tx
                    wy = m10 * lx + m11 * ly + m12 * lz + ty
                    wz = m20 * lx + m21 * ly + m22 * lz + tz
                    if cry_z_up_to_yup:
                        wx, wy, wz = wx, wz, -wy
                    remap[old_vi] = len(out_pos)
                    out_pos.append((wx, wy, wz))
                out_idx.append(remap[old_vi])

    if not out_pos or not out_idx:
        raise RuntimeError("過濾後沒有任何可用幾何三角形")

    xs = [p[0] for p in out_pos]
    ys = [p[1] for p in out_pos]
    zs = [p[2] for p in out_pos]

    if not keep_y_origin:
        # 偵測若非 Z-up 預旋轉且高度異常大於長度，將 CryEngine Z-up 轉 Y-up
        dx, dy, dz = max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)
        if not cry_z_up_to_yup and dy > dz * 1.35:
            out_pos = [(p[0], p[2], -p[1]) for p in out_pos]
            xs = [p[0] for p in out_pos]
            ys = [p[1] for p in out_pos]
            zs = [p[2] for p in out_pos]

        cx = (min(xs) + max(xs)) * 0.5
        cy = (min(ys) + max(ys)) * 0.5
        cz = (min(zs) + max(zs)) * 0.5
        out_pos = [(p[0] - cx, p[1] - cy, p[2] - cz) for p in out_pos]
        ref = (0.0, 0.0, 0.0)
    else:
        # 人物／護甲保留腳底 Y=0 共用原點
        ref = (0.0, (min(ys) + max(ys)) * 0.5, 0.0)

    out_norm = compute_smooth_normals(out_pos, out_idx, center_ref=ref)
    return out_pos, out_norm, out_idx


def write_glb(
    out_path: Path,
    mesh_name: str,
    positions: List[Tuple[float, float, float]],
    normals: List[Tuple[float, float, float]],
    indices: List[int],
) -> None:
    """封裝符合 Khronos glTF 2.0 規範的二進位 .glb 檔案。"""
    pos_bytes = b"".join(struct.pack("<3f", *p) for p in positions)
    norm_bytes = b"".join(struct.pack("<3f", *n) for n in normals)
    idx_bytes = struct.pack(f"<{len(indices)}I", *indices)

    bin_buf = pos_bytes + norm_bytes + idx_bytes
    while len(bin_buf) % 4 != 0:
        bin_buf += b"\x00"

    pmin = [min(p[k] for p in positions) for k in range(3)]
    pmax = [max(p[k] for p in positions) for k in range(3)]

    gltf = {
        "asset": {"version": "2.0", "generator": "StarCitizen-Cockpit-Pro p4k_to_glb"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": mesh_name}],
        "meshes": [
            {
                "name": mesh_name,
                "primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2, "mode": 4}],
            }
        ],
        "buffers": [{"byteLength": len(bin_buf)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_bytes), "target": 34962},
            {"buffer": 0, "byteOffset": len(pos_bytes), "byteLength": len(norm_bytes), "target": 34962},
            {"buffer": 0, "byteOffset": len(pos_bytes) + len(norm_bytes), "byteLength": len(idx_bytes), "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(positions), "type": "VEC3", "min": pmin, "max": pmax},
            {"bufferView": 1, "componentType": 5126, "count": len(normals), "type": "VEC3"},
            {"bufferView": 2, "componentType": 5125, "count": len(indices), "type": "SCALAR"},
        ],
    }

    json_bytes = json.dumps(gltf, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    j_hdr = struct.pack("<I4s", len(json_bytes), b"JSON")
    b_hdr = struct.pack("<I4s", len(bin_buf), b"BIN\x00")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + j_hdr + json_bytes + b_hdr + bin_buf)


def convert_preset(preset_id: str, p4k_path: Path, out_path: Path) -> dict:
    cfg = SHIP_PRESETS[preset_id]
    raw = read_p4k_entries(p4k_path, [cfg["cgf"], cfg["cgfm"]])
    nodes = parse_cgf_nodes(raw[cfg["cgf"]])
    subsets, local_pos, raw_idx = parse_cgfm_mesh(raw[cfg["cgfm"]])
    pos, norm, idx = assemble_and_smooth(
        nodes, subsets, local_pos, raw_idx, cfg["exclude_nodes"], cry_z_up_to_yup=True
    )
    write_glb(out_path, cfg["name"], pos, norm, idx)
    xs = [p[0] for p in pos]
    ys = [p[1] for p in pos]
    zs = [p[2] for p in pos]
    return {
        "out": str(out_path),
        "bytes": out_path.stat().st_size,
        "vertices": len(pos),
        "triangles": len(idx) // 3,
        "dimensions_m": (round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2), round(max(zs) - min(zs), 2)),
    }


_SHIP_TOKEN_ALIASES = {
    "mira": ("mira", "mrai"),
    "mrai": ("mira", "mrai"),
    "aegs": ("aegs", "ages"),
    "ages": ("aegs", "ages"),
}


def _find_best_ship_sources(class_name: str, idx_data: dict) -> Optional[dict]:
    """依船艦 class_name 從索引中尋找最佳來源（Holoviewer 優先，次選輕量 LOD3/LOD4 Exterior 主船體）。"""
    tokens = [t for t in _norm_key(class_name).split("_") if t and t not in ("sc", "pu", "ea", "ai")]
    if not tokens:
        return None

    tok_expanded = set(tokens)
    for t in tokens:
        tok_expanded.update(_SHIP_TOKEN_ALIASES.get(t, ()))

    def _token_matches(stem_part: str) -> bool:
        if stem_part in tok_expanded:
            return True
        if len(stem_part) >= 2:
            for t in tok_expanded:
                if t.startswith(stem_part) or (len(t) >= 2 and stem_part.startswith(t)):
                    return True
        return False

    # 1. Holoviewer_Ships 優先
    holos = idx_data.get("holo_ships", [])
    holo_map = {p.lower(): p for p in holos}
    best_score = 0.0
    best_item = None

    for p in holos:
        low = p.lower()
        if not low.endswith((".cgfm", ".cgam", ".obj")):
            continue
        base_full = os.path.basename(low).rsplit(".", 1)[0]
        base = re.sub(r"_lod\d+$", "", base_full)
        base_clean = re.sub(r"(_holo_?viewer|_holoviewer|_web|_ship)$", "", base)
        stem_parts = [x for x in base_clean.split("_") if x and x not in ("holo", "viewer", "holoviewer", "web", "ship")]
        score = 0.0
        for t in tokens:
            alts = _SHIP_TOKEN_ALIASES.get(t, (t,))
            if any(a in base for a in alts):
                score += 3.0
            elif any(a in low for a in alts):
                score += 1.0
        if score <= 0:
            continue
        # 需至少命中船型主字（第二個 token 如 gladius / hornet / zeus / avenger）
        if len(tokens) >= 2 and tokens[1] not in low:
            continue
        extra_cnt = sum(1 for sp in stem_parts if not _token_matches(sp))
        score -= extra_cnt * 2.5
        # Holoviewer 優先挑輕量 LOD3 > LOD2 > LOD1 > 基礎檔（避免 LOD0 達數十 MB）
        if base_full.endswith("_lod3"):
            score += 3.5
        elif base_full.endswith("_lod2"):
            score += 2.5
        elif base_full.endswith("_lod1"):
            score += 1.5
        elif base_full.endswith(("_lod4", "_lod5")):
            score -= 0.5
        if score > best_score:
            if low.endswith(".obj"):
                best_score = score
                best_item = {"kind": "obj", "obj": p}
            else:
                hdr_ext = ".cgf" if low.endswith(".cgfm") else ".cga"
                base_stem_path = re.sub(r"_lod\d+$", "", low.rsplit(".", 1)[0])
                hdr = holo_map.get(base_stem_path + hdr_ext) or holo_map.get(low.rsplit(".", 1)[0] + hdr_ext)
                if hdr:
                    best_score = score
                    best_item = {"kind": "ivo", "hdr": hdr, "mesh": p}

    if best_item and best_score >= 4.0:
        return best_item

    # 2. Exterior 輕量 LOD3 / LOD4（次選 LOD2/LOD1 或基礎 .cgam），嚴格排除子部件、掛架與武器
    exts = idx_data.get("ext_ships", [])
    ext_map = {p.lower(): p for p in exts}
    best_ext = None
    best_escore = -999.0
    sub_part_exact_tokens = {
        "dashboard", "decal", "seat", "door", "ramp", "gear", "landinggear", "turret",
        "missile", "thruster", "ladder", "panel", "glass", "mrck", "cml",
        "chaff", "flare", "countermeasure", "rack", "launcher", "cockpit", "canopy",
        "hatch", "bay", "elevator", "lift", "airlock", "docking", "collar", "visarea",
        "weapon", "gun", "gimbal", "mount", "hardpoint", "pod", "tank", "vent",
        "intake", "exhaust", "radar", "scanner", "antenna", "light", "lamp", "beacon",
        "proxy", "debris", "damage", "wreck", "interior", "pilot",
        "left", "right", "top", "bottom", "front", "rear", "nose", "tail",
        "s01", "s02", "s03", "s04", "s05",
    }
    sub_part_substrings = ("landinggear", "visarea", "countermeasure", "dashboard", "hardpoint", "cockpit", "turret", "mrck", "chaff")
    for p in exts:
        low = p.lower()
        if not low.endswith(".cgam"):
            continue
        if len(tokens) >= 2 and tokens[1] not in low:
            continue
        base = os.path.basename(low)
        stem = re.sub(r"_lod\d+\.cgam$", "", low)
        if stem.endswith(".cgam"):
            stem = stem[:-5]
        stem_base = os.path.basename(stem)
        stem_parts = [x for x in stem_base.split("_") if x]
        if any(sp in sub_part_exact_tokens for sp in stem_parts) or any(sk in base for sk in sub_part_substrings):
            continue

        score = 0.0
        for t in tokens:
            alts = _SHIP_TOKEN_ALIASES.get(t, (t,))
            if any(a in base for a in alts) or any(_token_matches(sp) and (sp in alts or t.startswith(sp)) for sp in stem_parts):
                score += 3.0
            elif any(a in low for a in alts):
                score += 1.0

        if base.endswith("_lod3.cgam"):
            score += 6.0
        elif base.endswith("_lod4.cgam"):
            score += 5.0
        elif base.endswith("_lod2.cgam"):
            score += 4.0
        elif "_lod" not in base:
            score += 3.0

        if stem_base == "_".join(tokens[:2]):
            score += 5.0

        extra_cnt = sum(1 for sp in stem_parts if not _token_matches(sp))
        score -= extra_cnt * 4.0
        score -= len(stem_base) * 0.05

        hdr = ext_map.get(stem + ".cga") or ext_map.get(stem + ".cgf")
        if hdr and score > best_escore:
            best_escore = score
            best_ext = {"kind": "ivo", "hdr": hdr, "mesh": p}

    return best_ext or best_item


def extract_ship_by_class(class_name: str, p4k_path: Optional[Path] = None) -> Optional[Path]:
    """依飛船 class_name（如 RSI_Zeus_ES、AEGS_Gladius）按需從 Data.p4k 解包並快取 .glb。"""
    p4k_path = resolve_p4k_path(p4k_path)
    norm = _norm_key(class_name)
    if not norm:
        return None

    # 先檢查 custom_models/ 與已快取 .glb
    if CUSTOM_DIR.is_dir():
        for p in CUSTOM_DIR.glob("*.glb"):
            if _norm_key(p.stem) == norm:
                return p
    cached_path = SHIPS_DIR / f"{norm}.glb"
    if cached_path.is_file():
        return cached_path

    if "zeus_es" in norm and (SHIPS_DIR / "rsi_zeus_es.glb").is_file():
        return SHIPS_DIR / "rsi_zeus_es.glb"

    if not p4k_path.is_file():
        return None

    idx_data = build_or_load_index(p4k_path)
    src = _find_best_ship_sources(class_name, idx_data)
    if not src:
        return None

    if src["kind"] == "obj":
        raw = read_p4k_entries(p4k_path, [src["obj"]])
        pos, idx = parse_obj_mesh(raw[src["obj"]])
        xs, ys, zs = [p[0] for p in pos], [p[1] for p in pos], [p[2] for p in pos]
        cx, cy, cz = (min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5, (min(zs) + max(zs)) * 0.5
        pos = [(p[0] - cx, p[1] - cy, p[2] - cz) for p in pos]
        norm_vecs = compute_smooth_normals(pos, idx)
        write_glb(cached_path, norm, pos, norm_vecs, idx)
        return cached_path

    raw = read_p4k_entries(p4k_path, [src["hdr"], src["mesh"]])
    nodes = parse_cgf_nodes(raw[src["hdr"]])
    subsets, local_pos, raw_idx = parse_cgfm_mesh(raw[src["mesh"]])
    excl = list(EXCLUDE_NODE_KWS)
    if "zeus" in norm and "mr" not in norm:
        excl.append("bounty_hunter")
    pos, norm_vecs, idx = assemble_and_smooth(nodes, subsets, local_pos, raw_idx, excl, cry_z_up_to_yup=True)
    write_glb(cached_path, norm, pos, norm_vecs, idx)
    return cached_path


def extract_pilot_base(
    p4k_path: Optional[Path] = None,
    out_path: Path = PILOT_BASE_PATH,
    force: bool = False,
) -> Optional[Path]:
    """從 Data.p4k 解出純淨奧德賽基底服成為 pilot_base.glb（不含頭盔，保留腳底 Y=0）。"""
    p4k_path = resolve_p4k_path(p4k_path)
    if not force and out_path.is_file():
        return out_path
    if not p4k_path.is_file():
        return None

    targets = [
        r"Data\Objects\Characters\Human\male_v7\armor\rsi\odyssey\m_rsi_odyssey_undersuit_01.skinm",
    ]
    raw = read_p4k_entries(p4k_path, targets)
    all_pos: List[Tuple[float, float, float]] = []
    all_norm: List[Tuple[float, float, float]] = []
    all_idx: List[int] = []
    for t in targets:
        subsets, local_pos, raw_idx = parse_cgfm_mesh(raw[t])
        pos, norm_vecs, idx = assemble_and_smooth([], subsets, local_pos, raw_idx, EXCLUDE_NODE_KWS, keep_y_origin=True, cry_z_up_to_yup=True)
        base_off = len(all_pos)
        all_pos.extend(pos)
        all_norm.extend(norm_vecs)
        all_idx.extend([i + base_off for i in idx])

    write_glb(out_path, "Pilot_Base", all_pos, all_norm, all_idx)
    return out_path


_ARMOR_PART_ALIASES = {
    "helmet": ("helmet", "helm"),
    "undersuit": ("undersuit", "suit"),
    "core": ("core", "torso", "chest"),
    "arms": ("arms", "arm"),
    "legs": ("legs", "leg"),
    "backpack": ("backpack", "pack"),
}


def _detect_armor_part(norm: str) -> Optional[str]:
    parts = set(norm.split("_"))
    for canon, aliases in _ARMOR_PART_ALIASES.items():
        if any(a in parts for a in aliases):
            return canon
    return None


def _fit_backpack_positions(pos: List[Tuple[float, float, float]]) -> List[Tuple[float, float, float]]:
    """將背包幾何貼合飛行員背部（維持直立 1:1 尺寸，背板貼齊 +Z >= 0.16, y中心=1.32）。"""
    if not pos:
        return pos
    xs = [p[0] for p in pos]
    ys = [p[1] for p in pos]
    zs = [p[2] for p in pos]
    dx, dy, dz = max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)
    max_dim = max(dx, dy, dz, 1e-4)
    scale = 0.62 / max_dim if max_dim < 0.25 else 1.0
    if scale != 1.0:
        pos = [(p[0] * scale, p[1] * scale, p[2] * scale) for p in pos]
        xs = [p[0] for p in pos]
        ys = [p[1] for p in pos]
        zs = [p[2] for p in pos]
    cx = (min(xs) + max(xs)) * 0.5
    cy = (min(ys) + max(ys)) * 0.5
    z_min = min(zs)
    return [(p[0] - cx, p[1] - cy + 1.32, p[2] - z_min + 0.16) for p in pos]


def extract_pilot_armor_by_class(item_class: str, p4k_path: Optional[Path] = None) -> Optional[Path]:
    """依 Game.log 裝備代碼按需解出單件人物護甲／頭盔／背包 .glb（保留腳底 Y=0 對齊）。"""
    p4k_path = resolve_p4k_path(p4k_path)
    norm = _norm_key(item_class)
    if not norm:
        return None
    out_path = PILOT_ARMOR_DIR / f"{norm}.glb"
    if out_path.is_file():
        return out_path
    if not p4k_path.is_file():
        return None

    # 去除尾端兩段塗裝色碼（如 _02_05_22 -> _02）
    parts = norm.split("_")
    stem_tokens = [t for t in (parts[:-2] if len(parts) > 4 else parts) if t not in ("m", "f")]
    target_part = _detect_armor_part(norm)
    part_aliases = _ARMOR_PART_ALIASES.get(target_part, ()) if target_part else ()

    idx_data = build_or_load_index(p4k_path)

    if target_part == "backpack":
        bp_list = idx_data.get("pilot_backpacks", [])
        bp_map = {p.lower(): p for p in bp_list}
        best_p = None
        best_score = -999.0
        for p in bp_list:
            low = p.lower()
            base = os.path.basename(low)
            if not base.endswith((".skinm", ".cgam", ".cgfm")):
                continue
            if "_reference" in low or "_prop" in low or "f_" in base[:2]:
                continue
            score = 0.0
            for t in stem_tokens:
                if t in base:
                    score += 3.0
                elif t in low:
                    score += 1.0
            if base.endswith(("_lod2.skinm", "_lod2.cgam", "_lod2.cgfm")):
                score += 4.5
            elif base.endswith(("_lod1.skinm", "_lod1.cgam", "_lod1.cgfm")):
                score += 3.5
            elif "_lod" not in base:
                score += 1.5
            else:
                score -= 2.0
            if base.startswith("m_"):
                score += 1.5
            score -= len(base) * 0.02
            if score > best_score:
                best_score = score
                best_p = p

        if not best_p or best_score < max(4.0, len(stem_tokens) * 1.5):
            return None

        low_bp = best_p.lower()
        nodes = []
        if low_bp.endswith((".cgam", ".cgfm")):
            stem = re.sub(r"_lod\d+\.(cgam|cgfm)$", "", low_bp)
            if stem.endswith((".cgam", ".cgfm")):
                stem = stem.rsplit(".", 1)[0]
            hdr = bp_map.get(stem + ".cga") or bp_map.get(stem + ".cgf")
            if hdr:
                raw = read_p4k_entries(p4k_path, [hdr, best_p])
                nodes = parse_cgf_nodes(raw[hdr])
                mesh_bytes = raw[best_p]
            else:
                mesh_bytes = read_p4k_entries(p4k_path, [best_p])[best_p]
            use_z_up = False
        else:
            mesh_bytes = read_p4k_entries(p4k_path, [best_p])[best_p]
            use_z_up = False

        subsets, local_pos, raw_idx = parse_cgfm_mesh(mesh_bytes)
        pos, _, idx = assemble_and_smooth(
            nodes, subsets, local_pos, raw_idx, EXCLUDE_NODE_KWS, keep_y_origin=True, cry_z_up_to_yup=use_z_up
        )
        pos = _fit_backpack_positions(pos)
        norm_vecs = compute_smooth_normals(pos, idx, center_ref=(0.0, 1.32, 0.25))
        write_glb(out_path, norm, pos, norm_vecs, idx)
        return out_path

    best_p = None
    best_score = -999
    for p in idx_data.get("pilot_armor", []):
        low = p.lower()
        base = os.path.basename(low)
        if "_lod" in base or "_reference" in low:
            continue
        part_hit = any(a in base for a in part_aliases) if part_aliases else True
        if part_aliases and not part_hit:
            continue
        # 避免頭盔／胸甲／腿甲誤配到含手臂的 arm/suit 網格
        if target_part in ("core", "helmet", "legs") and any(bad in base for bad in ("_arms", "_arm_", "_undersuit", "_suit")):
            continue

        score = 0
        for t in stem_tokens:
            if t in base:
                score += 3
            elif t.endswith("s") and len(t) > 3 and t[:-1] in base:
                score += 3
            elif t in low:
                score += 1
        if base.startswith("m_"):
            score += 2
        if part_aliases and part_hit:
            score += 4
        # 優先選擇與裝備前綴一致、且沒有多餘塗裝後綴的基礎網格
        if stem_tokens and stem_tokens[0] in low:
            score += 2
        score -= len(base) * 0.02

        if score > best_score:
            best_score = score
            best_p = p

    if not best_p or best_score < max(6, len(stem_tokens) * 2):
        return None

    raw = read_p4k_entries(p4k_path, [best_p])
    subsets, local_pos, raw_idx = parse_cgfm_mesh(raw[best_p])
    pos, norm_vecs, idx = assemble_and_smooth([], subsets, local_pos, raw_idx, EXCLUDE_NODE_KWS, keep_y_origin=True, cry_z_up_to_yup=True)
    write_glb(out_path, norm, pos, norm_vecs, idx)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="從 Star Citizen Data.p4k 解包並轉換船艦與人物裝備模型為 .glb")
    parser.add_argument("--preset", default="rsi_zeus_es", choices=sorted(SHIP_PRESETS.keys()))
    parser.add_argument("--ship", default="", help="依 class_name 按需解包指定船艦")
    parser.add_argument("--pilot-base", action="store_true", help="解包基礎 3D 飛行員模型")
    parser.add_argument("--force", action="store_true", help="強制覆寫重新解包")
    parser.add_argument("--armor", default="", help="依裝備代碼按需解包指定護甲")
    parser.add_argument("--build-index", action="store_true", help="建立 Data.p4k 索引快取")
    parser.add_argument("--p4k", default=str(DEFAULT_P4K))
    parser.add_argument("--out", default=str(SHIPS_DIR / "rsi_zeus_es.glb"))
    args = parser.parse_args()

    p4k = Path(args.p4k)
    if args.build_index:
        idx = build_or_load_index(p4k, force=True)
        print(f"INDEX_OK holo={len(idx['holo_ships'])} ext={len(idx['ext_ships'])} armor={len(idx['pilot_armor'])}")
    if args.pilot_base:
        p = extract_pilot_base(p4k, force=args.force)
        print(f"PILOT_BASE_OK path={p}")
    if args.ship:
        p = extract_ship_by_class(args.ship, p4k)
        print(f"SHIP_OK path={p}")
    if args.armor:
        p = extract_pilot_armor_by_class(args.armor, p4k)
        print(f"ARMOR_OK path={p}")
    if not (args.build_index or args.pilot_base or args.ship or args.armor):
        info = convert_preset(args.preset, p4k, Path(args.out))
        print(
            f"GLB_OK path={info['out']} bytes={info['bytes']} "
            f"verts={info['vertices']} tris={info['triangles']} dims_m={info['dimensions_m']}"
        )


if __name__ == "__main__":
    main()
