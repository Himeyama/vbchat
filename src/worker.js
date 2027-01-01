// 部屋ごとの Durable Object が WebSocket と席を持ち、発言は D1 に残す。
import { DurableObject } from 'cloudflare:workers';
import layout from '../public/layout.json';
import { isBlocked } from './filter.js';

const SEATS = layout.seats.length;
const MAX_PEOPLE = SEATS; // 定員は席の数（4）
const TIMEOUT = 10000; // 画面からの生存確認がこの間なければ、退室とみなす
const CHECK = 5000; // 確かめる間隔
const KEEP = 500; // 部屋ごとに残す発言の数
const VIP = 'ひかり'; // 満員でも入れて、閲覧のみに回されない名前
/** 玄関に、部屋の奥を向いて立つ */
const atDoor = () => ({ seat: null, small: false, x: between(layout.spawn.x), z: between(layout.spawn.z), yaw: layout.spawn.yaw });
const between = ([low, high]) => low + Math.random() * (high - low);
// 改行や制御文字、文字の向きを変える符号を除く
const clean = (value, max) =>
  [...String(value ?? '').replace(/[\p{Cc}\u202a-\u202e\u2066-\u2069]/gu, ' ').trim()].slice(0, max).join('');

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const match = url.pathname.match(/^\/api\/room\/([\w-]{1,32})$/);
    if (!match) return new Response('Not found', { status: 404 });
    if (request.headers.get('Upgrade') !== 'websocket') return new Response('Upgrade required', { status: 426 });
    // ほかのサイトの画面からはつながせない
    const origin = request.headers.get('Origin');
    if (origin && new URL(origin).host !== url.host) return new Response('Forbidden', { status: 403 });
    return env.ROOM.get(env.ROOM.idFromName(match[1])).fetch(request);
  },
};

