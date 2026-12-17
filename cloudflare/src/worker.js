// ভাটির পথে on Cloudflare Workers.
// Static files (public/index.html) are served by Workers Static Assets.
// /ws goes to one Durable Object that runs the lobby and every named room.
import { DurableObject } from 'cloudflare:workers';

const MAX_PRESENCE = 900;        // bytes of JSON per presence object (attachments are capped at 2 KB)
const MAX_MSGS_PER_SEC = 60;     // per connection
const ROOM_RE = /^[a-z0-9][a-z0-9_.-]{0,47}$/;
const KEY_RE = /^[a-z][a-z0-9_]{0,15}$/;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === '/ws') {
      if (request.headers.get('Upgrade') !== 'websocket') return new Response('Expected WebSocket', { status: 426 });
      const stub = env.GAME.get(env.GAME.idFromName('world'));
      return stub.fetch(request);
    }
    if (url.pathname === '/health') return new Response('ok');
    return env.ASSETS.fetch(request);
  },
};

export class GameRoom extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    // Answer the client heartbeat without waking the object.
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('{"t":"ping"}', '{"t":"pong"}'));
  }

  async fetch() {
    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair);
    const id = crypto.randomUUID().replace(/-/g, '').slice(0, 12);
    this.ctx.acceptWebSocket(server);
    server.serializeAttachment({ id, lp: {}, room: null, rp: {}, tok: MAX_MSGS_PER_SEC, at: Date.now() });
    send(server, { t: 'hello', id });
    const everyone = this.sockets();
    send(server, { t: 'snap', s: 'l', peers: everyone.map(([, a]) => ({ id: a.id, p: a.lp })) });
    broadcast(everyone, { t: 'peer', s: 'l', id, p: {} }, id);
    return new Response(null, { status: 101, webSocket: client });
  }

  // Every open socket with its state, optionally leaving one id out.
  sockets(except) {
    const out = [];
    for (const ws of this.ctx.getWebSockets()) {
      let a = null;
      try { a = ws.deserializeAttachment(); } catch {}
      if (a && a.id !== except) out.push([ws, a]);
    }
    return out;
  }
  members(room, except) { return this.sockets(except).filter(([, a]) => a.room === room); }

  leaveRoom(ws, a) {
    if (!a.room) return;
    broadcast(this.members(a.room, a.id), { t: 'gone', s: 'r', id: a.id });
    a.room = null; a.rp = {};
    ws.serializeAttachment(a);
  }

  async webSocketMessage(ws, raw) {
    if (typeof raw !== 'string') return;
    const a = ws.deserializeAttachment();
    if (!a) return;
    const now = Date.now();
    a.tok = Math.min(MAX_MSGS_PER_SEC, a.tok + (now - a.at) / 1000 * MAX_MSGS_PER_SEC);
    a.at = now;
    if (a.tok < 1) return;
    a.tok -= 1;
    let m;
    try { m = JSON.parse(raw); } catch { return; }
    if (!m || typeof m !== 'object') return;

    if (m.t === 'p') {
      const inRoom = m.s === 'r';
      if (inRoom && !a.room) return;
      const next = mergePresence(inRoom ? a.rp : a.lp, m.p);
      if (!next) { ws.serializeAttachment(a); return; }
      if (inRoom) a.rp = next; else a.lp = next;
      ws.serializeAttachment(a);
      if (inRoom) broadcast(this.members(a.room, a.id), { t: 'peer', s: 'r', id: a.id, p: next });
      else broadcast(this.sockets(a.id), { t: 'peer', s: 'l', id: a.id, p: next });
    } else if (m.t === 'join') {
      if (typeof m.r !== 'string' || !ROOM_RE.test(m.r)) return;
      this.leaveRoom(ws, a);
      a.room = m.r; a.rp = {};
      ws.serializeAttachment(a);
      const mates = this.members(m.r, a.id);
      send(ws, { t: 'snap', s: 'r', peers: [{ id: a.id, p: {} }, ...mates.map(([, b]) => ({ id: b.id, p: b.rp }))] });
      broadcast(mates, { t: 'peer', s: 'r', id: a.id, p: {} });
    } else if (m.t === 'leave') {
      this.leaveRoom(ws, a);
    } else {
      ws.serializeAttachment(a);
    }
  }

  async webSocketClose(ws, code) {
    this.gone(ws);
    try { ws.close(code === 1005 ? 1000 : code, 'bye'); } catch {}
  }
  async webSocketError(ws) { this.gone(ws); }

  gone(ws) {
    let a = null;
    try { a = ws.deserializeAttachment(); } catch {}
    if (!a || a.left) return;
    if (a.room) broadcast(this.members(a.room, a.id), { t: 'gone', s: 'r', id: a.id });
    broadcast(this.sockets(a.id), { t: 'gone', s: 'l', id: a.id });
    a.left = true;
    try { ws.serializeAttachment(a); } catch {}
  }
}

function send(ws, msg) {
  try { ws.send(typeof msg === 'string' ? msg : JSON.stringify(msg)); } catch {}
}
function broadcast(list, msg) {
  const s = JSON.stringify(msg);
  for (const [ws, a] of list) if (!a.left) send(ws, s);
}
function mergePresence(target, patch) {
  if (!patch || typeof patch !== 'object' || Array.isArray(patch)) return null;
  const next = { ...target };
  for (const [k, v] of Object.entries(patch)) {
    if (!KEY_RE.test(k)) return null;
    if (v === null) delete next[k]; else next[k] = v;
  }
  return JSON.stringify(next).length <= MAX_PRESENCE ? next : null;
}
