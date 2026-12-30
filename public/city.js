// ガラスの外の街。店はビルの 3 階で、道をはさんで雑居ビルが並ぶ。
// 絵はすべて開いたときに描き、面の明るさは向きで決める（灯りは使わない）。
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const GROUND = -7.2; // 店の床から道まで
const FLOOR = 3.3; // 1 階ぶんの高さ
const ROOM = { x0: -6.7, x1: 6.7, z0: -7.8, z1: 3.1 }; // 店の外形

let seed = 11;
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const pick = (list) => list[Math.floor(random() * list.length)];

const NAMES = ['喫茶 こもれび', 'らーめん 一番星', '居酒屋 ほたる', 'あおば歯科', 'ひばり書房', 'カラオケ 歌丸',
  'すずらん薬局', '学習塾 青空', '焼肉 まる福', 'クリーニング 白雪', '中華 龍門', 'そば処 たかせ', '不動産 みのり', '美容室 はな'];
const SIGN_COLORS = ['#b3242c', '#1d4f91', '#1f6b45', '#f2b500', '#f6f3ea', '#2a2a30', '#d9632a'];

function canvasTexture(width, height, draw) {
  const canvas = Object.assign(document.createElement('canvas'), { width, height });
  draw(canvas.getContext('2d'), width, height);
  const t = new THREE.CanvasTexture(canvas);
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.anisotropy = 8;
  return t;
}

/** 外壁 1 区画（幅 3.2 m × 1 階ぶん） */
function facade(wall, style) {
  return canvasTexture(256, 256, (c) => {
    c.fillStyle = wall;
    c.fillRect(0, 0, 256, 256);
    if (style === 'tile') { // 小口タイルの目地
      c.fillStyle = '#0000001c';
      for (let y = 0; y < 256; y += 10) c.fillRect(0, y, 256, 1.5);
      for (let y = 0; y < 256; y += 10) for (let x = (y / 10) % 2 ? 0 : 12; x < 256; x += 24) c.fillRect(x, y, 1.5, 10);
    }
    const glass = c.createLinearGradient(0, 60, 0, 200);
    glass.addColorStop(0, '#9fb6c6');
    glass.addColorStop(1, '#46596a');
    const [x, y, w, h] = style === 'band' ? [0, 62, 256, 130] : [34, 66, 188, 128];
    c.fillStyle = '#5b6064';
    c.fillRect(x - 5, y - 5, w + 10, h + 10);
    c.fillStyle = glass;
    c.fillRect(x, y, w, h);
    c.fillStyle = '#d9d6cc99'; // 下ろしたブラインド
    c.fillRect(x, y, w, h * 0.28);
    c.fillStyle = '#5b6064';
    for (let i = 1; i < 4; i++) c.fillRect(x + (w * i) / 4 - 2, y, 4, h);
    c.fillStyle = '#ffffff55';
    c.fillRect(x - 5, y + h + 5, w + 10, 7); // 窓台
    c.fillStyle = '#0000002a';
    c.fillRect(0, 244, 256, 12); // 階の境
  });
}

/** 1 階の店先（幅 4 m） */
function shopfront(name, color) {
  return canvasTexture(512, 400, (c) => {
    c.fillStyle = '#4a4744';
    c.fillRect(0, 0, 512, 400);
    const inside = c.createLinearGradient(0, 130, 0, 390);
    inside.addColorStop(0, '#ffe2ae');
    inside.addColorStop(1, '#7a5a3a');
    c.fillStyle = inside;
    c.fillRect(20, 130, 472, 258);
    c.fillStyle = '#2f2d2b';
    for (const x of [20, 176, 336, 484]) c.fillRect(x, 130, 9, 258);
    c.fillStyle = color;
    c.fillRect(8, 20, 496, 92);
    c.fillStyle = color === '#f6f3ea' || color === '#f2b500' ? '#222' : '#fff';
    c.font = '700 52px "Yu Gothic UI", "Hiragino Sans", sans-serif';
    c.textAlign = 'center';
    c.textBaseline = 'middle';
    c.fillText(name, 256, 68, 470);
    c.fillStyle = color; // のれん
    for (let x = 180; x < 330; x += 38) c.fillRect(x, 132, 34, 64);
  });
}

