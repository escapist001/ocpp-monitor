"""Реестр станций и наблюдаемые разрывы связи за текущий запуск."""
import asyncio
from collections import deque
from datetime import datetime, timezone
import time


def _now():
    return datetime.now(timezone.utc).isoformat()


class StationRegistry:
    def __init__(self, *, clock=time.monotonic, now=_now, history_limit=100):
        if history_limit < 1:
            raise ValueError('history_limit must be positive')
        self.stations = {}
        self._subscribers = set()
        self._clock, self._now = clock, now
        self._active = {}
        self._closed = deque(maxlen=history_limit)
        self._serial = 0
        self.history_limit = history_limit

    def incidents(self):
        tick = self._clock()
        items = []
        for item in [*self._closed, *self._active.values()]:
            value = {k: v for k, v in item.items() if not k.startswith('_')}
            if value['ended_at'] is None:
                value['duration_seconds'] = max(0, tick - item['_started_tick'])
            value['duration_seconds'] = round(value['duration_seconds'], 1)
            items.append(value)
        return {'items': sorted(items, key=lambda x: x['id'], reverse=True),
                'active_count': len(self._active), 'resolved_count': len(self._closed),
                'history_limit': self.history_limit}

    def snapshot(self):
        return {'stations': [dict(s) for s in self.stations.values()], 'incidents': self.incidents()}

    async def subscribe(self):
        q = asyncio.Queue()
        self._subscribers.add(q)
        await q.put({'type': 'snapshot', 'data': self.snapshot()})
        return q

    def unsubscribe(self, q):
        self._subscribers.discard(q)

    def _broadcast(self, event):
        for q in list(self._subscribers):
            q.put_nowait(event)

    async def upsert(self, cp_id, **fields):
        station = dict(self.stations.get(cp_id, {'id': cp_id}))
        previous_online = station.get('online')
        station.update(fields)
        station['updated_at'] = self._now()
        self.stations[cp_id] = station
        changed = False
        # Повторный Offline не открывает ещё один инцидент. Первый контакт
        # не считается восстановлением: до наблюдения историю не выдумываем.
        if fields.get('online') is False and previous_online is True and cp_id not in self._active:
            self._serial += 1
            self._active[cp_id] = {'id': self._serial, 'station_id': cp_id,
                                  'started_at': self._now(), 'ended_at': None,
                                  'duration_seconds': 0, '_started_tick': self._clock()}
            changed = True
        elif fields.get('online') is True and cp_id in self._active:
            item = self._active.pop(cp_id)
            item['ended_at'] = self._now()
            # Монотонные часы сохраняют длительность при переводе системных часов.
            item['duration_seconds'] = max(0, self._clock() - item['_started_tick'])
            self._closed.append(item)
            changed = True
        self._broadcast({'type': 'station', 'data': dict(station)})
        if changed:
            self._broadcast({'type': 'incidents', 'data': self.incidents()})


registry = StationRegistry()
