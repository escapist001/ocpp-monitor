"""
Веб-дашборд (FastAPI).

Отдаёт три вещи:
  GET  /api/stations  — текущий срез всех станций (JSON), удобно для проверки/интеграций;
  WS   /ws            — живой поток событий: дашборд подписывается и получает обновления;
  /                   — статическая страница дашборда (web/index.html).
"""

import asyncio
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from .registry import registry

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

app = FastAPI(title="OCPP Monitor", version="1.0")


@app.get("/api/stations")
async def get_stations():
    return registry.snapshot()


async def send_events(websocket: WebSocket, queue: asyncio.Queue):
    while True:
        event = await queue.get()
        try:
            await websocket.send_json(event)
        finally:
            queue.task_done()


async def wait_for_disconnect(websocket: WebSocket):
    # Дашборд только читает. Следим за отключением даже в паузах телеметрии.
    while (await websocket.receive())["type"] != "websocket.disconnect":
        pass


@app.websocket("/ws")
async def stream(websocket: WebSocket):
    await websocket.accept()
    queue = await registry.subscribe()
    tasks = {
        asyncio.create_task(send_events(websocket, queue)),
        asyncio.create_task(wait_for_disconnect(websocket)),
    }
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except WebSocketDisconnect:
        pass
    finally:
        registry.unsubscribe(queue)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


# статику монтируем последней, чтобы /api и /ws имели приоритет
app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
