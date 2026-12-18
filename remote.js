'use strict';
const byId = id => document.getElementById(id);
const defaultTip = byId('tip').textContent;
const rings = document.querySelectorAll('i');
const storageKey = 'reading-remote';
let code = location.hash.slice(1);
let key = '';
if (/^[a-zA-Z0-9_-]{32}$/.test(code)) {
  // Retrying a lost first response must present the same tab key.
  key = Array.from(crypto.getRandomValues(new Uint8Array(16)),
    b => b.toString(16).padStart(2, '0')).join('');
} else {
  code = '';
  try { key = sessionStorage.getItem(storageKey) || ''; } catch {}
}
if (location.hash) history.replaceState(null, '', location.pathname + location.search);

let online = false, paused = false, failures = 0;
let mode = 'idle', originX = 0, lastY = 0, span = 0;
let flight = null, timer, tipTimer;
let pending = [], updated = 0;

const settings = byId('settings');
const rates = {scroll: 1, zoom: 1};
function setRate(name, value) {
  const slider = byId(name + 'Rate');
  slider.value = value;
  rates[name] = slider.valueAsNumber / 100;
  byId(name + 'Value').value = rates[name].toFixed(1) + '×';
  slider.setAttribute('aria-valuetext', rates[name].toFixed(1) + ' 倍');
}

for (const name of Object.keys(rates)) {
  const slider = byId(name + 'Rate');
  const pref = 'reading-remote-' + name;
  let saved;
  try { saved = localStorage.getItem(pref); } catch {}
  setRate(name, saved || 100);
  slider.oninput = () => {
    setRate(name, slider.value);
    try { localStorage.setItem(pref, slider.value); } catch {}
  };
}
byId('tune').onclick = () => { rest(); settings.showModal(); };
byId('done').onclick = () => settings.close();
byId('resetRates').onclick = () => {
  for (const name of Object.keys(rates)) {
    setRate(name, 100);
    try { localStorage.removeItem('reading-remote-' + name); } catch {}
  }
};

function rest(next = 'idle') {
  mode = next;
  document.body.classList.remove('touching');
  for (const ring of rings) ring.hidden = true;
}

function show(status, title = '', hint = '') {
  rest();
  online = !title;
  if (!online && settings.open) settings.close();
  document.body.classList.toggle('online', online);
  byId('guide').hidden = !online;
  byId('message').hidden = online;
  byId('status').textContent = status;
  byId('title').textContent = title;
  byId('hint').textContent = hint;
  byId('retry').hidden = online || !failures;
}

function cancel() {
  clearTimeout(timer);
  const old = flight;
  flight = null;
  old?.abort();
  pending = [];
  rest();
}

function expired() {
  cancel();
  failures = 0;
  key = code = '';
  try { sessionStorage.removeItem(storageKey); } catch {}
  show('未连接', '请重新扫码', '使用电脑上的新二维码。如果没有显示二维码，点「重新配对」。');
}

function failed(request) {
  if (flight !== request) return;
  // Start the next attempt independently of Safari dispatching a close event.
  cancel();
  failures++;
  show('未连接', '正在重连', '请在电脑上打开遥控器，确认手机和电脑连接同一 Wi-Fi。');
  timer = setTimeout(send, Math.min(1500, failures * 300));
}

async function send() {
  if (flight || paused || document.hidden) return;
  if (!/^[a-f0-9]{32}$/.test(key)) return expired();
  clearTimeout(timer);
  const request = flight = new AbortController();
  const commands = pending;
  pending = [];
  timer = setTimeout(() => failed(request), 1500);
  try {
    const response = await fetch('/input', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({key, code: code || undefined, commands}),
      cache: 'no-store', signal: request.signal
    });
    if (flight !== request) return;
    if (response.status === 423) {
      cancel();
      failures = 0;
      show('已暂停', '电脑已锁定', '解锁电脑后会自动恢复连接。');
      timer = setTimeout(send, 1500);
      return;
    }
    if (response.status === 403 || response.status === 404) return expired();
    if (response.status !== 204 && response.status !== 409) return failed(request);
    clearTimeout(timer);
    flight = null;
    failures = 0;
    if (code) {
      try { sessionStorage.setItem(storageKey, key); } catch {}
      code = '';
    }
    if (!online) show('已连接');
    if (response.status === 409) {
      byId('tip').textContent = '操作受阻，请查看电脑端的提示';
      clearTimeout(tipTimer);
      tipTimer = setTimeout(() => { byId('tip').textContent = defaultTip; }, 3000);
    }
    if (performance.now() - updated > 300) pending = [];
    if (pending.length) send();
    else timer = setTimeout(send, 4000);
  } catch {
    failed(request);
  }
}

