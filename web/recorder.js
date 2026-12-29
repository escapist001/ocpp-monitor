import { powerInKw } from './telemetry.js';

function statusOf(station) {
  if (!station) return null;
  return station.online ? station.status || 'Connected' : 'Offline';
}

function reading(station) {
  // Карточка различает отсутствие показаний и измеренные 0 кВт.
  return station.meter == null ? null : powerInKw(station);
}

function compare(previous, current) {
  if (!previous) return [];
  const remaining = new Map(previous.map(station => [station.id, station]));
  const changes = [];
  let newReading = false;
  for (const station of current) {
    const { id } = station;
    const old = remaining.get(id);
    remaining.delete(id);
    const before = statusOf(old);
    const after = statusOf(station);
    if (before !== after) changes.push({ id, before, after });
    if (old && (old.online !== station.online || old.status !== station.status ||
        reading(old) !== reading(station))) newReading = true;
  }
  for (const [id, station] of remaining) {
    changes.push({ id, before: statusOf(station), after: null });
  }
  // Один heartbeat не занимает место в истории. При смене мощности кадр
  // нужен для графика, но перехода «Charging → Charging» в журнале нет.
  return newReading || changes.length ? changes : null;
}

export function createRecorder(limit = 180) {
  if (!Number.isSafeInteger(limit) || limit < 1) throw new RangeError('Invalid frame limit');
  const history = [];

  function capture(stations, at = Date.now()) {
    if (!Number.isFinite(at)) throw new RangeError('Invalid frame time');
    const index = history.findLastIndex(frame => frame.at <= at) + 1;
    const changes = compare(history[index - 1]?.stations, stations);
    if (changes === null) return false;
    const frame = { at, stations: structuredClone(stations), changes };

    // У запоздавшего снимка меняется только переход к соседнему кадру.
    // Одинаковое время оставляет события в порядке получения.
    const next = history[index];
    if (next) {
      const following = compare(stations, next.stations);
      if (following === null) history.splice(index, 1);
      else next.changes = following;
    }
    history.splice(index, 0, frame);
    if (history.length > limit) {
      const removed = history.shift();
      history[0].changes = [];
      if (removed === frame) return false;
    }
    return true;
  }

  return {
    capture,
    frames: () => structuredClone(history),
    clear() { history.length = 0; },
  };
}

// Это наблюдаемые интервалы журнала. Начало до первого кадра и исчезновение
// станции из данных не означают, что мы знаем время отказа или восстановления.
export function incidents(frames) {
  const events = [];
  const active = new Map();
  let previous = new Map();
  for (const [index, frame] of frames.entries()) {
    const current = new Map(frame.stations.map(s => [s.id, s]));
    for (const [id, event] of active) {
      const row = current.get(id);
      const status = statusOf(row);
      if (event.code === status) {
        event.last = index;
        continue;
      }
      event.next = status;
      event.end = index;
      active.delete(id);
    }
    for (const [id, station] of current) {
      const code = statusOf(station);
      if (active.has(id) || (code !== 'Faulted' && code !== 'Offline')) continue;
      const before = previous.get(id);
      const value = before?.online && before.status === 'Charging' &&
        ['W', 'kW'].includes(before.meter_unit) && before.meter != null &&
        Number.isFinite(Number(before.meter)) && Number(before.meter) >= 0 ? reading(before) : null;
      const event = { id, code, start: index, last: index, prior: statusOf(before), power: value };
      active.set(id, event);
      events.push(event);
    }
    previous = current;
  }
  return events.reverse();
}
