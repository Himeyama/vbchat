import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { clone } from 'three/addons/utils/SkeletonUtils.js';
import { VRMLoaderPlugin, VRMUtils } from '@pixiv/three-vrm';
import { Gait } from './gait.js?v=202701020041';

const LIGHT_SCALE = 4; // scripts/build_apartment.py の SCALE と同じ
// 席と歩けない所。scripts/build_apartment.py の寸法に合わせて手で書く（範囲は [x0, x1, z0, z1]）
const LAYOUT = await (await fetch('layout.json')).json();
const SEATS = LAYOUT.seats;
const $ = (id) => document.getElementById(id);
const el = (tag, className, text) => Object.assign(document.createElement(tag), { className, textContent: text ?? '' });

// ---- 画面 ----
const people = new Map(); // 接続の id → 人
let ws = null, myId = null, myName = '', entered = false;
let viewing = false, capacity = SEATS.length; // viewing は、満員で閲覧だけのとき
const me = () => people.get(myId);

const renderer = new THREE.WebGLRenderer({ canvas: $('view'), antialias: true });
renderer.toneMapping = THREE.AgXToneMapping;
renderer.toneMappingExposure = 2.1; // 陰影の絵に合わせた明るさ
renderer.localClippingEnabled = true;
const scene = new THREE.Scene();
scene.background = new THREE.Color('#d9dee3');
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 200) /* near が小さいと、遠くの重なった面がちらつく */;
const HOME = new THREE.Vector3(SEATS[0].view[0], 0.88, SEATS[0].view[1] - 0.1); // 入室前に見る席
const target = HOME.clone();
const orbit = { yaw: 0, pitch: 0.48, zoom: 1 };
// 部屋を切り取る 6 面（x, y, z の下限と上限）。数が変わるとシェーダーを作り直すので、使わない面は遠くへ置く
const cuts = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]].map((n) => new THREE.Plane(new THREE.Vector3(...n), 100));
const PITCH = [-0.45, 0.85]; // 下は目線より下から見上げる角度
const zoomBy = (k) => {
  orbit.zoom = THREE.MathUtils.clamp(orbit.zoom * k, 0.35, 1.8);
  placeCamera();
};

function placeCamera() {
  // 縦長の画面では離れて、4 席が入るようにする
  const d = (me()?.seat === null ? 2.5 : Math.min(2.75 * Math.max(1, 1.15 / camera.aspect), 3.9)) * orbit.zoom;
  camera.fov = camera.aspect < 0.8 ? 62 : 45;
  const dir = new THREE.Vector3(Math.sin(orbit.yaw) * Math.cos(orbit.pitch), Math.sin(orbit.pitch), Math.cos(orbit.yaw) * Math.cos(orbit.pitch));
  // 床の下へは回らず、距離を詰める。壁や天井の外へは出て、手前をふさぐ面を切り取って見せる
  const reach = dir.y < -1e-3 ? Math.min(d, (0.3 - target.y) / dir.y) : d;
  camera.position.copy(dir).multiplyScalar(reach).add(target);
  cutAway();
  camera.lookAt(target);
  camera.updateProjectionMatrix();
}

