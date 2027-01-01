/* monitor_app.js — 星際公民《桌機第二螢幕 21:9 純顯示監控台》（55.png + concept_c_pilot_lcars + 66.png 左翼＋動態淡入淡出背景） */
import { WaveformEngine } from '/js/waveforms.js';
import { PlanetOrb3D } from '/js/planet_orb.js';
import { StarmapNavOverlay } from '/js/starmap_nav.js';

const $ = (id) => document.getElementById(id);

const SUBSYS_9 = [
  ['powerplants', '電力'],
  ['weapons', '武器'],
  ['engines', '推進'],
  ['shield_generators', '護盾'],
  ['coolers', '冷卻'],
  ['life_support', '維生'],
  ['sensors', '雷達'],
  ['gravity_generators', '重力'],
  ['shield_emitters', '飛彈'],
];

const MODE_DESC_ZH = {
  1: '主模式：NAV（量子導航巡航）',
  2: '主模式：SCM（標準戰鬥機動）',
  3: '主模式：STL（匿蹤低特徵）',
};

const INTOX_ZH = ['清醒', '輕微', '中毒', '過量'];

const FLIGHT_SCENES = [
  { id: 'flight_space', zh: '深空星河', url: '/assets/scenes/flight_space.jpg' },
  { id: 'flight_station', zh: '軌道太空站', url: '/assets/scenes/flight_station.jpg' },
  { id: 'flight_planet_air', zh: '星球大氣飛行', url: '/assets/scenes/flight_planet_air.jpg' },
  { id: 'flight_surface', zh: '星球陸地風景', url: '/assets/scenes/flight_surface.jpg' },
  { id: 'flight_hangar', zh: '機庫停泊', url: '/assets/scenes/flight_hangar.jpg' },
];

const PILOT_SCENES = [
  { id: 'pilot_city', zh: '星際主城', url: '/assets/scenes/pilot_city.jpg' },
  { id: 'pilot_station', zh: '太空站大廳', url: '/assets/scenes/pilot_station.jpg' },
  { id: 'pilot_shop', zh: '商店／生活區', url: '/assets/scenes/pilot_shop.jpg' },
  { id: 'pilot_eva', zh: '深空 EVA 漫步', url: '/assets/scenes/pilot_eva.jpg' },
  { id: 'pilot_outpost', zh: '星球前哨荒野', url: '/assets/scenes/pilot_outpost.jpg' },
];

const STATION_KWS = ['station', 'port', 'seraphim', 'everus', 'tressler', 'baijini', 'grim', 'hex', 'levski', 'ruin', 'checkmate', 'orbituary', 'harbor', 'point', 'l1', 'l2', 'l3', 'l4', 'l5', '太空站', '哨站', '列夫斯基', '港口', '熾天使', '埃弗勒斯', '特雷斯勒', '白濟尼'];
const CITY_KWS = ['lorville', 'area18', 'area 18', 'new babbage', 'orison', '羅維爾', '18區', '新巴貝奇', '奧里森', '主城'];
const SHOP_KWS = ['shop', 'store', 'armory', 'galleria', 'clinic', 'hospital', 'hab', 'bar', 'admin', 'cargo', 'refinery', 'plaza', 'market', 'casaba', 'kel-to', '商店', '軍械', '診所', '醫院', '酒吧', '生活區', '廣場', '商場'];

const state = {
  view: 'flight',
  autoFollow: true,
  speedUnit: 'mps',
  fontScale: 100,
  connStatus: 'offline',
  ws: null,
  lastSnap: null,
  lastShipClass: '',
  lastArmorSig: '',
  lastMakerKey: '',
  shipSpecs: {},
  planetMining: [],
  lastShields: [100, 100, 100, 100],
  shieldHitUntil: [0, 0, 0, 0],
  lastLandingSeq: null,
  landingToastTimer: null,
  lastSpecKey: '',
  lastMiningKey: '',
  lastMiningOverlayKey: '',
  lastFxMode: '',
  lastModeTheme: '',
  fuelSamples: [],
  hungerSamples: [],
  thirstSamples: [],
  lastZoneSig: null,
  lastArmistice: null,
  zoneBannerTimer: null,
  pilotDownedSince: null,
  lastLifeMode: '',
  lastTimelineEvents: [],
  lastTimelineDraw: 0,
  domCache: new Map(),
};

const waves = new WaveformEngine();
let planetOrb = null;
let starmapNav = null;

/* ---------- 雙層淡入／淡出動態座標背景控制器 ---------- */
class SceneBackdropController {
  constructor(layerA, layerB, statusEl) {
    this.layers = [layerA, layerB];
    this.statusEl = statusEl;
    this.activeIdx = 0;
    this.currentId = '';
    this.simIdx = 0;
    this.simTimer = null;
    this.manualHoldUntil = 0;
    this.preloaded = new Set();
  }

  _pool(view) {
    return view === 'pilot' ? PILOT_SCENES : FLIGHT_SCENES;
  }

  preloadView(view) {
    for (const sc of this._pool(view)) {
      if (this.preloaded.has(sc.url)) continue;
      this.preloaded.add(sc.url);
      const img = new Image();
      img.src = sc.url;
    }
  }

  show(sceneObj) {
    if (!sceneObj || sceneObj.id === this.currentId) return;
    this.currentId = sceneObj.id;
    const nextIdx = 1 - this.activeIdx;
    const nextEl = this.layers[nextIdx];
    const prevEl = this.layers[this.activeIdx];
    if (nextEl) {
      nextEl.style.backgroundImage = `url('${sceneObj.url}')`;
      nextEl.classList.add('active');
    }
    if (prevEl) prevEl.classList.remove('active');
    this.activeIdx = nextIdx;
    if (this.statusEl) this.statusEl.textContent = `場景：${sceneObj.zh}`;
  }

  cycleNext(view) {
    const pool = this._pool(view);
    this.simIdx = (this.simIdx + 1) % pool.length;
    this.manualHoldUntil = performance.now() + 8000;
    this.show(pool[this.simIdx]);
  }

  syncSimCarousel(enabled, getView) {
    if (enabled) {
      if (this.simTimer) return;
      this.preloadView('flight');
      this.preloadView('pilot');
      this.simTimer = setInterval(() => {
        if (document.hidden || performance.now() < this.manualHoldUntil) return;
        const pool = this._pool(getView());
        this.simIdx = (this.simIdx + 1) % pool.length;
        this.show(pool[this.simIdx]);
      }, 5000);
    } else if (this.simTimer) {
      clearInterval(this.simTimer);
      this.simTimer = null;
    }
  }

  applyLiveScene(sceneId, view) {
    if (performance.now() < this.manualHoldUntil) return;
    const pool = this._pool(view);
    const hit = pool.find((s) => s.id === sceneId) || pool[0];
    this.show(hit);
  }
}

const sceneCtrl = new SceneBackdropController($('sceneLayerA'), $('sceneLayerB'), $('sceneStatusTag'));

function resolveLiveScene(snap, view) {
  const ast = snap?.actor?.state || {};
  const loc = ast.location || {};
  const veh = snap?.vehicle || {};
  const fl = veh.flight || {};
  const flSt = fl.state || {};
  const inst = fl.instruments || {};
  const vitals = snap?.actor?.vitals || {};
  const qt = veh.quantum_travel || {};
  const evs = snap?.analytics?.ticker_events || [];
  const latestLogText = evs.length ? evs.slice(0, 3).map((e) => String(e.text || '')).join(' ') : '';
  const locBlob = `${loc.path_display || ''} ${(loc.hierarchy || []).map((h) => `${h.id || ''} ${h.zh || ''} ${h.en || ''}`).join(' ')} ${latestLogText}`.toLowerCase();

  const hasKw = (kws) => kws.some((kw) => locBlob.includes(kw));

  if (view === 'pilot') {
    if (ast.locomotion_code === 2 || (vitals.gravity != null && vitals.gravity < 0.1) || !(snap?.actor?.environment?.breathable_atmosphere)) {
      return 'pilot_eva';
    }
    if (hasKw(SHOP_KWS)) return 'pilot_shop';
    if (hasKw(CITY_KWS)) return 'pilot_city';
    if (hasKw(STATION_KWS)) return 'pilot_station';
    return 'pilot_outpost';
  }

  const isLanded = !!flSt.is_landed;
  const isStation = hasKw(STATION_KWS);
  const isCity = hasKw(CITY_KWS);
  const rAlt = Number.isFinite(Number(inst.radar_altitude)) && Number(inst.radar_altitude) < 1e7 ? Number(inst.radar_altitude) : null;
  const atm = Number(inst.atmospheric_density) || 0;

  if (isLanded) return (isStation || isCity || loc.armistice_zone) ? 'flight_hangar' : 'flight_surface';
  if (qt.state_code === 4) return 'flight_space';
  if (isStation && (rAlt === null || rAlt < 20000)) return 'flight_station';
  if (atm > 0.02 || (rAlt !== null && rAlt < 25000)) return 'flight_planet_air';
  return 'flight_space';
}

/* ---------- Dirty-Check DOM 工具 ---------- */
function setText(id, text) {
  const key = 't:' + id;
  const val = String(text ?? '');
  if (state.domCache.get(key) === val) return;
  const el = $(id);
  if (el) { el.textContent = val; state.domCache.set(key, val); }
}

function setHtml(id, html) {
  const key = 'h:' + id;
  if (state.domCache.get(key) === html) return;
  const el = $(id);
  if (el) { el.innerHTML = html; state.domCache.set(key, html); }
}

