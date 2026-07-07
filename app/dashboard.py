"""
Веб-дашборд (FastAPI).

Отдаёт три вещи:
  GET  /api/stations  — текущий срез всех станций (JSON), удобно для проверки/интеграций;
  WS   /ws            — живой поток событий: дашборд подписывается и получает обновления;
  /                   — статическая страница дашборда (web/index.html).
"""

from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from .registry import registry

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

app = FastAPI(title="OCPP Monitor", version="1.0")


@app.get("/api/stations")
async def get_stations():
    return registry.snapshot()


@app.websocket("/ws")
async def stream(websocket: WebSocket):
    await websocket.accept()
    queue = await registry.subscribe()
    try:
        while True:
            event = await queue.get()
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        registry.unsubscribe(queue)


# статику монтируем последней, чтобы /api и /ws имели приоритет
app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
