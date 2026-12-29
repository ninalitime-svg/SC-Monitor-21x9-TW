/* waveforms.js — 統一單一迴圈 14 FPS 節流 2D Canvas 波形與心電圖引擎 */
export class WaveformEngine {
  constructor() {
    this.series = new Map();
    this.ecgHeartRate = 68;
    this.ecgPhase = 0;
    this.ecgHistory = new Float32Array(120);
    this.running = false;
    this.paused = false;
    this.lastDraw = 0;
    this.lastEcgTick = 0;
    this.rafId = 0;
  }

  registerSeries(id, canvasEl, opts = {}) {
    if (!canvasEl) return;
    const cap = opts.capacity || 80;
    this.series.set(id, {
      id,
      canvas: canvasEl,
      ctx: canvasEl.getContext('2d'),
      data: new Float32Array(cap),
      count: 0,
      cap,
      min: opts.min ?? 0,
      max: opts.max ?? 100,
      autoScale: opts.autoScale !== false,
      color: opts.color || '#00f5e1',
      fillAlpha: opts.fillAlpha ?? 0.24,
      gridLines: opts.gridLines ?? 3,
      showPeakLine: !!opts.showPeakLine,
      peakVal: 0,
      lastPush: 0,
      minIntervalMs: opts.minIntervalMs ?? 200,
    });
  }

  registerEcg(id, canvasEl, color = '#ff4769') {
    if (!canvasEl) return;
    this.series.set(id, {
      id,
      isEcg: true,
      canvas: canvasEl,
      ctx: canvasEl.getContext('2d'),
      color,
    });
  }

  registerDualOsc(id, canvasEl, opts = {}) {
    if (!canvasEl) return;
    const cap = opts.capacity || 90;
    this.series.set(id, {
      id,
      isDualOsc: true,
      canvas: canvasEl,
      ctx: canvasEl.getContext('2d'),
      dataA: new Float32Array(cap),
      dataB: new Float32Array(cap),
      count: 0,
      cap,
      minA: opts.minA ?? 0,
      maxA: opts.maxA ?? 1200,
      minB: opts.minB ?? 0,
      maxB: opts.maxB ?? 8,
      colorA: opts.colorA || '#4fd8ff',
      colorB: opts.colorB || '#ff9e38',
      lastPush: 0,
      minIntervalMs: opts.minIntervalMs ?? 120,
    });
  }

  pushDual(id, valA, valB, force = false) {
    const s = this.series.get(id);
    if (!s || !s.isDualOsc) return;
    const a = Number(valA);
    const b = Number(valB);
    if (!Number.isFinite(a) || !Number.isFinite(b)) return;
    const now = performance.now();
    if (!force && now - s.lastPush < s.minIntervalMs) return;
    s.lastPush = now;

    if (s.count < s.cap) {
      s.dataA[s.count] = a;
      s.dataB[s.count] = b;
      s.count += 1;
    } else {
      s.dataA.copyWithin(0, 1);
      s.dataB.copyWithin(0, 1);
      s.dataA[s.cap - 1] = a;
      s.dataB[s.cap - 1] = b;
    }
  }

  setColor(id, color) {
    const s = this.series.get(id);
    if (s) s.color = color;
  }

  setEcgRate(bpm) {
    const v = Number(bpm);
    if (Number.isFinite(v) && v >= 30 && v <= 220) {
      this.ecgHeartRate = v;
    }
  }

  push(id, value, force = false) {
    const s = this.series.get(id);
    if (!s || s.isEcg) return;
    const num = Number(value);
    if (!Number.isFinite(num)) return;
    const now = performance.now();
    if (!force && now - s.lastPush < s.minIntervalMs) return;
    s.lastPush = now;

    if (s.count < s.cap) {
      s.data[s.count] = num;
      s.count += 1;
    } else {
      s.data.copyWithin(0, 1);
      s.data[s.cap - 1] = num;
    }
    if (num > s.peakVal) s.peakVal = num;
  }

  seedSeries(id, values) {
    const s = this.series.get(id);
    if (!s || s.isEcg || !Array.isArray(values)) return;
    s.count = 0;
    s.peakVal = 0;
    values.forEach((v) => {
      const num = Number(v);
      if (Number.isFinite(num)) {
        if (s.count < s.cap) {
          s.data[s.count++] = num;
        } else {
          s.data.copyWithin(0, 1);
          s.data[s.cap - 1] = num;
        }
        if (num > s.peakVal) s.peakVal = num;
      }
    });
  }

