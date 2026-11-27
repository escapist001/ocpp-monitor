import asyncio
import json

from websockets.asyncio.client import connect

from app.csms import start_ocpp_server
from app.registry import registry


async def test_reconnecting_station_keeps_new_connection_online():
    server = await start_ocpp_server(port=0)
    port = server.sockets[0].getsockname()[1]
    address = f"ws://127.0.0.1:{port}/CP_1"

    try:
        async with asyncio.timeout(3):
            async with connect(address, subprotocols=["ocpp1.6"]) as previous:
                async with connect(address, subprotocols=["ocpp1.6"]) as current:
                    await current.send(json.dumps([
                        2, "boot", "BootNotification",
                        {"chargePointVendor": "Demo", "chargePointModel": "AC"},
                    ]))
                    assert json.loads(await current.recv())[2]["status"] == "Accepted"
                    await previous.wait_closed()
                    assert registry.stations["CP_1"]["status"] == "Available"
                    assert registry.stations["CP_1"]["online"]
    finally:
        server.close()
        await server.wait_closed()
