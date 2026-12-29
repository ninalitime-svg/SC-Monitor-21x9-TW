/* starmap_nav.js — 純自動、零滑鼠操作之 2D 全像星系軌道與量子躍遷倒數浮窗引擎（約 16 FPS，隱藏時 0% 耗能） */

const STAR_SYSTEMS = {
  stanton: {
    id: 'stanton',
    zh: '斯坦頓星系',
    en: 'STANTON SYSTEM',
    keywords: ['stanton', '斯坦頓', 'hurston', '赫斯頓', 'lorville', '羅維爾', 'everus', '艾弗勒斯', '埃弗勒斯', 'crusader', '十字軍', 'orison', '奧里森', 'seraphim', '熾天使', 'arccorp', '弧光', 'area18', 'area 18', '18區', 'baijini', '白濟尼', '白金尼', 'microtech', '微科', 'new babbage', '新巴貝奇', 'tressler', '特雷斯勒'],
    starColor: '#ffd166',
    starGlow: 'rgba(255, 193, 77, 0.36)',
    maxOrbit: 1.0,
    orbits: [0.28, 0.48, 0.68, 0.88],
    nodes: [
      { id: 'hurston', zh: '赫斯頓', en: 'Hurston', keywords: ['hurston', '赫斯頓'], orbitR: 0.28, angleDeg: 32, color: '#f59e0b', radius: 8.5, kind: 'planet' },
      { id: 'lorville', zh: '羅維爾', en: 'Lorville', keywords: ['lorville', '羅維爾'], orbitR: 0.28, angleDeg: 40, color: '#ffd08e', radius: 4.0, kind: 'station', parentId: 'hurston' },
      { id: 'everus', zh: '艾弗勒斯港', en: 'Everus Harbor', keywords: ['everus', '艾弗勒斯', '埃弗勒斯'], orbitR: 0.32, angleDeg: 22, color: '#38bdf8', radius: 4.2, kind: 'station', parentId: 'hurston' },

      { id: 'crusader', zh: '十字軍', en: 'Crusader', keywords: ['crusader', '十字軍'], orbitR: 0.48, angleDeg: 146, color: '#f472b6', radius: 11.5, kind: 'planet' },
      { id: 'orison', zh: '奧里森', en: 'Orison', keywords: ['orison', '奧里森'], orbitR: 0.48, angleDeg: 155, color: '#fbcfe8', radius: 4.0, kind: 'station', parentId: 'crusader' },
      { id: 'seraphim', zh: '熾天使站', en: 'Seraphim Station', keywords: ['seraphim', '熾天使'], orbitR: 0.53, angleDeg: 136, color: '#38bdf8', radius: 4.2, kind: 'station', parentId: 'crusader' },

      { id: 'arccorp', zh: '弧光星', en: 'ArcCorp', keywords: ['arccorp', '弧光'], orbitR: 0.68, angleDeg: 228, color: '#a78bfa', radius: 8.5, kind: 'planet' },
      { id: 'area18', zh: '18區', en: 'Area18', keywords: ['area18', 'area 18', '18區'], orbitR: 0.68, angleDeg: 236, color: '#ddd6fe', radius: 4.0, kind: 'station', parentId: 'arccorp' },
      { id: 'baijini', zh: '白金尼點', en: 'Baijini Point', keywords: ['baijini', '白濟尼', '白金尼'], orbitR: 0.72, angleDeg: 219, color: '#38bdf8', radius: 4.2, kind: 'station', parentId: 'arccorp' },

      { id: 'microtech', zh: '微科星', en: 'microTech', keywords: ['microtech', '微科'], orbitR: 0.88, angleDeg: 318, color: '#38bdf8', radius: 9.0, kind: 'planet' },
      { id: 'new_babbage', zh: '新巴貝奇', en: 'New Babbage', keywords: ['new babbage', 'babbage', '新巴貝奇'], orbitR: 0.88, angleDeg: 326, color: '#bae6fd', radius: 4.0, kind: 'station', parentId: 'microtech' },
      { id: 'tressler', zh: '特雷斯勒港', en: 'Port Tressler', keywords: ['tressler', '特雷斯勒'], orbitR: 0.92, angleDeg: 309, color: '#7dd3fc', radius: 4.2, kind: 'station', parentId: 'microtech' },

      { id: 'st_pyro_gate', zh: '派羅跳躍門', en: 'Pyro Gateway', keywords: ['pyro gateway', 'pyro jump', '派羅跳躍'], orbitR: 0.97, angleDeg: 95, color: '#ff785a', radius: 5.5, kind: 'gate' },
      { id: 'st_nyx_gate', zh: '尼克斯跳躍門', en: 'Nyx Gateway', keywords: ['nyx gateway', 'nyx jump', '尼克斯跳躍'], orbitR: 0.97, angleDeg: 274, color: '#22f59a', radius: 5.5, kind: 'gate' },
    ],
  },

  pyro: {
    id: 'pyro',
    zh: '派羅星系',
    en: 'PYRO SYSTEM',
    keywords: ['pyro', '派羅', 'bloom', '綻放', 'terminus', '終點站', 'ruin', '廢墟', 'checkmate', '將軍', 'orbituary', '軌道站', 'monox'],
    starColor: '#ff785a',
    starGlow: 'rgba(255, 88, 66, 0.38)',
    maxOrbit: 1.0,
    orbits: [0.22, 0.36, 0.50, 0.64, 0.78, 0.91],
    nodes: [
      { id: 'pyro_1', zh: '派羅一號', en: 'Pyro I', keywords: ['pyro i', 'pyro 1', '派羅一號'], orbitR: 0.22, angleDeg: 22, color: '#fb923c', radius: 6.5, kind: 'planet' },
      { id: 'pyro_2', zh: '派羅二號', en: 'Pyro II', keywords: ['pyro ii', 'pyro 2', 'monox', '派羅二號'], orbitR: 0.36, angleDeg: 112, color: '#f97316', radius: 7.0, kind: 'planet' },
      { id: 'checkmate', zh: '將軍站', en: 'Checkmate', keywords: ['checkmate', '將軍站'], orbitR: 0.40, angleDeg: 124, color: '#38bdf8', radius: 4.5, kind: 'station', parentId: 'pyro_2' },
      { id: 'pyro_3', zh: '派羅三號（綻放星）', en: 'Pyro III (Bloom)', keywords: ['pyro iii', 'pyro 3', 'bloom', '綻放', '派羅三號'], orbitR: 0.50, angleDeg: 205, color: '#34d399', radius: 8.5, kind: 'planet' },
      { id: 'orbituary', zh: '軌道站', en: 'Orbituary', keywords: ['orbituary', '軌道站'], orbitR: 0.55, angleDeg: 215, color: '#38bdf8', radius: 4.5, kind: 'station', parentId: 'pyro_3' },
      { id: 'pyro_4', zh: '派羅四號', en: 'Pyro IV', keywords: ['pyro iv', 'pyro 4', '派羅四號'], orbitR: 0.64, angleDeg: 282, color: '#facc15', radius: 7.0, kind: 'planet' },
      { id: 'pyro_5', zh: '派羅五號', en: 'Pyro V', keywords: ['pyro v', 'pyro 5', '派羅五號'], orbitR: 0.78, angleDeg: 48, color: '#fb7185', radius: 10.5, kind: 'planet' },
      { id: 'pyro_6', zh: '派羅六號（終點站）', en: 'Pyro VI (Terminus)', keywords: ['pyro vi', 'pyro 6', 'terminus', '終點站', '派羅六號'], orbitR: 0.91, angleDeg: 162, color: '#c084fc', radius: 8.5, kind: 'planet' },
      { id: 'ruin', zh: '廢墟站', en: 'Ruin Station', keywords: ['ruin', '廢墟站'], orbitR: 0.94, angleDeg: 150, color: '#ff4769', radius: 4.8, kind: 'station', parentId: 'pyro_6' },
      { id: 'pyro_st_gate', zh: '斯坦頓跳躍門', en: 'Stanton Gateway', keywords: ['stanton gateway', 'stanton jump', '斯坦頓跳躍'], orbitR: 0.97, angleDeg: 325, color: '#3be2ff', radius: 5.5, kind: 'gate' },
    ],
  },

  nyx: {
    id: 'nyx',
    zh: '尼克斯星系',
    en: 'NYX SYSTEM',
    keywords: ['nyx', '尼克斯', 'levski', '列夫斯基', 'delamar', '德拉馬爾', 'glaciem'],
    starColor: '#7dd3fc',
    starGlow: 'rgba(56, 189, 248, 0.34)',
    maxOrbit: 1.0,
    orbits: [0.38, 0.66, 0.88],
    nodes: [
      { id: 'nyx_1', zh: '尼克斯一號', en: 'Nyx I', keywords: ['nyx i', 'nyx 1', '尼克斯一號'], orbitR: 0.38, angleDeg: 38, color: '#38bdf8', radius: 8.5, kind: 'planet' },
      { id: 'delamar', zh: '德拉馬爾', en: 'Delamar', keywords: ['delamar', '德拉馬爾'], orbitR: 0.66, angleDeg: 155, color: '#34d399', radius: 8.0, kind: 'planet' },
      { id: 'levski', zh: '列夫斯基', en: 'Levski', keywords: ['levski', '列夫斯基'], orbitR: 0.72, angleDeg: 145, color: '#22f59a', radius: 5.0, kind: 'station', parentId: 'delamar' },
      { id: 'nyx_st_gate', zh: '斯坦頓跳躍門', en: 'Stanton Gateway', keywords: ['stanton gateway', 'stanton jump', '斯坦頓跳躍'], orbitR: 0.92, angleDeg: 280, color: '#3be2ff', radius: 5.5, kind: 'gate' },
      { id: 'nyx_pyro_gate', zh: '派羅跳躍門', en: 'Pyro Gateway', keywords: ['pyro gateway', 'pyro jump', '派羅跳躍'], orbitR: 0.92, angleDeg: 62, color: '#ff785a', radius: 5.5, kind: 'gate' },
    ],
  },
};