  setPaused(flag) {
    this.paused = !!flag;
  }

  start() {
    if (this.running) return;
    this.running = true;
    const tick = (now) => {
      this.rafId = requestAnimationFrame(tick);
      if (this.paused || document.hidden) return;
      if (now - this.lastDraw < 70) return; // ~14 FPS 省電節流
      const dt = this.lastEcgTick ? Math.min(0.15, (now - this.lastEcgTick) / 1000) : 0.07;
      this.lastDraw = now;
      this.lastEcgTick = now;

      this._advanceEcg(dt);
      this.series.forEach((s) => {
        if (!s.canvas.isConnected || s.canvas.offsetParent === null) return;
        this._syncCanvasSize(s.canvas);
        if (s.isEcg) {
          this._drawEcg(s);
        } else if (s.isDualOsc) {
          this._drawDualOsc(s);
        } else {
          this._drawArea(s);
        }
      });
    };
    this.rafId = requestAnimationFrame(tick);
  }

  _syncCanvasSize(canvas) {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const w = Math.max(40, Math.floor(canvas.clientWidth * dpr));
    const h = Math.max(24, Math.floor(canvas.clientHeight * dpr));
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
  }

  _advanceEcg(dt) {
    const beatsPerSec = this.ecgHeartRate / 60.0;
    const steps = 2;
    for (let k = 0; k < steps; k++) {
      this.ecgPhase = (this.ecgPhase + (dt / steps) * beatsPerSec) % 1.0;
      const p = this.ecgPhase;
      let y = 0.0;
      if (p > 0.10 && p < 0.19) y = 0.16 * Math.sin(((p - 0.10) / 0.09) * Math.PI);
      else if (p > 0.28 && p < 0.31) y = -0.22;
      else if (p >= 0.31 && p < 0.34) y = 0.96;
      else if (p >= 0.34 && p < 0.37) y = -0.40;
      else if (p > 0.48 && p < 0.62) y = 0.28 * Math.sin(((p - 0.48) / 0.14) * Math.PI);
      this.ecgHistory.copyWithin(0, 1);
      this.ecgHistory[this.ecgHistory.length - 1] = y;
    }
  }

