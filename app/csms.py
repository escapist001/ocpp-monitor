"""
CSMS — Charging Station Management System (центральная система).

Это «сервер зарядок»: реальные станции подключаются к нему по WebSocket и говорят
на языке OCPP 1.6. Наш класс ChargePoint описывает, как отвечать на каждое сообщение
станции (загрузка, пульс, смена статуса, показания счётчика, старт/стоп зарядки).

Используется настоящая библиотека `ocpp` — она знает схемы сообщений протокола,
поэтому мы работаем с осмысленными полями, а не с сырым JSON.
"""

import logging
from datetime import datetime, timezone

import websockets
from ocpp.routing import on
from ocpp.v16 import ChargePoint as BaseChargePoint
from ocpp.v16 import call_result
from ocpp.v16.enums import Action, AuthorizationStatus, RegistrationStatus

from .registry import registry

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s")
log = logging.getLogger("csms")
_connections = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ChargePoint(BaseChargePoint):
    """Обработчик одной подключённой станции. Каждое @on(...) — ответ на сообщение."""

    @on(Action.boot_notification)
    async def on_boot_notification(self, charge_point_vendor, charge_point_model, **kwargs):
        # Станция «представляется» при включении: модель и производитель.
        await registry.upsert(
            self.id, vendor=charge_point_vendor, model=charge_point_model,
            status="Available", online=True,
        )
        log.info("BootNotification от %s (%s / %s)", self.id, charge_point_vendor, charge_point_model)
        return call_result.BootNotification(
            current_time=_now(),
            interval=10,               # как часто станции слать heartbeat, сек
            status=RegistrationStatus.accepted,
        )

    @on(Action.heartbeat)
    async def on_heartbeat(self, **kwargs):
        # «Пульс» — станция жива. Обновляем отметку времени.
        await registry.upsert(self.id, last_heartbeat=_now(), online=True)
        return call_result.Heartbeat(current_time=_now())

    @on(Action.status_notification)
    async def on_status_notification(self, connector_id, error_code, status, **kwargs):
        # Смена статуса коннектора: Available / Charging / Faulted и т.д.
        await registry.upsert(
            self.id, status=status, connector_id=connector_id,
            error_code=error_code, online=True,
        )
        return call_result.StatusNotification()

    @on(Action.meter_values)
    async def on_meter_values(self, connector_id, meter_value, **kwargs):
        # Показания счётчика во время зарядки — вытаскиваем последнее значение мощности.
        value, unit = None, None
        try:
            sampled = meter_value[-1]["sampled_value"][0]
            value, unit = sampled.get("value"), sampled.get("unit")
        except (IndexError, KeyError, TypeError):
            pass
        await registry.upsert(self.id, meter=value, meter_unit=unit, online=True)
        return call_result.MeterValues()

    @on(Action.authorize)
    async def on_authorize(self, id_tag, **kwargs):
        # Проверка карты/тега пользователя. В демо принимаем всех.
        return call_result.Authorize(id_tag_info={"status": AuthorizationStatus.accepted})

    @on(Action.start_transaction)
    async def on_start_transaction(self, connector_id, id_tag, meter_start, timestamp, **kwargs):
        await registry.upsert(self.id, status="Charging", session_start=timestamp, online=True)
        tx_id = int(datetime.now(timezone.utc).timestamp()) % 1_000_000
        return call_result.StartTransaction(
            transaction_id=tx_id,
            id_tag_info={"status": AuthorizationStatus.accepted},
        )

    @on(Action.stop_transaction)
    async def on_stop_transaction(self, meter_stop, timestamp, transaction_id, **kwargs):
        await registry.upsert(self.id, status="Available", session_start=None, meter=None, online=True)
        return call_result.StopTransaction()


async def on_connect(websocket):
    """Вызывается на каждое новое подключение станции.

    В websockets 16 путь подключения лежит в websocket.request.path.
    Из пути берём id станции: ws://host:9000/CP_1  ->  CP_1
    """
    path = websocket.request.path
    cp_id = path.strip("/") or "unknown"

    # Проверяем, что станция говорит на нашем субпротоколе.
    if websocket.subprotocol != "ocpp1.6":
        log.warning("%s подключилась без субпротокола ocpp1.6", cp_id)

    # Позднее закрытие старого сокета не должно отключить уже новую сессию.
    _connections[cp_id] = websocket
    cp = ChargePoint(cp_id, websocket)
    await registry.upsert(cp_id, status="Connected", online=True)
    log.info("Станция %s подключилась", cp_id)
    try:
        await cp.start()   # бесконечный цикл: слушаем сообщения станции
    except websockets.ConnectionClosed:
        pass
    finally:
        if _connections.get(cp_id) is websocket:
            _connections.pop(cp_id, None)
            await registry.upsert(cp_id, online=False, status="Offline")
            log.info("Станция %s отключилась", cp_id)


async def start_ocpp_server(host: str = "0.0.0.0", port: int = 9000):
    """Поднять WebSocket-сервер OCPP, к которому подключаются станции."""
    server = await websockets.serve(on_connect, host, port, subprotocols=["ocpp1.6"])
    log.info("OCPP CSMS слушает ws://%s:%d", host, port)
    return server
