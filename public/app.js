import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { clone } from 'three/addons/utils/SkeletonUtils.js';
import { VRMLoaderPlugin, VRMUtils } from '@pixiv/three-vrm';
import { Gait } from './gait.js?v=202612302150';

const LIGHT_SCALE = 4; // scripts/build_room.py の SCALE と同じ
// 席と歩けない所は、scripts/build_room.py が書き出す
const LAYOUT = await (await fetch('layout.json')).json();
const SEATS = LAYOUT.seats;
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
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 200) /* near が小さいと、遠くの重なった面がちらつく */;
const HOME = new THREE.Vector3(SEATS[0].view[0], 0.88, SEATS[0].view[1] - 0.1); // 入店前に見る席
const target = HOME.clone();
const orbit = { yaw: 0, pitch: 0.48, zoom: 1 };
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
  // 壁や天井の先へは、向きを変えずに距離を詰める（詰めきれない壁際では、ガラスの少し外へ出る）
  const [x0, x1, z0, z1] = LAYOUT.bounds;
  let reach = d;
  for (const [axis, low, high] of [['x', x0, x1], ['y', 0.3, 2.6], ['z', z0, z1]]) {
    if (Math.abs(dir[axis]) > 1e-3) reach = Math.min(reach, ((dir[axis] > 0 ? high : low) - target[axis]) / dir[axis]);
  }
  camera.position.copy(dir).multiplyScalar(Math.max(reach, Math.min(d, 1.2))).add(target);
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
    ceiling: make(wood('hinoki_planks', 0.45, { roughness: 0.7, color: '#c89466' })),
    beam: make(wood('dark_wood', 0.8, { roughness: 0.6, color: '#8a6a58' })),
    brick: make(wood('brick_wall_13', 0.7)),
    plaster: make(wood('white_plaster_02', 0.5, { color: '#fff0d6' })),
    moquette: make({ map: ribColor, normalMap: ribNormal, roughness: 0.95, sheen: 1, sheenRoughness: 0.45,
      sheenColor: new THREE.Color('#c23a52'), envMapIntensity: 0.25 }, THREE.MeshPhysicalMaterial),
    plinth: make({ color: '#1c1815', roughness: 0.5 }),
    brass: make({ color: '#c99a45', metalness: 0.9, roughness: 0.25, envMapIntensity: 2 }),
    leaf: make({ color: '#4f7a2c', roughness: 0.6, side: THREE.DoubleSide }),
    ceramic: make({ color: '#f1f2f0', roughness: 0.12, envMapIntensity: 0.6 }),
    coffee: make({ color: '#2a1206', roughness: 0.05 }),
    glow_shade: glow('#ffd08a', 2.2),
  };
}

async function loadRoom() {
  const loader = new GLTFLoader();
  const [gltf, lightMap] = await Promise.all([loader.loadAsync('room.glb'), textures.loadAsync('textures/light.webp')]);
  lightMap.flipY = false;
  lightMap.channel = 1;
  lightMap.colorSpace = THREE.SRGBColorSpace;
  const table = materials(lightMap);
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    const name = o.material.name;
    if (name === 'glow_window') o.visible = false; // 焼くときの光だけに使う
    else if (name.startsWith('cup_')) cupParts.push(new THREE.Mesh(o.geometry, cupMaterials[name]));
    else o.material = table[name] ?? o.material;
  });
  gltf.scene.children.filter((o) => o.name.startsWith('cup_')).forEach((o) => o.removeFromParent());
  scene.add(gltf.scene);

  // ガラスの外は、日差しと影を焼いた日本の街（scripts/build_street.py）。遠くは空気でかすませる
  const [street, cityLight, sky, carPaint, groundLight, signPaint, logoPaint] = await Promise.all([
    new GLTFLoader().loadAsync('city.glb'), textures.loadAsync('textures/city.webp'), textures.loadAsync('textures/sky.jpg'), textures.loadAsync('textures/cars.jpg'), textures.loadAsync('textures/ground.webp'), textures.loadAsync('textures/signs.png'), textures.loadAsync('textures/logos.webp'),
  ]);
  cityLight.flipY = false;
  cityLight.channel = 0;
  cityLight.colorSpace = THREE.SRGBColorSpace;
  cityLight.anisotropy = 8;
  const baked = new THREE.MeshBasicMaterial({ map: cityLight, toneMapped: false });
  carPaint.flipY = false;
  carPaint.colorSpace = THREE.SRGBColorSpace;
  for (const t of [groundLight, signPaint, logoPaint]) {
    t.flipY = false;
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = 8;
  }
  // 車と電線の明るさは、頂点の色に焼いてある
  const painted = { ground: new THREE.MeshBasicMaterial({ map: groundLight, toneMapped: false }),
    signs: new THREE.MeshBasicMaterial({ map: signPaint, vertexColors: true, toneMapped: false, side: THREE.DoubleSide }),
    logos: new THREE.MeshBasicMaterial({ map: logoPaint, vertexColors: true, toneMapped: false }),
    cars: new THREE.MeshBasicMaterial({ map: carPaint, vertexColors: true, toneMapped: false }),
    wires: new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false }) };
  street.scene.traverse((o) => { if (o.isMesh) o.material = painted[o.name] ?? baked; });
  scene.add(street.scene);
  sky.mapping = THREE.EquirectangularReflectionMapping;
  sky.colorSpace = THREE.SRGBColorSpace;
  scene.background = sky;
  scene.fog = new THREE.Fog('#c9d8e6', 35, 170);
}

