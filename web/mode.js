// The simulator and watch tabs. app.py runs either the simulator or the watch node; a tab asks for
// the other one and reloads once it answers. Without app.py (watch.launch.py) there is no watch tab.
// See docs/PROTOCOL.md.
(() => {
const $ = id => document.getElementById(id);
const tab = $('tab-watch'), box = $('domain'), busy = $('switching'), field = $('domain-id'), ip = $('car-ip');
let info = null, T = s => s;
const url = () => window.Rosbag.url(false);
async function get() {
  const res = await fetch('/api/mode', { cache: 'no-store' });
  return res.ok ? res.json() : null;
}
function paint() {
  const replay = window.Rosbag.active, watching = !!info && info.mode === 'watch';
  $('tab-sim').setAttribute('aria-pressed', !replay && !watching);
  $('tab-replay').setAttribute('aria-pressed', replay);
  if (!tab.isConnected) return; // removed: there is no app.py
  tab.setAttribute('aria-pressed', !replay && watching);
  $('tab-domain').textContent = watching ? ' · ' + info.domain : '';
}
async function refresh() {
  try { info = await get(); } catch { return info; } // the node is just being replaced
  if (!info) tab.remove();
  paint();
  return info;
}
async function go(mode, domain, car_ip) {
  busy.showModal();
  try {
    const res = await fetch('/api/mode', { method: 'POST', headers: { 'X-Mode': '1' }, body: JSON.stringify({ mode, domain, car_ip }) });
    const old = await res.json();
    if (!res.ok) throw new Error(old.error || res.statusText);
    for (const end = Date.now() + 90000; Date.now() < end;) { // the first start of the simulator compiles
      await new Promise(ok => setTimeout(ok, 300));
      try { const now = await get(); if (now && now.run !== old.run) return location.assign(url()); } catch { /* not up yet */ }
    }
    throw new Error(T('No answer. Look at the terminal.'));
  } catch (e) {
    busy.close();
    $('domain-msg').textContent = e.message; box.showModal();
  }
}

$('tab-sim').onclick = () => {
  if (!info || info.mode === 'sim') { if (window.Rosbag.active) location.assign(url()); return; }
  // same number: the made-up /scan, /map and /tf would reach the car that was just watched
  if (info.domain === info.sim_domain && !confirm(T('The simulator uses ROS_DOMAIN_ID {0}, the same as the car. Turn the car off first. Start the simulator?', info.sim_domain))) return;
  go('sim');
};
tab.onclick = () => {
  if (!info) return;
  let last = null; try { last = localStorage.getItem('f1tenth_sym.domain'); } catch { /* private mode */ }
  field.value = info.mode === 'watch' ? info.domain : last ?? info.sim_domain;
  let lastIp = null; try { lastIp = localStorage.getItem('f1tenth_sym.car_ip'); } catch { /* private mode */ }
  ip.value = info.mode === 'watch' ? info.car_ip : lastIp ?? '';
  $('domain-msg').textContent = '';
  box.showModal(); field.select();
};
$('domain-cancel').onclick = () => box.close();
$('domain-form').onsubmit = e => {
  e.preventDefault();
  const domain = Number(field.value), carIp = ip.value.trim();
  box.close();
  try { localStorage.setItem('f1tenth_sym.domain', domain); localStorage.setItem('f1tenth_sym.car_ip', carIp); } catch { /* private mode */ }
  if (info.mode !== 'watch' || info.domain !== domain || info.car_ip !== carIp) return go('watch', domain, carIp);
  if (window.Rosbag.active) location.assign(url());
};
busy.addEventListener('cancel', e => e.preventDefault()); // Esc must not hide that we are waiting

window.Mode = { translate: t => { T = t; }, refresh, get info() { return info; } };
})();
