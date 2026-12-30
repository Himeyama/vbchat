import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { VRMLoaderPlugin, VRMUtils } from '@pixiv/three-vrm';

const LIGHT_SCALE = 4; // scripts/build_room.py の SCALE と同じ
const SEATS = [ // 左右のソファに 2 人ずつ。yaw は机を向く向き
  { x: -0.74, z: 0.34, yaw: Math.PI / 2, color: '#e8a33d' },
  { x: -0.74, z: -0.36, yaw: Math.PI / 2, color: '#4aa3df' },
  { x: 0.74, z: 0.34, yaw: -Math.PI / 2, color: '#6fbf73' },
  { x: 0.74, z: -0.36, yaw: -Math.PI / 2, color: '#d476b0' },
];

const $ = (id) => document.getElementById(id);
const el = (tag, className, text) => Object.assign(document.createElement(tag), { className, textContent: text ?? '' });

// ---- 画面 ----
const people = new Map(); // 接続の id → 人
let ws = null, myId = null, myName = '';
const me = () => people.get(myId);

const renderer = new THREE.WebGLRenderer({ canvas: $('view'), antialias: true });
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, 1, 0.05, 40);
const target = new THREE.Vector3(0, 0.88, -0.1);
const orbit = { yaw: 0, pitch: 0.34 };

function placeCamera() {
  // 縦長の画面では離れて、4 席が入るようにする
  const d = me()?.seat === null ? 2.5 : Math.min(2.75 * Math.max(1, 1.15 / camera.aspect), 3.9);
  camera.fov = camera.aspect < 0.8 ? 62 : 45;
  camera.position.set(Math.sin(orbit.yaw) * Math.cos(orbit.pitch), Math.sin(orbit.pitch), Math.cos(orbit.yaw) * Math.cos(orbit.pitch))
    .multiplyScalar(d).add(target);
  camera.position.clamp(new THREE.Vector3(-3.6, 0.3, -4.7), new THREE.Vector3(3.6, 2.55, 3.2)); // 壁の外へ出ない
  camera.lookAt(target);
  camera.updateProjectionMatrix();
}

const target_ = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 });
const composer = new EffectComposer(renderer, target_);
composer.addPass(new RenderPass(scene, camera));
composer.addPass(new UnrealBloomPass(new THREE.Vector2(512, 512), 0.28, 0.4, 1.4));
composer.addPass(new OutputPass());

function resize() {
  const w = innerWidth, h = innerHeight, ratio = Math.min(devicePixelRatio, 1.75);
  renderer.setPixelRatio(ratio);
  renderer.setSize(w, h, false);
  composer.setPixelRatio(ratio);
  composer.setSize(w, h);
  camera.aspect = w / h;
  placeCamera();
}
addEventListener('resize', resize);
resize();

let drag = null, dragged = 0;
$('view').addEventListener('pointerdown', (e) => {
  drag = e;
  dragged = 0;
  document.activeElement?.blur(); // 入力欄を離れて、歩けるようにする
  $('view').setPointerCapture(e.pointerId);
});
$('view').addEventListener('pointerup', (e) => {
  if (drag && dragged < 8) walkTo(e);
  drag = null;
});
$('view').addEventListener('pointercancel', () => { drag = null; });
$('view').addEventListener('pointermove', (e) => {
  if (!drag) return;
  dragged += Math.hypot(e.clientX - drag.clientX, e.clientY - drag.clientY);
  orbit.yaw -= (e.clientX - drag.clientX) * 0.004;
  if (me()?.seat !== null) orbit.yaw = THREE.MathUtils.clamp(orbit.yaw, -0.5, 0.5); // 歩く間はぐるりと回せる
  orbit.pitch = THREE.MathUtils.clamp(orbit.pitch + (e.clientY - drag.clientY) * 0.003, 0.15, 0.75);
  drag = e;
  placeCamera();
});