/** カメラと見ている所の間にある壁より手前を、描かないようにする */
function cutAway() {
  const inside = ([x0, x1, z0, z1]) => target.x > x0 && target.x < x1 && target.z > z0 && target.z < z1;
  const inToilet = inside(LAYOUT.toilet);
  const cell = inToilet ? LAYOUT.toilet : LAYOUT.room;
  const limit = { x: [cell[0], cell[1]], y: [-1, 2.25], z: [cell[2], cell[3]] }; // 残す範囲
  const from = target, to = camera.position;
  for (const [x0, x1, z0, z1] of inToilet ? [] : LAYOUT.walls) {
    // 視線が間仕切りに当たったら、当たった面から先も切る
    let enter = 0, leave = 1, face = null;
    for (const [axis, low, high] of [['x', x0, x1], ['z', z0, z1]]) {
      const run = to[axis] - from[axis];
      if (Math.abs(run) < 1e-6) {
        if (from[axis] < low || from[axis] > high) leave = -1;
        continue;
      }
      const [near, far] = [(low - from[axis]) / run, (high - from[axis]) / run].sort((a, b) => a - b);
      if (near > enter) { enter = near; face = { axis, side: run > 0 ? 1 : 0, at: run > 0 ? low : high }; }
      leave = Math.min(leave, far);
    }
    if (!face || enter >= leave) continue;
    const pick = face.side ? Math.min : Math.max;
    limit[face.axis][face.side] = pick(limit[face.axis][face.side], face.at + (face.side ? -0.02 : 0.02));
  }
  ['x', 'y', 'z'].forEach((axis, i) => {
    const [low, high] = limit[axis];
    cuts[i * 2].constant = to[axis] < low ? -low : 100;
    cuts[i * 2 + 1].constant = to[axis] > high ? high : 100;
  });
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
const fingers = new Map();
let spread = 0;
const gap = () => { const [a, b] = [...fingers.values()]; return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY); };
$('view').addEventListener('wheel', (e) => {
  e.preventDefault();
  zoomBy(Math.exp(THREE.MathUtils.clamp(e.deltaY, -200, 200) * 0.0012));
}, { passive: false });
for (const type of ['pointerup', 'pointercancel']) $('view').addEventListener(type, (e) => fingers.delete(e.pointerId));
$('view').addEventListener('pointerdown', (e) => {
  fingers.set(e.pointerId, e);
  if (fingers.size === 2) {
    spread = gap();
    drag = null;
    return;
  }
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
  if (fingers.has(e.pointerId)) fingers.set(e.pointerId, e);
  if (fingers.size === 2) {
    const now = gap();
    if (now > 0 && spread > 0) zoomBy(spread / now);
    spread = now;
    return;
  }
  if (!drag) return;
  dragged += Math.hypot(e.clientX - drag.clientX, e.clientY - drag.clientY);
  orbit.yaw -= (e.clientX - drag.clientX) * 0.004;
  turnCamera(0, 0);
  orbit.pitch = THREE.MathUtils.clamp(orbit.pitch + (e.clientY - drag.clientY) * 0.003, ...PITCH);
  drag = e;
  placeCamera();
});

function turnCamera(yaw, pitch) {
  orbit.yaw += yaw;
  if (me()?.seat != null) orbit.yaw = THREE.MathUtils.clamp(orbit.yaw, -1.2, 1.2); // 歩く間はぐるりと回せる
  orbit.pitch = THREE.MathUtils.clamp(orbit.pitch + pitch, ...PITCH);
  placeCamera();
}

// ---- 部屋 ----
const SHELL = ['wallpaper', 'ceiling', 'floor'];
const GLOSSY = ['porcelain', 'washlet', 'device', 'ac_white', 'ac_eye', 'chair_white'];

