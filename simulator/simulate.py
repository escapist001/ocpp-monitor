"""
Симулятор зарядных станций.

Настоящих станций под рукой нет, поэтому мы их эмулируем: каждая «станция» —
это OCPP-клиент, который подключается к нашему CSMS и ведёт себя как живая:
представляется при загрузке, шлёт пульс, иногда начинает «заряжать» и передаёт
показания счётчика, потом освобождается.

Запуск:  python simulator/simulate.py 6     (6 — сколько станций поднять)
"""

import asyncio
import random
import sys
from contextlib import suppress
from datetime import datetime, timezone

from ocpp.v16 import ChargePoint as BaseChargePoint
from ocpp.v16 import call
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SimStation(BaseChargePoint):
    async def boot(self, model: str, vendor: str):
        await self.call(call.BootNotification(charge_point_model=model, charge_point_vendor=vendor))

    async def heartbeat(self):
        await self.call(call.Heartbeat())

    async def status(self, value: str):
        await self.call(call.StatusNotification(connector_id=1, error_code="NoError", status=value))

    async def meter(self, watts: int):
        await self.call(call.MeterValues(connector_id=1, meter_value=[{
            "timestamp": _now(),
            "sampled_value": [{
                "value": str(watts),
                "measurand": "Power.Active.Import",
                "unit": "W",
            }],
        }]))


MODELS = ("Demo AC", "Demo DC")


async def run_station(index: int):
    cp_id = f"CP_{index:02d}"
    uri = f"ws://127.0.0.1:9000/{cp_id}"
    async with connect(uri, subprotocols=["ocpp1.6"]) as ws:
        cp = SimStation(cp_id, ws)
        receiver = asyncio.create_task(cp.start())
        try:
            await cp.boot(MODELS[index % len(MODELS)], "PortfolioSim")
            await cp.status("Available")
            await asyncio.sleep(index % 3)
            while not receiver.done():
                await cp.heartbeat()
                await cp.status("Charging")
                for _ in range(3):
                    await cp.meter(random.randint(3_000, 22_000))
                    await asyncio.sleep(2)
                await cp.status("Available")
                await asyncio.sleep(4)
        finally:
            receiver.cancel()
            with suppress(asyncio.CancelledError, ConnectionClosed):
                await receiver


async def main(n: int):
    print(f"Запускаю {n} станций, подключаюсь к ws://127.0.0.1:9000")
    await asyncio.gather(*(run_station(i + 1) for i in range(n)))


if __name__ == "__main__":
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    try:
        asyncio.run(main(count))
    except KeyboardInterrupt:
        print("Симулятор остановлен.")