// ---- 部屋 ----
const textures = new THREE.TextureLoader();
function photo(name, repeat, color = false) {
  const t = textures.load(`textures/${name}.jpg`);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.setScalar(repeat);
  t.anisotropy = 8;
  t.flipY = false;
  if (color) t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/** モケットの畝。色と法線を同じ形から描く（1 枚で 8 本、幅 0.28 m） */
function ribs() {
  const size = 256, color = document.createElement('canvas'), normal = document.createElement('canvas');
  color.width = color.height = normal.width = normal.height = size;
  const c = color.getContext('2d'), n = normal.getContext('2d');
  const ci = c.createImageData(size, size), ni = n.createImageData(size, size);
  let seed = 1;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const t = (x % 32) / 32, ridge = Math.sin(t * Math.PI), pile = random();
      const k = (0.55 + 0.45 * Math.sqrt(ridge)) * (0.82 + 0.36 * pile);
      const slope = -Math.cos(t * Math.PI) * 0.6 + (pile - 0.5) * 0.35;
      const i = (y * size + x) * 4, len = Math.hypot(slope, 1);
      ci.data.set([112 * k, 13 * k, 30 * k, 255], i);
      ni.data.set([127.5 + (127.5 * slope) / len, 127.5 + (random() - 0.5) * 50, 127.5 + 127.5 / len, 255], i);
    }
  }
  c.putImageData(ci, 0, 0);
  n.putImageData(ni, 0, 0);
  return [color, normal].map((canvas, i) => {
    const t = new THREE.CanvasTexture(canvas);
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.repeat.setScalar(1 / 0.28);
    t.anisotropy = 8;
    if (!i) t.colorSpace = THREE.SRGBColorSpace;
    return t;
  });
}

/** 窓の外。ぼかした庭木と空 */
function outside() {
  const canvas = Object.assign(document.createElement('canvas'), { width: 256, height: 256 });
  const c = canvas.getContext('2d');
  const sky = c.createLinearGradient(0, 0, 0, 256);
  sky.addColorStop(0, '#f4f8ff');
  sky.addColorStop(1, '#c4d2b0');
  c.fillStyle = sky;
  c.fillRect(0, 0, 256, 256);
  c.filter = 'blur(5px)';
  let seed = 5;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 420; i++) {
    const y = 256 - random() ** 1.7 * 170;
    c.fillStyle = `hsl(${80 + random() * 50} 35% ${25 + random() * 45}%)`;
    c.beginPath();
    c.arc(random() * 256, y, 6 + random() * 14, 0, 7);
    c.fill();
  }
  const t = new THREE.CanvasTexture(canvas);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/** 焼いた陰影を持つ面は、灯りと環境からは照り（反射）だけを受ける */
function bakedOnly(material) {
  material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <lights_fragment_maps>',
        THREE.ShaderChunk.lights_fragment_maps.replace('iblIrradiance += getIBLIrradiance( geometryNormal );', ''))
      .replace('#include <lights_fragment_end>', '#include <lights_fragment_end>\nreflectedLight.directDiffuse = vec3( 0.0 );');
  };
  return material;
}

function materials(lightMap) {
  const [ribColor, ribNormal] = ribs();
  const make = (options, Type = THREE.MeshStandardMaterial) =>
    bakedOnly(new Type({ lightMap, lightMapIntensity: Math.PI * LIGHT_SCALE, ...options }));
  const wood = (name, repeat, options = {}) => ({
    map: photo(`${name}_diff`, repeat, true), normalMap: photo(`${name}_nor`, repeat),
    roughnessMap: photo(`${name}_rough`, repeat), ...options,
  });
  // ニス塗り: 木の上に透明な層を重ねる
  const varnish = { clearcoat: 1, clearcoatRoughness: 0.16, envMapIntensity: 0.5, normalScale: new THREE.Vector2(0.3, 0.3) };
  const glow = (color, k) => new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(k), side: THREE.DoubleSide });
  return {
    floor: make({ ...wood('dark_wooden_planks', 0.55, { roughness: 0.45, color: '#9a8070' }) }),
    hinoki: make({ ...wood('hinoki_planks', 0.8, { roughness: 0.45, color: '#f0bc80', ...varnish }) }, THREE.MeshPhysicalMaterial),
    beam: make(wood('dark_wood', 0.8, { roughness: 0.6, color: '#8a6a58' })),
    brick: make(wood('brick_wall_13', 0.7)),
    plaster: make(wood('white_plaster_02', 0.5, { color: '#fff0d6' })),
    moquette: make({ map: ribColor, normalMap: ribNormal, roughness: 0.95, sheen: 1, sheenRoughness: 0.45,
      sheenColor: new THREE.Color('#c23a52'), envMapIntensity: 0.25 }, THREE.MeshPhysicalMaterial),
    plinth: make({ color: '#1c1815', roughness: 0.5 }),
    brass: make({ color: '#c99a45', metalness: 0.9, roughness: 0.25, envMapIntensity: 2 }),
    ceramic: make({ color: '#f1f2f0', roughness: 0.12, envMapIntensity: 0.6 }),
    coffee: make({ color: '#2a1206', roughness: 0.05 }),
    glow_shade: glow('#ffd08a', 2.2),
    glow_window: new THREE.MeshBasicMaterial({ map: outside() }),
  };
}