export class Room extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    // 生存確認には、部屋を起こさずに返事をする
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping', 'pong'));
  }

  /** 通信の途絶えた人を退室させる */
  sweep() {
    const limit = Date.now() - TIMEOUT;
    let left = false;
    for (const ws of this.ctx.getWebSockets()) {
      if (ws.readyState !== WebSocket.READY_STATE_OPEN) continue;
      const seen = Math.max(ws.deserializeAttachment().joined, this.ctx.getWebSocketAutoResponseTimestamp(ws)?.getTime() ?? 0);
      if (seen >= limit) continue;
      try { ws.send(JSON.stringify({ type: 'timeout' })); } catch { /* もう届かない */ }
      ws.close(4003, 'timeout');
      left = true;
    }
    if (left) this.broadcast({ type: 'users', users: this.users() });
  }

  async alarm() {
    this.sweep();
    // 閲覧だけの人も、途絶えたら片付ける
    if (this.open().length) await this.ctx.storage.setAlarm(Date.now() + CHECK);
  }

  async fetch(request) {
    const url = new URL(request.url);
    const room = url.pathname.split('/').pop();
    const name = clean(url.searchParams.get('name'), 16);
    if (!name) return new Response('name required', { status: 400 });
    this.sweep(); // 途絶えた人の席は、入る前に空ける
    if (isBlocked(name)) {
      const [client, server] = Object.values(new WebSocketPair());
      server.accept();
      server.send(JSON.stringify({ type: 'badname' }));
      server.close(4004, 'badname');
      return new Response(null, { status: 101, webSocket: client });
    }
    const [client, server] = Object.values(new WebSocketPair());
    // ここから受け付けまで await を挟まないので、同時に来ても定員を超えない
    // 満員なら、人物を出さずに閲覧だけしてもらう
    const viewer = this.users().length >= MAX_PEOPLE && !(name === VIP && this.evict());
    this.ctx.acceptWebSocket(server);
    const user = {
      id: crypto.randomUUID(), name, room, viewer, last: 0, joined: Date.now(),
      // 発言と一緒に残す接続元。ほかの利用者には送らない（users() に含めない）
      ip: request.headers.get('CF-Connecting-IP') ?? '', ua: clean(request.headers.get('User-Agent'), 256),
      ...atDoor(),
    };
    server.serializeAttachment(user);
    if ((await this.ctx.storage.getAlarm()) === null) await this.ctx.storage.setAlarm(Date.now() + CHECK);
    this.greet(server); // 入る前の発言は送らない
    return new Response(null, { status: 101, webSocket: client });
  }

  /** 入った人に今の様子を伝え、ほかの人にも知らせる（閲覧だけの人は知らせない） */
  greet(ws) {
    const { id, viewer } = ws.deserializeAttachment();
    const users = this.users();
    ws.send(JSON.stringify({ type: 'hello', id, viewer, capacity: MAX_PEOPLE, users }));
    if (!viewer) this.broadcast({ type: 'users', users }, ws);
  }

  open() {
    return this.ctx.getWebSockets().filter((ws) => ws.readyState === WebSocket.READY_STATE_OPEN);
  }

  /** いちばん長くいる人（VIP を除く）に、閲覧だけに回ってもらう。相手がいなければ false */
  evict() {
    const [oldest] = this.open()
      .map((ws) => ({ ws, user: ws.deserializeAttachment() }))
      .filter(({ user }) => !user.viewer && user.name !== VIP)
      .sort((a, b) => a.user.joined - b.user.joined);
    if (!oldest) return false;
    oldest.ws.serializeAttachment({ ...oldest.user, viewer: true, seat: null });
    oldest.ws.send(JSON.stringify({ type: 'viewing' }));
    return true;
  }

  /** 部屋にいる人（閲覧だけの人は含めない） */
  users(except) {
    return this.open()
      .filter((ws) => ws !== except)
      .map((ws) => ws.deserializeAttachment())
      .filter((user) => !user.viewer)
      .map(({ id, name, seat, small, x, z, yaw }) => ({ id, name, seat, small, x, z, yaw }));
  }

  broadcast(message, except) {
    const data = JSON.stringify(message);
    for (const ws of this.ctx.getWebSockets()) {
      if (ws === except) continue;
      try { ws.send(data); } catch { /* 閉じかけの接続は飛ばす */ }
    }
  }

  async webSocketMessage(ws, raw) {
    if (typeof raw !== 'string' || raw.length > 2000) return;
    let message;
    try { message = JSON.parse(raw); } catch { return; }
    if (ws.readyState !== WebSocket.READY_STATE_OPEN) return; // 退室させた相手の発言は受けない
    const user = ws.deserializeAttachment();

    if (user.viewer) {
      // 閲覧だけの人にできるのは、空きが出たときに入ることだけ
      if (message?.type !== 'enter' || this.users().length >= MAX_PEOPLE) return;
      ws.serializeAttachment({ ...user, ...atDoor(), viewer: false, joined: Date.now() });
      this.greet(ws);
      return;
    }

    if (message?.type === 'sit') {
      const seat = message.seat;
      if (!Number.isInteger(seat) || seat < 0 || seat >= SEATS) return;
      if (this.users(ws).some((u) => u.seat === seat)) return;
      ws.serializeAttachment({ ...user, seat });
      this.broadcast({ type: 'users', users: this.users() });
    } else if (message?.type === 'stand') {
      if (user.seat === null) return;
      // 座っていた席の手前に立つ
      const [x, z] = layout.seats[user.seat].stand;
      ws.serializeAttachment({ ...user, seat: null, small: false, x, z, yaw: 0 }); // 立つと元の大きさ
      this.broadcast({ type: 'users', users: this.users() });
    } else if (message?.type === 'move') {
      const { x, z, yaw } = message;
      if (user.seat !== null || ![x, z, yaw].every(Number.isFinite)) return;
      const [x0, x1, z0, z1] = layout.bounds;
      const to = { x: Math.max(x0, Math.min(x1, x)), z: Math.max(z0, Math.min(z1, z)), yaw };
      const grow = user.small && (to.x !== user.x || to.z !== user.z); // 歩くと元の大きさ
      ws.serializeAttachment({ ...user, ...to, small: user.small && !grow });
      if (grow) this.broadcast({ type: 'users', users: this.users() });
      this.broadcast({ type: 'move', id: user.id, ...to }, ws);
    } else if (message?.type === 'say') {
      const text = clean(message.text, 140);
      const now = Date.now();
      if (!text || now - user.last < 300) return;
      // /min は発言にせず、体を小さくする
      if (text === '/min') {
        ws.serializeAttachment({ ...user, last: now, small: true });
        this.broadcast({ type: 'users', users: this.users() });
        return;
      }
      ws.serializeAttachment({ ...user, last: now });
      // 問題のある発言は、残さず、本人にだけ知らせる
      if (isBlocked(text)) {
        ws.send(JSON.stringify({ type: 'blocked' }));
        return;
      }
      await this.env.DB.prepare('INSERT INTO messages (room, name, text, created_at, ip, user_agent) VALUES (?, ?, ?, ?, ?, ?)')
        .bind(user.room, user.name, text, now, user.ip ?? null, user.ua ?? null).run();
      // 古い発言の削除は多くの行を読むので、たまに行う
      if (Math.random() < 0.02) await this.env.DB
        .prepare('DELETE FROM messages WHERE room = ?1 AND id <= (SELECT id FROM messages WHERE room = ?1 ORDER BY id DESC LIMIT 1 OFFSET ?2)')
        .bind(user.room, KEEP).run();
      this.broadcast({ type: 'say', id: user.id, name: user.name, text, created_at: now });
    }
  }

  webSocketClose(ws) {
    this.broadcast({ type: 'users', users: this.users(ws) }, ws);
  }

  webSocketError(ws) {
    this.webSocketClose(ws);
  }
}
