/* zeus_stage3d.js — 大舞台高畫質 GLB 全像渲染器（HUD 俯視擺動 + 原廠曲面護盾片 + 全艦隊按需切換 + 30FPS 節流） */
import * as THREE from 'three';
import { GLTFLoader } from '/vendor/loaders/GLTFLoader.js';

const loader = new GLTFLoader();
const HUD_YAW = 0.0;
const HUD_PITCH = 0.54;
const HUD_DIST = 2.15;

function disposeObject(obj, skipMats = null) {
  if (!obj) return;
  obj.traverse((ch) => {
    if (ch.geometry) ch.geometry.dispose();
    if (ch.material) {
      const mats = Array.isArray(ch.material) ? ch.material : [ch.material];
      mats.forEach((m) => {
        if (!skipMats || !skipMats.has(m)) m.dispose();
      });
    }
  });
}

class ZeusStage3D {
  constructor() {
    this.host = null;
    this.renderer = null;
    this.scene = null;
    this.camera = null;
    this.root = null;
    this.shipPivot = null;
    this.shipContainer = null;
    this.shieldRoot = null;
    this.warpGroup = null;
    this.holoMat = null;
    this.edgeMats = [];
    this.edgeLines = [];
    this.radarRings = [];
    this.warpLines = [];

    this.loadedKey = '';
    this.pendingRequestKey = '';
    this.lastShipClass = '';

    this.hudFollowMode = true;
    this.yaw = HUD_YAW;
    this.pitch = HUD_PITCH;
    this.velYaw = 0;
    this.velPitch = 0;
    this.camDist = HUD_DIST;
    this.lastInteractAt = 0;
    this.dragging = false;

    this.edgesVisible = true;
    this.paused = false;
    this.hitFlash = 0;
    this.lastShieldSum = null;
    this.lastHeading = null;
    this.lastSpeed = null;
    this.targetBank = 0;
    this.targetPitch = 0;
    this.targetYawSlip = 0;
    this.curBank = 0;
    this.curPitch = 0;
    this.curYawSlip = 0;
    this.shakeAmp = 0;
    this.inQuantum = false;
    this.faceMode = 4;
    this.faceValues = [1, 1, 1, 1];
    this.faceHitTimers = [0, 0, 0, 0];
    this.testHitUntil = 0;
    this.testWarp = false;

    this.palette = {
      accent: new THREE.Color('#38bdf8'),
      accent2: new THREE.Color('#67e8f9'),
      warn: new THREE.Color('#f59e0b'),
      danger: new THREE.Color('#ef4444'),
    };
  }

  syncTheme() {
    try {
      const cs = getComputedStyle(document.body);
      this.palette.accent.set(cs.getPropertyValue('--accent').trim() || '#38bdf8');
      this.palette.accent2.set(cs.getPropertyValue('--accent2').trim() || '#67e8f9');
      this.palette.warn.set(cs.getPropertyValue('--warn').trim() || '#f59e0b');
      this.palette.danger.set(cs.getPropertyValue('--danger').trim() || '#ef4444');
    } catch {}
    if (this.holoMat) {
      this.holoMat.uniforms.uColor1.value.copy(this.palette.accent);
      this.holoMat.uniforms.uColor2.value.copy(this.palette.accent2);
      this.holoMat.uniforms.uDanger.value.copy(this.palette.danger);
    }
    this.edgeMats.forEach((m) => m.color.copy(this.palette.accent2));
    this.radarRings.forEach((r, idx) => r.mat.color.copy(idx % 2 === 0 ? this.palette.accent : this.palette.accent2));
    this.warpLines.forEach((w) => w.mat.color.copy(this.palette.accent2));
  }