function setWidth(id, pct) {
  const v = Math.max(0, Math.min(100, Number(pct) || 0)).toFixed(1) + '%';
  const key = 'w:' + id;
  if (state.domCache.get(key) === v) return;
  const el = $(id);
  if (el) { el.style.width = v; state.domCache.set(key, v); }
}

function setClass(id, cls) {
  const key = 'c:' + id;
  if (state.domCache.get(key) === cls) return;
  const el = $(id);
  if (el) { el.className = cls; state.domCache.set(key, cls); }
}

function setDashOffset(id, pct) {
  const off = (100 - Math.max(0, Math.min(100, Number(pct) || 0))).toFixed(2);
  const key = 'do:' + id;
  if (state.domCache.get(key) === off) return;
  const el = $(id);
  if (el) { el.setAttribute('stroke-dashoffset', off); state.domCache.set(key, off); }
}

function fmtMoney(n) {
  return '$ ' + Math.round(Number(n) || 0).toLocaleString('en-US');
}

function fmtEta(sec) {
  if (sec == null || !Number.isFinite(Number(sec))) return '--:--';
  const s = Math.max(0, Math.ceil(Number(sec)));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

function fmtAltitude(raw, maxAbs = 1e7) {
  if (raw == null || raw === '') return { valid: false, num: null, text: '--', unit: 'm' };
  const v = Number(raw);
  if (!Number.isFinite(v) || Math.abs(v) >= maxAbs) return { valid: false, num: null, text: '--', unit: 'm' };
  if (Math.abs(v) >= 10000) return { valid: true, num: v, text: (v / 1000).toFixed(1), unit: 'km' };
  return { valid: true, num: v, text: String(Math.round(v)), unit: 'm' };
}

function resolveLocDisplay(loc) {
  if (!loc) return '';
  if (loc.path_display) return loc.path_display;
  if (Array.isArray(loc.hierarchy) && loc.hierarchy.length) {
    return loc.hierarchy.map((h) => h.zh || h.en || '').filter(Boolean).join(' › ');
  }
  return '';
}

function renderSegCells(count, pct, cls) {
  const lit = Math.round((Math.max(0, Math.min(100, pct)) / 100) * count);
  return Array.from({ length: count }, (_, i) => `<span class="${cls}${i < lit ? ' on' : ''}"></span>`).join('');
}

function renderVitalRingsSvg(vitals, hungerEtaMin = null, thirstEtaMin = null) {
  const items = [
    ['生命', (vitals.health?.ratio ?? 1) * 100, '#22f59a', null],
    ['血氧', (vitals.oxygen?.ratio ?? 1) * 100, '#3be2ff', null],
    ['飽食', (vitals.hunger?.ratio ?? 1) * 100, '#ffb13b', hungerEtaMin],
    ['水分', (vitals.thirst?.ratio ?? 1) * 100, '#60a5fa', thirstEtaMin],
  ];
  return items.map(([label, pct, color, etaMin]) => {
    const p = Math.max(0, Math.min(100, pct));
    const off = (100 - p).toFixed(1);
    const lowEta = etaMin != null && etaMin <= 10;
    const col = p < 25 ? '#ff4769' : (lowEta ? '#ffb13b' : color);
    const etaHtml = etaMin != null && etaMin < 180 ? `<em class="vring-eta">約${Math.max(1, Math.round(etaMin))}分</em>` : '';
    return `<div class="vring-item${lowEta ? ' warn-low' : ''}">
      <svg viewBox="0 0 80 80" class="vring-svg">
        <circle cx="40" cy="40" r="32" class="vr-bg" />
        <circle cx="40" cy="40" r="32" class="vr-fg" pathLength="100" stroke="${col}" stroke-dasharray="100 100" stroke-dashoffset="${off}" />
      </svg>
      <div class="vring-txt"><b>${Math.round(p)}</b><span>${label}</span>${etaHtml}</div>
    </div>`;
  }).join('');
}

function renderCrimeStars(level) {
  const lv = Math.max(0, Math.min(5, Number(level) || 0));
  let out = '';
  for (let i = 1; i <= 5; i++) {
    const filled = i <= lv;
    out += `<svg viewBox="0 0 24 24" class="c-star" aria-hidden="true">
      <path d="M12 2.4l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 17.2l-5.8 3.1 1.1-6.5-4.7-4.6 6.5-.9L12 2.4z"
        fill="${filled ? '#ff3b5c' : 'none'}" stroke="#ff4769" stroke-width="1.8" />
    </svg>`;
  }
  return out;
}

/* ---------- 視圖 / 字體縮放 / 暫停控管 ---------- */
function applyFontScale(scale, persist = true) {
  const clamped = Math.max(80, Math.min(140, Math.round(Number(scale) || 100)));
  state.fontScale = clamped;
  document.documentElement.style.setProperty('--ui-scale', String(clamped / 100));
  setText('valFontScale', `${clamped}%`);
  if (persist) savePrefs({ font_scale: clamped });
}

function syncCanvasPauseStates() {
  const hid = document.hidden;
  const inFlight = state.view === 'flight';
  window.ZeusStage3D?.setPaused?.(hid || !inFlight);
  window.PilotStage3D?.setPaused?.(hid || inFlight);
  planetOrb?.setPaused?.(hid || !inFlight);
  starmapNav?.setPaused?.(hid || !inFlight);
}

function applyView(view) {
  state.view = view === 'pilot' ? 'pilot' : 'flight';
  document.body.dataset.view = state.view;
  $('tabFlight').classList.toggle('active', state.view === 'flight');
  $('tabPilot').classList.toggle('active', state.view === 'pilot');
  $('viewFlight').classList.toggle('hidden', state.view !== 'flight');
  $('viewPilot').classList.toggle('hidden', state.view !== 'pilot');
  $('flightTools').classList.toggle('hidden', state.view !== 'flight');

  // 切換視圖立即切換對應背景池的第一張（模擬模式下繼續每 5 秒輪播）
  const pool = state.view === 'pilot' ? PILOT_SCENES : FLIGHT_SCENES;
  if (state.connStatus === 'sim') {
    sceneCtrl.show(pool[sceneCtrl.simIdx % pool.length]);
  } else if (state.lastSnap) {
    sceneCtrl.applyLiveScene(resolveLiveScene(state.lastSnap, state.view), state.view);
  } else {
    sceneCtrl.show(pool[0]);
  }

  syncCanvasPauseStates();
  if (state.view !== 'flight') {
    $('approachMeter')?.classList.add('hidden');
    const mOv = $('miningPlanetOverlay');
    if (mOv) {
      mOv.classList.remove('open');
      mOv.setAttribute('aria-hidden', 'true');
    }
    state.lastMiningOverlayKey = '';
  }
  if (state.lastSnap) {
    renderSnapshot(state.lastSnap);
  }
  requestAnimationFrame(() => {
    if (state.view === 'flight') window.ZeusStage3D?.resize?.();
    else window.PilotStage3D?.resize?.();
  });
}

async function savePrefs(partial) {
  try {
    await fetch('/api/preferences', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(partial),
    });
  } catch {}
}

async function ensureShipModel(className) {
  if (!className || className === state.lastShipClass) return;
  state.lastShipClass = className;
  try {
    const r = await fetch(`/api/ship-model/${encodeURIComponent(className)}`);
    const j = await r.json();
    if (j.url && window.ZeusStage3D?.loadGlbUrl) {
      window.ZeusStage3D.loadGlbUrl(j.url);
    }
  } catch {}
}

function syncPilotArmor(armor) {
  if (!armor || !window.PilotStage3D?.syncArmor) return;
  const sig = JSON.stringify(armor);
  if (sig === state.lastArmorSig) return;
  state.lastArmorSig = sig;
  window.PilotStage3D.syncArmor(armor);
}

