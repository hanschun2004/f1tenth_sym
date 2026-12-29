// The rosbag tab. It asks the server for one moment of a recording and hands it to gui.js as the
// messages gui.js knows, so the replay looks like the watch mode. Also takes a dropped bag folder,
// on either tab. See docs/PROTOCOL.md.
(() => {
const $ = id => document.getElementById(id);
const REPLAY = new URLSearchParams(location.search).has('replay');
const tabURL = replay => { const q = new URLSearchParams(location.search); replay ? q.set('replay', '1') : q.delete('replay'); const s = q.toString(); return location.pathname + (s ? '?' + s : ''); };
const keep = (k, v) => { try { if (v === undefined) return JSON.parse(sessionStorage.getItem('f1tenth_sym.' + k)); sessionStorage.setItem('f1tenth_sym.' + k, JSON.stringify(v)); } catch { /* private mode */ } return null; };
const HEADERS = { 'X-Replay': '1' }, BAG_MAP = '(rosbag)';
let T = s => s, source = null, busy = false;

async function api(path, body) {
  const res = await fetch('/api/replay/' + path, body ? { method: 'POST', headers: HEADERS, body: JSON.stringify(body) } : {});
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}
// first index of list, sorted by time, that is later than t
const after = (list, t, at) => { let a = 0, b = list.length; while (a < b) { const m = (a + b) >> 1; if (at(list[m]) <= t) a = m + 1; else b = m; } return a; };

// ---- opening a bag ------------------------------------------------------
function message(text, bad) {
  const p = $('rp-msg'); p.textContent = text; p.className = bad ? 'bad' : '';
  if (!REPLAY) $('drop').hidden = !text; // on the simulator tab the panel only shows up for this
  $('rp-cancel').hidden = !(source && source.info) && REPLAY;
}
async function opening(work) {
  if (busy) return;
  busy = true; $('drop').hidden = false; $('drop').classList.add('busy');
  try {
    const info = await work();
    if (!REPLAY) return location.assign(tabURL(true));
    source.load(info);
  } catch (e) { message(e.message, true); } finally { busy = false; $('drop').classList.remove('busy'); }
}
const openPath = path => opening(() => { message(T('Reading the bag')); return api('open', { path }); });

function upload(session, file, done, total) {
  return new Promise((ok, fail) => {
    const x = new XMLHttpRequest();
    x.open('PUT', `/api/replay/upload/${session}/${encodeURIComponent(file.name)}`); x.setRequestHeader('X-Replay', '1');
    x.upload.onprogress = e => message(T('Copying {0}%', Math.round(100 * (done + e.loaded) / total)));
    x.onload = () => x.status === 200 ? ok() : fail(new Error(x.statusText));
    x.onerror = () => fail(new Error(T('Could not copy {0}', file.name)));
    x.send(file);
  });
}
const fileOf = entry => new Promise((ok, fail) => entry.file(ok, fail));
async function filesIn(dir) { // readEntries hands out at most 100 at a time
  const reader = dir.createReader(), out = [];
  for (;;) { const part = await new Promise((ok, fail) => reader.readEntries(ok, fail)); if (!part.length) return out; out.push(...part.filter(e => e.isFile)); }
}
function dropped(data) {
  // both must be read before the first await, the list is emptied after the event
  const entries = [...data.items].map(i => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean), plain = [...data.files];
  opening(async () => {
    const dir = entries.find(e => e.isDirectory);
    let name = dir ? dir.name : '', files = dir ? await Promise.all((await filesIn(dir)).map(fileOf)) : plain;
    files = files.filter(f => /\.(db3|db3-wal|db3-shm|mcap|yaml)$/.test(f.name));
    if (!files.some(f => /\.(db3|mcap)$/.test(f.name))) throw new Error(T('No .db3 or .mcap file in what was dropped'));
    name = name || files.find(f => /\.(db3|mcap)$/.test(f.name)).name;
    const session = Date.now().toString(36) + Math.random().toString(36).slice(2, 8), total = files.reduce((a, f) => a + f.size, 1);
    let done = 0;
    for (const f of files) { await upload(session, f, done, total); done += f.size; }
    message(T('Reading the bag'));
    return api('open', { upload: session, name });
  });
}
const hasFiles = e => e.dataTransfer && [...e.dataTransfer.types].includes('Files');
let canDrop = REPLAY; // on the simulator tab only once the server says it can replay
addEventListener('dragover', e => { if (!hasFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = canDrop ? 'copy' : 'none'; });
addEventListener('drop', e => { if (!hasFiles(e)) return; e.preventDefault(); if (canDrop) dropped(e.dataTransfer); });
// The GUI window knows where a dropped folder is, so nothing has to be copied. See window.py.
window.openBagPath = path => { if (canDrop) openPath(path); };

$('tab-sim').onclick = () => REPLAY && location.assign(tabURL(false));
$('tab-replay').onclick = () => REPLAY || location.assign(tabURL(true));
$('tab-sim').setAttribute('aria-pressed', !REPLAY); $('tab-replay').setAttribute('aria-pressed', REPLAY);
$('rp-path').onsubmit = e => { e.preventDefault(); const p = $('rp-input').value.trim(); if (p) openPath(p); };
$('rp-cancel').onclick = () => { $('drop').hidden = true; };

// ---- playing ------------------------------------------------------------
class Replay {
  constructor(gui) { // gui: receive, say, maps, check, checked
    this.gui = gui; this.info = null; this.t = 0; this.playing = false; this.topics = new Set(); this.marks = []; this.gen = 0;
    $('rp-open').onclick = () => { this.pause(); $('rp-msg').textContent = ''; $('rp-cancel').hidden = false; $('drop').hidden = false; $('rp-input').focus(); };
    $('rp-play').onclick = () => this.playing ? this.pause() : this.play();
    $('rp-back').onclick = () => this.step(-1); $('rp-next').onclick = () => this.step(1);
    $('rp-seek').oninput = e => { this.pause(); this.seek(this.frameAt(e.target.value / 1000)); };
    $('rp-step').onchange = e => this.stepBy(e.target.value);
    addEventListener('keydown', e => this.key(e));
    new ResizeObserver(() => this.drawTicks()).observe($('rp-ticks'));
  }
  async start() {
    try {
      const info = await api('info');
      if (info.loaded) return this.load(info);
    } catch (e) { message(e.message, true); }
    $('drop').hidden = false; $('rp-cancel').hidden = true;
    this.gui.receive({ type: 'hello', mode: 'watch', replay: true, commands: [], ego: 'ego_racecar', vehicle: { length: 0.58, width: 0.31, wheelbase: 0.33, center_offset: 0, max_steer: 0.42, max_speed: 10 } });
  }
  load(info) {
    this.pause(); this.info = info; this.gen++; this.marks = []; this.topics = new Set(); this.mapIndex = this.shown = null; this.times = [];
    this.mapName = info.maps.includes(BAG_MAP) ? BAG_MAP : '';
    $('drop').hidden = true; $('timeline').hidden = false;
    const same = keep('bag') || {}, back = same.name === info.name && same.duration === info.duration;
    this.t = back ? same.t : info.start;
    this.gui.receive({ type: 'hello', mode: 'watch', replay: true, ego: info.ego, vehicle: info.vehicle, commands: ['start_line', 'mark', 'clear_events', 'load_map', 'open_bag', 'subscribe', 'unsubscribe'] });
    this.gui.receive({ type: 'topics', topics: info.topics });
    this.gui.maps(info.maps, this.mapName);
    this.gui.check(back && same.checked || info.defaults);
    this.sendEvents(); this.fillSteps(); $('rp-seek').max = Math.ceil(info.duration * 1000); this.drawTicks();
    this.seek(this.t);
  }
  send(m) {
    if (m.type === 'subscribe') { this.topics.add(m.topic); this.seek(this.t); }
    else if (m.type === 'unsubscribe') this.topics.delete(m.topic);
    else if (!this.info) return;
    else if (m.type === 'mark') { this.marks.push({ kind: 'mark', t: this.t, at: this.info.epoch + this.t }); this.sendEvents(); this.drawTicks(); }
    else if (m.type === 'clear_events') { this.marks = []; this.sendEvents(); this.drawTicks(); }
    else if (m.type === 'load_map') { this.mapName = m.name; this.mapIndex = null; this.seek(this.t); }
    else if (m.type === 'start_line') api('start_line', { x: m.x, y: m.y, yaw: m.yaw }).then(laps => { Object.assign(this.info, laps); this.shown = null; this.seek(this.t); }).catch(e => this.gui.say(e.message, true));
  }
  sendEvents() { this.gui.receive({ type: 'events', events: [...this.info.events, ...this.marks].sort((a, b) => a.t - b.t) }); }

  // Only one request at a time: while it runs, later positions replace each other.
  async seek(t) {
    if (!this.info) return;
    this.t = Math.max(0, Math.min(this.info.duration, t)); this.want = true; this.drawPosition();
    if (this.busy) return;
    this.busy = true;
    try {
      while (this.want) {
        this.want = false;
        const gen = this.gen, at = this.t, topics = [...this.topics].map(n => '&topic=' + encodeURIComponent(n)).join('');
        const f = await api(`frame?t=${at.toFixed(6)}${topics}`);
        if (gen !== this.gen) continue;
        if (this.mapName && (this.mapIndex === null || this.mapName === BAG_MAP && f.map !== this.mapIndex)) await this.sendMap(at);
        this.show(f, at);
      }
    } catch (e) { this.pause(); this.gui.say(e.message, true); } finally { this.busy = false; }
  }
  async sendMap(t) {
    const name = this.mapName, m = await api(`map?name=${encodeURIComponent(name)}&t=${t.toFixed(6)}`);
    this.mapIndex = m.index;
    this.gui.receive({ ...m, type: 'map', available: this.info.maps, url: `/api/replay/map.png?name=${encodeURIComponent(name)}&t=${t.toFixed(6)}&v=${this.gen}-${m.index}` });
  }
  show(f, t) {
    const { track, series } = this.info, time = p => p[0];
    f.state.history = { trail: track.slice(after(track, t - 60, time), after(track, t, time)), trace: series.slice(after(series, t - 21, time), after(series, t, time)) };
    this.gui.receive(f.state);
    f.overlays.forEach(o => { if (this.topics.has(o.topic)) this.gui.receive(o); });
    const done = this.info.laps.filter(l => l.t <= t), hits = this.info.collisions.filter(c => c[0] <= t).map(c => c[1]), key = done.length + ':' + hits.length;
    if (key !== this.shown) { this.shown = key; this.gui.receive({ type: 'laps', start_line: this.info.start_line, cars: [{ id: this.info.ego, laps: done, collisions: hits }] }); }
    keep('bag', { name: this.info.name, duration: this.info.duration, t: this.t, checked: this.gui.checked() });
  }

  // ---- frames: one per message of the chosen topic --------------------
  fillSteps() {
    const s = $('rp-step'), first = Object.values(this.info.steps), names = [...first, ...this.info.topics.map(t => t.topic).filter(n => !first.includes(n))];
    s.replaceChildren(...names.map(n => Object.assign(document.createElement('option'), { value: n, textContent: n })));
    if (names.length) this.stepBy(names[0]);
  }
  async stepBy(topic) {
    const gen = this.gen; this.times = [];
    try { const d = await api('times?topic=' + encodeURIComponent(topic)); if (gen === this.gen && $('rp-step').value === topic) this.times = d.times; } catch (e) { this.gui.say(e.message, true); }
    this.drawPosition();
  }
  index() { return after(this.times, this.t + 5e-5, x => x) - 1; }
  frameAt(t) { const i = after(this.times, t, x => x) - 1; return i < 0 ? t : this.times[i] + 1e-6; }
  step(n) {
    if (!this.info || !this.times.length) return;
    this.pause();
    let i = this.index();
    if (n < 0 && i >= 0 && this.t - this.times[i] > 1e-3) i++; // between two frames: back to the earlier one first
    i = Math.max(0, Math.min(this.times.length - 1, i + n));
    this.seek(this.times[i] + 1e-6);
  }
  play() {
    if (!this.info) return;
    if (this.t >= this.info.duration - 0.01) this.t = 0;
    this.playing = true; this.drawButton();
    let before = performance.now();
    const tick = now => {
      if (!this.playing) return;
      const t = this.t + Math.min(0.25, (now - before) / 1000) * +$('rp-speed').value; before = now;
      this.seek(t);
      if (t >= this.info.duration) return this.pause();
      this.frame = requestAnimationFrame(tick);
    };
    this.frame = requestAnimationFrame(tick);
  }
  pause() { if (!this.playing) return; this.playing = false; cancelAnimationFrame(this.frame); this.drawButton(); this.seek(this.frameAt(this.t)); }
  key(e) {
    const el = e.target, typing = el.tagName === 'SELECT' || el.tagName === 'INPUT' && !/range|checkbox/.test(el.type);
    if (!this.info || typing || e.ctrlKey || e.metaKey || e.altKey || !$('drop').hidden || el.type === 'range' && el.id !== 'rp-seek') return;
    if (e.code === 'Space') { if (/BUTTON|SUMMARY|INPUT/.test(el.tagName) && el.id !== 'rp-seek') return; this.playing ? this.pause() : this.play(); }
    else if (e.code === 'ArrowLeft' || e.code === 'ArrowRight') this.step((e.code === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 10 : 1));
    else if (e.code === 'Home') { this.pause(); this.seek(0); }
    else if (e.code === 'End') { this.pause(); this.seek(this.info.duration); }
    else return;
    e.preventDefault();
  }

  // ---- the bar ----------------------------------------------------------
  drawButton() { const b = $('rp-play'); b.textContent = this.playing ? '❚❚' : '▶'; b.setAttribute('aria-label', T(this.playing ? 'Pause' : 'Play')); }
  drawPosition() {
    const d = this.info.duration, n = this.times.length, i = this.index();
    $('rp-seek').value = Math.round(this.t * 1000);
    $('rp-pos').textContent = `${this.t.toFixed(3)} / ${d.toFixed(3)} s` + (n ? ` · ${i + 1} / ${n}` : '');
  }
  drawTicks() {
    const c = $('rp-ticks'), w = c.clientWidth, h = c.clientHeight, dpr = devicePixelRatio || 1;
    if (!this.info || !w) return;
    c.width = Math.round(w * dpr); c.height = Math.round(h * dpr);
    const g = c.getContext('2d'), style = getComputedStyle(document.documentElement), x = t => 8 + (w - 16) * t / (this.info.duration || 1);
    g.scale(dpr, dpr);
    const tick = (t, color, top) => { g.fillStyle = style.getPropertyValue(color); g.fillRect(x(t) - 1, top, 2, h - top); };
    this.info.laps.forEach(l => tick(l.t, '--dim', h / 2));
    [...this.info.events, ...this.marks].forEach(e => tick(e.t, ['lost', 'jump', 'fault', 'collision'].includes(e.kind) ? '--bad' : e.kind === 'mark' ? '--ok' : '--dim', e.kind === 'back' || e.kind === 'fault_cleared' ? h / 2 : 0));
  }
}

window.Rosbag = { active: REPLAY, translate: t => { T = t; }, allow: yes => { canDrop = REPLAY || yes; }, start: gui => (source = new Replay(gui)) };
})();