/** 陰影は焼いた絵だけで決める。人を照らす灯りは受けず、つやのある物の映り込みだけを足す */
function bakedOnly(material) {
  material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <lights_fragment_maps>', `irradiance = vec3( 0.0 );\n${
        THREE.ShaderChunk.lights_fragment_maps.replace('iblIrradiance += getIBLIrradiance( geometryNormal );', '')}`)
      .replace('#include <lights_fragment_end>',
        '#include <lights_fragment_end>\nreflectedLight.directDiffuse = vec3( 0.0 );\nreflectedLight.directSpecular = vec3( 0.0 );');
  };
}

/** 照明の乳白のカバー。下を向いた面ほど明るい */
function lampCover(geometry) {
  const normal = geometry.attributes.normal;
  const glow = new Float32Array(normal.count * 3);
  for (let i = 0; i < normal.count; i++) {
    const k = 0.75 + 2.6 * Math.max(0, -normal.getY(i)) ** 3;
    glow.set([k, k * 0.95, k * 0.87], i * 3);
  }
  geometry.setAttribute('color', new THREE.BufferAttribute(glow, 3));
  return new THREE.MeshBasicMaterial({ vertexColors: true, clippingPlanes: cuts });
}

async function loadRoom() {
  const textures = new THREE.TextureLoader();
  const [gltf, ...lightMaps] = await Promise.all([new GLTFLoader().loadAsync('apartment.glb'),
    ...['room', 'things'].map((name) => textures.loadAsync(`textures/apartment_light_${name}.webp`))]);
  for (const map of lightMaps) {
    map.flipY = false;
    map.channel = 1;
    map.colorSpace = THREE.SRGBColorSpace;
    map.anisotropy = 4;
  }
  const shiny = new Set();
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    const m = o.material;
    if (m.name.startsWith('glow_')) {
      o.material = lampCover(o.geometry);
      return;
    }
    const shell = SHELL.includes(m.name);
    m.lightMap = lightMaps[shell ? 0 : 1];
    m.lightMapIntensity = Math.PI * LIGHT_SCALE;
    m.side = shell ? THREE.FrontSide : THREE.DoubleSide;
    m.clippingPlanes = cuts;
    if (m.map) m.map.anisotropy = 8;
    bakedOnly(m);
    if (m.metalness > 0.5 || GLOSSY.includes(m.name)) shiny.add(m);
  });
  scene.add(gltf.scene);

  // つやのある物には、その場所から見た景色を映す。トイレの物はトイレの中から見る
  const planes = cuts.map((plane) => plane.constant);
  for (const plane of cuts) plane.constant = 100;
  const shot = (...at) => {
    const cube = new THREE.CubeCamera(0.05, 20, new THREE.WebGLCubeRenderTarget(256, { type: THREE.HalfFloatType }));
    cube.position.set(...at);
    cube.update(renderer, scene);
    return cube.renderTarget.texture;
  };
  const room = shot(3.2, 1.5, 1.7), toilet = shot(1.72, 1.35, 1.0);
  cuts.forEach((plane, i) => { plane.constant = planes[i]; });
  for (const m of shiny) {
    m.envMap = ['porcelain', 'washlet', 'chrome'].includes(m.name) ? toilet : room;
    m.needsUpdate = true;
  }
}

// 人だけを照らす灯り（部屋の明るさは焼いてある）
const front = new THREE.DirectionalLight('#fff0dc', 0.4);
front.position.set(1.5, 2, 2);
scene.add(front, new THREE.HemisphereLight('#fff4e6', '#8a7060', 0.42));

// ---- 人 ----
const RADIUS = 0.16;
const SPEED = 6 / 3.6; // 6 km/h（m/s）
// 歩けない所 [x0, x1, z0, z1]
const BLOCKS = LAYOUT.blocks;
const [MIN_X, MAX_X, MIN_Z, MAX_Z] = LAYOUT.bounds;
const free = (x, z) => x > MIN_X && x < MAX_X && z > MIN_Z && z < MAX_Z
  && !BLOCKS.some(([a, b, c, d]) => x > a - RADIUS && x < b + RADIUS && z > c - RADIUS && z < d + RADIUS);

const BONES = ['spine', 'chest', 'leftUpperLeg', 'leftLowerLeg', 'leftFoot', 'leftToes', 'leftUpperArm', 'leftLowerArm',
  'rightUpperLeg', 'rightLowerLeg', 'rightFoot', 'rightToes', 'rightUpperArm', 'rightLowerArm'];
const bounds = new THREE.Sphere(new THREE.Vector3(0, 0.9, 0), 1.3);

/** 見本の 1 体。骨の向きはここで作って、複製へ写す */
const template = (async () => {
  const loader = new GLTFLoader();
  loader.register((parser) => new VRMLoaderPlugin(parser));
  const vrm = (await loader.loadAsync('avatar.vrm')).userData.vrm;
  VRMUtils.rotateVRM0(vrm);
  vrm.scene.updateMatrixWorld(true);
  const raw = BONES.map((name) => vrm.humanoid.getRawBoneNode(name)).filter(Boolean);
  const at = (name) => vrm.humanoid.getRawBoneNode(name)?.getWorldPosition(new THREE.Vector3());
  const hip = at('leftUpperLeg'), knee = at('leftLowerLeg'), foot = at('leftFoot'), toes = at('leftToes');
  // 脚の寸法から、歩幅と腰の上下を決める
  const gait = new Gait({
    thigh: hip.distanceTo(knee), shin: knee.distanceTo(foot), ankle: foot.y, ball: toes ? toes.z - foot.z : 0.12, heel: 0.05,
  });
  return { vrm, names: raw.map((bone) => bone.name), raw, hips: at('hips').y, gait };
})();

function newPerson(user) {
  const root = new THREE.Group();
  scene.add(root);
  const tag = el('div', 'tag');
  $('overlay').append(tag);
  const p = {
    id: user.id, name: user.name, small: user.small, seat: user.seat, x: user.x, z: user.z, yaw: user.yaw,
    root, tag, tops: [], meshes: [], model: null, bones: [], phase: 0, bubbles: [],
    head: new THREE.Vector3(user.x, 1.6, user.z),
  };
  root.position.set(p.x, 0, p.z);
  template.then(({ vrm, names, hips }) => {
    if (people.get(p.id) !== p) return; // 読み込む間に帰った
    p.model = clone(vrm.scene);
    p.hips = hips;
    root.add(p.model);
    p.bones = names.map((name) => p.model.getObjectByName(name));
    p.headBone = p.model.getObjectByName(vrm.humanoid.getRawBoneNode('head').name);
    p.model.traverse((o) => {
      if (!o.isMesh) return;
      o.boundingSphere = bounds; // 画面の外の人は描かない
      if (o.morphTargetInfluences) p.meshes.push(o);
      const list = [o.material].flat().map((m) => {
        if (!m.name.includes('Tops')) return m;
        const own = m.clone(); // 上着の色は人ごと
        p.tops.push({ m: own, color: m.color.clone(), shade: m.shadeColorFactor?.clone() });
        return own;
      });
      o.material = Array.isArray(o.material) ? list : list[0];
    });
    dress(p);
  });
  return p;
}

function removePerson(p) {
  scene.remove(p.root);
  for (const { m } of p.tops) m.dispose();
  p.tag.remove();
  people.delete(p.id);
}

/**
 * 上着を、ランダムな淡い色にする。
 * 色は接続ごとに振られる id から決めるので、入室のたびに変わり、どの画面でも同じに見える。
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

/** 見本の骨を動かす。phase は歩きの周期（1 で 2 歩）、amount は 0（立つ）〜 1（歩く） */
function pose({ vrm, gait }, seated, phase, amount, t) {
  const { humanoid } = vrm;
  const s = vrm.meta.metaVersion === '0' ? -1 : 1; // VRM 0 は正規化した骨の X と Z が逆向き
  const turn = (name, x, y = 0, z = 0) => humanoid.getNormalizedBoneNode(name)?.rotation.set(x * s, y, z * s);
  const step = gait.at(SPEED);
  for (const [side, k, shift] of [['left', 1, 0], ['right', -1, 0.5]]) {
    const p = (phase + shift) % 1;
    const [thigh, bent, pitch] = gait.leg(p, step).map((angle) => angle * amount);
    const swing = Math.cos(p * Math.PI * 2) * amount; // 腕は、同じ側の脚と逆に振る
    turn(`${side}UpperLeg`, seated ? -1.5 : -thigh, 0, seated ? k * 0.03 : 0);
    turn(`${side}LowerLeg`, seated ? 1.45 : bent);
    turn(`${side}Foot`, seated ? 0.05 : thigh - bent - pitch); // 足の裏は、地面に合わせる
    turn(`${side}Toes`, !seated && p < gait.walk.duty ? Math.min(0, pitch) : 0); // かかとが上がっても、指は地面に残る
    turn(`${side}UpperArm`, seated ? -0.12 : 0.34 * swing, 0, -k * 1.32);
    turn(`${side}LowerArm`, 0, -k * (seated ? 0.7 : 0.18 + 0.2 * Math.max(0, -swing)), 0);
  }
  turn('spine', seated ? 0.04 : 0.05 * amount);
  turn('chest', Math.sin(t * 1.6) * 0.012); // 息づかい
  humanoid.update();
  return seated ? 0 : gait.rise(phase, step) * amount; // 腰の上下
}

// ---- 歩く ----
const keys = new Set();
let goal = null, sent = '', sentAt = 0, seen = '';
const typing = () => document.activeElement?.tagName === 'INPUT';
const WALK_KEYS = { KeyW: [0, 1], KeyS: [0, -1], KeyA: [-1, 0], KeyD: [1, 0] };
const LOOK_KEYS = { ArrowLeft: [1, 0], ArrowRight: [-1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

addEventListener('keydown', (e) => {
  if (typing()) {
    if (e.key === 'Escape') document.activeElement.blur();
  } else if (WALK_KEYS[e.code] || LOOK_KEYS[e.code]) {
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
    if (!WALK_KEYS[code]) continue;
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
  const stopped = state === seen; // 前のコマから動いていない
  seen = state;
  // 歩いている間は 2 秒に 1 回。止まったら、その場所をすぐ知らせる
  if (state === sent || now - sentAt < (stopped ? 300 : 2000)) return;
  if (send({ type: 'move', x: p.x, z: p.z, yaw: p.yaw })) { sent = state; sentAt = now; }
}

function animate(p, dt, t, sample) {
  if (!p.model) return;
  const seated = p.seat !== null;
  const scale = THREE.MathUtils.lerp(p.model.scale.x, p.small ? 0.4 : 1, Math.min(1, dt * 8)); // /min で小さくなる
  p.model.scale.setScalar(scale);
  let moved = 0;
  if (seated) {
    const seat = SEATS[p.seat];
    p.root.position.set(seat.x, 0, seat.z);
    p.root.rotation.y = seat.yaw;
    p.model.position.y = seat.height - p.hips * scale; // 座面の上に腰を置く
  } else {
    // ほかの人は、届いた位置まで歩かせる（位置は数秒おきに届く）。離れすぎたら、そこへ移す
    const at = p.root.position;
    const dx = p.x - at.x, dz = p.z - at.z, gap = Math.hypot(dx, dz);
    const jump = gap > 7;
    const k = p.id === myId || jump ? 1 : Math.min(1, (SPEED * Math.max(1, gap / 3) * dt) / Math.max(gap, 1e-6));
    moved = jump ? 0 : gap * k;
    at.set(at.x + dx * k, 0, at.z + dz * k);
    const face = p.id !== myId && gap > 0.05 ? Math.atan2(dx, dz) : p.yaw; // 歩く間は進む向き
    p.root.rotation.y += Math.atan2(Math.sin(face - p.root.rotation.y), Math.cos(face - p.root.rotation.y)) * Math.min(1, dt * 12);
    p.model.position.y = 0;
  }
  // 進んだ距離だけ周期を進めるので、接地した足は滑らない
  p.phase = (p.phase + moved / (sample.gait.at(SPEED).stride * scale)) % 1;
  const amount = Math.min(1, moved / Math.max(dt, 1e-3) / SPEED);
  p.amount = THREE.MathUtils.lerp(p.amount ?? 0, amount, Math.min(1, dt * 9));
  const rise = pose(sample, seated, p.phase, p.amount, t + p.root.position.x * 3);
  if (!seated) p.model.position.y = rise * scale;
  sample.raw.forEach((bone, i) => p.bones[i].quaternion.copy(bone.quaternion));
  // まばたき
  const blink = (t + p.root.position.x * 3 + p.root.position.z + 60) % 4.2 < 0.12;
  for (const mesh of p.meshes) {
    const index = mesh.morphTargetDictionary?.Fcl_EYE_Close;
    if (index !== undefined) mesh.morphTargetInfluences[index] = blink ? 1 : 0;
  }
  p.root.updateMatrixWorld(true);
  p.headBone.getWorldPosition(p.head);
}

/** 歩いている間は、自分の後ろから追う */
function follow(dt) {
  const p = me();
  const standing = p && p.seat === null;
  const goalTarget = standing ? new THREE.Vector3(p.x, 1.35, p.z)
    : p ? new THREE.Vector3(SEATS[p.seat].view[0], 0.95, SEATS[p.seat].view[1]) : HOME;
  target.lerp(goalTarget, Math.min(1, dt * 6));
  if (!standing) orbit.yaw = THREE.MathUtils.lerp(orbit.yaw, THREE.MathUtils.clamp(Math.atan2(Math.sin(orbit.yaw), Math.cos(orbit.yaw)), -1.2, 1.2), Math.min(1, dt * 6));
  placeCamera();
}

// ---- 頭の上の名札と吹き出し ----
const sit = el('div', 'tag'), sitButton = el('button', 'sit', '');
let nearest = 0;
sitButton.type = 'button';
sitButton.onclick = () => { goal = null; send({ type: 'sit', seat: nearest }); };
sit.append(sitButton);
sit.hidden = true; // 席の位置に置くまで出さない
$('overlay').append(sit);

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
    place(p.tag, p.head, p.seat !== null && SEATS[p.seat].far ? 0.44 : 0.24);
    if (camera.position.distanceTo(p.head) > 9) p.tag.hidden = true; // 遠くの名札は出さない
  }
  const mine = me();
  sit.hidden = true;
  if (!mine || mine.seat !== null) return;
  const taken = new Set([...people.values()].map((p) => p.seat));
  let best = Infinity;
  SEATS.forEach((seat, i) => {
    const d = Math.hypot(seat.x - mine.x, seat.z - mine.z);
    if (!taken.has(i) && d < best) { best = d; nearest = i; }
  });
  if (best === Infinity) return;
  sitButton.textContent = `${SEATS[nearest].name}に座る`;
  place(sit, new THREE.Vector3(SEATS[nearest].x, 1.05, SEATS[nearest].z), 0);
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
    p.small = user.small;
    renderTag(p);
  }
  $('leave').hidden = me()?.seat == null;
  showViewing();
}

/** 閲覧だけの間は、入力欄の代わりに知らせを出す。空きが出たら入室のボタンも出す */
function showViewing() {
  const room = people.size < capacity;
  $('say').hidden = viewing;
  $('viewing').hidden = !viewing;
  $('viewing-text').textContent = room ? '空きが出ました' : '満員のため、閲覧のみです';
  $('enter').hidden = !room;
}

let audio = null; // 入室のボタンを押したときに作る（操作なしには音を出せない）

/** 発言が届いた合図。高い音を 2 つ、短く続ける。 */
// スマホは、画面を押した処理の中で一度鳴らさないと、あとから来る音が出ない
function unlockAudio() {
  if (!audio || audio.state === 'running') return;
  audio.resume();
  const silent = new AudioBufferSourceNode(audio, { buffer: audio.createBuffer(1, 1, audio.sampleRate) });
  silent.connect(audio.destination);
  silent.start();
}
// 別のアプリから戻ると止まっていることがあるので、触れるたびに起こす
for (const type of ['pointerdown', 'touchend', 'keydown']) addEventListener(type, unlockAudio, { capture: true, passive: true });

function chime() {
  if (!audio) return;
  audio.resume();
  [880, 1318.5].forEach((hz, i) => {
    const at = audio.currentTime + i * 0.09;
    const tone = new OscillatorNode(audio, { frequency: hz });
    const gain = new GainNode(audio, { gain: 0 });
    gain.gain.setValueAtTime(0, at);
    gain.gain.linearRampToValueAtTime(0.12, at + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.001, at + 0.35);
    tone.connect(gain).connect(audio.destination);
    tone.start(at);
    tone.stop(at + 0.4);
  });
}

const handlers = {
  hello: (m) => {
    myId = m.id;
    viewing = m.viewer;
    capacity = m.capacity;
    if (!entered && !viewing) orbit.yaw = LAYOUT.spawn.yaw + Math.PI; // 背中の側から、部屋の奥を見る
    entered = !viewing;
    setUsers(m.users);
    $('status').textContent = '';
  },
  users: (m) => setUsers(m.users),
  viewing: () => { // 満員のところへ優先の人が来て、閲覧だけに回った
    viewing = true;
    entered = false;
    goal = null;
    showViewing();
  },
  blocked: () => {
    $('status').textContent = '不適切な表現が含まれるため、送れませんでした';
    setTimeout(() => { $('status').textContent = ''; }, 4000);
  },
  move: (m) => {
    const p = people.get(m.id);
    if (p && m.id !== myId) Object.assign(p, { x: m.x, z: m.z, yaw: m.yaw });
  },
  say: (m) => {
    addLog(m);
    if (m.id !== myId) chime();
    const p = people.get(m.id);
    if (!p) return;
    // 続けて話すと、吹き出しを下に足していく
    const node = el('div', 'bubble');
    node.append(markdown(m.text));
    p.bubbles.push({ node, until: Date.now() + 8000 + m.text.length * 100 });
    p.bubbles.sort((a, b) => a.until - b.until);
    p.bubbles.splice(0, p.bubbles.length - 4);
    renderTag(p);
    node.animate([
      { transform: 'translateY(14px) scale(0.2, 0)', opacity: 0 },
      { transform: 'translateY(-4px) scale(0.92, 1.18)', opacity: 1, offset: 0.55 },
      { transform: 'translateY(1px) scale(1.06, 0.94)', offset: 0.78 },
      { transform: 'none' },
    ], { duration: 420, easing: 'ease-out' });
  },
};

const room = (new URLSearchParams(location.search).get('room') ?? 'main').replace(/[^\w-]/g, '').slice(0, 32) || 'main';
let retry = 1000;

/** 入室前の画面に戻す */
function goOut(message) {
  ws = null;
  myId = null;
  entered = false;
  viewing = false;
  setUsers([]);
  $('log').replaceChildren();
  $('panel').hidden = true;
  $('join').hidden = false;
  $('status').textContent = message;
}

function connect() {
  const url = new URL(`api/room/${room}`, location.href);
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
  url.searchParams.set('name', myName);
  let last = me() && { seat: me().seat, x: me().x, z: me().z, yaw: me().yaw };
  ws = new WebSocket(url);
  ws.onopen = () => { retry = 1000; };
  ws.onmessage = (e) => {
    if (e.data === 'pong') return;
    const m = JSON.parse(e.data);
    if (m.type === 'timeout' || m.type === 'badname') {
      ws.onclose = null; // つなぎ直さない
      return goOut({ timeout: '通信が途切れたため、退室になりました', badname: 'その名前は使えません' }[m.type]);
    }
    handlers[m.type]?.(m);
    // つなぎ直したら、元の席か場所に戻る
    if (m.type === 'hello' && last && !m.viewer) {
      if (last.seat !== null) send({ type: 'sit', seat: last.seat });
      else {
        Object.assign(me(), last);
        send({ type: 'move', ...last });
      }
      last = null;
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
  audio ??= new AudioContext();
  unlockAudio();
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
$('enter').onclick = () => send({ type: 'enter' });
$('leave').onclick = () => send({ type: 'stand' });
// 生存確認。約 10 秒途絶えると、退室になる
new Worker('ping.js?v=202701020041').onmessage = () => { if (ws?.readyState === WebSocket.OPEN) ws.send('ping'); };

// ---- 始める ----
$('join').hidden = true;
const [, sample] = await Promise.all([loadRoom(), template]);
$('join').hidden = false;
$('status').textContent = '';

const clock = new THREE.Clock();
renderer.setAnimationLoop(() => {
  const dt = Math.min(clock.getDelta(), 0.1), t = clock.elapsedTime;
  const mine = me();
  for (const code of keys) {
    if (LOOK_KEYS[code]) turnCamera(LOOK_KEYS[code][0] * dt * 1.8, LOOK_KEYS[code][1] * dt * 0.8);
  }
  if (mine && mine.seat === null) {
    steer(mine, dt);
    report(mine, performance.now());
  }
  for (const p of people.values()) animate(p, dt, t, sample);
  follow(dt);
  composer.render();
  placeTags();
});
