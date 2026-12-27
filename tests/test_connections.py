import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from app import csms
from app.registry import StationRegistry


class Sessions(unittest.IsolatedAsyncioTestCase):
    async def test_old_connection_close_does_not_disconnect_new_session(self):
        registry=StationRegistry();events={}
        class FakePoint:
            def __init__(self, _id, socket):self.socket=socket
            async def start(self):await events[id(self.socket)].wait()
        first=SimpleNamespace(request=SimpleNamespace(path='/A'),subprotocol='ocpp1.6')
        second=SimpleNamespace(request=SimpleNamespace(path='/A'),subprotocol='ocpp1.6')
        events[id(first)]=asyncio.Event();events[id(second)]=asyncio.Event()
        with patch.object(csms,'registry',registry),patch.object(csms,'ChargePoint',FakePoint),patch.object(csms,'_connections',{}):
            a=asyncio.create_task(csms.on_connect(first));await asyncio.sleep(0)
            b=asyncio.create_task(csms.on_connect(second));await asyncio.sleep(0)
            events[id(first)].set();await a
            self.assertTrue(registry.stations['A']['online'])
            self.assertEqual(registry.incidents()['active_count'],0)
            events[id(second)].set();await b
            self.assertFalse(registry.stations['A']['online'])
            self.assertEqual(registry.incidents()['active_count'],1)