// Keep at most one request in flight. Accumulate continuous motion during
// the Wi-Fi round trip, never replay failed or pre-suspension input.
function enqueue(command) {
  updated = performance.now();
  const last = pending.length - 1;
  if (command[0] === 'w' && pending[last]?.[0] === 'w') {
    const sum = Number(pending[last].slice(1)) + Number(command.slice(1));
    if (sum) pending[last] = 'w' + Math.max(-480, Math.min(480, sum));
    else pending.pop();
  } else if (pending.length < 8) {
    pending.push(command);
  }
  if (!flight && pending.length) send();
}

function pause() {
  paused = true;
  cancel();
}

function resume() {
  if (document.hidden || (!paused && flight)) return;
  paused = false;
  clearTimeout(timer);
  send();
}

document.addEventListener('visibilitychange', () => document.hidden ? pause() : resume());
window.addEventListener('pagehide', pause);
window.addEventListener('pageshow', resume);
window.addEventListener('online', resume);
window.addEventListener('hashchange', () => {
  if (location.hash) location.reload();
});
byId('retry').onclick = () => { cancel(); resume(); };
resume();

function distance(touches) {
  const a = touches[0], b = touches[1];
  return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
}

function touch(event) {
  if (settings.open || event.target.closest?.('button, dialog')) return;
  if (event.cancelable) event.preventDefault();
  const pts = event.touches;
  const count = pts.length;
  if (!online || paused || !count) return rest();
  // Never interpret lifting just one finger after a pinch as a scroll.
  if (count > 2 || event.type === 'touchcancel' || event.type === 'touchend') {
    return rest('ignore');
  }
  if (mode === 'ignore') return;
  if (event.type === 'touchstart') {
    if (count === 1) {
      mode = 'pending';
      originX = pts[0].clientX;
      lastY = pts[0].clientY;
    } else {
      mode = 'zoom';
      span = distance(pts);
    }
    document.body.classList.add('touching');
  }
  if (mode === 'idle') return;
  for (let i = 0; i < count; i++) {
    rings[i].hidden = false;
    rings[i].style.transform = 'translate(' + pts[i].clientX + 'px,' + pts[i].clientY + 'px)';
  }
  if (event.type !== 'touchmove') return;
  if (count === 2 && mode === 'zoom') {
    const spacing = 30 / rates.zoom;
    const steps = Math.trunc((distance(pts) - span) / spacing);
    span += steps * spacing;
    for (let i = 0; i < Math.min(4, Math.abs(steps)); i++) {
      enqueue(steps > 0 ? 'z1' : 'z-1');
    }
  } else if (count === 1 && (mode === 'pending' || mode === 'scroll')) {
    const dy = pts[0].clientY - lastY;
    if (mode === 'pending') {
      if (Math.abs(dy) < 5 || Math.abs(dy) < Math.abs(pts[0].clientX - originX)) return;
      mode = 'scroll';
    }
    // Up is negative on both the screen Y axis and the Windows wheel (scroll down).
    const units = 2 * rates.scroll;
    const delta = Math.round(dy * units);
    lastY += delta / units;
    if (delta) enqueue('w' + Math.max(-480, Math.min(480, delta)));
  }
}

for (const type of ['touchstart', 'touchmove', 'touchend', 'touchcancel']) {
  document.addEventListener(type, touch, {passive: false});
}
// Cancel Safari's own page pinch in addition to the standard touch events.
for (const type of ['gesturestart', 'gesturechange', 'gestureend']) {
  document.addEventListener(type, event => event.preventDefault(), {passive: false});
}