// ---- 窓ガラス ----
/** 斜めに流れる、うっすらした光の筋 */
function streaks() {
  const canvas = Object.assign(document.createElement('canvas'), { width: 512, height: 512 });
  const c = canvas.getContext('2d');
  c.fillStyle = '#000';
  c.fillRect(0, 0, 512, 512);
  for (const [at, width, light] of [[60, 70, 0.55], [150, 18, 0.8], [330, 120, 0.3], [430, 10, 0.6]]) {
    for (const shift of [-512, 0, 512]) { // くり返してもつながるように
      const g = c.createLinearGradient(at + shift, 0, at + shift + width, width * 0.5);
      g.addColorStop(0, '#0000');
      g.addColorStop(0.5, `rgba(255,255,255,${light})`);
      g.addColorStop(1, '#0000');
      c.fillStyle = g;
      c.beginPath();
      c.moveTo(at + shift, 0);
      c.lineTo(at + shift + width, 0);
      c.lineTo(at + shift + width - 256, 512);
      c.lineTo(at + shift - 256, 512);
      c.fill();
    }
  }
  const t = new THREE.CanvasTexture(canvas);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/** 店の外周に、色味・映り込み・光の筋を重ねたガラスを張る */
function addGlass() {
  const tint = new THREE.MeshBasicMaterial({ color: '#7fb3ad', transparent: true, opacity: 0.08, depthWrite: false });
  // 黒い鏡を足し合わせると、映り込みだけが乗る（斜めから見るほど強い）
  const mirror = new THREE.MeshPhysicalMaterial({ color: '#000', roughness: 0.03, ior: 2, envMapIntensity: 0.25,
    transparent: true, blending: THREE.AdditiveBlending, depthWrite: false });
  const shine = new THREE.MeshBasicMaterial({ map: streaks(), transparent: true, opacity: 0.05,
    blending: THREE.AdditiveBlending, depthWrite: false });
  // [幅, x, z, 室内を向く角度]。scripts/build_room.py の壁の位置に合わせる
  for (const [width, x, z, angle] of [[13.2, 0, -7.7, 0], [13.2, 0, 3, Math.PI], [10.7, -6.6, -2.35, Math.PI / 2], [10.7, 6.6, -2.35, -Math.PI / 2]]) {
    for (const material of [tint, mirror, shine]) {
      const geometry = new THREE.PlaneGeometry(width, 3);
      const uv = geometry.attributes.uv;
      for (let i = 0; i < uv.count; i++) uv.setX(i, (uv.getX(i) * width) / 3);
      const pane = new THREE.Mesh(geometry, material);
      pane.position.set(x, 1.5, z);
      pane.rotation.y = angle;
      scene.add(pane);
    }
  }
}

// 人のいる席に置くカップ
const cupParts = [];
const cupMaterials = {
  cup_ceramic: new THREE.MeshStandardMaterial({ color: '#d9dbd8', roughness: 0.15, envMapIntensity: 0.5 }),
  cup_coffee: new THREE.MeshStandardMaterial({ color: '#2a1206', roughness: 0.08, envMapIntensity: 0.4 }),
};
function newCup() {
  const cup = new THREE.Group();
  cup.add(...cupParts.map((part) => part.clone()));
  cup.visible = false;
  scene.add(cup);
  return cup;
}

// 吊り下げ灯。焼いた面には照りだけ、人には全体が当たる。見ている所の近くへ動かして使う
const lamps = [[0, -0.25, 2.2], [-3.4, -0.25, 1], [3.4, -0.25, 1]].map(([x, z, power]) => {
  const lamp = new THREE.PointLight('#ffc78a', power, 0, 2);
  lamp.userData.offset = new THREE.Vector3(x, 1.82, z);
  scene.add(lamp);
  return lamp;
});
const front = new THREE.DirectionalLight('#ffe6c8', 0.6);
front.position.set(0.5, 2, 3);
scene.add(front, new THREE.HemisphereLight('#ffe8cc', '#4a2a1a', 0.9));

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
    head: new THREE.Vector3(user.x, 1.6, user.z), cup: newCup(),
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
  scene.remove(p.root, p.cup);
  for (const { m } of p.tops) m.dispose();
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
  for (const lamp of lamps) lamp.position.copy(lamp.userData.offset).add(new THREE.Vector3(target.x, 0, target.z));
}

