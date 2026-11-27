"""Тесты реестра станций: хранение состояния и рассылка событий подписчикам."""

import asyncio

import pytest

from app.registry import StationRegistry


async def test_upsert_creates_station():
    reg = StationRegistry()
    await reg.upsert("CP_1", status="Available", online=True)

    assert "CP_1" in reg.stations
    st = reg.stations["CP_1"]
    assert st["id"] == "CP_1"
    assert st["status"] == "Available"
    assert st["online"] is True
    assert "updated_at" in st  # отметка времени проставляется автоматически


async def test_upsert_merges_fields():
    """Повторный upsert обновляет только переданные поля, остальное сохраняется."""
    reg = StationRegistry()
    await reg.upsert("CP_1", vendor="ABB", model="Terra", status="Available")
    await reg.upsert("CP_1", status="Charging")

    st = reg.stations["CP_1"]
    assert st["status"] == "Charging"   # обновилось
    assert st["vendor"] == "ABB"        # осталось с прошлого раза
    assert st["model"] == "Terra"


async def test_snapshot_lists_all_stations():
    reg = StationRegistry()
    await reg.upsert("CP_1", status="Available")
    await reg.upsert("CP_2", status="Charging")

    snap = reg.snapshot()
    ids = {s["id"] for s in snap["stations"]}
    assert ids == {"CP_1", "CP_2"}


async def test_subscribe_receives_initial_snapshot():
    """Новый подписчик сразу получает полный срез, без ожидания первого изменения."""
    reg = StationRegistry()
    await reg.upsert("CP_1", status="Available")

    q = await reg.subscribe()
    event = await asyncio.wait_for(q.get(), timeout=1)

    assert event["type"] == "snapshot"
    assert event["data"]["stations"][0]["id"] == "CP_1"


async def test_upsert_broadcasts_to_subscribers():
    """Изменение станции рассылается всем открытым дашбордам."""
    reg = StationRegistry()
    q = await reg.subscribe()
    await asyncio.wait_for(q.get(), timeout=1)  # снимаем стартовый snapshot

    await reg.upsert("CP_9", status="Charging")
    event = await asyncio.wait_for(q.get(), timeout=1)

    assert event["type"] == "station"
    assert event["data"]["id"] == "CP_9"
    assert event["data"]["status"] == "Charging"


async def test_unsubscribe_stops_delivery():
    reg = StationRegistry()
    q = await reg.subscribe()
    await asyncio.wait_for(q.get(), timeout=1)  # стартовый snapshot

    reg.unsubscribe(q)
    await reg.upsert("CP_1", status="Available")

    # после отписки очередь больше не наполняется
    with pytest.raises(asyncio.QueueEmpty):
        q.get_nowait()


async def test_broadcast_to_multiple_subscribers():
    reg = StationRegistry()
    q1 = await reg.subscribe()
    q2 = await reg.subscribe()
    for q in (q1, q2):
        await asyncio.wait_for(q.get(), timeout=1)  # стартовые snapshot'ы

    await reg.upsert("CP_1", status="Faulted")

    for q in (q1, q2):
        event = await asyncio.wait_for(q.get(), timeout=1)
        assert event["data"]["status"] == "Faulted"


async def test_queued_events_keep_the_state_when_they_were_sent():
    reg = StationRegistry()
    await reg.upsert("CP_1", status="Available")
    queue = await reg.subscribe()
    await reg.upsert("CP_1", status="Charging")
    await reg.upsert("CP_1", status="Offline")

    assert queue.get_nowait()["data"]["stations"][0]["status"] == "Available"
    assert queue.get_nowait()["data"]["status"] == "Charging"
    assert queue.get_nowait()["data"]["status"] == "Offline"


async def test_slow_subscriber_catches_up_with_a_bounded_queue():
    reg = StationRegistry()
    queue = await reg.subscribe()
    for index in range(200):
        await reg.upsert("CP_1", meter=index)

    assert 0 < queue.qsize() <= queue.maxsize
    assert queue.get_nowait()["type"] == "snapshot"
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    assert events[-1]["data"]["meter"] == 199
