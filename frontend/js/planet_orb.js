/* planet_orb.js — 低耗能純數學 3D 全像星球儀與 5 階段 QD 導航線連動引擎（16 FPS 輕量 2D Canvas） */
const PLANET_PRESETS = [
  { match: ['crusader', '十字軍', 'orison', '奧里森', 'seraphim'], name: '十字軍', core: '#b65f7a', lit: '#f5b8a4', dark: '#2c1628', grid: '#ffd3b6', atmo: '#ff9ebb' },
  { match: ['microtech', '微科', 'new babbage', '新巴貝奇', 'tressler'], name: '微科星', core: '#2b7ba8', lit: '#aef1ff', dark: '#081b2e', grid: '#67e8f9', atmo: '#38bdf8' },
  { match: ['hurston', '赫斯頓', 'lorville', '羅維爾', 'everus'], name: '赫斯頓', core: '#a85a26', lit: '#ffd08e', dark: '#241108', grid: '#ffb347', atmo: '#f59e0b' },
  { match: ['arccorp', '弧光', 'area18', '18區', 'baijini'], name: '弧光星', core: '#5b3fc4', lit: '#b5a8ff', dark: '#130c2f', grid: '#c4b5fd', atmo: '#a78bfa' },
  { match: ['nyx', '尼克斯', 'levski', '列夫斯基', 'delamar'], name: '列夫斯基', core: '#2e7c7a', lit: '#b7f5ec', dark: '#0a1f24', grid: '#38f2e6', atmo: '#22f59a' },
  { match: ['pyro', '派羅', 'ruin', 'checkmate', 'orbituary'], name: '派羅星系', core: '#a83226', lit: '#ff9c7a', dark: '#26090a', grid: '#ff785a', atmo: '#ff4769' },
];

const DEFAULT_PLANET = { name: '深空軌道', core: '#1d6b7d', lit: '#8be8ff', dark: '#071824', grid: '#38f2e6', atmo: '#00e5ff' };

export function resolvePlanetStyle(locObj) {
  const path = String((locObj && locObj.path_display) || '').toLowerCase();
  const hier = (locObj && Array.isArray(locObj.hierarchy)) ? locObj.hierarchy : [];
  const rawNames = [path, ...hier.map((h) => `${h.id || ''} ${h.zh || ''} ${h.en || ''}`.toLowerCase())].join(' ');
  const hit = PLANET_PRESETS.find((p) => p.match.some((kw) => rawNames.includes(kw)));
  if (hit) return hit;
  if (hier.length >= 2) {
    return { ...DEFAULT_PLANET, name: hier[1].zh || hier[1].en || '深空軌道' };
  }
  if (hier.length === 1) {
    return { ...DEFAULT_PLANET, name: hier[0].zh || hier[0].en || '深空軌道' };
  }
  return DEFAULT_PLANET;
}

function hashDestLatLon(name) {
  const s = String(name || 'target');
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  const u = ((h >>> 0) % 1000) / 1000;
  const v = (((h >>> 11) ^ h) >>> 0) % 1000 / 1000;
  const lon = (u * 2 - 1) * Math.PI;
  const lat = (v - 0.5) * (Math.PI * 0.62); // 控制在 ±55° 內利於觀察
  return { lat, lon };
}

function latLonToVec3(lat, lon, r = 1.0) {
  const cl = Math.cos(lat);
  return [r * cl * Math.sin(lon), r * Math.sin(lat), r * cl * Math.cos(lon)];
}

function rotY(v, a) {
  const c = Math.cos(a);
  const s = Math.sin(a);
  return [v[0] * c + v[2] * s, v[1], -v[0] * s + v[2] * c];
}

function rotX(v, a) {
  const c = Math.cos(a);
  const s = Math.sin(a);
  return [v[0], v[1] * c - v[2] * s, v[1] * s + v[2] * c];
}

function project(v, cx, cy, radius) {
  const fov = 3.6;
  const zScale = fov / (fov - v[2] * 0.55);
  return { x: cx + v[0] * radius * zScale, y: cy - v[1] * radius * zScale, z: v[2], s: zScale };
}