// ---- 頭の上の名札と吹き出し ----
const sit = el('div', 'tag'), sitButton = el('button', 'sit', 'ここに座る');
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
  if (best < Infinity) place(sit, new THREE.Vector3(SEATS[nearest].x, 1.05, SEATS[nearest].z), 0);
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
    p.cup.visible = p.seat !== null;
    if (p.cup.visible) {
      const seat = SEATS[p.seat];
      p.cup.position.fromArray(seat.cup);
      p.cup.rotation.y = seat.handle > 0 ? 0 : Math.PI;
    }
    renderTag(p);
  }
  $('leave').hidden = me()?.seat == null;
}

let audio = null; // 入店のボタンを押したときに作る（操作なしには音を出せない）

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
    setUsers(m.users);
    $('status').textContent = '';
  },
  users: (m) => setUsers(m.users),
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

/** 入店前の画面に戻す */
function goOut(message) {
  ws = null;
  myId = null;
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
  const last = me() && { seat: me().seat, x: me().x, z: me().z, yaw: me().yaw };
  ws = new WebSocket(url);
  ws.onopen = () => { retry = 1000; };
  ws.onmessage = (e) => {
    if (e.data === 'pong') return;
    const m = JSON.parse(e.data);
    if (m.type === 'full' || m.type === 'kicked' || m.type === 'timeout' || m.type === 'badname') {
      ws.onclose = null; // つなぎ直さない
      return goOut({ full: '満員です。席が空いてから入店してください', kicked: '満員のため、退店になりました',
        timeout: '通信が途切れたため、退店になりました', badname: 'その名前は使えません' }[m.type]);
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
$('leave').onclick = () => send({ type: 'stand' });
// 生存確認。約 10 秒途絶えると、退店になる
new Worker('ping.js?v=202612302150').onmessage = () => { if (ws?.readyState === WebSocket.OPEN) ws.send('ping'); };

// ---- 始める ----
$('join').hidden = true;
const [, sample] = await Promise.all([loadRoom(), template]);
// テーブルや金具に映り込む景色を、部屋そのものから作る
await new Promise((done) => {
  THREE.DefaultLoadingManager.onLoad = done;
  setTimeout(done, 4000);
});
const pmrem = new THREE.PMREMGenerator(renderer);
scene.position.set(-HOME.x, -1.2, -HOME.z); // 映り込みは、机の上の高さから見る
scene.updateMatrixWorld(true);
scene.environment = pmrem.fromScene(scene, 0, 0.1, 90).texture;
scene.position.set(0, 0, 0);
pmrem.dispose();
addGlass(); // 映り込みを作った後に張る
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