const RING_CIRC = 2 * Math.PI * 52; // r = 52 -> 326.73
const ARRIVED_HOLD_MS = 2200;

function hashUnit(text, seed = 0) {
  const s = String(text || 'node');
  let h = (2166136261 ^ seed) >>> 0;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return (h % 1000) / 1000;
}

function fmtMmKm(distM) {
  if (distM == null || !Number.isFinite(Number(distM)) || Number(distM) <= 0) return '--';
  const d = Number(distM);
  if (d >= 1e9) return `${(d / 1e9).toFixed(2)} Gm`;
  if (d >= 1e6) return `${(d / 1e6).toFixed(1)} Mm`;
  if (d >= 1e3) return `${(d / 1e3).toFixed(1)} km`;
  return `${Math.round(d)} m`;
}

function fmtCountdown(sec) {
  if (sec == null || !Number.isFinite(Number(sec))) return '--:--';
  const s = Math.max(0, Math.ceil(Number(sec)));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

function buildStars(count = 68) {
  const stars = [];
  for (let i = 0; i < count; i++) {
    stars.push({
      x: hashUnit(`sx-${i}`, 11),
      y: hashUnit(`sy-${i}`, 29),
      r: 0.7 + hashUnit(`sr-${i}`, 47) * 1.4,
      a: 0.16 + hashUnit(`sa-${i}`, 73) * 0.48,
    });
  }
  return stars;
}

function nodeSearchBlob(obj) {
  if (!obj) return '';
  if (typeof obj === 'string') return obj.toLowerCase();
  return `${obj.id || ''} ${obj.zh || ''} ${obj.en || ''}`.toLowerCase();
}

function locSearchBlob(locObj) {
  if (!locObj) return '';
  const parts = [locObj.path_display || ''];
  if (Array.isArray(locObj.hierarchy)) {
    for (const h of locObj.hierarchy) parts.push(nodeSearchBlob(h));
  }
  return parts.join(' ').toLowerCase();
}

function matchNodeInSystem(sys, blob) {
  if (!blob || !blob.trim()) return null;
  let best = null;
  let bestScore = 0;
  for (const n of sys.nodes) {
    for (const kw of n.keywords) {
      if (kw && blob.includes(kw)) {
        // 站點／主城優先於母星，較長關鍵字權重較高
        const bonus = n.kind === 'planet' ? 0 : 12;
        const score = kw.length + bonus;
        if (score > bestScore) {
          bestScore = score;
          best = n;
        }
      }
    }
  }
  return best;
}

export function resolveSystemAndNodes(locObj, qtObj) {
  const locBlob = locSearchBlob(locObj);
  const destObj = (qtObj && qtObj.destination) || null;
  const destBlob = nodeSearchBlob(destObj);
  const combined = `${locBlob} ${destBlob}`;

  let bestSys = STAR_SYSTEMS.stanton;
  let bestScore = 0;
  for (const sys of Object.values(STAR_SYSTEMS)) {
    let score = 0;
    for (const kw of sys.keywords) {
      if (combined.includes(kw)) score += kw.length;
    }
    if (score > bestScore) {
      bestScore = score;
      bestSys = sys;
    }
  }

  let origin = matchNodeInSystem(bestSys, locBlob);
  let dest = matchNodeInSystem(bestSys, destBlob);

  const destZh = (destObj && (destObj.zh || destObj.en)) || (dest ? dest.zh : '未知目標');
  const destEn = (destObj && destObj.en) || (dest ? dest.en : '');

  if (!origin) {
    const label = (locObj && Array.isArray(locObj.hierarchy) && locObj.hierarchy.length > 0)
      ? (locObj.hierarchy[locObj.hierarchy.length - 1].zh || locObj.hierarchy[locObj.hierarchy.length - 1].en || '目前位置')
      : '目前位置';
    origin = {
      id: '__origin__',
      zh: label,
      en: '',
      orbitR: 0.44,
      angleDeg: Math.round(hashUnit(label, 3) * 360),
      color: '#3be2ff',
      radius: 5.0,
      kind: 'station',
      synthetic: true,
    };
  }

  if (!dest) {
    const parentHit = matchNodeInSystem(bestSys, `${destBlob} ${locBlob}`);
    const baseR = parentHit ? Math.min(0.95, parentHit.orbitR + 0.05) : 0.78;
    const baseAng = parentHit
      ? (parentHit.angleDeg + 18 + Math.round((hashUnit(destZh, 17) - 0.5) * 20)) % 360
      : Math.round(hashUnit(destZh, 19) * 360);
    dest = {
      id: '__dest__',
      zh: destZh,
      en: destEn,
      orbitR: baseR,
      angleDeg: baseAng,
      color: '#ffb13b',
      radius: 5.2,
      kind: 'station',
      synthetic: true,
    };
  }

  // 起點與終點若落在同一節點，微移起點視覺偏移讓航線仍清晰可見
  if (origin.id === dest.id) {
    origin = {
      ...origin,
      id: '__origin_local__',
      orbitR: Math.max(0.18, origin.orbitR - 0.14),
      angleDeg: (origin.angleDeg + 28) % 360,
      synthetic: true,
    };
  }

  return { system: bestSys, origin, dest, destZh, destEn };
}

function findMiningHint(planetMiningList, destBlob, locBlob) {
  if (!Array.isArray(planetMiningList) || !planetMiningList.length) return '';
  const search = `${destBlob} ${locBlob}`.toLowerCase();
  if (!search.trim()) return '';
  let best = null;
  let bestLen = 0;
  for (const item of planetMiningList) {
    for (const al of item.aliases || []) {
      if (al && search.includes(al) && al.length > bestLen) {
        best = item;
        bestLen = al.length;
      }
    }
  }
  if (!best) return '';
  const ores = (best.ship && best.ship.length ? best.ship : (best.fps || [])).slice(0, 4);
  if (!ores.length) return '';
  return `${best.zh}：${ores.join('、')}`;
}

export class StarmapNavOverlay {
  constructor(overlayEl, canvasEl) {
    this.overlay = overlayEl;
    this.canvas = canvasEl;
    this.ctx = canvasEl ? canvasEl.getContext('2d') : null;
    this.stars = buildStars(68);

    this.paused = true;
    this.running = false;
    this.lastDraw = 0;

    this.phase = 'hidden'; // hidden | aligning | traveling | arrived
    this.isOpen = false;
    this.wasActiveQt = false;
    this.arrivedUntil = 0;

    this.sys = STAR_SYSTEMS.stanton;
    this.origin = this.sys.nodes[0];
    this.dest = this.sys.nodes[1];
    this.destZh = '';
    this.destEn = '';
    this.routeKey = '';
    this.initialDistM = null;
    this.progress = 0.0;
    this.spoolPct = 0;
    this.calPct = 0;
    this.etaSec = null;
    this.remDistM = null;
    this.fuelPct = null;

    this.elSys = document.getElementById('smSysName');
    this.elBadge = document.getElementById('smPhaseBadge');
    this.elRoute = document.getElementById('smRoutePath');
    this.elRingFg = document.getElementById('smRingFg');
    this.elEtaBig = document.getElementById('smEtaBig');
    this.elEtaSub = document.getElementById('smEtaSub');
    this.elDist = document.getElementById('smDistVal');
    this.elFuel = document.getElementById('smFuelVal');
    this.elSpoolBar = document.getElementById('smSpoolBar');
    this.elSpoolPct = document.getElementById('smSpoolPct');
    this.elCalBar = document.getElementById('smCalBar');
    this.elCalPct = document.getElementById('smCalPct');
    this.elDestZh = document.getElementById('smDestZh');
    this.elDestEn = document.getElementById('smDestEn');
    this.elDestMining = document.getElementById('smDestMining');
  }

  setPaused(flag) {
    this.paused = !!flag;
  }

  _setOpen(flag) {
    if (this.isOpen === flag) return;
    this.isOpen = flag;
    if (!this.overlay) return;
    this.overlay.classList.toggle('open', flag);
    this.overlay.setAttribute('aria-hidden', flag ? 'false' : 'true');
  }

  updateFromTelemetry(snap, viewMode, planetMiningList) {
    if (!this.overlay) return;
    if (!snap || viewMode !== 'flight') {
      this.phase = 'hidden';
      this.wasActiveQt = false;
      this.arrivedUntil = 0;
      this._setOpen(false);
      return;
    }

    const ast = (snap.actor && snap.actor.state) || {};
    const loc = ast.location || {};
    const veh = snap.vehicle || {};
    const inst = (veh.flight && veh.flight.instruments) || {};
    const qt = veh.quantum_travel || {};
    const qtCode = Number(qt.state_code) || 0;
    const now = performance.now();

    const fuelVal = inst.quantum_fuel != null && Number.isFinite(Number(inst.quantum_fuel))
      ? Math.round(Number(inst.quantum_fuel) * 100)
      : null;
    this.fuelPct = fuelVal;

    const spool = Math.max(0, Math.min(1, Number(qt.spool_ratio) || 0));
    const cal = Math.max(0, Math.min(1, Number(qt.calibration_ratio) || 0));
    this.spoolPct = Math.round(spool * 100);
    this.calPct = Math.round(cal * 100);

    const rem = qt.remaining_distance_m != null && Number.isFinite(Number(qt.remaining_distance_m))
      ? Number(qt.remaining_distance_m)
      : null;
    const eta = qt.eta_seconds != null && Number.isFinite(Number(qt.eta_seconds))
      ? Number(qt.eta_seconds)
      : null;

    if (qtCode === 3 || qtCode === 4) {
      const resolved = resolveSystemAndNodes(loc, qt);
      const rk = `${resolved.system.id}|${resolved.origin.id}|${resolved.dest.id}|${resolved.destZh}`;
      if (rk !== this.routeKey) {
        this.routeKey = rk;
        this.initialDistM = rem && rem > 0 ? rem : null;
      }
      this.sys = resolved.system;
      this.origin = resolved.origin;
      this.dest = resolved.dest;
      this.destZh = resolved.destZh;
      this.destEn = resolved.destEn;

      this.remDistM = rem;
      this.etaSec = eta;
      this.wasActiveQt = true;
      this.arrivedUntil = 0;

      if (qtCode === 3) {
        this.phase = 'aligning';
        this.progress = 0.0;
      } else {
        this.phase = 'traveling';
        if (rem != null && rem > 0) {
          if (!this.initialDistM || rem > this.initialDistM) this.initialDistM = rem;
          this.progress = Math.max(0.03, Math.min(0.96, 1.0 - rem / this.initialDistM));
        } else {
          this.progress = Math.min(0.94, this.progress + 0.012);
        }
      }

      this._setOpen(true);
      this._syncDom(loc, qt, planetMiningList);
      return;
    }

    // 剛從校準／量子航行切換回冷卻或待機：保留 2.2 秒抵達確認動畫再自動收合回右下角
    if (this.wasActiveQt && (qtCode === 5 || qtCode === 2)) {
      this.wasActiveQt = false;
      this.phase = 'arrived';
      this.arrivedUntil = now + ARRIVED_HOLD_MS;
      this.progress = 1.0;
      this.etaSec = 0;
      this.remDistM = 0;
      this._setOpen(true);
      this._syncDom(loc, qt, planetMiningList);
      return;
    }

    if (this.phase === 'arrived' && now < this.arrivedUntil) {
      this._setOpen(true);
      return;
    }

    this.phase = 'hidden';
    this.routeKey = '';
    this.initialDistM = null;
    this._setOpen(false);
  }

  _syncDom(loc, qt, planetMiningList) {
    if (this.overlay) this.overlay.dataset.phase = this.phase;
    if (this.elSys) this.elSys.textContent = this.sys.zh;

    let badgeTxt = '量子航行';
    let etaBig = fmtCountdown(this.etaSec);
    let etaSub = '剩餘躍遷時間';
    let ringRatio = this.progress;

    if (this.phase === 'aligning') {
      badgeTxt = '量子校準鎖定';
      const pct = Math.max(this.spoolPct, this.calPct);
      etaBig = `${pct}%`;
      etaSub = '目標校準充能';
      ringRatio = pct / 100;
    } else if (this.phase === 'arrived') {
      badgeTxt = '已抵達星域';
      etaBig = '抵達';
      etaSub = '即將收合回右下角';
      ringRatio = 1.0;
    } else if (this.etaSec == null) {
      etaBig = `${Math.round(this.progress * 100)}%`;
      etaSub = '躍遷航行進度';
    }

    if (this.elBadge) this.elBadge.textContent = badgeTxt;
    if (this.elRoute) this.elRoute.textContent = `${this.origin.zh} → ${this.destZh}`;
    if (this.elEtaBig) this.elEtaBig.textContent = etaBig;
    if (this.elEtaSub) this.elEtaSub.textContent = etaSub;
    if (this.elRingFg) {
      const clamped = Math.max(0, Math.min(1, ringRatio));
      this.elRingFg.style.strokeDasharray = `${RING_CIRC.toFixed(2)}`;
      this.elRingFg.style.strokeDashoffset = `${(RING_CIRC * (1 - clamped)).toFixed(2)}`;
    }
    if (this.elDist) this.elDist.textContent = this.phase === 'arrived' ? '0 km' : fmtMmKm(this.remDistM);
    if (this.elFuel) this.elFuel.textContent = this.fuelPct != null ? `${this.fuelPct}%` : '--';

    if (this.elSpoolBar) this.elSpoolBar.style.width = `${this.spoolPct}%`;
    if (this.elSpoolPct) this.elSpoolPct.textContent = `${this.spoolPct}%`;
    if (this.elCalBar) this.elCalBar.style.width = `${this.calPct}%`;
    if (this.elCalPct) this.elCalPct.textContent = `${this.calPct}%`;

    if (this.elDestZh) this.elDestZh.textContent = this.destZh || '目標地點';
    if (this.elDestEn) this.elDestEn.textContent = this.destEn || this.sys.en;

    if (this.elDestMining) {
      const hint = findMiningHint(planetMiningList, nodeSearchBlob(qt && qt.destination), locSearchBlob(loc));
      if (hint) {
        this.elDestMining.textContent = `採礦速查｜${hint}`;
        this.elDestMining.classList.remove('hidden');
      } else {
        this.elDestMining.textContent = '星域導航資訊｜保持航線監控中';
        this.elDestMining.classList.remove('hidden');
      }
    }
  }

  start() {
    if (this.running || !this.canvas || !this.ctx) return;
    this.running = true;
    const step = (now) => {
      requestAnimationFrame(step);
      if (this.paused || !this.isOpen || this.phase === 'hidden' || document.hidden) return;
      if (now - this.lastDraw < 62) return; // ~16 FPS 省電節流
      this.lastDraw = now;
      this._render(now * 0.001);
    };
    requestAnimationFrame(step);
  }

  _syncSize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const w = Math.max(120, Math.floor(this.canvas.clientWidth * dpr));
    const h = Math.max(120, Math.floor(this.canvas.clientHeight * dpr));
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }
    return { w, h, dpr };
  }

  _nodePos(node, cx, cy, maxR) {
    const rad = (node.angleDeg * Math.PI) / 180;
    const r = node.orbitR * maxR;
    return {
      x: cx + Math.cos(rad) * r,
      y: cy + Math.sin(rad) * r * 0.86, // 微橢圓呈現俯視軌道感
    };
  }

  _render(t) {
    const { w, h, dpr } = this._syncSize();
    const ctx = this.ctx;
    ctx.clearRect(0, 0, w, h);

    const cx = w * 0.5;
    const cy = h * 0.51;
    const maxR = Math.max(60, Math.min(w * 0.44, h * 0.46));
    const sys = this.sys;

    // 1. 深空底層星塵與精密十字座標線
    for (const s of this.stars) {
      ctx.fillStyle = `rgba(210, 236, 255, ${s.a.toFixed(2)})`;
      ctx.beginPath();
      ctx.arc(s.x * w, s.y * h, s.r * dpr, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.save();
    ctx.strokeStyle = 'rgba(59, 226, 255, 0.08)';
    ctx.lineWidth = 1 * dpr;
    ctx.beginPath();
    ctx.moveTo(w * 0.06, cy);
    ctx.lineTo(w * 0.94, cy);
    ctx.moveTo(cx, h * 0.06);
    ctx.lineTo(cx, h * 0.94);
    ctx.stroke();

    // 2. 行星軌道虛線環
    for (const rFrac of sys.orbits) {
      ctx.beginPath();
      ctx.ellipse(cx, cy, rFrac * maxR, rFrac * maxR * 0.86, 0, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(110, 180, 255, 0.22)';
      ctx.lineWidth = 1 * dpr;
      ctx.setLineDash([4 * dpr, 5 * dpr]);
      ctx.stroke();
    }
    ctx.setLineDash([]);
    ctx.restore();

    // 3. 恆星核心柔光
    const sunGrad = ctx.createRadialGradient(cx, cy, 2 * dpr, cx, cy, 34 * dpr);
    sunGrad.addColorStop(0, '#ffffff');
    sunGrad.addColorStop(0.28, sys.starColor);
    sunGrad.addColorStop(0.65, sys.starGlow);
    sunGrad.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = sunGrad;
    ctx.beginPath();
    ctx.arc(cx, cy, 34 * dpr, 0, Math.PI * 2);
    ctx.fill();

    // 4. 起點與終點發光量子航線
    const p0 = this._nodePos(this.origin, cx, cy, maxR);
    const p2 = this._nodePos(this.dest, cx, cy, maxR);
    const mx = (p0.x + p2.x) * 0.5;
    const my = (p0.y + p2.y) * 0.5;
    const dx = p2.x - p0.x;
    const dy = p2.y - p0.y;
    const dist = Math.hypot(dx, dy) || 1;
    const bend = Math.min(48 * dpr, dist * 0.22);
    const ctrl = { x: mx - (dy / dist) * bend, y: my + (dx / dist) * bend };

    const evalCurve = (u) => {
      const iv = 1 - u;
      return {
        x: iv * iv * p0.x + 2 * iv * u * ctrl.x + u * u * p2.x,
        y: iv * iv * p0.y + 2 * iv * u * ctrl.y + u * u * p2.y,
      };
    };

    const routeColor = this.phase === 'arrived'
      ? '#22f59a'
      : (this.phase === 'aligning' ? '#ffb13b' : '#3be2ff');

    ctx.save();
    // 航線底軌
    ctx.beginPath();
    ctx.moveTo(p0.x, p0.y);
    ctx.quadraticCurveTo(ctrl.x, ctrl.y, p2.x, p2.y);
    ctx.strokeStyle = this.phase === 'arrived' ? 'rgba(34,245,154,0.45)' : 'rgba(159,122,255,0.34)';
    ctx.lineWidth = 2.4 * dpr;
    ctx.setLineDash([7 * dpr, 6 * dpr]);
    ctx.lineDashOffset = -t * 28 * dpr;
    ctx.stroke();
    ctx.setLineDash([]);

    // 已飛越之流光實線
    if (this.progress > 0.01) {
      ctx.beginPath();
      const steps = 28;
      const limit = Math.max(1, Math.round(steps * Math.min(1, this.progress)));
      for (let i = 0; i <= limit; i++) {
        const pt = evalCurve((i / steps) * (this.progress / (limit / steps || 1)));
        if (i === 0) ctx.moveTo(pt.x, pt.y);
        else ctx.lineTo(pt.x, pt.y);
      }
      ctx.strokeStyle = routeColor;
      ctx.lineWidth = 3.2 * dpr;
      ctx.shadowColor = routeColor;
      ctx.shadowBlur = 12 * dpr;
      ctx.stroke();
      ctx.shadowBlur = 0;
    }

    // 校準鎖定動畫：目標外圈縮合掃描
    if (this.phase === 'aligning') {
      const pulse = 1 + 0.55 * (1 - ((t * 1.1) % 1));
      ctx.strokeStyle = `rgba(255, 177, 59, ${(0.85 - (pulse - 1)).toFixed(2)})`;
      ctx.lineWidth = 1.8 * dpr;
      ctx.beginPath();
      ctx.arc(p2.x, p2.y, 16 * pulse * dpr, 0, Math.PI * 2);
      ctx.stroke();
    } else if (this.phase === 'arrived') {
      const wave = (t * 0.9) % 1;
      ctx.strokeStyle = `rgba(34, 245, 154, ${(1 - wave).toFixed(2)})`;
      ctx.lineWidth = 2.2 * dpr;
      ctx.beginPath();
      ctx.arc(p2.x, p2.y, (10 + wave * 34) * dpr, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.restore();

    // 5. 繪製全部星系節點與繁體中文標籤
    const allNodes = [...sys.nodes];
    if (this.origin.synthetic) allNodes.push(this.origin);
    if (this.dest.synthetic) allNodes.push(this.dest);

    ctx.textBaseline = 'middle';
    for (const n of allNodes) {
      const pt = this._nodePos(n, cx, cy, maxR);
      const isOrigin = n.id === this.origin.id;
      const isDest = n.id === this.dest.id;
      const rad = (isDest || isOrigin ? Math.max(n.radius, 6.2) : n.radius) * dpr;

      if (isDest) {
        ctx.save();
        ctx.strokeStyle = routeColor;
        ctx.lineWidth = 1.8 * dpr;
        const br = rad + 6 * dpr;
        const bl = 5 * dpr;
        // 十字鎖定角括號
        ctx.beginPath();
        ctx.moveTo(pt.x - br, pt.y - br + bl); ctx.lineTo(pt.x - br, pt.y - br); ctx.lineTo(pt.x - br + bl, pt.y - br);
        ctx.moveTo(pt.x + br - bl, pt.y - br); ctx.lineTo(pt.x + br, pt.y - br); ctx.lineTo(pt.x + br, pt.y - br + bl);
        ctx.moveTo(pt.x - br, pt.y + br - bl); ctx.lineTo(pt.x - br, pt.y + br); ctx.lineTo(pt.x - br + bl, pt.y + br);
        ctx.moveTo(pt.x + br - bl, pt.y + br); ctx.lineTo(pt.x + br, pt.y + br); ctx.lineTo(pt.x + br, pt.y + br - bl);
        ctx.stroke();
        ctx.restore();
      } else if (isOrigin) {
        ctx.strokeStyle = '#3be2ff';
        ctx.lineWidth = 1.6 * dpr;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, rad + 4.5 * dpr, 0, Math.PI * 2);
        ctx.stroke();
      }

      ctx.fillStyle = isDest ? routeColor : (isOrigin ? '#3be2ff' : n.color);
      ctx.beginPath();
      if (n.kind === 'gate') {
        ctx.moveTo(pt.x, pt.y - rad);
        ctx.lineTo(pt.x + rad, pt.y);
        ctx.lineTo(pt.x, pt.y + rad);
        ctx.lineTo(pt.x - rad, pt.y);
        ctx.closePath();
      } else {
        ctx.arc(pt.x, pt.y, rad, 0, Math.PI * 2);
      }
      ctx.fill();

      // 標籤繪製（主星／跳躍門／起終點永遠顯示；小站點微淡顯示避免擠疊）
      const showBig = isOrigin || isDest || n.kind === 'planet' || n.kind === 'gate';
      const fontSize = (isOrigin || isDest ? 12.5 : (n.kind === 'planet' ? 11 : 9.5)) * dpr;
      ctx.font = `${isOrigin || isDest ? '900' : '700'} ${fontSize}px "Microsoft JhengHei", "Noto Sans TC", sans-serif`;
      const lx = pt.x + rad + 6 * dpr;
      const ly = pt.y + (n.kind === 'station' && !isOrigin && !isDest ? -8 * dpr : 0);
      ctx.fillStyle = isDest
        ? '#ffffff'
        : (isOrigin ? '#9eeeff' : (showBig ? 'rgba(226, 238, 255, 0.88)' : 'rgba(160, 185, 215, 0.62)'));
      ctx.fillText(n.zh, lx, ly);
    }

    // 6. 躍遷航行中的飛船光點箭頭
    if (this.phase === 'traveling' || this.phase === 'arrived') {
      const u = Math.max(0.02, Math.min(1, this.progress));
      const pos = evalCurve(u);
      const ahead = evalCurve(Math.min(1, u + 0.03));
      const ang = Math.atan2(ahead.y - pos.y, ahead.x - pos.x);
      ctx.save();
      ctx.translate(pos.x, pos.y);
      ctx.rotate(ang);
      ctx.fillStyle = '#ffffff';
      ctx.shadowColor = routeColor;
      ctx.shadowBlur = 14 * dpr;
      ctx.beginPath();
      ctx.moveTo(9 * dpr, 0);
      ctx.lineTo(-6 * dpr, -5 * dpr);
      ctx.lineTo(-3 * dpr, 0);
      ctx.lineTo(-6 * dpr, 5 * dpr);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }
  }
}