/* ---------- 遙測快照渲染 ---------- */
function renderSnapshot(snap) {
  if (!snap) return;
  state.lastSnap = snap;

  const game = snap.game || {};
  const dbg = game.debug || {};
  const actor = snap.actor || {};
  const vitals = actor.vitals || {};
  const env = actor.environment || {};
  const ast = actor.state || {};
  const loc = ast.location || {};
  const contract = ast.tracked_contract || ast.contract || null;
  const veh = snap.vehicle || {};
  const fl = veh.flight || {};
  const flSt = fl.state || {};
  const flSet = fl.settings || {};
  const inst = fl.instruments || {};
  const pwr = veh.power || {};
  const ann = veh.annunciators || {};
  const sh = veh.shields || {};
  const wp = snap.weapons || {};
  const ffb = snap.force_feedback || {};
  const loadout = snap.loadout || {};
  const analytics = snap.analytics || {};

  // 自動跟隨入座／離座
  if (state.autoFollow && ast.locomotion_code) {
    const target = ast.locomotion_code === 3 && veh.class_name ? 'flight' : 'pilot';
    if (target !== state.view) applyView(target);
  }

  // LIVE 模式下依據真實座標切換場景圖
  if (state.connStatus !== 'sim') {
    sceneCtrl.applyLiveScene(resolveLiveScene(snap, state.view), state.view);
  }

  // 頂部共用資料
  const locPath = resolveLocDisplay(loc) || '尚未取得星域';
  const isSafe = !!loc.armistice_zone;
  const cliFps = dbg.fps != null ? Math.round(dbg.fps) : '--';
  const srvFps = dbg.server?.fps != null ? dbg.server.fps.toFixed(1) : '--';
  const ping = dbg.network?.ping_ms != null ? `${Math.round(dbg.network.ping_ms)} ms` : '-- ms';
  const vramUsedGb = dbg.vram?.used_mb != null ? (dbg.vram.used_mb / 1024).toFixed(1) : '--';

  setText('fLocPath', locPath);
  setText('pLocPath', locPath);
  setClass('fLawPill', 'law-pill ' + (isSafe ? 'safe' : 'combat'));
  setText('fLawPill', isSafe ? '安全區' : '自由交戰區');
  setClass('pLawPill', 'law-pill ' + (isSafe ? 'safe' : 'combat'));
  setText('pLawPill', isSafe ? '安全區' : '自由交戰區');

  setText('fCliFps', cliFps);
  setText('fSrvFps', srvFps);
  setText('fPing', ping);

  // K. 遊戲宇宙時間雙時鐘
  if (dbg.universe_time_unix_ms != null && Number.isFinite(Number(dbg.universe_time_unix_ms))) {
    const ud = new Date(Number(dbg.universe_time_unix_ms));
    if (!Number.isNaN(ud.getTime())) {
      const y = ud.getUTCFullYear();
      const mo = String(ud.getUTCMonth() + 1).padStart(2, '0');
      const da = String(ud.getUTCDate()).padStart(2, '0');
      setText('tbUniverseClock', `宇宙 ${y}.${mo}.${da}`);
    }
  }

  // J. 管轄區／安全區切換提示
  updateZoneSwitchBanner(loc, isSafe);

  // 艦名與艦船小圓標
  const shipTitle = veh.name_zh || veh.name_en || '待機中';
  const shipEn = veh.name_en || (veh.class_name || '').replace(/_/g, ' ').toUpperCase();
  setText('shipBannerName', shipTitle);
  setText('shipSubEn', shipEn);

  const makerKey = veh.manufacturer_en || veh.manufacturer_zh || '';
  if (makerKey && makerKey !== state.lastMakerKey) {
    state.lastMakerKey = makerKey;
    const logoSvg = window.ScIcons?.getMaker?.(makerKey || veh.class_name || '') || '';
    if (logoSvg) setHtml('fShipIcon', logoSvg);
  }

  // 主模式（C. 動態主題色：SCM 藍青 / NAV 亮紫 / STL 暗綠）
  const modeCode = veh.master_mode?.mode_code || 2;
  const modeShort = modeCode === 1 ? 'NAV' : (modeCode === 3 ? 'STL' : 'SCM');
  const modeKey = modeCode === 1 ? 'nav' : (modeCode === 3 ? 'stealth' : 'scm');
  setText('stageModeBadge', modeShort);
  setText('shipModeDesc', MODE_DESC_ZH[modeCode] || MODE_DESC_ZH[2]);
  if (modeKey !== state.lastModeTheme) {
    state.lastModeTheme = modeKey;
    document.body.dataset.mode = modeKey;
  }

  // 飛行狀態 4 項
  const gearTxt = flSt.gear_zh || flSt.gear || '無';
  const gearOn = flSt.gear_deployed != null ? !!flSt.gear_deployed : flSt.gear_code === 3;
  const coupledOn = !!flSet.ifcs_coupled?.active;
  const vtolTxt = flSt.vtol_zh || flSt.vtol || '無';
  const vtolOn = flSt.vtol_deployed != null ? !!flSt.vtol_deployed : flSt.vtol_code === 3;
  const lightsOn = !!veh.lights_enabled;

  setText('fValGear', gearTxt);
  setClass('fValGear', 'fs-v' + (gearOn ? ' on-amber' : ''));
  setText('fValCoupled', coupledOn ? '開啟' : '解除');
  setClass('fValCoupled', 'fs-v' + (coupledOn ? ' on-green' : ' on-amber'));
  setText('fValVtol', vtolTxt);
  setClass('fValVtol', 'fs-v' + (vtolOn ? ' on-amber' : ''));
  setText('fValLights', lightsOn ? '開啟' : '關閉');
  setClass('fValLights', 'fs-v' + (lightsOn ? ' on-green' : ''));

  // 船體與護盾 12 格條
  const hullPct = Math.round((veh.health ?? 1) * 100);
  const shTotalPct = Math.round((sh.level ?? 1) * 100);
  setHtml('hullSegCells', renderSegCells(12, hullPct, 'sc12'));
  setText('hullPctVal', hullPct + '%');
  setHtml('shieldSegCells', renderSegCells(12, shTotalPct, 'sc12'));
  setText('shieldPctVal', shTotalPct + '%');

  // 3D 飛船與四向護盾標籤（統一由 ZeusStage3D.updateFromVehicle 載入模型，避免雙重 API 請求）
  if (veh.class_name) {
    window.ZeusStage3D?.updateFromVehicle?.(veh, ffb);
  }
  updateShipSpecStrip(veh.class_name);

  const faces = Array.isArray(sh.faces) ? sh.faces : [];
  const fPct = faces[0] ?? sh.front ?? sh.level ?? 1;
  const bPct = faces[1] ?? sh.back ?? sh.level ?? 1;
  const lPct = faces[2] ?? sh.left ?? (faces.length === 1 ? faces[0] : sh.level ?? 1);
  const rPct = faces[3] ?? sh.right ?? (faces.length === 1 ? faces[0] : sh.level ?? 1);
  const shVals = [Math.round(fPct * 100), Math.round(bPct * 100), Math.round(lPct * 100), Math.round(rPct * 100)];
  const shIds = [
    ['shBoxF', 'shLblF', 'shBarF'],
    ['shBoxB', 'shLblB', 'shBarB'],
    ['shBoxL', 'shLblL', 'shBarL'],
    ['shBoxR', 'shLblR', 'shBarR'],
  ];
  const nowMs = performance.now();
  for (let i = 0; i < 4; i++) {
    const val = shVals[i];
    if (val <= state.lastShields[i] - 2) state.shieldHitUntil[i] = nowMs + 750;
    state.lastShields[i] = val;
    const isHit = nowMs < state.shieldHitUntil[i];
    const isLow = val < 30;
    setText(shIds[i][1], val + '%');
    setWidth(shIds[i][2], val);
    setClass(shIds[i][0], 'sh-box' + (isLow ? ' low' : '') + (isHit ? ' hit' : ''));
  }

  const hasDanger = Object.values(ann).some((st) => String(st).includes('major') || String(st).includes('minor'));
  setClass('holoAlertChip', 'holo-alert-chip' + (hasDanger ? ' alert' : ''));
  setText('holoAlertChip', hasDanger ? '系統告警' : '全系統正常');

  // 情境特效（紅警脈衝 / 量子流線 / 步戰環境邊光）
  updateSceneEffects(shTotalPct, ann, veh.quantum_travel || {}, vitals, env);

  // 4 顆主圓環：氫燃料（B. 續航預估）/ 量子燃料（低量警示）/ 空速 / 過載
  const hPct = Math.round((inst.hydrogen_fuel ?? 0) * 100);
  const qPct = inst.quantum_fuel != null ? Math.round(inst.quantum_fuel * 100) : 0;
  const spdMps = Number.isFinite(Number(inst.speed_mps)) && Math.abs(Number(inst.speed_mps)) < 1e6 ? Number(inst.speed_mps) : 0;
  const spdShow = state.speedUnit === 'kmh' ? Math.round(spdMps * 3.6) : Math.round(spdMps);
  const gCur = inst.g_meter?.current ?? 1.0;

  const hEtaMin = estimateDrainMinutes(state.fuelSamples, inst.hydrogen_fuel, 30000);
  setDashOffset('arcHydrogen', hPct);
  setText('hydPctVal', hPct + '%');
  setText('hydEtaVal', hEtaMin != null && hEtaMin < 600 ? `約${Math.max(1, Math.round(hEtaMin))}分` : '充裕');
  setClass('ringHydrogenBox', 'glow-ring-box amber' + (hPct > 0 && hPct < 15 ? ' warn-low' : ''));

  const qLow = inst.quantum_fuel != null && qPct < 15;
  setDashOffset('arcQuantum', qPct);
  setText('qtPctVal', inst.quantum_fuel != null ? qPct + '%' : '--');
  setText('qtWarnVal', inst.quantum_fuel == null ? '--' : (qLow ? '低量警示' : '正常'));
  setClass('ringQuantumBox', 'glow-ring-box cyan' + (qLow ? ' warn-low' : ''));

  setDashOffset('arcSpeed', Math.min(100, (spdMps / 1200) * 100));
  setText('valSpeed', spdShow);
  setText('valSpeedUnit', state.speedUnit === 'kmh' ? 'km/h' : 'm/s');
  setDashOffset('arcGLoad', Math.min(100, (gCur / 8.0) * 100));
  setText('valGLoad', gCur.toFixed(2));

  // 中右高度與航向
  const radAltFmt = fmtAltitude(inst.radar_altitude, 1e7);
  const seaAltFmt = fmtAltitude(inst.altitude, 1e8);
  const vs = Number.isFinite(Number(inst.vertical_speed)) && Math.abs(Number(inst.vertical_speed)) < 1e5 ? Number(inst.vertical_speed) : 0;
  setText('valAlt', seaAltFmt.text);
  setText('valAltUnit', seaAltFmt.unit);
  setText('valRadarAlt', radAltFmt.text);
  setText('valRadarUnit', radAltFmt.unit);
  setText('valHeading', (inst.heading ?? 0).toFixed(1).padStart(5, '0'));
  setText('valVspeed', (vs >= 0 ? '+' : '') + vs.toFixed(1));

  // 9 顆子系統燈
  let pwrOn = 0;
  setHtml('subsysStrip9', SUBSYS_9.map(([k, lbl]) => {
    const on = !!pwr[k];
    if (on) pwrOn += 1;
    return `<div class="ss9-item${on ? '' : ' off'}"><i class="ss9-led"></i><span>${lbl}</span></div>`;
  }).join(''));
  setText('pwrCountBadge', `${pwrOn}/9`);

  // 10 格加力推進
  const boostPct = Math.round((inst.boost?.reserves ?? 0) * 100);
  setText('boostPctVal', boostPct + '%');
  setHtml('boostCells', renderSegCells(10, boostPct, 'bc10'));

  // 航程統計、本趟擊殺與合約戰報、進場降落儀與著陸評等
  const sess = analytics.session || {};
  setText('stTime', sess.flight_time_str || '00:00:00');
  setText('stTopSpd', state.speedUnit === 'kmh' ? `${Math.round((sess.top_speed_mps || 0) * 3.6)} km/h` : `${Math.round(sess.top_speed_mps || 0)} m/s`);
  setText('stPeakG', `${(sess.peak_g || 0).toFixed(1)} G`);
  setText('stKills', String(sess.kills ?? 0));
  setText('stContracts', String(sess.contracts_completed ?? 0));

  updateApproachMeter(!!flSt.is_landed, gearOn, inst.radar_altitude, vs);

  const land = analytics.landing || {};
  maybeShowLandingToast(land);
  const lastL = land.last;
  const bestL = land.best;
  if (lastL) {
    setClass('landGrade', 'lc-grade ' + (lastL.grade_code || ''));
    setText('landGrade', lastL.grade_zh || '已著陸');
    setText('landStars', '★'.repeat(lastL.stars || 0) + '☆'.repeat(Math.max(0, 5 - (lastL.stars || 0))));
    setText('landVspeed', `觸地 ${Number(lastL.vspeed_mps || 0).toFixed(2)} m/s`);
  } else {
    setClass('landGrade', 'lc-grade');
    setText('landGrade', '等待著陸');
    setText('landStars', '☆☆☆☆☆');
    setText('landVspeed', '觸地 -- m/s');
  }
  setText('landBest', bestL ? `最佳 ${bestL.grade_zh} ${Number(bestL.vspeed_mps || 0).toFixed(2)}` : '最佳 --');

  // H. 近 10 分鐘戰況迷你時間軸（每秒節流重繪）
  state.lastTimelineEvents = Array.isArray(analytics.timeline_events) ? analytics.timeline_events : [];
  const tNow = performance.now();
  if (tNow - state.lastTimelineDraw >= 1000) {
    state.lastTimelineDraw = tNow;
    drawMiniTimeline();
  }

  // 合約追蹤（飛航＋步戰共用，F. 時限警示：<5 分琥珀 / <1 分紅閃）
  const objText = contract ? (contract.current_objective_zh || contract.current_objective || '執行中') : '';
  if (contract && contract.title_zh) {
    const done = contract.objectives_completed ?? 0;
    const tot = Math.max(1, contract.objectives_total ?? 1);
    const cp = Math.round((done / tot) * 100);
    const remSec = contract.ends_at_unix_ms
      ? Math.max(0, Math.floor((contract.ends_at_unix_ms - Date.now()) / 1000))
      : null;
    const timerTxt = remSec != null ? `剩餘 ${fmtEta(remSec)}` : '無時限';
    const urgencyCls = remSec != null && remSec <= 60
      ? ' contract-crit'
      : (remSec != null && remSec <= 300 ? ' contract-warn' : '');

    setClass('fContractCard', 'glass-card f-contract-card' + urgencyCls);
    setClass('pContractCard', 'lcars-card lc-green' + urgencyCls);
    setText('fContractTitle', contract.title_zh);
    setText('fContractObj', objText);
    setWidth('fContractBar', cp);
    setText('fContractProg', `${done} / ${tot}`);
    setText('fContractTimer', timerTxt);

    setText('pContractTitle', contract.title_zh);
    setText('pContractObj', objText);
    setWidth('pContractBar', cp);
    setText('pContractProg', `${done} / ${tot}`);
    setText('pContractGiver', '委託方：' + (contract.giver_zh || '--'));
    setText('pContractTimer', timerTxt);
  } else {
    setClass('fContractCard', 'glass-card f-contract-card');
    setClass('pContractCard', 'lcars-card lc-green');
    setText('fContractTitle', '目前無追蹤合約');
    setText('fContractObj', '等待合約明細…');
    setWidth('fContractBar', 0); setText('fContractProg', '0 / 0'); setText('fContractTimer', '無時限');
    setText('pContractTitle', '目前無追蹤合約');
    setText('pContractObj', '等待合約明細…');
    setWidth('pContractBar', 0); setText('pContractProg', '0 / 0');
    setText('pContractGiver', '委託方：--'); setText('pContractTimer', '無時限');
  }

  // 全部艦砲與反制
  const wlist = Array.isArray(wp.weapons) ? wp.weapons : [];
  setText('wpnPresetName', wp.preset_name || '全部艦砲 (ALL)');
  setText('valDecoy', wp.decoy ?? 0);
  setText('valNoise', wp.noise ?? 0);
  setHtml('wpnList', wlist.slice(0, 4).map((w) => {
    const cls = !w.is_powered ? 'off' : (!w.ready_to_fire ? 'not-ready' : '');
    const stTxt = !w.is_powered ? '斷電' : (w.ready_to_fire ? '就緒' : '待機');
    return `<div class="wpn-row ${cls}"><span class="wn">${w.name_zh || w.name_en}</span><span class="ws">${stTxt}</span></div>`;
  }).join('') || '<div class="wpn-row off"><span class="wn">目前無艦砲資訊</span><span class="ws">--</span></div>');

  // 3D 全像星球儀（替換 55.png 右下紅叉區）＋ A. 量子躍遷倒數大卡 ＋ B+C 星圖導航自動彈出浮窗 ＋ SCMDB 採礦小抄與左下礦物覆蓋視窗
  planetOrb?.updateFromTelemetry?.(snap);
  starmapNav?.updateFromTelemetry?.(snap, state.view, state.planetMining);
  updateQtCountdownCard(veh.quantum_travel || {});
  updatePlanetMiningChip(loc);
  updateMiningKeybindOverlay(veh, ast, loc);

  // 步戰左翼：4 環（D. 飢餓／口渴倒數預估）＋心率＋心電圖＋2×3 環境＋ E. 重傷倒地遮罩
  const hr = Math.round(vitals.heart_rate ?? 68);
  waves.setEcgRate(hr);
  setText('pHrVal', hr);
  const hEta = estimateDrainMinutes(state.hungerSamples, vitals.hunger?.ratio, 45000);
  const tEta = estimateDrainMinutes(state.thirstSamples, vitals.thirst?.ratio, 45000);
  setHtml('pilotVitalRings', renderVitalRingsSvg(vitals, hEta, tEta));
  updatePilotLifeOverlay(vitals);
  const breathOk = !!env.breathable_atmosphere;
  setClass('pBreathChip', 'breath-chip ' + (breathOk ? 'ok' : 'bad'));
  setText('pBreathChip', breathOk ? '適宜大氣' : '不可呼吸');
  setText('pExtTemp', `${(env.external_temperature ?? 0).toFixed(1)}°C`);
  setText('pRad', (env.ambient_radiation_rate ?? 0).toFixed(2));
  setText('pGrav', `${(vitals.gravity ?? 1).toFixed(2)} G`);
  setText('pPress', `${(vitals.pressure ?? 1).toFixed(2)} atm`);
  setText('pBodyTemp', `${(vitals.body_temperature?.current ?? 36.6).toFixed(1)}°C`);
  setText('pIntox', INTOX_ZH[Math.max(0, Math.min(3, Number(vitals.intoxication_level) || 0))]);

  // 步戰中央：角色 3D 放射裝配＋金額＋本趟淨收支＋犯罪星
  setText('pilotRoleChip', `玩家：${ast.player_name || '--'} ｜ ${ast.locomotion_zh || '步行'}`);
  setText('pilotUecVal', fmtMoney(ast.uec_balance));
  const uecDelta = Number(sess.uec_delta || 0);
  const deltaSign = uecDelta > 0 ? '+' : (uecDelta < 0 ? '-' : '+');
  setText('pilotUecDelta', `本趟 ${deltaSign}${Math.abs(Math.round(uecDelta)).toLocaleString('en-US')}`);
  setClass('pilotUecDelta', 'uec-delta-chip ' + (uecDelta > 0 ? 'pos' : (uecDelta < 0 ? 'neg' : 'flat')));
  setHtml('crimeArc', renderCrimeStars(ast.crime_stat));
  const armor = loadout.armor || {};
  setText('eqInHand', loadout.in_hand?.name_zh || '空手');
  setText('eqPrimary', loadout.primary?.name_zh || '未裝備');
  setText('eqSecondary', loadout.secondary?.name_zh || '未裝備');
  setText('eqSidearm', loadout.sidearm?.name_zh || '未裝備');
  setText('eqUtility1', loadout.utility_1?.name_zh || '未裝備');
  setText('eqUtility2', loadout.utility_2?.name_zh || '未裝備');
  setText('eqHelmet', armor.helmet?.name_zh || '未裝備');
  setText('eqCore', armor.core?.name_zh || '未裝備');
  setText('eqArms', armor.arms?.name_zh || '未裝備');
  setText('eqLegs', armor.legs?.name_zh || '未裝備');
  setText('eqBackpack', armor.backpack?.name_zh || '未裝備');
  if (state.view === 'pilot') syncPilotArmor(armor);

  // 步戰右欄：2×2 效能與伺服器監控 ＋ G. 卡頓原因判讀
  const vramBudGb = dbg.vram?.budget_mb != null ? (dbg.vram.budget_mb / 1024).toFixed(1) : '--';
  setText('pShardName', dbg.shard_name || '--');
  const diag = diagnosePerf(dbg);
  setText('pPerfDiagBadge', diag.text);
  setClass('pPerfDiagBadge', 'perf-diag-badge ' + diag.cls);
  setText('spCliFps', cliFps);
  setText('spCliMs', `主 ${dbg.main_thread_ms ?? '--'} / 渲 ${dbg.render_thread_ms ?? '--'} / GPU ${dbg.gpu_ms ?? '--'} ms`);
  setText('spSrvFps', srvFps);
  setText('spSrvHitch', `卡頓 ${dbg.server?.hitch_count ?? 0} ｜ 最長 ${dbg.server?.max_frame_time_ms ?? '--'} ms`);
  setText('spPing', ping);
  const netKbps = dbg.network?.bps_in != null ? Math.round(dbg.network.bps_in / 1000) : '--';
  setText('spNetLoss', `遺失 ${(dbg.network?.packet_loss_percent ?? 0).toFixed(1)}% ｜ ${netKbps} Kbps`);
  setText('spVram', vramUsedGb === '--' ? '--' : `${vramUsedGb} GB`);
  setText('spVramBudget', `上限 ${vramBudGb} GB`);

  // 即時事件日誌（步戰底部資訊欄已依需求移除）
  const evs = Array.isArray(analytics.ticker_events) ? analytics.ticker_events : [];
  if (evs.length) {
    setHtml('pilotLogList', evs.slice(0, 15).map((e) =>
      `<div class="log-row ${e.level || 'info'}"><span class="lt">[${e.time_str}]</span><span class="lc">${e.category}</span><span class="lx">${e.text}</span></div>`
    ).join(''));
  }

  // 推送波形資料
  waves.pushDual('flightOsc', spdMps, gCur);
  if (dbg.fps != null) waves.push('cliFps', dbg.fps);
  if (dbg.server?.fps != null) waves.push('srvFps', dbg.server.fps);
  if (dbg.network?.ping_ms != null) waves.push('ping', dbg.network.ping_ms);
  if (dbg.vram?.used_mb != null) waves.push('vram', dbg.vram.used_mb / 1024);
}

