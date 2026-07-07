"""
Реестр станций — единый источник правды о состоянии всех зарядных станций.

Здесь же живёт механизм «подписки»: дашборд открывает WebSocket, подписывается,
и при любом изменении состояния станции получает событие. Так дашборд обновляется
в реальном времени, без опроса сервера по таймеру.

Оба сервера (OCPP и веб-дашборд) работают в одном процессе и одном event loop,
поэтому им достаточно общего объекта в памяти — без внешней базы или брокера.
"""

import asyncio
from datetime import datetime, timezone


def _now() -> str:
    """Текущее время в формате ISO 8601 с таймзоной — так его ждёт протокол OCPP."""
    return datetime.now(timezone.utc).isoformat()


class StationRegistry:
    def __init__(self) -> None:
        # id станции -> словарь с её состоянием
        self.stations: dict[str, dict] = {}
        # очереди подписчиков (каждый открытый дашборд = одна очередь)
        self._subscribers: set[asyncio.Queue] = set()

    def snapshot(self) -> dict:
        """Полный текущий срез — отдаём новому дашборду сразу после подключения."""
        return {"stations": list(self.stations.values())}

    async def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subscribers.add(q)
        # сразу шлём полный срез, чтобы дашборд не ждал первого изменения
        await q.put({"type": "snapshot", "data": self.snapshot()})
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def _broadcast(self, event: dict) -> None:
        """Разослать событие всем подписанным дашбордам."""
        for q in list(self._subscribers):
            q.put_nowait(event)

    async def upsert(self, cp_id: str, **fields) -> None:
        """Создать или обновить станцию и разослать изменение подписчикам."""
        station = self.stations.get(cp_id, {"id": cp_id})
        station.update(fields)
        station["updated_at"] = _now()
        self.stations[cp_id] = station
        self._broadcast({"type": "station", "data": station})


# единый экземпляр на весь процесс
registry = StationRegistry()