async function loadRoom() {
  const loader = new GLTFLoader();
  const [gltf, lightMap] = await Promise.all([loader.loadAsync('room.glb'), textures.loadAsync('textures/light.png')]);
  lightMap.flipY = false;
  lightMap.channel = 1;
  lightMap.colorSpace = THREE.SRGBColorSpace;
  const table = materials(lightMap);
  gltf.scene.traverse((o) => {
    if (o.isMesh) o.material = table[o.material.name] ?? o.material;
  });
  scene.add(gltf.scene);
}

// 吊り下げ灯。焼いた面には照りだけ、人には全体が当たる
for (const [x, y, z, power] of [[0, 1.82, -0.25, 2.2], [-2.89, 1.72, -0.15, 1], [2.89, 1.72, -0.15, 1]]) {
  const lamp = new THREE.PointLight('#ffc78a', power, 0, 2);
  lamp.position.set(x, y, z);
  scene.add(lamp);
}
const front = new THREE.DirectionalLight('#ffe6c8', 0.6);
front.position.set(0.5, 2, 3);
scene.add(front, new THREE.HemisphereLight('#ffe8cc', '#4a2a1a', 0.9));

// ---- 人 ----
const RADIUS = 0.16;
const SPEED = 1.3; // m/s
// 歩けない所 [x0, x1, z0, z1]。scripts/build_room.py の席と壁に合わせる
const BLOCKS = [
  [-1.24, 1.24, -0.92, 0.72], [-3.8, -1.97, -2.85, 0.81], [1.97, 3.8, -2.85, 0.81],
  [-1.55, -0.15, -2.72, -2.05], [0.15, 1.55, -2.72, -2.05], [-0.5, 0.5, -3.83, -3.37],
];
const free = (x, z) => x > -3.6 && x < 3.6 && z > -4.65 && z < 3.15
  && !BLOCKS.some(([a, b, c, d]) => x > a - RADIUS && x < b + RADIUS && z > c - RADIUS && z < d + RADIUS);

const avatarData = fetch('avatar.vrm').then((r) => r.arrayBuffer());
const avatarLoader = new GLTFLoader();
avatarLoader.register((parser) => new VRMLoaderPlugin(parser));

function newPerson(user) {
  const root = new THREE.Group();
  scene.add(root);
  const tag = el('div', 'tag');
  $('overlay').append(tag);
  const p = {
    id: user.id, name: user.name, seat: user.seat, x: user.x, z: user.z, yaw: user.yaw,
    root, tag, tops: [], vrm: null, sitY: 0, phase: 0, bubbles: [], head: new THREE.Vector3(user.x, 1.6, user.z),
  };
  root.position.set(p.x, 0, p.z);
  avatarData.then(async (data) => {
    const vrm = (await avatarLoader.parseAsync(data.slice(0), '')).userData.vrm;
    VRMUtils.rotateVRM0(vrm);
    if (people.get(p.id) !== p) return VRMUtils.deepDispose(vrm.scene); // 読み込む間に帰った
    p.vrm = vrm;
    root.add(vrm.scene);
    // 上着の材質と元の色を覚えて、染める
    vrm.scene.traverse((o) => {
      o.frustumCulled = false;
      for (const m of [o.material ?? []].flat()) {
        if (m.name.includes('Tops')) p.tops.push({ m, color: m.color.clone(), shade: m.shadeColorFactor?.clone() });
      }
    });
    dress(p);
    // 座ったときに、座面の上へ腰が来る高さを測る
    pose(p, true, 0);
    p.vrm.update(0);
    root.updateMatrixWorld(true);
    p.sitY = 0.57 - vrm.humanoid.getRawBoneNode('hips').getWorldPosition(new THREE.Vector3()).y;
  });
  return p;
}