/* ---------- 完全版新增：Erkul 飛船規格、SCMDB 採礦小抄、紅警情境特效與精準降落儀 ---------- */
async function loadReferenceData() {
  try {
    const r = await fetch('/api/reference-data');
    if (!r.ok) return;
    const j = await r.json();
    state.shipSpecs = (j.ship_specs && j.ship_specs.ships) || {};
    state.planetMining = (j.planet_mining && j.planet_mining.locations) || [];
    state.lastSpecKey = '';
    state.lastMiningKey = '';
    state.lastMiningOverlayKey = '';
    if (state.lastSnap) {
      updateShipSpecStrip(state.lastSnap?.vehicle?.class_name);
      updatePlanetMiningChip(state.lastSnap?.actor?.state?.location || {});
      updateMiningKeybindOverlay(
        state.lastSnap?.vehicle || {},
        state.lastSnap?.actor?.state || {},
        state.lastSnap?.actor?.state?.location || {},
      );
    }
  } catch {}
}

function updateShipSpecStrip(className) {
  const key = String(className || '').trim().toLowerCase();
  if (!key || key === state.lastSpecKey) return;
  const specs = state.shipSpecs || {};
  if (!Object.keys(specs).length) return;
  state.lastSpecKey = key;

  let rec = specs[key];
  if (!rec) {
    const stripped = key.replace(/_(gs|pu|ai|exec|bis\d*|collector.*)$/, '');
    rec = specs[stripped] || specs[stripped + '_gs'];
  }
  if (!rec) {
    setText('shipSpecStrip', '艦船規格：查無 Erkul 對應紀錄');
    return;
  }
  const parts = [];
  if (rec.c > 0) parts.push(`貨倉 ${rec.c} SCU`);
  else if (rec.r) parts.push(rec.r);
  if (rec.sh) parts.push(`護盾 ${rec.sh}`);
  if (rec.qd) parts.push(`量子 ${rec.qd}`);
  if (rec.nav > 0) parts.push(`極速 ${rec.nav} m/s`);
  else if (rec.scm > 0) parts.push(`巡航 ${rec.scm} m/s`);
  setText('shipSpecStrip', parts.join(' ｜ ') || '艦船規格就緒');
  const el = $('shipSpecStrip');
  if (el) {
    const tip = [
      rec.r ? `定位：${rec.r}` : '',
      `貨倉：${rec.c} SCU`,
      rec.sh ? `護盾：${rec.sh}` : '',
      rec.qd ? `量子：${rec.qd}` : '',
      rec.pw ? `發電：${rec.pw}` : '',
      rec.scm ? `SCM：${rec.scm} m/s` : '',
      rec.nav ? `NAV：${rec.nav} m/s` : '',
      rec.cr ? `船員：${rec.cr} 人` : '',
    ].filter(Boolean).join(' ｜ ');
    el.title = `Erkul 基準規格 — ${tip}`;
  }
}

