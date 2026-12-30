// 部屋ごとの Durable Object が WebSocket と席を持ち、発言は D1 に残す。
import { DurableObject } from 'cloudflare:workers';
import layout from '../public/layout.json';

const SEATS = layout.seats.length;
const MAX_PEOPLE = SEATS; // 定員は席の数（60）
const HISTORY = 30;
const KEEP = 500; // 部屋ごとに残す発言の数
const VIP = 'ひかり'; // 満員でも入れて、追い出されない名前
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
  async fetch(request) {
    const url = new URL(request.url);
    const room = url.pathname.split('/').pop();
    const name = clean(url.searchParams.get('name'), 16);
    if (!name) return new Response('name required', { status: 400 });
    const { results } = await this.env.DB
      .prepare('SELECT name, text, created_at FROM messages WHERE room = ? ORDER BY id DESC LIMIT ?')
      .bind(room, HISTORY).all();
    const [client, server] = Object.values(new WebSocketPair());
    // ここから受け付けまで await を挟まないので、同時に来ても 4 人を超えない
    if (this.users().length >= MAX_PEOPLE && !(name === VIP && this.evict())) {
      server.accept();
      server.send(JSON.stringify({ type: 'full' }));
      server.close(4001, 'full');
      return new Response(null, { status: 101, webSocket: client });
    }
    this.ctx.acceptWebSocket(server);
    const user = {
      id: crypto.randomUUID(), name, room, seat: null, small: false, last: 0, joined: Date.now(),
      x: Math.random() * 3 - 1.5, z: 1.4 + Math.random() * 0.8, yaw: Math.PI, // 手前の通路に、奥を向いて立つ
    };
    server.serializeAttachment(user);
    server.send(JSON.stringify({ type: 'hello', id: user.id, users: this.users(), history: results.reverse() }));
    this.broadcast({ type: 'users', users: this.users() }, server);
    return new Response(null, { status: 101, webSocket: client });
  }

  /** いちばん長くいる人（VIP を除く）に帰ってもらう。相手がいなければ false */
  evict() {
    const [oldest] = this.ctx.getWebSockets()
      .filter((ws) => ws.readyState === WebSocket.READY_STATE_OPEN)
      .map((ws) => ({ ws, user: ws.deserializeAttachment() }))
      .filter(({ user }) => user.name !== VIP)
      .sort((a, b) => a.user.joined - b.user.joined);
    if (!oldest) return false;
    oldest.ws.send(JSON.stringify({ type: 'kicked' }));
    oldest.ws.close(4002, 'kicked');
    return true;
  }

  users(except) {
    return this.ctx.getWebSockets()
      .filter((ws) => ws !== except && ws.readyState === WebSocket.READY_STATE_OPEN)
      .map((ws) => ws.deserializeAttachment())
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
    if (ws.readyState !== WebSocket.READY_STATE_OPEN) return; // 退店させた相手の発言は受けない
    const user = ws.deserializeAttachment();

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
      await this.env.DB.prepare('INSERT INTO messages (room, name, text, created_at) VALUES (?, ?, ?, ?)')
        .bind(user.room, user.name, text, now).run();
      await this.env.DB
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