  makeHoloMaterial() {
    return new THREE.ShaderMaterial({
      uniforms: {
        uColor1: { value: this.palette.accent.clone() },
        uColor2: { value: this.palette.accent2.clone() },
        uDanger: { value: this.palette.danger.clone() },
        uTime: { value: 0 },
        uHitFlash: { value: 0 },
      },
      vertexShader: `
        varying vec3 vNormalView;
        varying vec3 vViewDir;
        varying vec3 vLocalPos;
        void main() {
          vLocalPos = position;
          vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
          vNormalView = normalize(normalMatrix * normal);
          vViewDir = normalize(-mvPos.xyz);
          gl_Position = projectionMatrix * mvPos;
        }
      `,
      fragmentShader: `
        uniform vec3 uColor1;
        uniform vec3 uColor2;
        uniform vec3 uDanger;
        uniform float uTime;
        uniform float uHitFlash;
        varying vec3 vNormalView;
        varying vec3 vViewDir;
        varying vec3 vLocalPos;

        void main() {
          float ndotv = clamp(abs(dot(normalize(vNormalView), normalize(vViewDir))), 0.0, 1.0);
          float fresnel = pow(1.0 - ndotv, 2.35);
          float rimCore = pow(1.0 - ndotv, 5.0);
          float scanBand = 0.5 + 0.5 * sin(vLocalPos.z * 0.45 - uTime * 2.2);

          vec3 col = mix(uColor1, uColor2, fresnel * 0.78 + rimCore * 0.22);
          col = mix(col, uDanger, clamp(uHitFlash, 0.0, 1.0));

          float alpha = 0.10 + fresnel * 0.82 + rimCore * 0.30 + scanBand * 0.05;
          gl_FragColor = vec4(col, clamp(alpha, 0.05, 0.96));
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.DoubleSide,
    });
  }

  makeShieldPlateMaterial() {
    return new THREE.ShaderMaterial({
      uniforms: {
        uColor: { value: this.palette.accent2.clone() },
        uOpacity: { value: 0.45 },
        uFlash: { value: 0.0 },
        uLevel: { value: 1.0 },
      },
      vertexShader: `
        varying vec2 vUv;
        varying vec3 vNormalView;
        varying vec3 vViewDir;
        void main() {
          vUv = uv;
          vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
          vNormalView = normalize(normalMatrix * normal);
          vViewDir = normalize(-mvPos.xyz);
          gl_Position = projectionMatrix * mvPos;
        }
      `,
      fragmentShader: `
        uniform vec3 uColor;
        uniform float uOpacity;
        uniform float uFlash;
        uniform float uLevel;
        varying vec2 vUv;
        varying vec3 vNormalView;
        varying vec3 vViewDir;

        void main() {
          float lv = clamp(uLevel, 0.0, 1.0);
          float halfW = mix(0.10, 0.50, lv);
          float halfH = mix(0.20, 0.50, lv);
          float lx = (vUv.x - (0.5 - halfW)) / max(0.001, halfW * 2.0);
          float ly = (vUv.y - (0.5 - halfH)) / max(0.001, halfH * 2.0);
          if (lx < 0.0 || lx > 1.0 || ly < 0.0 || ly > 1.0) discard;

          // 柔和邊框發光 + 上下弧面漸層淡出（完全無蜘蛛網線框）
          float rimX = smoothstep(0.0, 0.11, lx) * smoothstep(1.0, 0.89, lx);
          float rimY = smoothstep(0.0, 0.15, ly) * smoothstep(1.0, 0.85, ly);
          float edgeGlow = (1.0 - rimX * rimY);
          float ndotv = clamp(abs(dot(normalize(vNormalView), normalize(vViewDir))), 0.0, 1.0);
          float fresnel = pow(1.0 - ndotv, 1.5);

          float alpha = uOpacity * (0.16 + edgeGlow * 0.65 + fresnel * 0.35 + uFlash * 0.55);
          vec3 col = uColor * (1.0 + edgeGlow * 0.55 + uFlash * 0.8);
          gl_FragColor = vec4(col, clamp(alpha, 0.03, 0.88));
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.DoubleSide,
    });
  }

  init(hostEl) {
    if (!hostEl) return;
    this.host = hostEl;
    this.syncTheme();

    this.renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setClearColor(0x000000, 0);
    hostEl.appendChild(this.renderer.domElement);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(34, 1, 0.05, 50);
    this.camera.position.set(0, 0.32, this.camDist);
    this.camera.lookAt(0, 0, 0);

    this.root = new THREE.Group();
    this.scene.add(this.root);

    this.shipPivot = new THREE.Group();
    this.root.add(this.shipPivot);

    this.shipContainer = new THREE.Group();
    this.shipPivot.add(this.shipContainer);

    this.holoMat = this.makeHoloMaterial();
    // 已移除 3D 底座圓環，讓飛船全像作為純粹無邊框大尺寸背景圖層
    this.buildShieldPlates();
    this.buildWarpField();
    this.bindControls(hostEl);

    if (window.ResizeObserver) {
      new ResizeObserver(() => this.resize()).observe(hostEl);
    }
    this.resize();
    this.loadGlbUrl('/models/ships/rsi_zeus_es.glb?v=3');
    this.startLoop();
  }

  buildRadarBase() {
    const addRing = (rIn, rOut, segs, opacity, y = -0.36) => {
      const mat = new THREE.MeshBasicMaterial({
        color: this.palette.accent.clone(),
        transparent: true,
        opacity,
        side: THREE.DoubleSide,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const mesh = new THREE.Mesh(new THREE.RingGeometry(rIn, rOut, segs), mat);
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.y = y;
      this.scene.add(mesh);
      this.radarRings.push({ mesh, mat });
    };
    addRing(1.06, 1.075, 72, 0.44, -0.36);
    addRing(0.76, 0.772, 48, 0.24, -0.36);

    const tickPts = [];
    for (let i = 0; i < 36; i++) {
      const a = (i / 36) * Math.PI * 2;
      const r0 = i % 3 === 0 ? 0.98 : 1.02;
      tickPts.push(new THREE.Vector3(Math.cos(a) * r0, -0.36, Math.sin(a) * r0));
      tickPts.push(new THREE.Vector3(Math.cos(a) * 1.06, -0.36, Math.sin(a) * 1.06));
    }
    const tickMat = new THREE.LineBasicMaterial({
      color: this.palette.accent2.clone(),
      transparent: true,
      opacity: 0.38,
      blending: THREE.AdditiveBlending,
    });
    this.scene.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(tickPts), tickMat));
    this.radarRings.push({ mesh: null, mat: tickMat });
  }

  buildShieldPlates() {
    this.shieldRoot = new THREE.Group();
    this.root.add(this.shieldRoot);

    const makePlate = (thetaStart, thetaLen, rTop = 1.08, rBot = 1.02, h = 0.42) => {
      const geo = new THREE.CylinderGeometry(rTop, rBot, h, 24, 1, true, thetaStart, thetaLen);
      const mat = this.makeShieldPlateMaterial();
      const mesh = new THREE.Mesh(geo, mat);
      this.shieldRoot.add(mesh);
      return { mesh, mat };
    };

    // 1 面：光滑無網格的 Fresnel 氣泡能量罩
    const bubbleGeo = new THREE.SphereGeometry(1.08, 32, 20);
    const bubbleMat = new THREE.ShaderMaterial({
      uniforms: {
        uColor: { value: this.palette.accent2.clone() },
        uOpacity: { value: 0.40 },
        uFlash: { value: 0.0 },
      },
      vertexShader: `
        varying vec3 vN;
        varying vec3 vV;
        void main() {
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          vN = normalize(normalMatrix * normal);
          vV = normalize(-mv.xyz);
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        uniform vec3 uColor;
        uniform float uOpacity;
        uniform float uFlash;
        varying vec3 vN;
        varying vec3 vV;
        void main() {
          float f = pow(1.0 - clamp(abs(dot(normalize(vN), normalize(vV))), 0.0, 1.0), 2.8);
          float a = uOpacity * (f * 0.9 + uFlash * 0.4);
          gl_FragColor = vec4(uColor, clamp(a, 0.0, 0.85));
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.DoubleSide,
    });
    const bubbleMesh = new THREE.Mesh(bubbleGeo, bubbleMat);
    this.shieldRoot.add(bubbleMesh);
    this.bubbleShield = { mesh: bubbleMesh, mat: bubbleMat };

    // CylinderGeometry theta=0 朝 +Z（機尾）, PI 朝 -Z（機鼻）, PI*1.5 朝 -X（左）, PI*0.5 朝 +X（右）
    const arc4 = Math.PI * 0.38;
    this.quadShields = [
      makePlate(Math.PI - arc4 * 0.5, arc4),        // Front (-Z)
      makePlate(0 - arc4 * 0.5, arc4),              // Back (+Z)
      makePlate(Math.PI * 1.5 - arc4 * 0.5, arc4),  // Left (-X)
      makePlate(Math.PI * 0.5 - arc4 * 0.5, arc4),  // Right (+X)
    ];

    const arc2 = Math.PI * 0.82;
    this.biShields = [
      makePlate(Math.PI - arc2 * 0.5, arc2),
      makePlate(0 - arc2 * 0.5, arc2),
    ];
  }

  buildWarpField() {
    this.warpGroup = new THREE.Group();
    for (let i = 0; i < 64; i++) {
      const a = Math.random() * Math.PI * 2;
      const r = 0.65 + Math.random() * 1.15;
      const z = -3.0 + Math.random() * 6.0;
      const pts = [
        new THREE.Vector3(Math.cos(a) * r, Math.sin(a) * r * 0.55, z),
        new THREE.Vector3(Math.cos(a) * r, Math.sin(a) * r * 0.55, z - 0.52),
      ];
      const mat = new THREE.LineBasicMaterial({
        color: this.palette.accent2.clone(),
        transparent: true,
        opacity: 0.72,
        blending: THREE.AdditiveBlending,
      });
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), mat);
      this.warpGroup.add(line);
      this.warpLines.push({ line, mat, speed: 0.14 + Math.random() * 0.18 });
    }
    this.warpGroup.visible = false;
    this.scene.add(this.warpGroup);
  }

  async ensureShipModel(className) {
    const key = String(className || 'RSI_Zeus_ES').trim();
    if (!key || this.pendingRequestKey === key) return;
    this.pendingRequestKey = key;
    try {
      const resp = await fetch(`/api/ship-model/${encodeURIComponent(key)}`);
      if (resp.ok) {
        const data = await resp.json();
        if (data && data.url) this.loadGlbUrl(data.url);
      }
    } catch {}
  }

  loadGlbUrl(url) {
    if (this.loadedKey === url) return;
    this.loadedKey = url;

    loader.load(
      url,
      (gltf) => {
        while (this.shipContainer.children.length) {
          const old = this.shipContainer.children[0];
          this.shipContainer.remove(old);
          disposeObject(old, new Set([this.holoMat]));
        }
        this.edgeMats = [];
        this.edgeLines = [];

        const model = gltf.scene;
        const box = new THREE.Box3().setFromObject(model);
        const size = new THREE.Vector3();
        const center = new THREE.Vector3();
        box.getSize(size);
        box.getCenter(center);
        const maxDim = Math.max(size.x, size.y, size.z, 0.001);
        const normScale = 1.62 / maxDim;

        model.traverse((obj) => {
          if (!obj.isMesh || !obj.geometry) return;
          const geo = obj.geometry;

          const occluderMat = new THREE.MeshBasicMaterial({
            color: 0x030a14,
            transparent: true,
            opacity: 0.88,
            polygonOffset: true,
            polygonOffsetFactor: 2,
            polygonOffsetUnits: 2,
          });
          const occMesh = new THREE.Mesh(geo, occluderMat);
          occMesh.position.copy(obj.position);
          occMesh.rotation.copy(obj.rotation);
          occMesh.scale.copy(obj.scale);

          const holoMesh = new THREE.Mesh(geo, this.holoMat);
          holoMesh.position.copy(obj.position);
          holoMesh.rotation.copy(obj.rotation);
          holoMesh.scale.copy(obj.scale);

          const triCount = geo.index ? geo.index.count / 3 : geo.attributes.position.count / 3;
          const edgeAngle = triCount > 80000 ? 45 : triCount > 35000 ? 36 : 28;
          const edgesGeo = new THREE.EdgesGeometry(geo, edgeAngle);
          const edgeMat = new THREE.LineBasicMaterial({
            color: this.palette.accent2.clone(),
            transparent: true,
            opacity: 0.42,
            blending: THREE.AdditiveBlending,
            depthWrite: false,
          });
          const lines = new THREE.LineSegments(edgesGeo, edgeMat);
          lines.visible = this.edgesVisible;
          holoMesh.add(lines);
          this.edgeMats.push(edgeMat);
          this.edgeLines.push(lines);

          const group = new THREE.Group();
          group.add(occMesh);
          group.add(holoMesh);
          group.scale.setScalar(normScale);
          group.position.set(-center.x * normScale, -center.y * normScale, -center.z * normScale);
          this.shipContainer.add(group);
        });
      },
      undefined,
      (err) => console.error('GLB 載入失敗:', err)
    );
  }

  bindControls(hostEl) {
    let lx = 0;
    let ly = 0;
    hostEl.addEventListener('pointerdown', (e) => {
      this.dragging = true;
      lx = e.clientX;
      ly = e.clientY;
      this.velYaw = 0;
      this.velPitch = 0;
      this.lastInteractAt = performance.now();
      try { hostEl.setPointerCapture(e.pointerId); } catch {}
    });
    hostEl.addEventListener('pointermove', (e) => {
      if (!this.dragging) return;
      const dx = e.clientX - lx;
      const dy = e.clientY - ly;
      lx = e.clientX;
      ly = e.clientY;
      this.yaw += dx * 0.0085;
      this.pitch = Math.max(-0.45, Math.min(1.05, this.pitch + dy * 0.0065));
      this.velYaw = dx * 0.002;
      this.velPitch = dy * 0.0015;
      this.lastInteractAt = performance.now();
    });
    const end = (e) => {
      if (!this.dragging) return;
      this.dragging = false;
      this.lastInteractAt = performance.now();
      try { hostEl.releasePointerCapture(e.pointerId); } catch {}
    };
    hostEl.addEventListener('pointerup', end);
    hostEl.addEventListener('pointercancel', end);
    hostEl.addEventListener('wheel', (e) => {
      e.preventDefault();
      this.camDist = Math.max(1.35, Math.min(3.8, this.camDist + e.deltaY * 0.0015));
    }, { passive: false });
    hostEl.addEventListener('dblclick', () => this.resetView());
  }

  resetView() {
    this.yaw = HUD_YAW;
    this.pitch = HUD_PITCH;
    this.camDist = HUD_DIST;
    this.velYaw = 0;
    this.velPitch = 0;
    this.lastInteractAt = 0;
  }

  setHudFollowMode(flag) {
    this.hudFollowMode = !!flag;
    if (this.hudFollowMode) this.resetView();
  }

  setEdgesVisible(flag) {
    this.edgesVisible = !!flag;
    this.edgeLines.forEach((l) => { l.visible = this.edgesVisible; });
  }

  setPaused(flag) {
    this.paused = !!flag;
  }

  triggerTestHit() {
    this.hitFlash = 1.0;
    this.testHitUntil = performance.now() + 2600;
    this.faceHitTimers[0] = 1.0;
    this.shakeAmp = 0.04;
  }

  setTestWarp(flag) {
    this.testWarp = !!flag;
  }

  updateFromVehicle(v, ffb = null) {
    if (!v) {
      this.inQuantum = this.testWarp;
      return;
    }
    if (v.class_name) {
      if (this.lastShipClass && this.lastShipClass !== v.class_name) {
        this.lastShieldSum = null;
        this.faceValues = [];
      }
      this.lastShipClass = v.class_name;
      this.ensureShipModel(v.class_name);
    }

    const inst = v.flight && v.flight.instruments;
    if (inst) {
      if (this.lastHeading != null && typeof inst.heading === 'number') {
        let dh = inst.heading - this.lastHeading;
        if (dh > 180) dh -= 360;
        if (dh < -180) dh += 360;
        this.targetBank = Math.max(-0.42, Math.min(0.42, -dh * 0.065));
        this.targetYawSlip = Math.max(-0.18, Math.min(0.18, -dh * 0.025));
      }
      this.lastHeading = inst.heading;

      const vspdPitch = (inst.vertical_speed || 0) * 0.0045;
      let accelPitch = 0;
      if (this.lastSpeed != null && typeof inst.speed_mps === 'number') {
        accelPitch = Math.max(-0.10, Math.min(0.10, (inst.speed_mps - this.lastSpeed) * 0.004));
      }
      this.lastSpeed = inst.speed_mps;
      this.targetPitch = Math.max(-0.30, Math.min(0.30, vspdPitch + accelPitch));
    }

    if (ffb && ffb.gunfire > 0.1) {
      this.shakeAmp = Math.max(this.shakeAmp, ffb.gunfire * 0.022);
    }

    const qt = v.quantum_travel;
    this.inQuantum = this.testWarp || !!(qt && qt.state_code === 4) || !!(inst && inst.speed_mps >= 100000);

    const shieldsPowered = !(v.power && v.power.shield_generators === false);
    const isNavMode = !!(v.master_mode && v.master_mode.mode_code !== 2);
    const ann = v.annunciators;
    const officialHit = !!(ann && ann.hit && ann.hit !== 'off' && ann.hit !== 'nominal');
    const allowDropHit = (!this.inQuantum && !isNavMode && shieldsPowered) || officialHit;

    const sh = v.shields;
    if (sh) {
      const rawFaces = Array.isArray(sh.faces) && sh.faces.length
        ? sh.faces
        : [sh.front, sh.back, sh.left, sh.right].filter((x) => x != null);
      let mappedFaces;
      if (rawFaces.length >= 4) {
        mappedFaces = [rawFaces[0], rawFaces[1], rawFaces[2], rawFaces[3]];
      } else if (rawFaces.length === 2) {
        mappedFaces = [rawFaces[0], rawFaces[1], sh.level, sh.level];
      } else {
        const single = rawFaces.length === 1 ? rawFaces[0] : sh.level;
        mappedFaces = [single, single, single, single];
      }
      this.faceMode = 4;
      if (allowDropHit) {
        for (let i = 0; i < 4; i++) {
          if (mappedFaces[i] != null && this.faceValues[i] != null && mappedFaces[i] < this.faceValues[i] - 0.02) {
            this.faceHitTimers[i] = 1.0;
            this.hitFlash = 0.85;
            this.shakeAmp = 0.03;
          }
        }
      }
      this.faceValues = mappedFaces;
      const sum = this.faceValues.reduce((a, b) => a + (b || 0), 0);
      if (allowDropHit && this.lastShieldSum != null && sum < this.lastShieldSum - 0.03) {
        this.hitFlash = 1.0;
      }
      this.lastShieldSum = sum;
    }
    if (officialHit) {
      this.hitFlash = Math.max(this.hitFlash, 0.72);
    }
  }

  resize() {
    if (!this.host || !this.renderer) return;
    const w = Math.max(60, this.host.clientWidth);
    const h = Math.max(60, this.host.clientHeight);
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  startLoop() {
    let prev = performance.now();
    let lastDraw = 0;
    const step = (now) => {
      requestAnimationFrame(step);
      if (this.paused || !this.renderer || !this.renderer.domElement.isConnected) return;
      if (now - lastDraw < 32) return; // 節流至 ~30 FPS 省電降載
      lastDraw = now;

      const dt = Math.min(0.08, (now - prev) / 1000);
      prev = now;
      const t = now * 0.001;

      if (this.hudFollowMode) {
        if (!this.dragging && (now - this.lastInteractAt > 2500)) {
          // 鬆開手 2.5 秒後平滑彈回 HUD 俯視角度，不自轉
          this.yaw += (HUD_YAW - this.yaw) * 0.08;
          this.pitch += (HUD_PITCH - this.pitch) * 0.08;
        } else {
          this.yaw += this.velYaw;
          this.pitch = Math.max(-0.45, Math.min(1.05, this.pitch + this.velPitch));
        }
      } else {
        this.yaw += this.velYaw + dt * 0.24;
        this.pitch = Math.max(-0.45, Math.min(1.05, this.pitch + this.velPitch));
      }
      this.velYaw *= 0.88;
      this.velPitch *= 0.88;

      this.curBank += (this.targetBank - this.curBank) * 0.14;
      this.curPitch += (this.targetPitch - this.curPitch) * 0.14;
      this.curYawSlip += (this.targetYawSlip - this.curYawSlip) * 0.14;
      this.targetBank *= 0.92;
      this.targetYawSlip *= 0.92;

      this.shakeAmp = Math.max(0, this.shakeAmp - dt * 0.12);
      const sx = (Math.random() - 0.5) * this.shakeAmp;
      const sy = (Math.random() - 0.5) * this.shakeAmp;

      this.root.rotation.y = this.yaw;
      this.root.rotation.x = this.pitch;
      this.shipPivot.rotation.z = this.curBank;
      this.shipPivot.rotation.x = this.curPitch;
      this.shipPivot.rotation.y = this.curYawSlip;
      this.shipPivot.position.set(sx, sy + Math.sin(t * 1.8) * 0.012, 0);

      const hitActive = performance.now() < this.testHitUntil ? 0.65 : 0;
      this.hitFlash = Math.max(hitActive, this.hitFlash - dt * 1.6);
      if (this.holoMat) {
        this.holoMat.uniforms.uTime.value = t;
        this.holoMat.uniforms.uHitFlash.value = this.hitFlash;
      }

      this.camera.position.set(0, 0.28, this.camDist);
      this.camera.lookAt(0, -0.04, 0);

      const colorForRatio = (r) => {
        if (r == null) return this.palette.accent2;
        if (r < 0.25) return this.palette.danger;
        if (r < 0.60) return this.palette.warn;
        return this.palette.accent2;
      };

      this.bubbleShield.mesh.visible = false;
      this.biShields.forEach((s) => { s.mesh.visible = false; });
      this.quadShields.forEach((s) => { s.mesh.visible = false; });

      const syncPlate = (plate, ratio, idx, isBubble = false) => {
        this.faceHitTimers[idx] = Math.max(0, (this.faceHitTimers[idx] || 0) - dt * 2.4);
        const eff = performance.now() < this.testHitUntil && idx === 0 ? Math.min(ratio ?? 1, 0.18) : ratio;
        if (eff != null && eff <= 0.008) {
          plate.mesh.visible = false;
          return;
        }
        plate.mesh.visible = true;
        plate.mat.uniforms.uColor.value.copy(this.faceHitTimers[idx] > 0.2 ? this.palette.danger : colorForRatio(eff));
        plate.mat.uniforms.uFlash.value = this.faceHitTimers[idx];
        const lv = eff == null ? 1.0 : Math.max(0.02, Math.min(1.0, eff));
        if (isBubble) {
          plate.mesh.scale.setScalar(eff == null ? 1.0 : (0.76 + 0.24 * lv));
        } else if (plate.mat.uniforms.uLevel) {
          plate.mat.uniforms.uLevel.value = lv;
        }
        plate.mat.uniforms.uOpacity.value = eff == null ? 0.12 : (eff < 0.25 ? 0.24 + 0.18 * Math.sin(t * 7) : 0.18 + lv * 0.44);
      };

      for (let i = 0; i < 4; i++) syncPlate(this.quadShields[i], this.faceValues[i], i, false);

      this.warpGroup.visible = this.inQuantum;
      if (this.inQuantum) {
        this.warpLines.forEach((w) => {
          w.line.position.z += w.speed;
          if (w.line.position.z > 3.2) w.line.position.z = -3.2;
        });
      }

      this.renderer.render(this.scene, this.camera);
    };
    requestAnimationFrame(step);
  }
}

window.ZeusStage3D = new ZeusStage3D();