const MINING_EXCLUDED_CLASSES = new Set(['drak_golem_ox']);
const MINING_GROUND_CLASSES = new Set(['grin_roc', 'grin_roc_ds', 'argo_atls_geo']);
const MINING_SHIP_CLASSES = new Set([
  'gama_hyun', // 蓋塔克 休恩（採礦／打撈雙專業）
  'misc_prospector',
  'argo_mole',
  'drak_golem',
  'rsi_arrastra',
  'rsi_orion',
]);

const MINING_TYPE_ZH = {
  planet: '星球',
  moon: '衛星',
  belt: '小行星帶',
  cave: '洞穴',
};

const ORE_TIER_ZH = {
  top: '高價',
  high: '優質',
  std: '常見',
};

function detectMiningVehicle(className, operatorModeZh) {
  const key = String(className || '').trim().toLowerCase();
  const baseKey = key.replace(/_(gs|pu|ai|exec|bis\d*|collector.*)$/, '');
  if (MINING_EXCLUDED_CLASSES.has(key) || MINING_EXCLUDED_CLASSES.has(baseKey)) {
    return { isMiner: false, isGround: false };
  }
  if (MINING_GROUND_CLASSES.has(key) || MINING_GROUND_CLASSES.has(baseKey)) {
    return { isMiner: true, isGround: true };
  }
  if (MINING_SHIP_CLASSES.has(key) || MINING_SHIP_CLASSES.has(baseKey)) {
    return { isMiner: true, isGround: false };
  }
  const spec = (state.shipSpecs && (state.shipSpecs[key] || state.shipSpecs[baseKey])) || null;
  const roleTxt = String(spec?.r || '').toLowerCase();
  if (roleTxt.includes('mining') || roleTxt.includes('採礦')) {
    return { isMiner: true, isGround: false };
  }
  if (String(operatorModeZh || '').trim() === '採礦') {
    return { isMiner: true, isGround: false };
  }
  return { isMiner: false, isGround: false };
}

function findMiningLocation(loc) {
  const locs = state.planetMining || [];
  const blob = [
    loc?.path_display || '',
    ...(Array.isArray(loc?.hierarchy) ? loc.hierarchy.map((h) => `${h.id || ''} ${h.en || ''} ${h.zh || ''}`) : []),
  ].join(' ').toLowerCase();
  if (!locs.length || !blob.trim()) return { blob, best: null };

  let best = null;
  let bestLen = 0;
  for (const item of locs) {
    for (const al of item.aliases || []) {
      if (al && blob.includes(al) && al.length > bestLen) {
        best = item;
        bestLen = al.length;
      }
    }
  }
  return { blob, best };
}

function _buildDetailFallback(names) {
  if (!Array.isArray(names) || !names.length) return [];
  const pct = Math.max(5, Math.round(100 / names.length));
  return names.map((n, idx) => ({ n, p: pct, t: idx < 2 ? 'high' : 'std' }));
}

function updateMiningKeybindOverlay(veh, ast, loc) {
  const ov = $('miningPlanetOverlay');
  if (!ov) return;
  if (state.view !== 'flight') {
    if (state.lastMiningOverlayKey !== '') {
      state.lastMiningOverlayKey = '';
      ov.classList.remove('open');
      ov.setAttribute('aria-hidden', 'true');
    }
    return;
  }

  const miner = detectMiningVehicle(veh?.class_name, ast?.operator_mode_zh);
  const { best } = findMiningLocation(loc);
  const allowTypes = miner.isGround ? ['planet', 'moon', 'cave'] : ['planet', 'moon', 'belt'];
  const show = miner.isMiner && best && allowTypes.includes(best.type);

  const key = show ? `${best.en}|${miner.isGround ? 'g' : 's'}|${veh?.class_name || ''}` : '';
  if (key === state.lastMiningOverlayKey) return;
  state.lastMiningOverlayKey = key;

  if (!show) {
    ov.classList.remove('open');
    ov.setAttribute('aria-hidden', 'true');
    return;
  }

  const shipDet = Array.isArray(best.ship_detail) && best.ship_detail.length
    ? best.ship_detail
    : _buildDetailFallback(best.ship);
  const fpsDet = Array.isArray(best.fps_detail) && best.fps_detail.length
    ? best.fps_detail
    : _buildDetailFallback(best.fps);

  const primary = (miner.isGround && fpsDet.length) ? fpsDet : (shipDet.length ? shipDet : fpsDet);
  const secList = (miner.isGround && fpsDet.length) ? (best.ship || []) : (best.fps || []);
  const secLabel = (miner.isGround && fpsDet.length) ? '艦載採礦' : '載具／手採';

  setText('mpTitle', best.zh || best.en || '星球礦物');
  setText('mpTypeBadge', MINING_TYPE_ZH[best.type] || '星體');
  setText('mpSrcTag', miner.isGround ? 'SCMDB 寶石情報' : 'SCMDB 礦物情報');
  setHtml('mpPrimaryList', primary.slice(0, 6).map((item) => {
    const tier = item.t === 'top' || item.t === 'high' ? item.t : 'std';
    const tierTxt = ORE_TIER_ZH[tier] || '常見';
    const pct = Math.max(2, Math.min(100, Number(item.p) || 0));
    return `<div class="mp-ore-row ${tier}">` +
      `<div class="mp-ore-top">` +
        `<span class="mp-ore-name">${item.n}</span>` +
        `<span class="mp-ore-meta"><em class="mp-tier">${tierTxt}</em><b>${pct}%</b></span>` +
      `</div>` +
      `<div class="mp-bar"><i style="width:${pct}%"></i></div>` +
    `</div>`;
  }).join(''));
  setText('mpSecondaryRow', secList.length ? `${secLabel}：${secList.join('・')}` : `${secLabel}：無特別紀錄`);

  ov.classList.add('open');
  ov.setAttribute('aria-hidden', 'false');
}

