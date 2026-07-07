"""
Точка входа: поднимает оба сервера в одном event loop.

  - OCPP CSMS       на ws://localhost:9000  (сюда подключаются станции)
  - веб-дашборд     на http://localhost:8000 (сюда заходит человек)

Запуск из корня проекта:  python -m app.main
"""

import asyncio

import uvicorn

from .csms import start_ocpp_server
from .dashboard import app


async def main() -> None:
    # 1) сервер для станций
    await start_ocpp_server(host="0.0.0.0", port=9000)

    # 2) веб-сервер дашборда в том же цикле
    config = uvicorn.Config(app, host="0.0.0.0", port=8000, log_level="warning", loop="asyncio")
    server = uvicorn.Server(config)
    print("\n  Дашборд:  http://localhost:8000")
    print("  OCPP:     ws://localhost:9000/<ID станции>\n")
    await server.serve()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Остановлено.")