/** 縦に長い袖看板 */
function blade(name, color) {
  return canvasTexture(96, 512, (c) => {
    c.fillStyle = color;
    c.fillRect(0, 0, 96, 512);
    c.strokeStyle = '#ffffffaa';
    c.lineWidth = 6;
    c.strokeRect(5, 5, 86, 502);
    c.fillStyle = color === '#f6f3ea' || color === '#f2b500' ? '#222' : '#fff';
    c.textAlign = 'center';
    c.textBaseline = 'middle';
    const letters = [...name.replace(' ', '')];
    const size = Math.min(66, 470 / letters.length);
    c.font = `700 ${size}px "Yu Gothic UI", "Hiragino Sans", sans-serif`;
    letters.forEach((ch, i) => {
      const y = 256 + (i - (letters.length - 1) / 2) * size * 1.08;
      c.save();
      c.translate(48, y);
      if (ch === 'ー') c.rotate(Math.PI / 2);
      c.fillText(ch, 0, 0);
      c.restore();
    });
  });
}

export function createCity() {
  const city = new THREE.Group();
  const batches = new Map(); // 材質ごとに形をまとめて、描く回数を減らす
  const material = (key, options) => {
    if (!batches.has(key)) {
      batches.set(key, { material: new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false, ...options }), parts: [] });
    }
    return batches.get(key);
  };
  const flat = (color) => material(color, { color });

  /** 向きで明るさを変えた形を足す。上が明るく、北と東の面は少し暗い */
  function add(batch, geometry) {
    const normal = geometry.attributes.normal;
    const colors = new Float32Array(normal.count * 3);
    for (let i = 0; i < normal.count; i++) {
      const k = normal.getY(i) > 0.7 ? 1 : normal.getY(i) < -0.7 ? 0.5 : 0.78 + 0.14 * normal.getZ(i) - 0.06 * normal.getX(i);
      colors.set([k, k, k], i * 3);
    }
    geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    batch.parts.push(geometry);
  }

  function box(batch, x, y, z, w, h, d, tile) {
    const geometry = new THREE.BoxGeometry(w, h, d);
    if (tile) { // 絵を実寸でくり返す。箱の面は +X, -X, +Y, -Y, +Z, -Z の順
      const sizes = [[d, h], [d, h], [w, d], [w, d], [w, h], [w, h]];
      const uv = geometry.attributes.uv;
      for (let i = 0; i < uv.count; i++) {
        const [u, v] = sizes[Math.floor(i / 4)];
        uv.setXY(i, uv.getX(i) * Math.max(1, Math.round(u / tile[0])), uv.getY(i) * Math.max(1, Math.round(v / tile[1])));
      }
    }
    geometry.translate(x, y, z);
    add(batch, geometry);
  }

  /** 街の側（angle の向き）を向いた 1 枚の板 */
  function panel(batch, x, y, z, w, h, angle) {
    const geometry = new THREE.PlaneGeometry(w, h);
    geometry.rotateY(angle);
    geometry.translate(x, y, z);
    add(batch, geometry);
  }

  const walls = [['#b9a58c', 'tile'], ['#8d5c48', 'tile'], ['#d8d4ca', 'plain'], ['#c9c2b2', 'band'], ['#7f8890', 'band'], ['#e6e1d3', 'tile']]
    .map(([color, style], i) => material(`wall${i}`, { map: facade(color, style) }));
  const shops = NAMES.map((name, i) => material(`shop${i}`, { map: shopfront(name, SIGN_COLORS[i % SIGN_COLORS.length]) }));
  const blades = NAMES.map((name, i) => material(`blade${i}`, { map: blade(name, SIGN_COLORS[(i + 2) % SIGN_COLORS.length]), side: THREE.DoubleSide }));

  // ---- 地面と道路。店のまわりを、歩道・車道・歩道が囲む ----
  const cx = 0, cz = (ROOM.z0 + ROOM.z1) / 2;
  const half = { x: (ROOM.x1 - ROOM.x0) / 2, z: (ROOM.z1 - ROOM.z0) / 2 };
  const PAVE = 2.6, ROAD = 8;
  const ring = (inner, width, color, y) => {
    const x = half.x + inner, z = half.z + inner;
    for (const s of [-1, 1]) {
      box(flat(color), cx, y, cz + s * (z + width / 2), 150, 0.1, width);
      box(flat(color), cx + s * (x + width / 2), y, cz, width, 0.1, z * 2);
    }
  };
  box(flat('#8f8b82'), cx, GROUND - 0.2, cz, 170, 0.2, 170);
  ring(0, PAVE, '#b4ada0', GROUND);
  ring(PAVE, ROAD, '#55565a', GROUND - 0.04);
  ring(PAVE + ROAD, PAVE, '#b4ada0', GROUND);
  const edge = { x: half.x + PAVE, z: half.z + PAVE };
  for (const s of [-1, 1]) {
    const road = { x: cx + s * (edge.x + ROAD / 2), z: cz + s * (edge.z + ROAD / 2) };
    for (let t = -40; t <= 40; t += 5) { // 中央線
      if (Math.abs(t) > edge.x + 3) box(flat('#e9e7df'), t, GROUND + 0.02, road.z, 2.6, 0.02, 0.15);
      if (Math.abs(t) > edge.z + 3) box(flat('#e9e7df'), road.x, GROUND + 0.02, cz + t, 0.15, 0.02, 2.6);
    }
    for (let i = 0; i < 9; i++) { // 横断歩道
      box(flat('#e9e7df'), -2.6 + i * 0.65, GROUND + 0.02, road.z, 0.4, 0.02, ROAD - 1);
      box(flat('#e9e7df'), road.x, GROUND + 0.02, cz - 2.6 + i * 0.65, ROAD - 1, 0.02, 0.4);
    }
    for (const t of [-1, 1]) { // ガードレール
      box(flat('#d7d9da'), t * (edge.x / 2 + 6), GROUND + 0.7, cz + s * (edge.z - 0.15), edge.x + 2, 0.18, 0.06);
      box(flat('#d7d9da'), cx + s * (edge.x - 0.15), GROUND + 0.7, cz + t * (edge.z / 2 + 3), 0.06, 0.18, edge.z - 4);
    }
  }

  // ---- 足もとの階（この店が入るビル） ----
  box(walls[0], cx, (GROUND - 0.15) / 2, cz, half.x * 2, -GROUND - 0.15, half.z * 2, [3.2, FLOOR]);

  // ---- 向かいの雑居ビル ----
  /** 道に面した 1 棟。along は道に沿う向き、face は道を向く角度 */
  function building(x, z, width, depth, along, face) {
    const floors = 3 + Math.floor(random() ** 1.5 * 6);
    const height = floors * FLOOR;
    const [w, d] = along === 'x' ? [width, depth] : [depth, width];
    const wall = pick(walls);
    box(wall, x, GROUND + height / 2, z, w, height, d, [3.2, FLOOR]);
    box(flat('#77736c'), x, GROUND + height + 0.25, z, w + 0.15, 0.5, d + 0.15); // パラペット
    box(flat('#9a9a96'), x + (random() - 0.5) * w * 0.4, GROUND + height + 1.1, z + (random() - 0.5) * d * 0.4, 1.8, 1.2, 1.6); // 屋上の室外機
    const out = { x: Math.sin(face), z: Math.cos(face) };
    const side = { x: out.z, z: -out.x };
    const front = depth / 2 + 0.03;
    const shop = Math.floor(random() * shops.length);
    panel(shops[shop], x + out.x * front, GROUND + 1.6, z + out.z * front, width - 0.3, 3.1, face);
    box(flat(SIGN_COLORS[shop % SIGN_COLORS.length]), x + out.x * (front + 0.4), GROUND + 2.95, z + out.z * (front + 0.4),
      along === 'x' ? width - 0.4 : 0.8, 0.08, along === 'x' ? 0.8 : width - 0.4); // ひさし
    if (random() < 0.85) { // 袖看板。道に直角に出す
      const h = Math.min(height - 4, 2.4 + random() * 3);
      const off = (width / 2 - 0.5) * (random() < 0.5 ? -1 : 1);
      panel(pick(blades), x + out.x * (front + 0.55) + side.x * off, GROUND + 3.6 + h / 2, z + out.z * (front + 0.55) + side.z * off,
        0.85, h, face + Math.PI / 2);
    }
  }
  const BACK = PAVE * 2 + ROAD; // 店の壁から向かいの建物の前面まで
  for (const s of [-1, 1]) {
    for (const [along, length, away] of [['x', 46, half.z + BACK], ['z', 30, half.x + BACK]]) {
      for (let t = -length; t < length;) {
        const width = 4.5 + random() * 4.5, depth = 7 + random() * 4;
        const at = t + width / 2;
        if (along === 'x') building(cx + at, cz + s * (away + depth / 2), width, depth, 'x', s > 0 ? Math.PI : 0);
        else building(cx + s * (away + depth / 2), cz + at, width, depth, 'z', s > 0 ? -Math.PI / 2 : Math.PI / 2);
        t += width + 0.25;
      }
    }
  }
  // 遠くの高いビル
  for (let i = 0; i < 70; i++) {
    const angle = random() * Math.PI * 2, r = 55 + random() * 35, h = 14 + random() * 30, w = 6 + random() * 8;
    box(pick(walls), Math.cos(angle) * r, GROUND + h / 2, cz + Math.sin(angle) * r, w, h, w, [3.2, FLOOR]);
  }

  // ---- 電柱と電線 ----
  for (const s of [-1, 1]) {
    const z = cz + s * (half.z + PAVE + ROAD + 0.5);
    for (let x = -36; x <= 36; x += 12) {
      box(flat('#8c877d'), x, GROUND + 5.5, z, 0.26, 11, 0.26);
      for (const h of [10.6, 9.8]) box(flat('#5d5a55'), x, GROUND + h, z, 0.1, 0.1, 1.5);
      box(flat('#a7a49c'), x + 0.35, GROUND + 9, z, 0.45, 0.9, 0.45); // 変圧器
    }
    for (const dz of [-0.6, 0, 0.6]) box(flat('#2b2b2d'), 0, GROUND + 10.65, z + dz, 72, 0.025, 0.025);
    box(flat('#2b2b2d'), 0, GROUND + 9.82, z, 72, 0.035, 0.035);
  }

  // ---- 車と街路樹 ----
  const car = (x, z, along, color) => {
    const [w, d] = along === 'x' ? [4.2, 1.7] : [1.7, 4.2];
    box(flat(color), x, GROUND + 0.65, z, w, 0.65, d);
    box(flat('#33404c'), x, GROUND + 1.2, z, w * (along === 'x' ? 0.55 : 0.94), 0.48, d * (along === 'z' ? 0.55 : 0.94));
    box(flat(color), x, GROUND + 1.48, z, w * (along === 'x' ? 0.46 : 0.9), 0.1, d * (along === 'z' ? 0.46 : 0.9));
    for (const a of [-1, 1]) for (const b of [-1, 1]) {
      box(flat('#161616'), x + a * w * (along === 'x' ? 0.32 : 0.48), GROUND + 0.33, z + b * d * (along === 'z' ? 0.32 : 0.48), 0.5, 0.62, 0.3);
    }
  };
  const PAINT = ['#e9ebec', '#22242a', '#b8bcc0', '#9c2b2b', '#2d4a78', '#f0c23a'];
  for (const s of [-1, 1]) {
    for (const t of [-24, -13, 8, 19, 31]) car(t + random() * 3, cz + s * (edge.z + ROAD * (random() < 0.5 ? 0.25 : 0.75)), 'x', pick(PAINT));
    car(cx + s * (edge.x + ROAD * 0.3), cz - 6 + random() * 3, 'z', pick(PAINT));
    for (let x = -30; x <= 30; x += 7.5) {
      const z = cz + s * (edge.z - 0.7);
      box(flat('#6b5138'), x, GROUND + 1.2, z, 0.18, 2.4, 0.18);
      const crown = new THREE.IcosahedronGeometry(1.05, 1);
      crown.scale(1, 0.9, 1);
      crown.translate(x, GROUND + 3, z);
      add(flat(random() < 0.5 ? '#557a3a' : '#6a8c40'), crown.index ? crown.toNonIndexed() : crown);
    }
  }

  for (const { material: m, parts } of batches.values()) {
    if (!parts.length) continue;
    const merged = mergeGeometries(parts.map((g) => (g.index ? g.toNonIndexed() : g)));
    city.add(new THREE.Mesh(merged, m));
  }

  const sky = canvasTexture(16, 256, (c) => {
    const g = c.createLinearGradient(0, 0, 0, 256);
    g.addColorStop(0, '#7fb0e8');
    g.addColorStop(0.45, '#c4dcf3');
    g.addColorStop(0.55, '#e8eef2');
    g.addColorStop(1, '#cfd2d2');
    c.fillStyle = g;
    c.fillRect(0, 0, 16, 256);
  });
  sky.mapping = THREE.EquirectangularReflectionMapping;
  return { city, sky };
}