function removePerson(p) {
  scene.remove(p.root);
  if (p.vrm) VRMUtils.deepDispose(p.vrm.scene);
  p.tag.remove();
  people.delete(p.id);
}

/**
 * 上着を、ランダムな淡い色にする。
 * 色は接続ごとに振られる id から決めるので、入店のたびに変わり、どの画面でも同じに見える。
 */
function dress(p) {
  let hash = 2166136261;
  for (const ch of p.id) hash = Math.imul(hash ^ ch.charCodeAt(0), 16777619) >>> 0;
  const tint = new THREE.Color().setHSL(hash / 2 ** 32, 0.65, 0.8, THREE.SRGBColorSpace);
  p.tag.style.setProperty('--c', `#${tint.getHexString()}`);
  for (const { m, color, shade } of p.tops) {
    m.color.copy(color).multiply(tint);
    if (shade) m.shadeColorFactor.copy(shade).multiply(tint);
  }
}

/** 骨の向きを決める。seated でなければ立ち姿で、stride が 0 より大きければ歩く */
function pose(p, seated, stride) {
  const { humanoid } = p.vrm;
  const s = p.vrm.meta.metaVersion === '0' ? -1 : 1; // VRM 0 は正規化した骨の X と Z が逆向き
  const turn = (name, x, y = 0, z = 0) => humanoid.getNormalizedBoneNode(name)?.rotation.set(x * s, y, z * s);
  for (const [side, k] of [['left', 1], ['right', -1]]) {
    const swing = Math.sin(p.phase) * k * stride;
    turn(`${side}UpperLeg`, seated ? -1.5 : swing * 0.45, 0, seated ? k * 0.03 : 0);
    turn(`${side}LowerLeg`, seated ? 1.45 : Math.max(0, -Math.cos(p.phase) * k) * 0.9 * stride);
    turn(`${side}UpperArm`, seated ? -0.12 : -swing * 0.3, 0, -k * 1.32);
    turn(`${side}LowerArm`, 0, -k * (seated ? 0.7 : 0.15), 0);
  }
  turn('spine', seated ? 0.04 : 0);
}

// ---- 歩く ----
const keys = new Set();
let goal = null, sent = '', sentAt = 0;
const typing = () => document.activeElement?.tagName === 'INPUT';
const WALK_KEYS = { KeyW: [0, 1], ArrowUp: [0, 1], KeyS: [0, -1], ArrowDown: [0, -1],
  KeyA: [-1, 0], ArrowLeft: [-1, 0], KeyD: [1, 0], ArrowRight: [1, 0] };

addEventListener('keydown', (e) => {
  if (typing()) {
    if (e.key === 'Escape') document.activeElement.blur();
  } else if (WALK_KEYS[e.code]) {
    keys.add(e.code);
    e.preventDefault();
  } else if (e.key === 'Enter' && ws && e.target === document.body) {
    $('text').focus();
    e.preventDefault();
  }
});
addEventListener('keyup', (e) => keys.delete(e.code));
addEventListener('blur', () => keys.clear());
$('text').addEventListener('focus', () => keys.clear());

/** 床を押した所へ向かう */
function walkTo(e) {
  const p = me();
  if (!p || p.seat !== null) return;
  const ray = new THREE.Raycaster();
  ray.setFromCamera(new THREE.Vector2((e.clientX / innerWidth) * 2 - 1, 1 - (e.clientY / innerHeight) * 2), camera);
  goal = ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), new THREE.Vector3());
}

