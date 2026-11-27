import asyncio

from app.dashboard import app
from app.registry import registry


async def test_stream_unsubscribes_when_browser_closes_without_new_telemetry():
    incoming = asyncio.Queue()
    outgoing = asyncio.Queue()
    scope = {
        "type": "websocket",
        "asgi": {"version": "3.0"},
        "path": "/ws",
        "root_path": "",
        "headers": [],
        "query_string": b"",
        "subprotocols": [],
    }

    await incoming.put({"type": "websocket.connect"})
    stream = asyncio.create_task(app(scope, incoming.get, outgoing.put))
    try:
        assert (await asyncio.wait_for(outgoing.get(), 1))["type"] == "websocket.accept"
        assert (await asyncio.wait_for(outgoing.get(), 1))["type"] == "websocket.send"
        await incoming.put({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(stream, 1)
        assert not registry._subscribers
    finally:
        if not stream.done():
            stream.cancel()
            await asyncio.gather(stream, return_exceptions=True)
