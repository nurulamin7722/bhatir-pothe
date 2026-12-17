// ভাটির পথে — game server: serves index.html and relays multiplayer presence over WebSocket.
// Run: npm install && npm start   (PORT env var, default 3000)
'use strict';
const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { WebSocketServer } = require('ws');

const PORT = Number(process.env.PORT) || 3000;
// The only files served, by URL.
const HTML = 'text/html; charset=utf-8';
const FILES = {
  '/': ['index.html', HTML], '/index.html': ['index.html', HTML],
  '/nilphamari': ['nilphamari.html', HTML], '/nilphamari.html': ['nilphamari.html', HTML],
  '/nilphamari.json': ['nilphamari.json', 'application/json; charset=utf-8'],
};
const MAX_PRESENCE = 4096;      // bytes of JSON per presence object
const MAX_MSGS_PER_SEC = 60;    // per connection
const ROOM_RE = /^[a-z0-9][a-z0-9_.-]{0,47}$/;
const KEY_RE = /^[a-z][a-z0-9_]{0,15}$/;

const server = http.createServer((req, res) => {
  const url = (req.url || '/').split('?')[0];
  if (url === '/health') { res.writeHead(200, { 'content-type': 'text/plain' }); res.end('ok'); return; }
  const file = Object.hasOwn(FILES, url) ? FILES[url] : null;
  if (!file) { res.writeHead(404, { 'content-type': 'text/plain' }); res.end('Not found'); return; }
  fs.readFile(path.join(__dirname, file[0]), (err, data) => {
    if (err) { res.writeHead(500); res.end(file[0] + ' missing'); return; }
    res.writeHead(200, { 'content-type': file[1], 'cache-control': 'no-cache' });
    res.end(data);
  });
});

const wss = new WebSocketServer({ server, path: '/ws', maxPayload: 8192 });
const peers = new Map();  // id -> { ws, lp, room, rp, tokens, at }
const rooms = new Map();  // room name -> Set of ids

function sendTo(id, msg) {
  const p = peers.get(id);
  if (p && p.ws.readyState === 1) p.ws.send(typeof msg === 'string' ? msg : JSON.stringify(msg));
}
function broadcast(ids, msg, except) {
  const s = JSON.stringify(msg);
  for (const id of ids) if (id !== except) sendTo(id, s);
}
function leaveRoom(id) {
  const me = peers.get(id);
  if (!me || !me.room) return;
  const set = rooms.get(me.room);
  if (set) {
    set.delete(id);
    broadcast(set, { t: 'gone', s: 'r', id });
    if (!set.size) rooms.delete(me.room);
  }
  me.room = null; me.rp = {};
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

wss.on('connection', ws => {
  const id = crypto.randomBytes(6).toString('hex');
  const me = { ws, lp: {}, room: null, rp: {}, tokens: MAX_MSGS_PER_SEC, at: Date.now(), alive: true };
  peers.set(id, me);
  sendTo(id, { t: 'hello', id });
  sendTo(id, { t: 'snap', s: 'l', peers: [...peers].map(([i, p]) => ({ id: i, p: p.lp })) });
  broadcast(peers.keys(), { t: 'peer', s: 'l', id, p: me.lp }, id);

  ws.on('pong', () => { me.alive = true; });
  ws.on('message', raw => {
    const now = Date.now();
    me.tokens = Math.min(MAX_MSGS_PER_SEC, me.tokens + (now - me.at) / 1000 * MAX_MSGS_PER_SEC);
    me.at = now;
    if (me.tokens < 1) return;
    me.tokens -= 1;
    let m;
    try { m = JSON.parse(raw); } catch { return; }
    if (!m || typeof m !== 'object') return;

    if (m.t === 'p') {
      const inRoom = m.s === 'r';
      if (inRoom && !me.room) return;
      const next = mergePresence(inRoom ? me.rp : me.lp, m.p);
      if (!next) return;
      if (inRoom) { me.rp = next; broadcast(rooms.get(me.room) || [], { t: 'peer', s: 'r', id, p: next }, id); }
      else { me.lp = next; broadcast(peers.keys(), { t: 'peer', s: 'l', id, p: next }, id); }
    } else if (m.t === 'join') {
      if (typeof m.r !== 'string' || !ROOM_RE.test(m.r)) return;
      leaveRoom(id);
      me.room = m.r; me.rp = {};
      if (!rooms.has(m.r)) rooms.set(m.r, new Set());
      const set = rooms.get(m.r);
      set.add(id);
      sendTo(id, { t: 'snap', s: 'r', peers: [...set].map(i => ({ id: i, p: peers.get(i).rp })) });
      broadcast(set, { t: 'peer', s: 'r', id, p: me.rp }, id);
    } else if (m.t === 'leave') {
      leaveRoom(id);
    }
  });
  ws.on('close', () => {
    leaveRoom(id);
    peers.delete(id);
    broadcast(peers.keys(), { t: 'gone', s: 'l', id });
  });
});

// Drop connections that stopped answering.
setInterval(() => {
  for (const p of peers.values()) {
    if (!p.alive) { p.ws.terminate(); continue; }
    p.alive = false;
    try { p.ws.ping(); } catch {}
  }
}, 30000).unref();

server.listen(PORT, () => console.log(`ভাটির পথে চলছে: http://localhost:${PORT}`));