function steer(p, dt) {
  let dx = 0, dz = 0;
  for (const code of keys) {
    const [right, ahead] = WALK_KEYS[code];
    dx += right * Math.cos(orbit.yaw) - ahead * Math.sin(orbit.yaw);
    dz += -right * Math.sin(orbit.yaw) - ahead * Math.cos(orbit.yaw);
  }
  let step = SPEED * dt;
  if (dx || dz) goal = null;
  else if (goal) {
    dx = goal.x - p.x;
    dz = goal.z - p.z;
    step = Math.min(step, Math.hypot(dx, dz));
    if (step < 0.01) goal = null;
  }
  const length = Math.hypot(dx, dz);
  if (length < 1e-3) return;
  const x = p.x + (dx / length) * step, z = p.z + (dz / length) * step;
  // 当たったら、壁に沿って滑る
  if (free(x, z)) { p.x = x; p.z = z; }
  else if (free(x, p.z)) p.x = x;
  else if (free(p.x, z)) p.z = z;
  else goal = null;
  p.yaw = Math.atan2(dx, dz);
}

function report(p, now) {
  const state = [p.x.toFixed(2), p.z.toFixed(2), p.yaw.toFixed(2)].join();
  if (state === sent || now - sentAt < 100) return;
  if (send({ type: 'move', x: p.x, z: p.z, yaw: p.yaw })) { sent = state; sentAt = now; }
}

function animate(p, dt, t) {
  if (!p.vrm) return;
  const seated = p.seat !== null;
  let moved = 0;
  if (seated) {
    const seat = SEATS[p.seat];
    p.root.position.set(seat.x, 0, seat.z);
    p.root.rotation.y = seat.yaw;
    p.vrm.scene.position.y = p.sitY;
  } else {
    // ほかの人は、届いた位置へなめらかに寄せる
    const at = p.root.position;
    const gap = Math.hypot(p.x - at.x, p.z - at.z);
    const k = p.id === myId || gap > 1.5 ? 1 : Math.min(1, dt * 10);
    moved = gap > 1.5 ? 0 : gap * k;
    at.set(at.x + (p.x - at.x) * k, 0, at.z + (p.z - at.z) * k);
    p.root.rotation.y += Math.atan2(Math.sin(p.yaw - p.root.rotation.y), Math.cos(p.yaw - p.root.rotation.y)) * Math.min(1, dt * 12);
    p.vrm.scene.position.y = 0;
  }
  p.phase += moved * 4.8;
  const stride = Math.min(1, moved / Math.max(dt, 1e-3) / SPEED);
  p.stride = THREE.MathUtils.lerp(p.stride ?? 0, stride, Math.min(1, dt * 10));
  pose(p, seated, p.stride);
  // 息づかいとまばたき
  const chest = p.vrm.humanoid.getNormalizedBoneNode('chest');
  if (chest) chest.rotation.x = Math.sin(t * 1.6 + p.root.position.x * 3) * 0.012;
  p.vrm.expressionManager?.setValue('blink', (t + p.root.position.x * 3 + 9) % 4.2 < 0.12 ? 1 : 0);
  p.vrm.update(dt);
  p.root.updateMatrixWorld(true);
  p.vrm.humanoid.getRawBoneNode('head').getWorldPosition(p.head);
}

/** 歩いている間は、自分の後ろから追う */
function follow(dt) {
  const p = me();
  const standing = p && p.seat === null;
  const goalTarget = standing ? new THREE.Vector3(p.x, 1.35, p.z) : new THREE.Vector3(0, 0.88, -0.1);
  target.lerp(goalTarget, Math.min(1, dt * 6));
  if (!standing) orbit.yaw = THREE.MathUtils.lerp(orbit.yaw, THREE.MathUtils.clamp(Math.atan2(Math.sin(orbit.yaw), Math.cos(orbit.yaw)), -0.5, 0.5), Math.min(1, dt * 6));
  placeCamera();
}