function updatePlanetMiningChip(loc) {
  const { blob, best } = findMiningLocation(loc);
  if (blob === state.lastMiningKey) return;
  state.lastMiningKey = blob;

  const chip = $('planetMiningChip');
  if (!chip || !best || (!best.ship?.length && !best.fps?.length)) {
    chip?.classList.add('hidden');
    return;
  }
  const ores = (best.ship && best.ship.length ? best.ship : best.fps).slice(0, 4);
  setText('pmLocTag', `採礦 ${best.zh}`);
  setText('pmOresText', ores.join('・'));
  const shipStr = best.ship?.length ? `艦採：${best.ship.join('、')}` : '';
  const fpsStr = best.fps?.length ? `手採／載具：${best.fps.join('、')}` : '';
  chip.title = `SCMDB 礦物速查（${best.zh}）\n${[shipStr, fpsStr].filter(Boolean).join('\n')}`;
  chip.classList.remove('hidden');
}

function updateSceneEffects(shTotalPct, ann, qt, vitals, env) {
  let fx = '';
  let bannerMsg = '';

  if (state.view === 'flight') {
    const mislOn = String(ann.misl || '').includes('major') || String(ann.misl || '').includes('minor');
    const hitOn = String(ann.hit || '').includes('major') || String(ann.hit || '').includes('minor');
    const shLow = Number.isFinite(shTotalPct) && shTotalPct > 0 && shTotalPct < 30;
    const qtCode = Number(qt?.state_code || 0);

    if (mislOn) {
      fx = 'red-alert';
      bannerMsg = '紅警警告 ｜ 偵測到飛彈鎖定';
    } else if (hitOn) {
      fx = 'red-alert';
      bannerMsg = '紅警警告 ｜ 艦體受到攻擊';
    } else if (shLow) {
      fx = 'red-alert';
      bannerMsg = `護盾危急 ｜ 總護盾僅剩 ${shTotalPct}%`;
    } else if (qtCode === 4) {
      fx = 'qt-warp';
    } else if (qtCode === 3) {
      fx = 'qt-align';
    }
  } else {
    const isDownOrDead = !!vitals?.is_downed || !!vitals?.is_dead || vitals?.life_state === 'downed' || vitals?.life_state === 'dead';
    const hpPct = (vitals.health?.ratio ?? 1) * 100;
    const o2Pct = (vitals.oxygen?.ratio ?? 1) * 100;
    const extT = Number(env.external_temperature ?? 20);
    const rad = Number(env.ambient_radiation_rate ?? 0);
    const breathOk = env.breathable_atmosphere !== false;

    if (isDownOrDead) {
      // 重傷倒地／陣亡時由中央 #pilotDownedOverlay 獨佔顯示，抑制 #fxAlertBanner 避免重疊
      fx = 'env-danger';
      bannerMsg = '';
    } else if (hpPct < 35 || o2Pct < 35 || (!breathOk && o2Pct < 75)) {
      fx = 'env-danger';
      bannerMsg = hpPct < 35 ? `生命危急 ｜ 剩餘 ${Math.round(hpPct)}%` : '環境警告 ｜ 血氧偏低或無可呼吸大氣';
    } else if (rad > 0.5 || extT > 65) {
      fx = 'env-rad';
    } else if (extT < -50) {
      fx = 'env-cold';
    }
  }

  if (fx !== state.lastFxMode) {
    state.lastFxMode = fx;
    if (fx) document.body.dataset.fx = fx;
    else delete document.body.dataset.fx;
  }
  const banner = $('fxAlertBanner');
  if (banner) {
    if (bannerMsg) {
      setText('fxAlertText', bannerMsg);
      banner.classList.remove('hidden');
      // 第 2 優先警報顯示時，隱藏低優先的中央區域提示避免重疊
      $('fxZoneBanner')?.classList.remove('show');
    } else {
      banner.classList.add('hidden');
    }
  }
}

function updateApproachMeter(isLanded, gearOn, radarAlt, vspeed) {
  const box = $('approachMeter');
  if (!box) return;
  const altValid = radarAlt != null && Number.isFinite(Number(radarAlt)) && Number(radarAlt) > 0.5 && Number(radarAlt) < 200;
  const show = state.view === 'flight' && !isLanded && altValid && (gearOn || vspeed < -0.25);
  if (!show) {
    box.classList.add('hidden');
    return;
  }
  box.classList.remove('hidden');
  const absVs = Math.abs(Math.min(0, Number(vspeed || 0)));
  setText('amAltVal', `${Math.round(Number(radarAlt))} m`);
  setText('amVsVal', `${vspeed >= 0 ? '+' : ''}${Number(vspeed || 0).toFixed(1)} m/s`);

  // 將 0 ~ 6.0 m/s 映射至 4% ~ 96% 垂直位置
  const pct = Math.max(4, Math.min(96, (absVs / 6.0) * 92 + 4));
  const cur = $('amCursor');
  if (cur) cur.style.top = pct.toFixed(1) + '%';

  let zone = '絲滑區';
  let cls = '';
  if (absVs >= 4.5) { zone = '危險過快'; cls = 'hard'; }
  else if (absVs >= 2.0) { zone = '重著陸區'; cls = 'firm'; }
  else if (absVs >= 0.8) { zone = '平穩區'; cls = 'smooth'; }
  setText('amZoneVal', zone);
  setClass('amZoneVal', cls);
}

function maybeShowLandingToast(land) {
  const seq = Number(land?.seq || 0);
  if (state.lastLandingSeq === null) {
    state.lastLandingSeq = seq;
    return;
  }
  if (seq <= state.lastLandingSeq || !land?.last) return;
  state.lastLandingSeq = seq;

  const toast = $('landingToast');
  if (!toast || state.view !== 'flight') return;
  const info = land.last;
  setText('ltGrade', info.grade_zh || '著陸完成');
  setText('ltStars', '★'.repeat(info.stars || 0) + '☆'.repeat(Math.max(0, 5 - (info.stars || 0))));
  setText('ltMeta', `觸地 ${Number(info.vspeed_mps || 0).toFixed(2)} m/s`);
  toast.className = 'landing-toast show ' + (info.grade_code || '');
  // 第 3 優先著陸評等顯示期間，主動退讓中央區域提示避免與進入安全區重疊
  $('fxZoneBanner')?.classList.remove('show');
  if (state.landingToastTimer) clearTimeout(state.landingToastTimer);
  state.landingToastTimer = setTimeout(() => {
    toast.classList.remove('show');
  }, 3600);
}

/* ---------- A～K 擴充工具函式（純記憶體低耗能運算） ---------- */
function estimateDrainMinutes(samples, rawRatio, windowMs = 30000) {
  if (rawRatio == null || !Number.isFinite(Number(rawRatio))) return null;
  const r = Math.max(0, Math.min(1, Number(rawRatio)));
  const now = performance.now();
  // 若數值突然補充（回升 > 3%），重設視窗重新統計
  if (samples.length && r > samples[samples.length - 1].r + 0.03) {
    samples.length = 0;
  }
  if (!samples.length || now - samples[samples.length - 1].t >= 900) {
    samples.push({ t: now, r });
  }
  const cutoff = now - windowMs;
  while (samples.length > 2 && samples[0].t < cutoff) {
    samples.shift();
  }
  if (samples.length < 3) return null;
  const first = samples[0];
  const last = samples[samples.length - 1];
  const dtSec = (last.t - first.t) / 1000;
  const dr = first.r - last.r;
  if (dtSec < 3.5 || dr <= 0.0005) return null;
  const ratePerSec = dr / dtSec;
  return (r / ratePerSec) / 60.0;
}

function fmtQtDistance(meters) {
  const m = Number(meters);
  if (!Number.isFinite(m) || m < 0) return '--';
  if (m >= 1e9) return `${(m / 1e9).toFixed(2)} Gm`;
  if (m >= 1e6) return `${(m / 1e6).toFixed(1)} Mm`;
  if (m >= 1e3) return `${Math.round(m / 1e3)} km`;
  return `${Math.round(m)} m`;
}

