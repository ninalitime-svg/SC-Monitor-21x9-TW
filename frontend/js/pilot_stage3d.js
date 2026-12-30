/* pilot_stage3d.js — 步戰人物卡 3D 裝甲全像投影引擎（自動按需疊加 Data.p4k 護甲 .glb） */
import * as THREE from 'three';
import { GLTFLoader } from '/vendor/loaders/GLTFLoader.js';

const loader = new GLTFLoader();

function smoothstep(edge0, edge1, x) {
  const t = Math.max(0, Math.min(1, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

/**
 * 載入時一次性自然站姿關節轉換（零每幀額外耗能）：
 * 依據《星際公民》male_v7 實測肩關節座標 (±0.195, 1.475, 0.015)，
 * 將原始大字 A-Pose 雙臂平滑垂放至身體兩側自然放鬆站姿，
 * 基底服、內衣與所有臂甲套用完全相同的轉換以確保毫米級貼合。
 */
function applyNaturalStandPose(geometry, slotName) {
  if (!geometry || !geometry.attributes || !geometry.attributes.position) return;
  if (slotName === 'backpack') return;
  const isArmSlot = slotName === 'base' || slotName === 'undersuit' || slotName === 'arms';

  const pos = geometry.attributes.position;
  const norm = geometry.attributes.normal;
  const shX = 0.195;
  const shY = 1.475;
  const shZ = 0.015;
  const maxAngZ = 0.80; // ~45.8 度向下收攏至兩側自然站姿
  const maxAngX = -0.22; // 輕微向髖側收回前伸前臂
  const minX = isArmSlot ? 0.168 : 0.24;

  let changed = false;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    const ax = Math.abs(x);

    // 僅對肩關節外側與手臂高度區間套用平滑權重，軀幹與下肢 100% 不變動；
    // 非手臂部位（如誤含手臂的胸甲／連身服）於 |x| > 0.24 強制套用完全相同的 100% 垂放角度，杜絕四隻手重疊
    if (ax <= minX || y <= 0.96) continue;
    const wx = isArmSlot
      ? smoothstep(0.168, 0.255, ax)
      : smoothstep(0.24, 0.30, ax);
    const wy = smoothstep(0.96, 1.14, y);
    const w = wx * wy;
    if (w <= 0.0001) continue;
    changed = true;

    const sx = x >= 0 ? 1 : -1;
    const px = sx * shX;
    const dx = x - px;
    const dy = y - shY;
    const dz = z - shZ;

    // 1. 繞肩關節 Z 軸自然下垂
    const az = -sx * maxAngZ * w;
    const cz = Math.cos(az);
    const sz = Math.sin(az);
    const x1 = dx * cz - dy * sz;
    const y1 = dx * sz + dy * cz;

    // 2. 繞肩關節 X 軸微調前臂自然貼靠大腿外側
    const axRot = maxAngX * w;
    const cx = Math.cos(axRot);
    const sxr = Math.sin(axRot);
    const y2 = y1 * cx - dz * sxr;
    const z2 = y1 * sxr + dz * cx;

    pos.setXYZ(i, px + x1, shY + y2, shZ + z2);

    if (norm) {
      const nx = norm.getX(i);
      const ny = norm.getY(i);
      const nz = norm.getZ(i);
      const nx1 = nx * cz - ny * sz;
      const ny1 = nx * sz + ny * cz;
      const ny2 = ny1 * cx - nz * sxr;
      const nz2 = ny1 * sxr + nz * cx;
      norm.setXYZ(i, nx1, ny2, nz2);
    }
  }
  if (!changed) return;
  pos.needsUpdate = true;
  if (norm) norm.needsUpdate = true;
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
}

// GPU 共用頂點變形：僅保留平時站立微幅自然呼吸（倒地時改為以腰部為中心平趴，不扭曲腿部）
const PILOT_POSE_DEFORM_GLSL = `
  vec3 deformPilotPose(vec3 p, float t, float crouch) {
    float breathEnv = (1.0 - crouch * 0.75);
    float breath = sin(t * 1.45) * breathEnv;
    float chestW = smoothstep(0.92, 1.38, p.y);
    p.y += breath * 0.011 * chestW;
    float chestBand = smoothstep(1.05, 1.32, p.y) * (1.0 - smoothstep(1.42, 1.58, p.y));
    p.z -= breath * 0.009 * chestBand * (p.z < 0.0 ? 1.0 : -0.35);
    return p;
  }
`;

function disposeObj(obj, skipMats = null) {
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

class PilotStage3D {
  constructor() {
    this.host = null;
    this.renderer = null;
    this.scene = null;
    this.camera = null;
    this.pivot = null;
    this.bodyGroup = null;
    this.baseGroup = null;
    this.armorSlots = {};
    this.armorClasses = {};
    this.slotReqId = {};
    this.holoMat = null;
    this.occMat = null;
    this.coneMat = null;
    this.ringMats = [];

    this.yaw = Math.PI - 0.26;
    this.velYaw = 0;
    this.dragging = false;
    this.paused = true;
    this.baseLoaded = false;
    this.baseCamZ = 3.64;
    this.isDowned = false;
    this.isDead = false;
    this.downedBlend = 0;

    this.palette = {
      accent: new THREE.Color('#38bdf8'),
      accent2: new THREE.Color('#67e8f9'),
    };
    this.dangerColor1 = new THREE.Color('#ff3b5c');
    this.dangerColor2 = new THREE.Color('#ff9cb0');
    this._tmpC1 = new THREE.Color();
    this._tmpC2 = new THREE.Color();
  }

  setDownedState(isDowned, isDead = false) {
    this.isDowned = !!isDowned;
    this.isDead = !!isDead;
  }

  syncTheme() {
    try {
      const cs = getComputedStyle(document.body);
      this.palette.accent.set(cs.getPropertyValue('--accent').trim() || '#38bdf8');
      this.palette.accent2.set(cs.getPropertyValue('--accent2').trim() || '#67e8f9');
    } catch {}
    if (this.holoMat) {
      this.holoMat.uniforms.uColor1.value.copy(this.palette.accent);
      this.holoMat.uniforms.uColor2.value.copy(this.palette.accent2);
    }
    if (this.coneMat) this.coneMat.uniforms.uColor.value.copy(this.palette.accent);
    this.ringMats.forEach((m, i) => m.color.copy(i % 2 === 0 ? this.palette.accent2 : this.palette.accent));
  }

  makePilotOccMat() {
    return new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uCrouch: { value: 0 },
      },
      vertexShader: `
        uniform float uTime;
        uniform float uCrouch;
        ${PILOT_POSE_DEFORM_GLSL}
        void main() {
          vec3 p = deformPilotPose(position, uTime, uCrouch);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
        }
      `,
      fragmentShader: `
        void main() {
          gl_FragColor = vec4(0.008, 0.031, 0.063, 0.78);
        }
      `,
      transparent: true,
      polygonOffset: true,
      polygonOffsetFactor: 2,
      polygonOffsetUnits: 2,
    });
  }

  makePilotHoloMat() {
    return new THREE.ShaderMaterial({
      uniforms: {
        uColor1: { value: this.palette.accent.clone() },
        uColor2: { value: this.palette.accent2.clone() },
        uTime: { value: 0 },
        uCrouch: { value: 0 },
      },
      vertexShader: `
        uniform float uTime;
        uniform float uCrouch;
        varying vec3 vN;
        varying vec3 vV;
        varying vec3 vPos;
        ${PILOT_POSE_DEFORM_GLSL}
        void main() {
          vec3 p = deformPilotPose(position, uTime, uCrouch);
          vPos = p;
          vec4 mv = modelViewMatrix * vec4(p, 1.0);
          vN = normalize(normalMatrix * normal);
          vV = normalize(-mv.xyz);
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        uniform vec3 uColor1;
        uniform vec3 uColor2;
        uniform float uTime;
        varying vec3 vN;
        varying vec3 vV;
        varying vec3 vPos;
        void main() {
          float ndv = clamp(abs(dot(normalize(vN), normalize(vV))), 0.0, 1.0);
          float fresnel = pow(1.0 - ndv, 2.2);
          float scan = 0.5 + 0.5 * sin(vPos.y * 95.0 - uTime * 3.0);
          float beam = smoothstep(0.0, 0.25, sin(vPos.y * 3.5 - uTime * 1.4));
          vec3 col = mix(uColor1, uColor2, fresnel * 0.8 + beam * 0.2);
          float alpha = 0.14 + fresnel * 0.78 + scan * 0.10;
          gl_FragColor = vec4(col, clamp(alpha, 0.06, 0.94));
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
    this.camera = new THREE.PerspectiveCamera(32, 1, 0.05, 20);
    this.camera.position.set(0, 1.05, 3.64);
    this.camera.lookAt(0, 1.03, 0);

    this.pivot = new THREE.Group();
    this.pivot.rotation.order = 'YXZ';
    this.pivot.position.set(0, 0.96, 0);
    this.scene.add(this.pivot);

    // 以腰部（y=0.96m）為旋轉支點：站立時腳底貼於 0.0，倒地時精準繞腰部平趴至中間下方
    this.bodyGroup = new THREE.Group();
    this.bodyGroup.position.set(0, -0.96, 0);
    this.pivot.add(this.bodyGroup);

    this.baseGroup = new THREE.Group();
    this.bodyGroup.add(this.baseGroup);

    this.holoMat = this.makePilotHoloMat();
    this.occMat = this.makePilotOccMat();
    // 已移除腳底圓環與光柱錐，讓 3D 人物作為純淨無框大尺寸背景圖層
    this.bindControls(hostEl);

    if (window.ResizeObserver) {
      new ResizeObserver(() => this.resize()).observe(hostEl);
    }
    this.resize();
    this.loadBaseModel();
    this.startLoop();
  }

  buildPedestalAndCone() {
    const addRing = (rIn, rOut, op, y = 0.01) => {
      const mat = new THREE.MeshBasicMaterial({
        color: this.palette.accent2.clone(),
        transparent: true,
        opacity: op,
        side: THREE.DoubleSide,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const m = new THREE.Mesh(new THREE.RingGeometry(rIn, rOut, 48), mat);
      m.rotation.x = -Math.PI / 2;
      m.position.y = y;
      this.scene.add(m);
      this.ringMats.push(mat);
    };
    addRing(0.56, 0.59, 0.65, 0.01);
    addRing(0.46, 0.475, 0.42, 0.01);
    addRing(0.32, 0.33, 0.25, 0.01);

    // 底部向上柔和投影光柱錐
    const coneGeo = new THREE.CylinderGeometry(0.48, 0.56, 1.85, 36, 1, true);
    this.coneMat = new THREE.ShaderMaterial({
      uniforms: { uColor: { value: this.palette.accent.clone() } },
      vertexShader: `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      fragmentShader: `
        uniform vec3 uColor;
        varying vec2 vUv;
        void main(){
          float fade = pow(1.0 - vUv.y, 1.9);
          gl_FragColor = vec4(uColor, fade * 0.14);
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.DoubleSide,
    });
    const cone = new THREE.Mesh(coneGeo, this.coneMat);
    cone.position.y = 0.93;
    this.scene.add(cone);
  }

  wrapHoloScene(sceneObj, slotName = 'other') {
    const grp = new THREE.Group();
    sceneObj.traverse((obj) => {
      if (!obj.isMesh || !obj.geometry) return;
      applyNaturalStandPose(obj.geometry, slotName);
      const occ = new THREE.Mesh(obj.geometry, this.occMat);
      const holo = new THREE.Mesh(obj.geometry, this.holoMat);
      grp.add(occ);
      grp.add(holo);
    });
    return grp;
  }

  loadBaseModel() {
    if (this.baseLoaded) return;
    this.baseLoaded = true;
    loader.load(
      '/models/pilot/pilot_base.glb?v=2',
      (gltf) => {
        const wrapped = this.wrapHoloScene(gltf.scene, 'base');
        this.baseGroup.add(wrapped);
      },
      undefined,
      (err) => console.warn('基礎人物模型載入失敗:', err)
    );
  }

  _clearSlot(slot) {
    if (this.armorSlots[slot]) {
      this.bodyGroup.remove(this.armorSlots[slot]);
      disposeObj(this.armorSlots[slot], new Set([this.holoMat, this.occMat]));
      delete this.armorSlots[slot];
    }
    if (slot === 'undersuit' && this.baseGroup) {
      this.baseGroup.visible = true;
    }
  }

  async syncArmor(armorObj) {
    if (!armorObj) return;
    const slots = ['undersuit', 'helmet', 'core', 'arms', 'legs', 'backpack'];
    for (const slot of slots) {
      const item = armorObj[slot];
      const cls = item && item.class_name ? item.class_name : '';
      if (this.armorClasses[slot] === cls) continue;
      this.armorClasses[slot] = cls;
      const reqId = (this.slotReqId[slot] || 0) + 1;
      this.slotReqId[slot] = reqId;

      this._clearSlot(slot);
      if (!cls) continue;

      try {
        const resp = await fetch(`/api/pilot-armor-model/${encodeURIComponent(cls)}`);
        if (!resp.ok) continue;
        const data = await resp.json();
        if (!data || !data.url || this.slotReqId[slot] !== reqId || this.armorClasses[slot] !== cls) continue;
        loader.load(
          data.url,
          (gltf) => {
            if (this.slotReqId[slot] !== reqId || this.armorClasses[slot] !== cls) {
              disposeObj(gltf.scene);
              return;
            }
            this._clearSlot(slot);
            const grp = this.wrapHoloScene(gltf.scene, slot);
            this.armorSlots[slot] = grp;
            this.bodyGroup.add(grp);
            if (slot === 'undersuit' && this.baseGroup) {
              this.baseGroup.visible = false;
            }
          },
          undefined,
          () => {}
        );
      } catch {}
    }
  }

  bindControls(hostEl) {
    let lx = 0;
    hostEl.addEventListener('pointerdown', (e) => {
      this.dragging = true;
      lx = e.clientX;
      this.velYaw = 0;
      try { hostEl.setPointerCapture(e.pointerId); } catch {}
    });
    hostEl.addEventListener('pointermove', (e) => {
      if (!this.dragging) return;
      const dx = e.clientX - lx;
      lx = e.clientX;
      this.yaw += dx * 0.011;
      this.velYaw = dx * 0.002;
    });
    const end = (e) => {
      if (!this.dragging) return;
      this.dragging = false;
      try { hostEl.releasePointerCapture(e.pointerId); } catch {}
    };
    hostEl.addEventListener('pointerup', end);
    hostEl.addEventListener('pointercancel', end);
    hostEl.addEventListener('dblclick', () => { this.yaw = Math.PI - 0.26; this.velYaw = 0; });
  }

  setPaused(flag) {
    this.paused = !!flag;
    if (!this.paused) this.resize();
  }

  resize() {
    if (!this.host || !this.renderer) return;
    const w = Math.max(60, this.host.clientWidth);
    const h = Math.max(60, this.host.clientHeight);
    this.renderer.setSize(w, h, false);
    const aspect = w / h;
    this.camera.aspect = aspect;
    // 確保完整顯示頭盔頂部至靴底（y: -0.02m ~ 2.08m），窄比例時自動拉遠避免指尖裁切
    this.baseCamZ = aspect < 0.78 ? Math.min(4.8, 3.64 * (0.78 / Math.max(0.45, aspect))) : 3.64;
    this.camera.position.set(0, 1.05, this.baseCamZ);
    this.camera.lookAt(0, 1.03, 0);
    this.camera.updateProjectionMatrix();
  }

  startLoop() {
    let lastDraw = 0;
    const step = (now) => {
      requestAnimationFrame(step);
      if (this.paused || !this.renderer || !this.renderer.domElement.isConnected) return;
      if (now - lastDraw < 32) return;
      lastDraw = now;

      const t = now * 0.001;
      const targetDown = (this.isDowned || this.isDead) ? 1 : 0;
      this.downedBlend += (targetDown - this.downedBlend) * 0.10;
      const b = this.downedBlend;

      this.yaw += this.velYaw;
      this.velYaw *= 0.90;

      // 站立維持原位微幅呼吸；倒地／陣亡時以腰部為中心平趴至畫面中間下方並轉為警示紅光
      const standYaw = this.yaw + Math.sin(t * 0.65) * 0.06;
      this.pivot.rotation.y = standYaw + (Math.PI * 0.56 - standYaw) * b;
      this.pivot.rotation.x = -1.48 * b;
      this.pivot.position.set(0, 0.96 - 0.72 * b, 0);

      this.camera.position.set(0, 1.05, this.baseCamZ);
      this.camera.lookAt(0, 1.03, 0);

      if (this.occMat) {
        this.occMat.uniforms.uTime.value = t;
        this.occMat.uniforms.uCrouch.value = b;
      }
      if (this.holoMat) {
        this.holoMat.uniforms.uTime.value = t;
        this.holoMat.uniforms.uCrouch.value = b;
        this._tmpC1.copy(this.palette.accent).lerp(this.dangerColor1, b);
        this._tmpC2.copy(this.palette.accent2).lerp(this.dangerColor2, b);
        this.holoMat.uniforms.uColor1.value.copy(this._tmpC1);
        this.holoMat.uniforms.uColor2.value.copy(this._tmpC2);
      }
      this.renderer.render(this.scene, this.camera);
    };
    requestAnimationFrame(step);
  }
}

window.PilotStage3D = new PilotStage3D();