function wrapAngle(a) {
  let r = a;
  while (r > Math.PI) r -= Math.PI * 2;
  while (r < -Math.PI) r += Math.PI * 2;
  return r;
}

export class PlanetOrb3D {
  constructor(canvasEl) {
    this.canvas = canvasEl;
    this.ctx = canvasEl ? canvasEl.getContext('2d') : null;
    this.paused = true;
    this.running = false;
    this.lastDraw = 0;

    this.planet = DEFAULT_PLANET;
    this.yaw = 0.0;
    this.pitch = 0.28;
    this.phase = 'idle'; // idle | aligning | traveling | approaching | landed
    this.phaseZh = '軌道自轉';
    this.destName = '';
    this.destLatLon = { lat: 0.22, lon: 0.35 };
    this.routeCharge = 0.0; // 0..1 校準充能
    this.routeProgress = 0.0; // 0..1 躍遷/進場進度
    this.initialDistM = null;
    this.lastLanded = false;
    this.landedHoldUntil = 0;
    this.shipEtaText = '';
  }

  setPaused(flag) {
    this.paused = !!flag;
  }

  updateFromTelemetry(snap) {
    if (!snap) return;
    const ast = (snap.actor && snap.actor.state) || {};
    const loc = ast.location || {};
    const veh = snap.vehicle || {};
    const fl = veh.flight || {};
    const flSt = fl.state || {};
    const inst = fl.instruments || {};
    const qt = veh.quantum_travel || {};

    this.planet = resolvePlanetStyle(loc);

    const qtCode = Number(qt.state_code) || 0;
    const qtDest = qt.destination && (qt.destination.zh || qt.destination.en || '');
    const isLanded = !!flSt.is_landed;
    const now = performance.now();

    if (qtDest && qtDest !== this.destName) {
      this.destName = qtDest;
      this.destLatLon = hashDestLatLon(qtDest);
      this.initialDistM = null;
    }

    // 偵測觸地上升緣，保留 2.8 秒著陸綠光脈衝後自動收合回復常態自轉
    if (isLanded && !this.lastLanded) {
      this.landedHoldUntil = now + 2800;
      this.phase = 'landed';
      this.phaseZh = '已著陸復位中';
      this.routeProgress = 1.0;
    }
    this.lastLanded = isLanded;

    if (now < this.landedHoldUntil) {
      this.phase = 'landed';
      this.phaseZh = '已著陸';
      this.shipEtaText = '觸地完成';
      return;
    }

    if (qtCode === 3) {
      // QD 校準中：展開導航線並充能
      this.phase = 'aligning';
      this.phaseZh = 'QD 校準鎖定';
      this.routeCharge = Math.max(0.08, Math.min(1.0, Math.max(Number(qt.spool_ratio) || 0, Number(qt.calibration_ratio) || 0)));
      this.routeProgress = 0.0;
      this.initialDistM = Number(qt.remaining_distance_m) > 0 ? Number(qt.remaining_distance_m) : this.initialDistM;
      this.shipEtaText = `校準 ${Math.round(this.routeCharge * 100)}%`;
      return;
    }

    if (qtCode === 4) {
      // 量子躍遷中：依真實剩餘距離推進飛船光點
      this.phase = 'traveling';
      this.phaseZh = '量子航行中';
      this.routeCharge = 1.0;
      const rem = Number(qt.remaining_distance_m);
      if (Number.isFinite(rem) && rem > 0) {
        if (!this.initialDistM || rem > this.initialDistM) this.initialDistM = rem;
        this.routeProgress = Math.max(0.03, Math.min(0.95, 1.0 - rem / this.initialDistM));
      } else {
        this.routeProgress = Math.min(0.92, this.routeProgress + 0.01);
      }
      const eta = qt.eta_seconds;
      this.shipEtaText = eta != null ? `ETA ${Math.ceil(eta)}s` : '躍遷推進';
      return;
    }

    // 非躍遷狀態：若靠近地表（有效雷達高 < 12km 或大氣密度 > 0.05 且未著陸）進入綠色進場軌跡
    const rAlt = inst.radar_altitude != null && Number.isFinite(Number(inst.radar_altitude)) && Number(inst.radar_altitude) < 1e7
      ? Number(inst.radar_altitude)
      : null;
    const atm = Number(inst.atmospheric_density) || 0;
    if (!isLanded && ((rAlt !== null && rAlt < 12000 && (qtCode === 5 || atm > 0.04)) || (this.phase === 'traveling' && rAlt !== null && rAlt < 15000))) {
      this.phase = 'approaching';
      this.phaseZh = '進場下降';
      this.routeCharge = 1.0;
      const altRatio = rAlt !== null ? Math.max(0, Math.min(1, rAlt / 10000)) : 0.4;
      this.routeProgress = Math.max(0.65, Math.min(0.99, 1.0 - altRatio * 0.35));
      this.shipEtaText = rAlt !== null ? (rAlt >= 1000 ? `${(rAlt / 1000).toFixed(1)} km` : `${Math.round(rAlt)} m`) : '進場中';
      return;
    }

    this.phase = 'idle';
    this.phaseZh = isLanded ? '地表待命' : '軌道巡航';
    this.routeCharge = 0.0;
    this.routeProgress = 0.0;
    this.initialDistM = null;
    this.shipEtaText = '';
  }

