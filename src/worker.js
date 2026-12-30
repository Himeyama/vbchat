// 部屋ごとの Durable Object が WebSocket と席を持ち、発言は D1 に残す。
import { DurableObject } from 'cloudflare:workers';

const SEATS = 4;
const MAX_CONNECTIONS = 20;
const HISTORY = 30;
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
    if (this.ctx.getWebSockets().length >= MAX_CONNECTIONS) return new Response('Room is full', { status: 503 });

    const { results } = await this.env.DB
      .prepare('SELECT name, text, created_at FROM messages WHERE room = ? ORDER BY id DESC LIMIT ?')
      .bind(room, HISTORY).all();
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);
    const user = { id: crypto.randomUUID(), name, room, seat: null, last: 0 };
    server.serializeAttachment(user);
    server.send(JSON.stringify({ type: 'hello', id: user.id, seats: this.seats(), history: results.reverse() }));
    return new Response(null, { status: 101, webSocket: client });
  }

  seats(except) {
    return this.ctx.getWebSockets()
      .filter((ws) => ws !== except)
      .map((ws) => ws.deserializeAttachment())
      .filter((u) => u.seat !== null)
      .map(({ id, name, seat }) => ({ id, name, seat }));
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
    const user = ws.deserializeAttachment();

    if (message?.type === 'sit') {
      const seat = message.seat;
      if (!Number.isInteger(seat) || seat < 0 || seat >= SEATS) return;
      if (this.seats(ws).some((u) => u.seat === seat)) return;
      ws.serializeAttachment({ ...user, seat });
      this.broadcast({ type: 'seats', seats: this.seats() });
    } else if (message?.type === 'stand') {
      ws.serializeAttachment({ ...user, seat: null });
      this.broadcast({ type: 'seats', seats: this.seats() });
    } else if (message?.type === 'say') {
      const text = clean(message.text, 140);
      const now = Date.now();
      if (!text || user.seat === null || now - user.last < 700) return;
      ws.serializeAttachment({ ...user, last: now });
      await this.env.DB.prepare('INSERT INTO messages (room, name, text, created_at) VALUES (?, ?, ?, ?)')
        .bind(user.room, user.name, text, now).run();
      this.broadcast({ type: 'say', id: user.id, name: user.name, text, created_at: now });
    }
  }

  webSocketClose(ws) {
    this.broadcast({ type: 'seats', seats: this.seats(ws) }, ws);
  }

  webSocketError(ws) {
    this.webSocketClose(ws);
  }
}
