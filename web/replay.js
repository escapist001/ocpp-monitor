import { createRecorder, incidents } from './recorder.js';
import { summarize } from './telemetry.js';

export function mountReplay(labels) {
  const recorder = createRecorder(180);
  const el = (id) => document.getElementById('record-' + id);
  const panel = document.getElementById('replay');
  const range = el('position');
  const select = el('station');
  const format = new Intl.DateTimeFormat('ru-RU', { timeStyle: 'medium' });
  const label = (code) => labels.get(code) ?? code ?? 'Вне сети';
  let frozen;
  let frames = [];
  let scope = [];

  const kind = el('event-kind');
  const list = el('events');
  const expand = el('more');
  let limit = 5;

  function renderEvents() {
    const events = incidents(frames).filter(item => !kind.value || item.code === kind.value);
    const rows = events.slice(0, limit).map(item => {
      const row = document.createElement('button');
      row.type = 'button';
      row.dataset.state = item.code;
      row.dataset.index = item.start;
      const head = document.createElement('b');
      head.textContent = item.id;
      const tag = document.createElement('span');
      tag.textContent = item.code === 'Offline' ? 'Нет связи' : 'Ошибка';
      const time = document.createElement('time');
      const first = format.format(frames[item.start].at);
      time.textContent = (item.prior ? '' : '≤ ') + first;
      const detail = document.createElement('small');
      const change = item.end === undefined ? 'В последнем кадре' :
        (item.next ? 'Затем ' + label(item.next).toLowerCase() : 'Нет данных') + ' · ' + format.format(frames[item.end].at);
      detail.textContent = (item.power == null ? '' : 'До сбоя ' + item.power.toFixed(1).replace('.', ',') + ' кВт · ') + change;
      row.append(time, head, tag, detail);
      row.addEventListener('click', () => {
        frozen ??= scope;
        range.value = String(item.start);
        renderMoment();
        range.focus();
        range.scrollIntoView({ block: 'center', behavior: 'instant' });
      });
      return row;
    });
    el('total').textContent = String(events.length);
    el('empty').hidden = !!events.length;
    expand.hidden = events.length <= limit;
    list.replaceChildren(...rows);
    markEvent();
  }

  function markEvent() {
    list.querySelectorAll('button').forEach(button => {
      button.setAttribute('aria-current', String(button.dataset.index === range.value));
    });
  }
  // Перед ручным разбором останавливаем только просмотр, иначе новые
  // события сдвинут кнопки под пальцем. Сбор показаний идёт дальше.
  const freeze = () => {
    frozen ??= scope;
    renderMoment();
  };
  list.addEventListener('focusin', freeze);
  kind.addEventListener('change', () => {
    freeze();
    limit = 5;
    renderEvents();
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
      list.animate?.([{opacity: .45, transform: 'translateX(6px)'}, {opacity: 1, transform: 'none'}], {duration: 160});
    }
  });
  expand.addEventListener('click', () => {
    freeze();
    const first = limit;
    limit += 10;
    renderEvents();
    list.children[first]?.focus();
  });

  function renderMoment() {
    markEvent();
    const index = Number(range.value);
    const frame = frames[index];
    if (!frame) return;
    const { stations, changes, at } = frame;
    const kw = summarize(stations).power.toFixed(1);
    el('power').textContent = kw + ' кВт';
    el('time').textContent = format.format(at);
    el('time').dateTime = new Date(at).toISOString();
    el('index').textContent = (index + 1) + ' из ' + frames.length;
    el('mode').textContent = frozen ? 'Просмотр записи' : 'Последние данные';
    el('now').disabled = !frozen;
    range.setAttribute('aria-valuetext', [format.format(at), kw + ' кВт', el('index').textContent].join(', '));
    el('chart').querySelector('.current')?.classList.remove('current');
    el('chart').children[index]?.classList.add('current');
    const before = new Map(changes.map(item => [item.id, item]));
    const lines = stations.map(item => {
      const current = item.online ? item.status || 'Connected' : 'Offline';
      const diff = before.get(item.id);
      before.delete(item.id);
      return [item.id, diff ? label(diff.before) + ' → ' + label(diff.after) : label(current), current];
    });
    for (const change of before.values()) lines.push([change.id, label(change.before) + ' → Нет данных', null]);
    if (!lines.length) lines.push(['—', 'Нет данных в этот момент', null]);
    el('log').replaceChildren(...lines.map(([id, state, code]) => {
      const row = document.createElement('li');
      const name = document.createElement('b');
      name.textContent = id;
      const text = document.createElement('span');
      text.textContent = state;
      text.dataset.state = code || '';
      row.append(name, text);
      return row;
    }));
  }

  function refresh() {
    scope = frozen ?? recorder.frames();
    if (!scope.length) return;
    const ids = new Set(scope.flatMap(f => [...f.stations, ...f.changes].map(s => s.id)));
    const selected = select.value;
    if (select.length !== ids.size + 1 || [...ids].some((id, i) => select.options[i+1]?.value !== id)) {
      select.replaceChildren(new Option('Вся сеть', ''), ...[...ids].map(id => new Option(id, id)));
      if (ids.has(selected)) select.value = selected;
    }
    const match = station => !select.value || station.id === select.value;
    frames = scope.map(f => ({
      at: f.at, changes: f.changes.filter(match), stations: f.stations.filter(match),
    }));
    const power = frames.map(item => summarize(item.stations).power);
    const max = Math.max(...power, 1);
    el('chart').replaceChildren(...power.map(n => {
      const bar = document.createElement('i');
      bar.style.height = Math.max(3, 100 * n / max) + '%';
      return bar;
    }));
    range.max = String(frames.length - 1);
    range.disabled = frames.length === 1;
    if (!frozen) range.value = range.max;
    document.getElementById('recorder').hidden = false;
    renderEvents();
    renderMoment();
  }

  // Новые сообщения продолжают поступать. При перемотке фиксируем видимый отрезок.
  range.addEventListener('input', () => {
    frozen ??= scope;
    renderMoment();
  });
  el('now').addEventListener('click', () => {
    frozen = undefined;
    refresh();
    range.focus();
  });
  select.addEventListener('change', refresh);
  panel.addEventListener('toggle', () => {
    if (panel.open) refresh();
    else frozen = undefined;
  });
  el('save').addEventListener('click', () => {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([JSON.stringify({ version: 1, station: select.value || null, frames }, null, 2)], { type: 'application/json' }));
    link.download = 'ocpp-' + frames[0].at + '.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 2000);
  });
  let pending = false;
  return (list) => {
    if (!recorder.capture(list, Date.now()) || pending) return;
    pending = true;
    requestAnimationFrame(() => {
      pending = false;
      const latest = recorder.frames();
      el('count').textContent = format.format(latest[0].at) + ' – ' + format.format(latest.at(-1).at);
      if (panel.open && !frozen) refresh();
    });
  };
}
