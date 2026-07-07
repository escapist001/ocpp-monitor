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
from datetime import datetime, timezone

import websockets
from ocpp.v16 import ChargePoint as BaseChargePoint
from ocpp.v16 import call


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


VENDORS = ["ABB", "Schneider", "EVBox", "Wallbox", "PortfolioSim"]
MODELS = ["Terra 54", "EVlink Pro", "Elvi", "Pulsar Plus", "DemoDC-60"]


async def run_station(index: int):
    cp_id = f"CP_{index:02d}"
    uri = f"ws://localhost:9000/{cp_id}"
    async with websockets.connect(uri, subprotocols=["ocpp1.6"]) as ws:
        cp = SimStation(cp_id, ws)
        asyncio.ensure_future(cp.start())        # слушаем ответы CSMS в фоне

        await cp.boot(random.choice(MODELS), random.choice(VENDORS))
        await cp.status("Available")

        while True:
            await cp.heartbeat()
            # с некоторой вероятностью станция уходит в «зарядку»
            if random.random() < 0.45:
                await cp.status("Charging")
                for _ in range(random.randint(2, 4)):
                    await cp.meter(random.randint(3_000, 22_000))
                    await asyncio.sleep(random.uniform(1.5, 3))
                await cp.status("Available")
            # изредка имитируем неисправность
            elif random.random() < 0.08:
                await cp.status("Faulted")
                await asyncio.sleep(3)
                await cp.status("Available")

            await asyncio.sleep(random.uniform(3, 6))


async def main(n: int):
    print(f"Поднимаю {n} станций, подключаюсь к ws://localhost:9000 ...")
    await asyncio.gather(*(run_station(i + 1) for i in range(n)))


if __name__ == "__main__":
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    try:
        asyncio.run(main(count))
    except KeyboardInterrupt:
        print("Симулятор остановлен.")