function updateQtCountdownCard(qt) {
  const card = $('qtCountdownCard');
  if (!card) return;
  const code = Number(qt?.state_code || 0);
  if (code !== 3 && code !== 4) {
    card.classList.add('hidden');
    return;
  }
  card.classList.remove('hidden');
  setText('qtcPhase', code === 4 ? '量子航行中' : '量子校準中');
  setText('qtcDest', qt?.destination?.zh || qt?.destination?.en || '鎖定航點中');
  setText('qtcDist', fmtQtDistance(qt?.remaining_distance_m));
  setText('qtcEta', qt?.eta_seconds != null ? fmtEta(qt.eta_seconds) : '待命');
  const spPct = Math.round(Math.max(0, Math.min(1, Number(qt?.spool_ratio || 0))) * 100);
  const caPct = Math.round(Math.max(0, Math.min(1, Number(qt?.calibration_ratio || 0))) * 100);
  setWidth('qtcSpoolBar', spPct);
  setText('qtcSpoolPct', spPct + '%');
  setWidth('qtcCalBar', caPct);
  setText('qtcCalPct', caPct + '%');
}

function updateZoneSwitchBanner(loc, isSafe) {
  const jurZh = loc?.jurisdiction?.zh || loc?.jurisdiction?.en || '';
  const sig = `${jurZh}|${isSafe ? 1 : 0}`;
  if (state.lastZoneSig === null) {
    state.lastZoneSig = sig;
    state.lastArmistice = isSafe;
    return;
  }
  if (sig === state.lastZoneSig) return;
  const prevArm = state.lastArmistice;
  state.lastZoneSig = sig;
  state.lastArmistice = isSafe;

  const box = $('fxZoneBanner');
  if (!box) return;
  // 中央訊息仲裁：若更高優先級視窗（倒地、紅警／危急、著陸評等、星圖導航）正在顯示，略過區域提示避免重疊
  const downedActive = $('pilotDownedOverlay') && !$('pilotDownedOverlay').classList.contains('hidden');
  const alertActive = $('fxAlertBanner') && !$('fxAlertBanner').classList.contains('hidden');
  const landingActive = $('landingToast') && $('landingToast').classList.contains('show');
  const starmapActive = $('starmapNavOverlay') && $('starmapNavOverlay').classList.contains('open');
  if (downedActive || alertActive || landingActive || starmapActive) return;

  let tag = '區域切換';
  let msg = '';
  let cls = '';
  if (prevArm !== isSafe) {
    tag = isSafe ? '安全區域' : '警戒區域';
    msg = isSafe ? `進入安全區${jurZh ? '（' + jurZh + '）' : ''}` : `離開安全區・自由交戰${jurZh ? '（' + jurZh + '）' : ''}`;
    cls = isSafe ? 'safe' : 'warn';
  } else if (jurZh) {
    tag = '管轄變更';
    msg = `進入 ${jurZh}`;
  }
  if (!msg) return;
  setText('fzTag', tag);
  setText('fzText', msg);
  box.className = 'fx-zone-banner show ' + cls;
  if (state.zoneBannerTimer) clearTimeout(state.zoneBannerTimer);
  state.zoneBannerTimer = setTimeout(() => {
    box.classList.remove('show');
  }, 2600);
}

function updatePilotLifeOverlay(vitals) {
  const isDead = !!vitals?.is_dead || vitals?.life_state === 'dead';
  const isDown = !isDead && (!!vitals?.is_downed || vitals?.life_state === 'downed');
  const mode = isDead ? 'dead' : (isDown ? 'downed' : '');
  const ov = $('pilotDownedOverlay');
  window.PilotStage3D?.setDownedState?.(isDown, isDead);
  if (mode !== state.lastLifeMode) {
    state.lastLifeMode = mode;
    if (mode) {
      state.pilotDownedSince = Date.now();
      document.body.dataset.pilotLife = mode;
      ov?.classList.remove('hidden');
      // 第 1 優先倒地／陣亡顯示時，立刻清除其他中央彈窗避免重疊
      $('fxAlertBanner')?.classList.add('hidden');
      $('fxZoneBanner')?.classList.remove('show');
      setText('pdoTag', isDead ? '生命訊號中斷' : '醫療緊急狀態');
      setText('pdoTitle', isDead ? '角色陣亡｜等待重生' : '重傷倒地｜等待救援');
    } else {
      state.pilotDownedSince = null;
      delete document.body.dataset.pilotLife;
      ov?.classList.add('hidden');
    }
  }
  if (mode && state.pilotDownedSince != null) {
    const elSec = Math.max(0, Math.floor((Date.now() - state.pilotDownedSince) / 1000));
    setText('pdoTimer', `已持續 ${fmtEta(elSec)}`);
  }
}

function diagnosePerf(dbg) {
  const cli = Number(dbg?.fps);
  const srv = Number(dbg?.server?.fps);
  const hitch = Number(dbg?.server?.hitch_count || 0);
  const loss = Number(dbg?.network?.packet_loss_percent || 0);
  const gpuMs = Number(dbg?.gpu_ms || 0);
  const frameMs = Number(dbg?.frame_time_ms || 0);
  const vramUsed = Number(dbg?.vram?.used_mb || 0);
  const vramBud = Number(dbg?.vram?.budget_mb || 0);
  const vramPct = vramBud > 0 ? vramUsed / vramBud : 0;

  if (loss >= 1.0) return { text: `網路掉包 ${loss.toFixed(1)}%`, cls: 'bad' };
  if (Number.isFinite(srv) && srv > 0 && (srv < 18 || hitch >= 2)) return { text: '伺服器卡頓', cls: 'warn' };
  if (vramPct >= 0.92) return { text: '顯存逼近上限', cls: 'bad' };
  if (frameMs > 18 && gpuMs / frameMs >= 0.85) return { text: '本機顯卡滿載', cls: 'warn' };
  if (Number.isFinite(cli) && cli > 0 && cli < 30) return { text: '本機幀率偏低', cls: 'warn' };
  return { text: '流暢正常', cls: 'ok' };
}

function drawMiniTimeline() {
  const cv = $('cvTimeline10m');
  if (!cv) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = Math.max(80, cv.clientWidth || 120);
  const h = Math.max(14, cv.clientHeight || 18);
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
    cv.width = Math.round(w * dpr);
    cv.height = Math.round(h * dpr);
  }
  const ctx = cv.getContext('2d');
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  // 背景基準中線與 2 分鐘刻度
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.25)';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(4, h / 2);
  ctx.lineTo(w - 4, h / 2);
  ctx.stroke();
  for (let i = 1; i < 5; i++) {
    const gx = 4 + ((w - 8) * i) / 5;
    ctx.beginPath();
    ctx.moveTo(gx, h / 2 - 3);
    ctx.lineTo(gx, h / 2 + 3);
    ctx.stroke();
  }

  const nowMs = Date.now();
  const spanMs = 10 * 60 * 1000;
  const colors = {
    hit: '#ff4769',
    missile: '#ff4769',
    kill: '#ffb13b',
    landing: '#22f59a',
    quantum: '#3be2ff',
  };
  let count = 0;
  for (const ev of state.lastTimelineEvents) {
    const age = nowMs - Number(ev.ts_ms || 0);
    if (age < 0 || age > spanMs) continue;
    count += 1;
    const x = 4 + (1 - age / spanMs) * (w - 8);
    ctx.fillStyle = colors[ev.kind] || '#cbd5e1';
    ctx.beginPath();
    ctx.arc(x, h / 2, ev.kind === 'kill' || ev.kind === 'missile' ? 3.2 : 2.6, 0, Math.PI * 2);
    ctx.fill();
  }
  setText('tlCountTxt', `${count} 件`);
}

/* ---------- WebSocket 連線 ---------- */
function connectWs() {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const ws = new WebSocket(`${proto}//${location.host}/ws`);
  state.ws = ws;

  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === 'hello') {
        if (msg.preferences) {
          applyFontScale(msg.preferences.font_scale || 100, false);
          state.autoFollow = msg.preferences.auto_follow !== false;
          $('chkAutoFollow').checked = state.autoFollow;
          state.speedUnit = msg.preferences.speed_unit === 'kmh' ? 'kmh' : 'mps';
        }
        updateConnBadge(msg.conn_status, msg.conn_message);
        if (msg.snapshot) renderSnapshot(msg.snapshot);
      } else if (msg.type === 'telemetry') {
        updateConnBadge(msg.conn_status, msg.conn_message);
        if (msg.snapshot) renderSnapshot(msg.snapshot);
      } else if (msg.type === 'status') {
        updateConnBadge(msg.conn_status, msg.conn_message);
      }
    } catch {}
  };
  ws.onclose = () => {
    updateConnBadge('offline', '重連中…');
    setTimeout(connectWs, 1800);
  };
}

function updateConnBadge(status, msg) {
  state.connStatus = status;
  const dot = $('connDot');
  dot.className = 'conn-dot';
  if (status === 'connected') {
    dot.classList.add('online');
    setText('connBadge', 'LIVE 20Hz');
    sceneCtrl.syncSimCarousel(false, () => state.view);
  } else if (status === 'sim') {
    dot.classList.add('sim');
    setText('connBadge', '模擬預覽');
    sceneCtrl.syncSimCarousel(true, () => state.view);
  } else if (status === 'stale') {
    dot.classList.add('stale');
    setText('connBadge', '逾時');
    sceneCtrl.syncSimCarousel(false, () => state.view);
  } else {
    setText('connBadge', msg || '待機');
    sceneCtrl.syncSimCarousel(false, () => state.view);
  }
}