// ---- 頭の上の名札と吹き出し ----
const seatTags = SEATS.map((seat, index) => {
  const tag = el('div', 'tag'), button = el('button', 'sit', 'ここに座る');
  button.type = 'button';
  button.onclick = () => { goal = null; send({ type: 'sit', seat: index }); };
  tag.append(button);
  $('overlay').append(tag);
  return { tag, at: new THREE.Vector3(seat.x, 1.05, seat.z) };
});

function renderTag(p) {
  p.tag.replaceChildren(...p.bubbles.map((b) => b.node), el('div', 'who', p.name + (p.id === myId ? '（あなた）' : '')));
}

function place(tag, at, lift) {
  const v = at.clone();
  v.y += lift;
  v.project(camera);
  tag.hidden = v.z > 1; // カメラの後ろ
  if (tag.hidden) return;
  const w = tag.offsetWidth, h = tag.offsetHeight;
  const x = THREE.MathUtils.clamp((v.x * 0.5 + 0.5) * innerWidth - w / 2, 4, Math.max(4, innerWidth - w - 4));
  const y = THREE.MathUtils.clamp((0.5 - v.y * 0.5) * innerHeight - h, 4, Math.max(4, innerHeight - h - 4));
  tag.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
}

function placeTags() {
  const now = Date.now();
  for (const p of people.values()) {
    if (p.bubbles[0]?.until < now) {
      p.bubbles = p.bubbles.filter((b) => b.until >= now);
      renderTag(p);
    }
    // 奥の席は、手前の札と重ならないように上げる
    place(p.tag, p.head, p.seat !== null && SEATS[p.seat].z < 0 ? 0.44 : 0.24);
  }
  const mine = me();
  seatTags.forEach(({ tag, at }, index) => {
    const taken = [...people.values()].some((p) => p.seat === index);
    if (!mine || mine.seat !== null || taken) tag.hidden = true;
    else place(tag, at, 0);
  });
}

// ---- 通信 ----
function send(message) {
  if (ws?.readyState !== WebSocket.OPEN) return false;
  ws.send(JSON.stringify(message));
  return true;
}

/**
 * **太字**・*斜体*・`コード`・# 見出し を要素にする。
 * HTML としては解釈せず、文字はすべて文字のまま入れる。
 */
