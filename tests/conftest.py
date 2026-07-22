"""Общие фикстуры тестов.

Реестр станций — глобальный синглтон (один процесс = одно состояние).
Перед каждым тестом чистим его, чтобы тесты не влияли друг на друга.
"""

import pytest

from app.registry import registry


@pytest.fixture(autouse=True)
def clean_registry():
    registry.stations.clear()
    registry._subscribers.clear()
    yield
    registry.stations.clear()
    registry._subscribers.clear()


class DummyConnection:
    """Заглушка WebSocket-соединения: обработчикам оно не нужно, а конструктору — да."""

    subprotocol = "ocpp1.6"

    async def send(self, *_):  # pragma: no cover - в юнит-тестах не вызывается
        pass

    async def recv(self):  # pragma: no cover
        pass


@pytest.fixture
def charge_point():
    """Готовый обработчик станции с id 'CP_1' и заглушкой соединения."""
    from app.csms import ChargePoint
    return ChargePoint("CP_1", DummyConnection())
