"""Повторяемый разрыв и восстановление связи двух локальных станций.

Запуск: python -m simulator.incidents --port 9000
Подключается только к 127.0.0.1. Настоящие зарядные устройства не нужны.
"""
import argparse
import asyncio
import websockets
from simulator.simulate import SimStation


async def connection(name, port, hold):
    async with websockets.connect(f'ws://127.0.0.1:{port}/{name}', subprotocols=['ocpp1.6']) as ws:
        cp = SimStation(name, ws)
        reader = asyncio.create_task(cp.start())
        try:
            await cp.boot('Connection demo', 'Simulator')
            await cp.heartbeat()
            await asyncio.sleep(hold)
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)


async def main(port):
    await asyncio.gather(connection('DEMO_RECOVERED',port,1),connection('DEMO_OFFLINE',port,1))
    await asyncio.sleep(3)
    print('DEMO_RECOVERED reconnecting; DEMO_OFFLINE stays disconnected',flush=True)
    await connection('DEMO_RECOVERED',port,30)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=9000)
    asyncio.run(main(parser.parse_args().port))
