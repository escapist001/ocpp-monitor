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
