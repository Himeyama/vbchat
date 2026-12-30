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
const renderer = new THREE.WebGLRenderer({ canvas: $('view'), antialias: true });
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, 1, 0.05, 40);
const target = new THREE.Vector3(0, 0.88, -0.1);
const orbit = { yaw: 0, pitch: 0.34 };

function placeCamera() {
  // 縦長の画面では離れて、4 席が入るようにする
  const d = Math.min(2.75 * Math.max(1, 1.15 / camera.aspect), 3.9);
  camera.fov = camera.aspect < 0.8 ? 62 : 45;
  camera.position.set(Math.sin(orbit.yaw) * Math.cos(orbit.pitch), Math.sin(orbit.pitch), Math.cos(orbit.yaw) * Math.cos(orbit.pitch))
    .multiplyScalar(d).add(target);
  camera.position.y = Math.min(camera.position.y, 2.55);
  camera.position.z = Math.min(camera.position.z, 3.1);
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

let drag = null;
$('view').addEventListener('pointerdown', (e) => { drag = e; $('view').setPointerCapture(e.pointerId); });
$('view').addEventListener('pointerup', () => { drag = null; });
$('view').addEventListener('pointermove', (e) => {
  if (!drag) return;
  orbit.yaw = THREE.MathUtils.clamp(orbit.yaw - (e.clientX - drag.clientX) * 0.004, -0.5, 0.5);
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
  const varnish = { clearcoat: 1, clearcoatRoughness: 0.08, envMapIntensity: 0.7 };
  // 丸太は木目を縦にする
  const upright = (options) => {
    for (const t of [options.map, options.normalMap, options.roughnessMap]) t.rotation = Math.PI / 2;
    return options;
  };
  const glow = (color, k) => new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(k), side: THREE.DoubleSide });
  return {
    floor: make({ ...wood('dark_wooden_planks', 0.55, { roughness: 0.45, color: '#9a8070' }) }),
    hinoki: make({ ...wood('hinoki_planks', 0.8, { roughness: 0.45, color: '#f0bc80', ...varnish }) }, THREE.MeshPhysicalMaterial),
    log: make(upright(wood('hinoki_planks', 0.9, { roughness: 0.5, color: '#d89a5c', ...varnish })), THREE.MeshPhysicalMaterial),
    beam: make(wood('dark_wood', 0.8, { roughness: 0.6, color: '#8a6a58' })),
    brick: make(wood('brick_wall_13', 0.7)),
    plaster: make(wood('white_plaster_02', 0.5, { color: '#fff0d6' })),
    moquette: make({ map: ribColor, normalMap: ribNormal, roughness: 0.95, sheen: 1, sheenRoughness: 0.45,
      sheenColor: new THREE.Color('#c23a52'), envMapIntensity: 0.25 }, THREE.MeshPhysicalMaterial),
    plinth: make({ color: '#1c1815', roughness: 0.5 }),
    brass: make({ color: '#c99a45', metalness: 0.9, roughness: 0.25, envMapIntensity: 2 }),
    ceramic: make({ color: '#eee8da', roughness: 0.15 }),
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
for (const [x, y, z, power] of [[0, 1.82, -0.25, 2.2], [-2.5, 1.72, -0.15, 1], [2.5, 1.72, -0.15, 1]]) {
  const lamp = new THREE.PointLight('#ffc78a', power, 0, 2);
  lamp.position.set(x, y, z);
  scene.add(lamp);
}
const front = new THREE.DirectionalLight('#ffe6c8', 0.6);
front.position.set(0.5, 2, 3);
scene.add(front, new THREE.HemisphereLight('#ffe8cc', '#4a2a1a', 0.9));

// ---- 人 ----
const people = SEATS.map((seat, index) => {
  const root = new THREE.Group();
  root.position.set(seat.x, 0, seat.z);
  root.rotation.y = seat.yaw;
  root.visible = false;
  scene.add(root);
  const tag = el('div', 'tag');
  tag.style.setProperty('--c', seat.color);
  $('overlay').append(tag);
  return { index, seat, root, tag, tops: [], vrm: null,head: new THREE.Vector3(seat.x, 1.3, seat.z), user: null, text: '', until: 0 };
});

async function loadPeople() {
  const loader = new GLTFLoader();
  loader.register((parser) => new VRMLoaderPlugin(parser));
  const data = await (await fetch('avatar.vrm')).arrayBuffer();
  await Promise.all(people.map(async (p) => {
    const gltf = await loader.parseAsync(data.slice(0), '');
    const vrm = gltf.userData.vrm;
    VRMUtils.rotateVRM0(vrm);
    p.vrm = vrm;
    p.root.add(vrm.scene);
    sit(p);
    // 上着の材質と元の色を覚えておき、座る人ごとに染め直す
    vrm.scene.traverse((o) => {
      o.frustumCulled = false;
      for (const m of [o.material ?? []].flat()) {
        if (m.name.includes('Tops')) p.tops.push({ m, color: m.color.clone(), shade: m.shadeColorFactor?.clone() });
      }
    });
    dress(p);
  }));
}

/**
 * 上着を、ランダムな淡い色にする。
 * 色は接続ごとに振られる id から決めるので、入店のたびに変わり、どの画面でも同じに見える。
 */
function dress(p) {
  if (!p.user) return;
  let hash = 2166136261;
  for (const ch of p.user.id) hash = Math.imul(hash ^ ch.charCodeAt(0), 16777619) >>> 0;
  const tint = new THREE.Color().setHSL(hash / 2 ** 32, 0.65, 0.8, THREE.SRGBColorSpace);
  p.tag.style.setProperty('--c', `#${tint.getHexString()}`);
  for (const { m, color, shade } of p.tops) {
    m.color.copy(color).multiply(tint);
    if (shade) m.shadeColorFactor.copy(shade).multiply(tint);
  }
}

/** ソファに座らせ、手を机の手前に置く */
function sit(p) {
  const { humanoid } = p.vrm;
  // VRM 0 は正規化した骨の X と Z が逆向き
  const s = p.vrm.meta.metaVersion === '0' ? -1 : 1;
  const turn = (name, x, y = 0, z = 0) => humanoid.getNormalizedBoneNode(name)?.rotation.set(x * s, y, z * s);
  for (const [side, k] of [['left', 1], ['right', -1]]) {
    turn(`${side}UpperLeg`, -1.5, 0, k * 0.03);
    turn(`${side}LowerLeg`, 1.45);
    turn(`${side}UpperArm`, -0.12, 0, -k * 1.32);
    turn(`${side}LowerArm`, 0, -k * 0.7, 0);
  }
  turn('spine', 0.04);
  p.vrm.update(0);
  p.root.updateMatrixWorld(true);
  const hips = humanoid.getRawBoneNode('hips').getWorldPosition(new THREE.Vector3());
  p.vrm.scene.position.y += 0.57 - hips.y; // 座面 0.46 m の上に腰を置く
  p.root.updateMatrixWorld(true);
  humanoid.getRawBoneNode('head').getWorldPosition(p.head);
}

// ---- 頭の上の札 ----
let ws = null, myId = null, myName = '';

function renderTag(p) {
  const mine = p.user && p.user.id === myId;
  const parts = [];
  if (p.text) parts.push(el('div', 'bubble', p.text));
  if (p.user) parts.push(el('div', 'who', p.user.name + (mine ? '（あなた）' : '')));
  if (!p.user && ws && !people.some((q) => q.user?.id === myId)) {
    const button = el('button', 'sit', 'ここに座る');
    button.type = 'button';
    button.onclick = () => send({ type: 'sit', seat: p.index });
    parts.push(button);
  }
  if (mine) {
    p.form ??= sayForm();
    parts.push(p.form);
  }
  const typing = document.activeElement === p.form?.firstChild;
  p.tag.replaceChildren(...parts);
  if (typing && mine) p.form.firstChild.focus();
}

function sayForm() {
  const form = el('form', 'say'), input = el('input'), button = el('button', '', '送る');
  input.maxLength = 140;
  input.placeholder = 'ここに入力して Enter';
  input.setAttribute('aria-label', 'メッセージ');
  input.enterKeyHint = 'send';
  form.append(input, button);
  form.onsubmit = (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (text && send({ type: 'say', text })) input.value = '';
    input.focus();
  };
  return form;
}

function placeTags() {
  const v = new THREE.Vector3(), now = Date.now();
  for (const p of people) {
    if (p.text && now > p.until) { p.text = ''; renderTag(p); }
    v.copy(p.head);
    v.y += p.seat.z < 0 ? 0.44 : 0.24; // 奥の席は、手前の札と重ならないように上げる
    v.project(camera);
    const w = p.tag.offsetWidth, h = p.tag.offsetHeight;
    const x = THREE.MathUtils.clamp((v.x * 0.5 + 0.5) * innerWidth - w / 2, 4, Math.max(4, innerWidth - w - 4));
    const y = THREE.MathUtils.clamp((0.5 - v.y * 0.5) * innerHeight - h, 4, Math.max(4, innerHeight - h - 4));
    p.tag.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
  }
}

// ---- 通信 ----
function send(message) {
  if (ws?.readyState !== WebSocket.OPEN) return false;
  ws.send(JSON.stringify(message));
  return true;
}

function addLog({ name, text }) {
  const item = el('li');
  item.append(el('b', '', `${name}: `), text);
  $('log').append(item);
  while ($('log').children.length > 100) $('log').firstChild.remove();
  $('log').scrollTop = $('log').scrollHeight;
}

function setSeats(list) {
  for (const p of people) {
    const user = list.find((u) => u.seat === p.index) ?? null;
    if (user?.id !== p.user?.id) p.text = '';
    p.user = user;
    p.root.visible = !!user;
    dress(p);
    renderTag(p);
  }
  $('leave').hidden = !list.some((u) => u.id === myId);
}

const handlers = {
  hello: (m) => {
    myId = m.id;
    $('log').replaceChildren();
    m.history.forEach(addLog);
    setSeats(m.seats);
    $('status').textContent = m.seats.length >= 4 ? '満席です。空くまで見ていられます' : '';
  },
  seats: (m) => setSeats(m.seats),
  say: (m) => {
    addLog(m);
    const p = people.find((q) => q.user?.id === m.id);
    if (!p) return;
    p.text = m.text;
    p.until = Date.now() + 8000 + m.text.length * 100;
    renderTag(p);
  },
};

const room = (new URLSearchParams(location.search).get('room') ?? 'main').replace(/[^\w-]/g, '').slice(0, 32) || 'main';
let retry = 1000;

function connect() {
  const url = new URL(`api/room/${room}`, location.href);
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
  url.searchParams.set('name', myName);
  const seat = people.find((p) => p.user && p.user.id === myId)?.index;
  ws = new WebSocket(url);
  ws.onopen = () => {
    retry = 1000;
    if (seat !== undefined) send({ type: 'sit', seat });
  };
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    handlers[m.type]?.(m);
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
  connect();
};
$('leave').onclick = () => send({ type: 'stand' });

// ---- 始める ----
await Promise.all([loadRoom(), loadPeople()]);
// テーブルや金具に映り込む景色を、部屋そのものから作る
await new Promise((done) => {
  THREE.DefaultLoadingManager.onLoad = done;
  setTimeout(done, 4000);
});
const pmrem = new THREE.PMREMGenerator(renderer);
for (const p of people) p.root.visible = false;
scene.position.y = -1.2; // 映り込みは、机の上の高さから見る
scene.updateMatrixWorld(true);
scene.environment = pmrem.fromScene(scene, 0, 0.1, 20).texture;
scene.position.y = 0;
pmrem.dispose();
setSeats(people.map((p) => p.user).filter(Boolean));
$('status').textContent = '';

const clock = new THREE.Clock();
renderer.setAnimationLoop(() => {
  const dt = Math.min(clock.getDelta(), 0.1), t = clock.elapsedTime;
  for (const p of people) {
    if (!p.root.visible || !p.vrm) continue;
    // 息づかいとまばたき
    const chest = p.vrm.humanoid.getNormalizedBoneNode('chest');
    if (chest) chest.rotation.x = Math.sin(t * 1.6 + p.index * 2) * 0.012;
    p.vrm.expressionManager?.setValue('blink', (t + p.index * 1.3) % 4.2 < 0.12 ? 1 : 0);
    p.vrm.update(dt);
  }
  composer.render();
  placeTags();
});
