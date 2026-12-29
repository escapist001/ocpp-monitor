import { mountReplay } from './replay.js';
import { startDemo } from './demo.js';
import { powerInKw, summarize } from './telemetry.js';

const STATUSES = new Map([
  ['Charging', 'Заряжается'],
  ['Available', 'Свободна'],
  ['Faulted', 'Неисправна'],
  ['Offline', 'Офлайн'],
  ['Connected', 'Подключена'],
  ['Preparing', 'Подготовка'],
  ['SuspendedEVSE', 'Пауза станции'],
  ['SuspendedEV', 'Пауза автомобиля'],
  ['Finishing', 'Завершение'],
  ['Reserved', 'Зарезервирована'],
  ['Unavailable', 'Недоступна'],
]);
const capture = mountReplay(STATUSES);
const SAMPLE_INTERVAL_MS = 250;
const HISTORY_SIZE = 140;

const element = (id) => document.getElementById(id);
const grid = element('grid');
const empty = element('empty');
const template = element('station-card');
const cards = new Map();
const stations = new Map();
const filters = element('station-filters');
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const numbers = new Map([
  ['total', element('c-total')],
  ['charging', element('c-charging')],
  ['available', element('c-available')],
  ['offline', element('c-offline')],
  ['power', element('power')],
  ['peak', element('c-peak')],
]);

let totals = { ...summarize([]), peak: 0 };
const displayed = { ...totals };
let lastFrame = performance.now();
let lastSample = 0;
const history = [];
let selectedStatus = 'all';
let demoPaused = false;

function timeSinceHeartbeat(iso) {
  const last = Date.parse(iso);
  if (!Number.isFinite(last)) return '';
  const seconds = Math.max(0, Math.floor((Date.now() - last) / 1000));
  return seconds < 60 ? seconds + ' с назад' : Math.floor(seconds / 60) + ' мин назад';
}

function renderStation(station) {
  let card = cards.get(station.id);
  if (!card) {
    card = template.content.firstElementChild.cloneNode(true);
    cards.set(station.id, card);
    grid.append(card);
  }

  const status = station.status || 'Connected';
  const previousStatus = card.dataset.s;
  card.dataset.s = status;
  if (previousStatus && previousStatus !== status && !reducedMotion.matches) {
    card.classList.remove('flash');
    // Перезапуск CSS-анимации при последовательных сменах статуса.
    void card.offsetWidth;
    card.classList.add('flash');
  }

  const chip = card.querySelector('.chip');
  chip.dataset.s = status;
  chip.textContent = STATUSES.get(status) ?? status;
  card.querySelector('.cid').textContent = station.id;
  card.querySelector('.model').textContent = [station.vendor, station.model].filter(Boolean).join(' · ') || '—';
  card.querySelector('.connector').textContent = 'коннектор ' + (station.connector_id ?? '—');
  card.querySelector('.heartbeat').textContent = timeSinceHeartbeat(station.last_heartbeat);

  const showPower = station.online && status === 'Charging' && station.meter != null;
  card.querySelector('.meter-reading').hidden = !showPower;
  card.querySelector('.meter-empty').hidden = showPower;
  card.querySelector('.meter-value').textContent = powerInKw(station).toFixed(1);
}

function updateTotals() {
  const snapshot = [...stations.values()];
  capture(snapshot);
  const current = summarize(snapshot);
  totals = { ...totals, ...current, peak: Math.max(totals.peak, current.power) };
  applyFilter();
}

function applyFilter() {
  let visible = 0;
  for (const [id, station] of stations) {
    const status = station.online ? station.status : 'Offline';
    const matches = selectedStatus === 'all' || selectedStatus === status;
    cards.get(id).hidden = !matches;
    if (matches) visible += 1;
  }
  empty.hidden = visible > 0;
  if (visible === 0) {
    empty.textContent = stations.size === 0
      ? 'Ждём подключения станций. Запусти симулятор, чтобы увидеть телеметрию.'
      : 'Станций с этим статусом пока нет.';
  }
}

function applyStation(station) {
  stations.set(station.id, station);
  renderStation(station);
  updateTotals();
}