function markdown(text) {
  const inline = (part) => part.split(/(`[^`]+`|\*\*.+?\*\*|\*[^*]+\*)/).filter(Boolean).map((token) => {
    if (/^`[^`]+`$/.test(token)) return el('code', '', token.slice(1, -1));
    for (const [tag, n] of [['strong', 2], ['em', 1]]) {
      const mark = '*'.repeat(n);
      if (token.length > 2 * n && token.startsWith(mark) && token.endsWith(mark)) {
        const node = el(tag);
        node.append(...inline(token.slice(n, -n)));
        return node;
      }
    }
    return document.createTextNode(token);
  });
  const heading = text.match(/^(#{1,3})\s+(.+)$/);
  const box = el('span', heading ? `h${heading[1].length}` : '');
  box.append(...inline(heading ? heading[2] : text));
  return box;
}

function addLog({ name, text }) {
  const item = el('li');
  item.append(el('b', '', `${name}: `), markdown(text));
  $('log').append(item);
  while ($('log').children.length > 100) $('log').firstChild.remove();
  $('log').scrollTop = $('log').scrollHeight;
}

function setUsers(list) {
  for (const p of [...people.values()]) if (!list.some((u) => u.id === p.id)) removePerson(p);
  for (const user of list) {
    let p = people.get(user.id);
    if (!p) people.set(user.id, (p = newPerson(user)));
    // 自分の位置は、歩いている手元の値を使う。席を立った直後だけ受け取る
    if (user.id !== myId || p.seat !== user.seat) Object.assign(p, { seat: user.seat, x: user.x, z: user.z, yaw: user.yaw });
    renderTag(p);
  }
  $('leave').hidden = me()?.seat == null;
}

const handlers = {
  hello: (m) => {
    myId = m.id;
    $('log').replaceChildren();
    m.history.forEach(addLog);
    setUsers(m.users);
    $('status').textContent = '';
    $('hint').hidden = false;
  },
  users: (m) => setUsers(m.users),
  move: (m) => {
    const p = people.get(m.id);
    if (p && m.id !== myId) Object.assign(p, { x: m.x, z: m.z, yaw: m.yaw });
  },
  say: (m) => {
    addLog(m);
    const p = people.get(m.id);
    if (!p) return;
    // 続けて話すと、吹き出しを下に足していく
    const node = el('div', 'bubble');
    node.append(markdown(m.text));
    p.bubbles.push({ node, until: Date.now() + 8000 + m.text.length * 100 });
    p.bubbles.sort((a, b) => a.until - b.until);
    p.bubbles.splice(0, p.bubbles.length - 4);
    renderTag(p);
  },
};

const room = (new URLSearchParams(location.search).get('room') ?? 'main').replace(/[^\w-]/g, '').slice(0, 32) || 'main';
let retry = 1000;

/** 入店前の画面に戻す */
function goOut(message) {
  ws = null;
  myId = null;
  setUsers([]);
  $('log').replaceChildren();
  $('panel').hidden = $('hint').hidden = true;
  $('join').hidden = false;
  $('status').textContent = message;
}

function connect() {
  const url = new URL(`api/room/${room}`, location.href);
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
  url.searchParams.set('name', myName);
  const last = me() && { seat: me().seat, x: me().x, z: me().z, yaw: me().yaw };
  ws = new WebSocket(url);
  ws.onopen = () => { retry = 1000; };
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.type === 'full' || m.type === 'kicked') {
      ws.onclose = null; // つなぎ直さない
      return goOut(m.type === 'full' ? '満員です。席が空いてから入店してください' : '満員のため、退店になりました');
    }
    handlers[m.type]?.(m);
    // つなぎ直したら、元の席か場所に戻る
    if (m.type === 'hello' && last) {
      if (last.seat !== null) send({ type: 'sit', seat: last.seat });
      else {
        Object.assign(me(), last);
        send({ type: 'move', ...last });
      }
    }
  };
  ws.onclose = () => {
    $('status').textContent = '接続が切れました。つなぎ直しています…';
    setTimeout(connect, retry);
    retry = Math.min(retry * 2, 15000);
  };
}

$('name').value = localStorage.getItem('vbchat.name') ?? '';
$('join').onsubmit = (e) => {
  e.preventDefault();
  myName = $('name').value.trim();
  if (!myName || $('join').hidden) return;
  localStorage.setItem('vbchat.name', myName);
  $('join').hidden = true;
  $('panel').hidden = false;
  $('status').textContent = '';
  connect();
};
$('say').onsubmit = (e) => {
  e.preventDefault();
  const text = $('text').value.trim();
  if (text && send({ type: 'say', text })) $('text').value = '';
  $('text').focus();
};
$('leave').onclick = () => send({ type: 'stand' });

// ---- 始める ----
$('join').hidden = true;
await Promise.all([loadRoom(), avatarData]);
// テーブルや金具に映り込む景色を、部屋そのものから作る
await new Promise((done) => {
  THREE.DefaultLoadingManager.onLoad = done;
  setTimeout(done, 4000);
});
const pmrem = new THREE.PMREMGenerator(renderer);
scene.position.y = -1.2; // 映り込みは、机の上の高さから見る
scene.updateMatrixWorld(true);
scene.environment = pmrem.fromScene(scene, 0, 0.1, 20).texture;
scene.position.y = 0;
pmrem.dispose();
$('join').hidden = false;
$('status').textContent = '';

const clock = new THREE.Clock();
renderer.setAnimationLoop(() => {
  const dt = Math.min(clock.getDelta(), 0.1), t = clock.elapsedTime;
  const mine = me();
  if (mine && mine.seat === null) {
    steer(mine, dt);
    report(mine, performance.now());
  }
  for (const p of people.values()) animate(p, dt, t);
  follow(dt);
  composer.render();
  placeTags();
});