  _drawEcg(s) {
    const { ctx, canvas, color } = s;
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    // 淡背景基線
    ctx.strokeStyle = 'rgba(255,255,255,0.08)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, h * 0.56);
    ctx.lineTo(w, h * 0.56);
    ctx.stroke();

    const len = this.ecgHistory.length;
    ctx.beginPath();
    for (let i = 0; i < len; i++) {
      const x = (i / (len - 1)) * w;
      const y = h * 0.56 - this.ecgHistory[i] * (h * 0.40);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = Math.max(1.5, h * 0.042);
    ctx.lineJoin = 'round';
    ctx.shadowColor = color;
    ctx.shadowBlur = 6;
    ctx.stroke();
    ctx.shadowBlur = 0;
  }

  _drawArea(s) {
    const { ctx, canvas, data, count, color, fillAlpha, gridLines } = s;
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    // 參考格線
    if (gridLines > 0) {
      ctx.strokeStyle = 'rgba(148,163,184,0.12)';
      ctx.lineWidth = 1;
      for (let i = 1; i <= gridLines; i++) {
        const y = (h / (gridLines + 1)) * i;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
        ctx.stroke();
      }
    }
    if (count < 2) return;

    let minV = s.min;
    let maxV = s.max;
    if (s.autoScale) {
      let lo = Infinity;
      let hi = -Infinity;
      for (let i = 0; i < count; i++) {
        if (data[i] < lo) lo = data[i];
        if (data[i] > hi) hi = data[i];
      }
      const span = Math.max(1e-3, hi - lo);
      minV = Math.min(s.min, lo - span * 0.12);
      maxV = Math.max(hi + span * 0.15, minV + Math.max(1, s.max - s.min) * 0.25);
    }
    const range = Math.max(1e-3, maxV - minV);
    const padT = Math.max(6, Math.min(18, h * 0.08));
    const padB = Math.max(4, Math.min(12, h * 0.05));
    const padR = 7;
    const usableW = Math.max(10, w - padR);
    const usableH = Math.max(10, h - padT - padB);

    const toX = (i) => (i / Math.max(1, count - 1)) * usableW;
    const toY = (v) => padT + (1 - Math.max(0, Math.min(1, (v - minV) / range))) * usableH;

    // 峰值虛線
    if (s.showPeakLine && s.peakVal > 0) {
      const py = toY(Math.min(maxV, s.peakVal));
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = color + '66';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, py);
      ctx.lineTo(usableW, py);
      ctx.stroke();
      ctx.restore();
    }

    // 漸層填充
    const grad = ctx.createLinearGradient(0, padT, 0, h);
    grad.addColorStop(0, _hexToRgba(color, fillAlpha));
    grad.addColorStop(1, _hexToRgba(color, 0.01));

    ctx.beginPath();
    ctx.moveTo(toX(0), h);
    for (let i = 0; i < count; i++) {
      ctx.lineTo(toX(i), toY(data[i]));
    }
    ctx.lineTo(toX(count - 1), h);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    // 主曲線
    ctx.beginPath();
    for (let i = 0; i < count; i++) {
      const x = toX(i);
      const y = toY(data[i]);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = Math.max(1.6, Math.min(2.8, h * 0.024));
    ctx.lineJoin = 'round';
    ctx.stroke();

    // 右端亮點（限制最大半徑避免高圖表產生過大圓球）
    const lx = toX(count - 1);
    const ly = toY(data[count - 1]);
    ctx.beginPath();
    ctx.arc(lx, ly, Math.max(2.6, Math.min(5.0, h * 0.025)), 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
  }

  _drawDualOsc(s) {
    const { ctx, canvas, dataA, dataB, count, colorA, colorB } = s;
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    // 示波器精密格線
    ctx.strokeStyle = 'rgba(79, 216, 255, 0.13)';
    ctx.lineWidth = 1;
    const rows = 4;
    const cols = 8;
    for (let r = 1; r < rows; r++) {
      const y = Math.round((h / rows) * r) + 0.5;
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }
    for (let c = 1; c < cols; c++) {
      const x = Math.round((w / cols) * c) + 0.5;
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
    }
    // 中心十字參考軸
    ctx.strokeStyle = 'rgba(79, 216, 255, 0.25)';
    ctx.beginPath();
    ctx.moveTo(0, h * 0.5); ctx.lineTo(w, h * 0.5);
    ctx.stroke();

    if (count < 2) return;

    const padY = Math.max(5, h * 0.10);
    const padR = 6;
    const usableW = Math.max(10, w - padR);
    const usableH = Math.max(10, h - padY * 2);
    const toX = (i) => (i / Math.max(1, count - 1)) * usableW;

    const drawTrace = (arr, minV, maxV, color, fillAlpha) => {
      const range = Math.max(1e-3, maxV - minV);
      const toY = (v) => padY + (1 - Math.max(0, Math.min(1, (v - minV) / range))) * usableH;

      const grad = ctx.createLinearGradient(0, padY, 0, h);
      grad.addColorStop(0, _hexToRgba(color, fillAlpha));
      grad.addColorStop(1, _hexToRgba(color, 0.0));
      ctx.beginPath();
      ctx.moveTo(toX(0), h);
      for (let i = 0; i < count; i++) ctx.lineTo(toX(i), toY(arr[i]));
      ctx.lineTo(toX(count - 1), h);
      ctx.closePath();
      ctx.fillStyle = grad;
      ctx.fill();

      ctx.beginPath();
      for (let i = 0; i < count; i++) {
        const x = toX(i);
        const y = toY(arr[i]);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = Math.max(1.5, Math.min(2.4, h * 0.032));
      ctx.lineJoin = 'round';
      ctx.shadowColor = color;
      ctx.shadowBlur = 5;
      ctx.stroke();
      ctx.shadowBlur = 0;

      const lx = toX(count - 1);
      const ly = toY(arr[count - 1]);
      ctx.beginPath();
      ctx.arc(lx, ly, Math.max(2.3, Math.min(4.2, h * 0.042)), 0, Math.PI * 2);
      ctx.fillStyle = '#ffffff';
      ctx.fill();
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.5;
      ctx.stroke();
    };

    // 動態上限，讓低速飛行仍有清晰曲線起伏
    let hiA = s.maxA * 0.25;
    let hiB = s.maxB * 0.45;
    for (let i = 0; i < count; i++) {
      if (dataA[i] > hiA) hiA = dataA[i];
      if (dataB[i] > hiB) hiB = dataB[i];
    }
    drawTrace(dataA, 0, hiA * 1.18, colorA, 0.16);
    drawTrace(dataB, 0, hiB * 1.22, colorB, 0.12);
  }
}

function _hexToRgba(hex, alpha) {
  const clean = (hex || '#00f5e1').replace('#', '');
  if (clean.length !== 6) return `rgba(0, 245, 225, ${alpha})`;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}