  start() {
    if (this.running || !this.canvas || !this.ctx) return;
    this.running = true;
    const step = (now) => {
      requestAnimationFrame(step);
      if (this.paused || document.hidden || !this.canvas.isConnected || this.canvas.offsetParent === null) return;
      if (now - this.lastDraw < 62) return; // ~16 FPS 省電節流
      const dt = this.lastDraw ? Math.min(0.12, (now - this.lastDraw) / 1000) : 0.06;
      this.lastDraw = now;
      this._render(dt, now * 0.001);
    };
    requestAnimationFrame(step);
  }

  _syncSize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const w = Math.max(80, Math.floor(this.canvas.clientWidth * dpr));
    const h = Math.max(80, Math.floor(this.canvas.clientHeight * dpr));
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }
    return { w, h, dpr };
  }

  _render(dt, t) {
    const { w, h, dpr } = this._syncSize();
    const ctx = this.ctx;
    ctx.clearRect(0, 0, w, h);

    // 目標轉角：常態自轉，導航/進場/著陸期間平滑把落點轉向正面
    if (this.phase === 'idle') {
      this.yaw += dt * 0.24;
      this.pitch += (0.28 - this.pitch) * 0.05;
    } else {
      const targetYaw = -this.destLatLon.lon;
      this.yaw += wrapAngle(targetYaw - this.yaw) * 0.09;
      this.pitch += (this.destLatLon.lat * 0.65 - this.pitch) * 0.08;
    }

    const cx = w * 0.5;
    const cy = h * 0.52;
    const R = Math.max(30, Math.min(w, h) * 0.34);
    const p = this.planet;

    // 1. 重裝甲雷達底層十字準星、同心圓與 360° 精密刻度環
    ctx.save();
    ctx.strokeStyle = 'rgba(79, 216, 255, 0.11)';
    ctx.lineWidth = 1 * dpr;
    ctx.beginPath();
    ctx.moveTo(0, cy); ctx.lineTo(w, cy);
    ctx.moveTo(cx, 0); ctx.lineTo(cx, h);
    ctx.stroke();

    const tickOuter = R * 1.44;
    for (const mult of [1.18, 1.38, 1.44]) {
      ctx.beginPath();
      ctx.arc(cx, cy, R * mult, 0, Math.PI * 2);
      ctx.strokeStyle = mult > 1.4 ? 'rgba(79, 216, 255, 0.24)' : (mult > 1.3 ? 'rgba(255, 148, 46, 0.14)' : 'rgba(79, 216, 255, 0.12)');
      ctx.lineWidth = (mult > 1.4 ? 1.15 : 0.9) * dpr;
      ctx.stroke();
    }
    // 72 格 360° 精密刻度線（每 6 格加長為亮主刻度）
    for (let i = 0; i < 72; i++) {
      const ang = (i / 72) * Math.PI * 2 - Math.PI / 2;
      const major = i % 6 === 0;
      const mid = i % 3 === 0;
      const rIn = tickOuter - (major ? 7.5 : (mid ? 4.8 : 2.8)) * dpr;
      const rOut = tickOuter;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(ang) * rIn, cy + Math.sin(ang) * rIn);
      ctx.lineTo(cx + Math.cos(ang) * rOut, cy + Math.sin(ang) * rOut);
      ctx.strokeStyle = major ? 'rgba(79, 216, 255, 0.56)' : 'rgba(79, 216, 255, 0.22)';
      ctx.lineWidth = (major ? 1.2 : 0.75) * dpr;
      ctx.stroke();
    }
    // 4 個方位短括號
    ctx.strokeStyle = 'rgba(255, 168, 62, 0.45)';
    ctx.lineWidth = 1.6 * dpr;
    for (const baseAng of [0, Math.PI / 2, Math.PI, Math.PI * 1.5]) {
      ctx.beginPath();
      ctx.arc(cx, cy, R * 1.51, baseAng - 0.16, baseAng + 0.16);
      ctx.stroke();
    }

    // 四角取景折角
    const bl = Math.max(8, 11 * dpr);
    const bm = 5 * dpr;
    ctx.strokeStyle = 'rgba(255, 148, 46, 0.42)';
    ctx.lineWidth = 1.4 * dpr;
    ctx.beginPath();
    ctx.moveTo(bm, bm + bl); ctx.lineTo(bm, bm); ctx.lineTo(bm + bl, bm);
    ctx.moveTo(w - bm - bl, bm); ctx.lineTo(w - bm, bm); ctx.lineTo(w - bm, bm + bl);
    ctx.moveTo(bm, h - bm - bl); ctx.lineTo(bm, h - bm); ctx.lineTo(bm + bl, h - bm);
    ctx.moveTo(w - bm - bl, h - bm); ctx.lineTo(w - bm, h - bm); ctx.lineTo(w - bm, h - bm - bl);
    ctx.stroke();
    ctx.restore();

    // 2. 外層大氣柔光暈
    const halo = ctx.createRadialGradient(cx, cy, R * 0.85, cx, cy, R * 1.48);
    halo.addColorStop(0, p.atmo + '38');
    halo.addColorStop(0.55, p.atmo + '12');
    halo.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.arc(cx, cy, R * 1.48, 0, Math.PI * 2);
    ctx.fill();

    // 2. 立體傾斜軌道環（後半弧）
    this._drawOrbitRing(ctx, cx, cy, R * 1.32, p.grid, 0.28, true, dpr);

    // 3. 球體本體漸層填充
    const bodyGrad = ctx.createRadialGradient(cx - R * 0.32, cy - R * 0.32, R * 0.08, cx, cy, R);
    bodyGrad.addColorStop(0, p.lit);
    bodyGrad.addColorStop(0.45, p.core);
    bodyGrad.addColorStop(1, p.dark);
    ctx.fillStyle = bodyGrad;
    ctx.beginPath();
    ctx.arc(cx, cy, R, 0, Math.PI * 2);
    ctx.fill();

    // 4. 3D 經緯全像網格（背面自動淡化）
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, R, 0, Math.PI * 2);
    ctx.clip();

    // 緯線
    const lats = [-60, -30, 0, 30, 60];
    for (const deg of lats) {
      const lat = (deg * Math.PI) / 180;
      ctx.beginPath();
      let started = false;
      for (let i = 0; i <= 48; i++) {
        const lon = (i / 48) * Math.PI * 2;
        let v = latLonToVec3(lat, lon, 1.0);
        v = rotX(rotY(v, this.yaw), this.pitch);
        if (v[2] >= -0.05) {
          const pt = project(v, cx, cy, R);
          if (!started) { ctx.moveTo(pt.x, pt.y); started = true; }
          else ctx.lineTo(pt.x, pt.y);
        } else {
          started = false;
        }
      }
      ctx.strokeStyle = deg === 0 ? p.grid + '66' : p.grid + '2e';
      ctx.lineWidth = (deg === 0 ? 1.3 : 0.8) * dpr;
      ctx.stroke();
    }

    // 經線
    for (let m = 0; m < 12; m++) {
      const lon = (m / 12) * Math.PI * 2;
      ctx.beginPath();
      let started = false;
      for (let i = 0; i <= 32; i++) {
        const lat = -Math.PI * 0.5 + (i / 32) * Math.PI;
        let v = latLonToVec3(lat, lon, 1.0);
        v = rotX(rotY(v, this.yaw), this.pitch);
        if (v[2] >= -0.05) {
          const pt = project(v, cx, cy, R);
          if (!started) { ctx.moveTo(pt.x, pt.y); started = true; }
          else ctx.lineTo(pt.x, pt.y);
        } else {
          started = false;
        }
      }
      ctx.strokeStyle = p.grid + '28';
      ctx.lineWidth = 0.8 * dpr;
      ctx.stroke();
    }
    ctx.restore();

    // 球體高光邊緣環
    ctx.strokeStyle = p.grid + '88';
    ctx.lineWidth = 1.4 * dpr;
    ctx.beginPath();
    ctx.arc(cx, cy, R, 0, Math.PI * 2);
    ctx.stroke();

    // 5. 立體傾斜軌道環（前半弧）
    this._drawOrbitRing(ctx, cx, cy, R * 1.32, p.grid, 0.55, false, dpr);

    // 6. 5 階段 QD 導航線、目標信標與飛船光點
    if (this.phase !== 'idle') {
      this._drawQdOverlay(ctx, cx, cy, R, t, dpr);
    }

    // 7. 頂角狀態標籤（繁體中文）
    const fontPx = Math.max(10, Math.round(11 * dpr));
    ctx.font = `700 ${fontPx}px "Microsoft JhengHei UI", sans-serif`;
    ctx.textBaseline = 'top';
    ctx.fillStyle = p.grid;
    ctx.fillText(this.planet.name, 8 * dpr, 6 * dpr);

    const statusCol = this.phase === 'landed' || this.phase === 'approaching'
      ? '#22f59a'
      : (this.phase === 'aligning' || this.phase === 'traveling' ? '#ffb347' : '#8ea6c5');
    ctx.textAlign = 'right';
    ctx.fillStyle = statusCol;
    const badge = this.shipEtaText ? `${this.phaseZh} ｜ ${this.shipEtaText}` : this.phaseZh;
    ctx.fillText(badge, w - 8 * dpr, 6 * dpr);
    ctx.textAlign = 'left';
  }

  _drawOrbitRing(ctx, cx, cy, rMajor, color, alpha, backHalf, dpr) {
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-0.26);
    ctx.beginPath();
    if (backHalf) ctx.ellipse(0, 0, rMajor, rMajor * 0.28, 0, Math.PI, Math.PI * 2);
    else ctx.ellipse(0, 0, rMajor, rMajor * 0.28, 0, 0, Math.PI);
    ctx.strokeStyle = color;
    ctx.globalAlpha = alpha;
    ctx.lineWidth = (backHalf ? 1.0 : 1.5) * dpr;
    if (backHalf) ctx.setLineDash([4 * dpr, 4 * dpr]);
    ctx.stroke();
    ctx.restore();
  }

  _drawQdOverlay(ctx, cx, cy, R, t, dpr) {
    const target3D = rotX(rotY(latLonToVec3(this.destLatLon.lat, this.destLatLon.lon, 1.01), this.yaw), this.pitch);
    const dstPt = project(target3D, cx, cy, R);

    // 外軌道起點固定於左上象限
    const startPt = { x: cx - R * 1.42, y: cy - R * 0.72 };
    const ctrlPt = { x: cx - R * 0.78, y: cy - R * 1.15 };

    const isGreen = this.phase === 'approaching' || this.phase === 'landed';
    const routeCol = isGreen ? '#22f59a' : '#ffb347';

    // 繪製底層導航虛線弧
    const steps = 40;
    const bez = (u) => {
      const a = 1 - u;
      return {
        x: a * a * startPt.x + 2 * a * u * ctrlPt.x + u * u * dstPt.x,
        y: a * a * startPt.y + 2 * a * u * ctrlPt.y + u * u * dstPt.y,
      };
    };

    ctx.save();
    ctx.beginPath();
    for (let i = 0; i <= steps; i++) {
      const pt = bez(i / steps);
      if (i === 0) ctx.moveTo(pt.x, pt.y);
      else ctx.lineTo(pt.x, pt.y);
    }
    ctx.strokeStyle = routeCol;
    ctx.globalAlpha = this.phase === 'aligning' ? 0.35 + this.routeCharge * 0.45 : 0.42;
    ctx.lineWidth = 1.6 * dpr;
    ctx.setLineDash([5 * dpr, 4 * dpr]);
    ctx.lineDashOffset = -t * 18 * dpr;
    ctx.stroke();
    ctx.restore();

    // 已飛過 / 已充能亮實線
    const activeEnd = this.phase === 'aligning' ? this.routeCharge : this.routeProgress;
    if (activeEnd > 0.02) {
      ctx.save();
      ctx.beginPath();
      const segs = Math.max(4, Math.round(steps * activeEnd));
      for (let i = 0; i <= segs; i++) {
        const pt = bez((i / segs) * activeEnd);
        if (i === 0) ctx.moveTo(pt.x, pt.y);
        else ctx.lineTo(pt.x, pt.y);
      }
      ctx.strokeStyle = routeCol;
      ctx.lineWidth = 2.6 * dpr;
      ctx.shadowColor = routeCol;
      ctx.shadowBlur = 8 * dpr;
      ctx.stroke();
      ctx.restore();
    }

    // 飛船當前位置（沿曲線切線旋轉的小飛船箭頭圖標）
    const shipU = this.phase === 'aligning' ? 0.0 : this.routeProgress;
    const shipPt = bez(shipU);
    const nextPt = bez(Math.min(1.0, shipU + 0.03));
    const prevPt = bez(Math.max(0.0, shipU - 0.03));
    const ang = Math.atan2(nextPt.y - prevPt.y, nextPt.x - prevPt.x);
    ctx.save();
    ctx.translate(shipPt.x, shipPt.y);
    ctx.rotate(ang);
    ctx.fillStyle = '#ffffff';
    ctx.shadowColor = routeCol;
    ctx.shadowBlur = 10 * dpr;
    const sz = 5.6 * dpr;
    ctx.beginPath();
    ctx.moveTo(sz * 1.35, 0);
    ctx.lineTo(-sz * 0.9, -sz * 0.72);
    ctx.lineTo(-sz * 0.45, 0);
    ctx.lineTo(-sz * 0.9, sz * 0.72);
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    // 目標落點信標脈衝圈
    const pulse = (Math.sin(t * 6.5) * 0.5 + 0.5);
    ctx.save();
    ctx.strokeStyle = routeCol;
    ctx.lineWidth = 1.6 * dpr;
    ctx.beginPath();
    ctx.arc(dstPt.x, dstPt.y, (5.5 + pulse * 6.5) * dpr, 0, Math.PI * 2);
    ctx.globalAlpha = 0.85 - pulse * 0.55;
    ctx.stroke();
    ctx.globalAlpha = 1.0;
    ctx.fillStyle = routeCol;
    ctx.beginPath();
    ctx.arc(dstPt.x, dstPt.y, 3.5 * dpr, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    // 目標繁中地名標籤
    if (this.destName) {
      const lbl = this.phase === 'landed' ? `${this.destName}（已著陸）` : this.destName;
      const fontPx = Math.max(10, Math.round(11 * dpr));
      ctx.font = `800 ${fontPx}px "Microsoft JhengHei UI", sans-serif`;
      const tw = ctx.measureText(lbl).width;
      const lx = Math.min(ctx.canvas.width - tw - 12 * dpr, Math.max(6 * dpr, dstPt.x + 10 * dpr));
      const ly = Math.max(20 * dpr, dstPt.y - 16 * dpr);
      ctx.fillStyle = 'rgba(4, 8, 18, 0.86)';
      ctx.fillRect(lx - 4 * dpr, ly - 2 * dpr, tw + 8 * dpr, fontPx + 5 * dpr);
      ctx.strokeStyle = routeCol;
      ctx.lineWidth = 1 * dpr;
      ctx.strokeRect(lx - 4 * dpr, ly - 2 * dpr, tw + 8 * dpr, fontPx + 5 * dpr);
      ctx.fillStyle = '#fff';
      ctx.textBaseline = 'top';
      ctx.fillText(lbl, lx, ly + 1 * dpr);
    }
  }
}