function applySnapshot(snapshot) {
  stations.clear();
  for (const station of snapshot) {
    stations.set(station.id, station);
    renderStation(station);
  }
  // После перезапуска сервера новый снимок может уже не содержать прежние станции.
  for (const [id, card] of cards) {
    if (!stations.has(id)) {
      card.remove();
      cards.delete(id);
    }
  }
  updateTotals();
}

const canvas = element('spark');
const context = canvas.getContext('2d');

function drawHistory() {
  const { width, height } = canvas.getBoundingClientRect();
  if (!context || !width || !height) return;
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  const pixelWidth = Math.round(width * ratio);
  const pixelHeight = Math.round(height * ratio);
  if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
    canvas.width = pixelWidth;
    canvas.height = pixelHeight;
  }
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, width, height);
  if (history.length < 2) return;

  const highest = Math.max(1, ...history);
  const start = HISTORY_SIZE - history.length;
  context.beginPath();
  history.forEach((power, index) => {
    const x = (start + index) / (HISTORY_SIZE - 1) * width;
    const y = height - 3 - power / highest * (height - 8);
    if (index === 0) context.moveTo(x, y);
    else context.lineTo(x, y);
  });
  context.strokeStyle = '#88e2d2';
  context.lineWidth = 2;
  context.lineJoin = 'round';
  context.stroke();
}

function drawMetrics(now) {
  const elapsed = Math.min(now - lastFrame, 200);
  lastFrame = now;
  const progress = reducedMotion.matches ? 1 : Math.min(1, elapsed / 90);
  for (const [key, output] of numbers) {
    displayed[key] += (totals[key] - displayed[key]) * progress;
    if (Math.abs(totals[key] - displayed[key]) < 0.02) displayed[key] = totals[key];
    const digits = key === 'power' || key === 'peak' ? 1 : 0;
    const formatted = displayed[key].toFixed(digits);
    if (output.textContent !== formatted) output.textContent = formatted;
  }
  if (!demoPaused && now - lastSample >= SAMPLE_INTERVAL_MS) {
    lastSample = now;
    history.push(totals.power);
    if (history.length > HISTORY_SIZE) history.shift();
    drawHistory();
  }
  requestAnimationFrame(drawMetrics);
}

function setConnection(label, online) {
  element('conn').textContent = label;
  element('dot').classList.toggle('on', online);
}

function connectTelemetry() {
  const endpoint = new URL('/ws', location.href);
  endpoint.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const socket = new WebSocket(endpoint);
  socket.addEventListener('open', () => setConnection('В реальном времени', true));
  socket.addEventListener('close', () => {
    setConnection('Переподключение…', false);
    totals.power = 0;
    setTimeout(connectTelemetry, 1500);
  });
  socket.addEventListener('message', ({ data }) => {
    const event = JSON.parse(data);
    if (event.type === 'snapshot') applySnapshot(event.data.stations);
    if (event.type === 'station') applyStation(event.data);
  });
}

if (new URLSearchParams(location.search).has('demo') || location.hostname.endsWith('.github.io')) {
  element('demo-note').hidden = false;
  setConnection('Демо', false);
  const demo = startDemo(applySnapshot);
  const toggle = element('demo-toggle');
  toggle.hidden = false;
  toggle.addEventListener('click', () => {
    demoPaused = !demoPaused;
    if (demoPaused) demo.pause();
    else demo.resume();
    toggle.textContent = demoPaused ? 'Продолжить' : 'Пауза';
    setConnection(demoPaused ? 'Демо на паузе' : 'Демо', false);
  });
} else {
  connectTelemetry();
}

filters.addEventListener('click', (event) => {
  const control = event.target.closest('button[data-filter]');
  if (!control) return;
  selectedStatus = control.dataset.filter;
  for (const button of filters.querySelectorAll('button')) {
    button.setAttribute('aria-pressed', button === control ? 'true' : 'false');
  }
  applyFilter();
});

window.addEventListener('resize', drawHistory);
setInterval(() => {
  if (!demoPaused) stations.forEach(renderStation);
}, 15000);
requestAnimationFrame(drawMetrics);