/* ---------- 手機／平板 QR Code 連線彈窗 ---------- */
async function openLanModal() {
  const modal = $('lanModal');
  if (!modal) return;
  modal.classList.remove('hidden');
  setHtml('lanQrBox', '載入 QR Code 中…');
  setHtml('lanUrlList', '');
  try {
    const r = await fetch('/api/lan-info');
    if (!r.ok) {
      setHtml('lanQrBox', '無法取得區網資訊');
      return;
    }
    const j = await r.json();
    const endpoints = Array.isArray(j.endpoints) ? j.endpoints : [];
    const renderQr = (svgStr) => setHtml('lanQrBox', svgStr || '無法產生 QR Code');

    if (!endpoints.length) {
      renderQr(j.qr_svg);
      setHtml('lanUrlList', `<div class="lan-url-item active"><b>${j.primary_url || ''}</b><span>目前未偵測到區網 IP，請確認已連上 Wi-Fi 或開啟行動熱點</span></div>`);
      return;
    }

    renderQr(endpoints[0].qr_svg || j.qr_svg);
    setHtml('lanUrlList', endpoints.map((ep, idx) =>
      `<button type="button" class="lan-url-item${idx === 0 ? ' active' : ''}" data-lan-idx="${idx}">` +
        `<b>${ep.url}</b>` +
        `<span>${ep.label || '區域網路'}</span>` +
      `</button>`
    ).join(''));

    $('lanUrlList')?.querySelectorAll('.lan-url-item').forEach((btn) => {
      btn.onclick = () => {
        const idx = Number(btn.dataset.lanIdx || 0);
        const ep = endpoints[idx];
        if (!ep) return;
        renderQr(ep.qr_svg);
        $('lanUrlList')?.querySelectorAll('.lan-url-item').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
      };
    });
  } catch {
    setHtml('lanQrBox', '連線伺服器失敗');
  }
}

/* ---------- 連線彈窗 ---------- */
async function openModal() {
  $('connectModal').classList.remove('hidden');
  try {
    const r = await fetch('/api/status');
    const j = await r.json();
    const gs = j.game_setup || {};
    $('inputAddr').value = j.addr || '127.0.0.1:2942';
    $('modalSetupStatus').textContent = gs.game_root
      ? `偵測到遊戲目錄：${gs.game_root}（口令${gs.passphrase_detected ? '已偵測' : '未偵測'}）`
      : '尚未自動偵測到遊戲安裝目錄，可手動輸入位址或使用離線模擬預覽。';
    $('modalSharedModelInfo').textContent = `3D 模型快取：${j.shared_models ? '已共用 Pro 版快取' : '本機獨立快取'}｜繁中詞庫 ${j.zh_stats?.key_count ?? 0} 筆`;
  } catch {}
}

/* ---------- 初始化 ---------- */
function init() {
  const scEmblem = window.ScIcons?.get?.('sc_emblem') || '';
  if (scEmblem) setHtml('fShipIcon', scEmblem);

  sceneCtrl.preloadView('flight');
  sceneCtrl.show(FLIGHT_SCENES[0]);

  window.ZeusStage3D?.init?.($('zeusStageHost'));
  window.PilotStage3D?.init?.($('pilotStageHost'));
  window.PilotStage3D?.setPaused?.(true);

  planetOrb = new PlanetOrb3D($('cvPlanet3D'));
  planetOrb.start();
  starmapNav = new StarmapNavOverlay($('starmapNavOverlay'), $('cvStarmapNav'));
  starmapNav.start();
  syncCanvasPauseStates();

  waves.registerSeries('cliFps', $('cvCliFps'), { color: '#22f59a', min: 20, max: 100 });
  waves.registerSeries('srvFps', $('cvSrvFps'), { color: '#3be2ff', min: 5, max: 35 });
  waves.registerSeries('ping', $('cvPing'), { color: '#ffb13b', min: 0, max: 120 });
  waves.registerSeries('vram', $('cvVram'), { color: '#9f7aff', min: 4, max: 14 });
  waves.registerDualOsc('flightOsc', $('cvFlightOsc'), { colorA: '#3be2ff', colorB: '#ffb13b', minA: 0, maxA: 1200, minB: 0, maxB: 8 });
  // 預填平滑雙波初值，避免啟動首幀出現單一斜直線
  for (let i = 0; i < 36; i++) {
    const sA = 180 + 85 * Math.sin(i * 0.32);
    const sB = 1.6 + 0.85 * Math.cos(i * 0.44);
    waves.pushDual('flightOsc', sA, sB, true);
  }
  waves.registerEcg('ecgPilot', $('cvEcgPilot'), '#ff4769');
  waves.start();

  $('tabFlight').onclick = () => applyView('flight');
  $('tabPilot').onclick = () => applyView('pilot');
  $('btnNextScene').onclick = () => sceneCtrl.cycleNext(state.view);
  $('btnFontDec').onclick = () => applyFontScale(state.fontScale - 5);
  $('btnFontInc').onclick = () => applyFontScale(state.fontScale + 5);
  $('chkAutoFollow').onchange = (e) => {
    state.autoFollow = !!e.target.checked;
    savePrefs({ auto_follow: state.autoFollow });
  };

  $('btnHudFollow').onclick = () => {
    if (!window.ZeusStage3D) return;
    const next = !window.ZeusStage3D.hudFollowMode;
    window.ZeusStage3D.setHudFollowMode?.(next);
    $('btnHudFollow').classList.toggle('active', next);
  };
  $('btnHoloReset').onclick = () => window.ZeusStage3D?.resetView?.();
  $('btnHoloEdges').onclick = () => {
    if (!window.ZeusStage3D) return;
    const next = !window.ZeusStage3D.edgesVisible;
    window.ZeusStage3D.setEdgesVisible?.(next);
    $('btnHoloEdges').classList.toggle('active', next);
  };

  $('speedUnitToggle').onclick = () => {
    state.speedUnit = state.speedUnit === 'mps' ? 'kmh' : 'mps';
    savePrefs({ speed_unit: state.speedUnit });
    if (state.lastSnap) renderSnapshot(state.lastSnap);
  };

  $('btnResetSession').onclick = async () => {
    try { await fetch('/api/reset-session', { method: 'POST' }); } catch {}
  };

  $('btnFullscreen').onclick = () => {
    if (!document.fullscreenElement) document.documentElement.requestFullscreen?.();
    else document.exitFullscreen?.();
  };

  $('btnLanQr').onclick = openLanModal;
  $('btnCloseLan').onclick = () => $('lanModal').classList.add('hidden');
  $('lanModal').onclick = (e) => { if (e.target === $('lanModal')) $('lanModal').classList.add('hidden'); };

  $('btnConnectModal').onclick = openModal;
  $('btnCloseModal').onclick = () => $('connectModal').classList.add('hidden');
  $('btnConnectLive').onclick = async () => {
    await fetch('/api/connect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ addr: $('inputAddr').value, passphrase: $('inputPass').value }),
    });
    $('connectModal').classList.add('hidden');
  };
  $('btnStartSim').onclick = async () => {
    await fetch('/api/simulate', { method: 'POST' });
    $('connectModal').classList.add('hidden');
  };
  $('btnDisconnect').onclick = async () => {
    await fetch('/api/disconnect', { method: 'POST' });
    $('connectModal').classList.add('hidden');
  };
  if ($('btnBrowseGameRoot')) {
    $('btnBrowseGameRoot').onclick = async () => {
      $('modalSetupStatus').textContent = '正在開啟資料夾選擇視窗，請選取《星際公民》LIVE 或 PTU 目錄…';
      try {
        const br = await fetch('/api/setup/browse-folder', { method: 'POST' });
        const bj = await br.json();
        if (!bj.ok || !bj.path) {
          if (bj.cancelled) {
            await refreshStatus();
          } else {
            $('modalSetupStatus').textContent = bj.message || '開啟資料夾視窗失敗';
          }
          return;
        }
        const sr = await fetch('/api/setup/save', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ game_root: bj.path }),
        });
        const sj = await sr.json();
        if (sj.ok && sj.game_setup) {
          const gs = sj.game_setup;
          $('modalSetupStatus').textContent = `已設定遊戲目錄：${gs.game_root}（Data.p4k ${gs.data_p4k_exists ? '已找到' : '未找到'}｜口令${gs.passphrase_detected ? '已偵測' : '未偵測'}）`;
        } else {
          $('modalSetupStatus').textContent = sj.message || '儲存遊戲目錄失敗';
        }
      } catch (err) {
        $('modalSetupStatus').textContent = `設定遊戲目錄失敗：${err}`;
      }
    };
  }
  $('btnEnableCfg').onclick = async () => {
    const r = await fetch('/api/game-setup/enable', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    const j = await r.json();
    $('modalSetupStatus').textContent = j.message || (j.ok ? '已更新 USER.cfg' : '設定失敗');
  };
  $('btnRefreshZh').onclick = async () => {
    const r = await fetch('/api/zh/refresh', { method: 'POST' });
    const j = await r.json();
    $('modalSharedModelInfo').textContent = `繁中詞庫已重載：共 ${j.key_count ?? 0} 筆`;
  };

  const ro = new ResizeObserver(() => {
    if (state.view === 'flight') window.ZeusStage3D?.resize?.();
    else window.PilotStage3D?.resize?.();
  });
  ro.observe($('zeusStageHost'));
  ro.observe($('pilotStageHost'));

  document.addEventListener('visibilitychange', () => {
    waves.setPaused(document.hidden);
    syncCanvasPauseStates();
  });

  const updateClock = () => {
    const t = new Date().toLocaleTimeString('zh-Hant-TW', { hour12: false });
    setText('fClock', t);
  };
  updateClock();
  setInterval(updateClock, 1000);

  loadReferenceData();
  connectWs();
}

window.addEventListener('DOMContentLoaded', init);
