"""Локальный запуск центральной системы и веб-дашборда."""

import asyncio
import logging

import uvicorn

from .csms import start_ocpp_server
from .dashboard import app


async def main() -> None:
    host = "127.0.0.1"
    ocpp_server = await start_ocpp_server(host, 9000)
    web_server = uvicorn.Server(
        uvicorn.Config(app, host=host, port=8000, log_level="warning", loop="asyncio")
    )
    print(f"Дашборд  http://{host}:8000")
    print(f"OCPP     ws://{host}:9000/<ID станции>")
    try:
        await web_server.serve()
    finally:
        ocpp_server.close()
        await ocpp_server.wait_closed()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Остановлено.")
