import copy
import json
import unittest
from unittest.mock import patch

from app import dashboard
from app.registry import StationRegistry
from app.report import build_incident_report


class Reports(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tick = 0
        self.registry = StationRegistry(clock=lambda: self.tick, now=lambda: '2026-01-01T00:00:00+00:00', history_limit=2)

    async def down(self, name):
        await self.registry.upsert(name, online=True)
        await self.registry.upsert(name, online=False)

    async def test_empty_report_does_not_invent_statistics(self):
        report = build_incident_report(self.registry.snapshot(), generated_at='fixed')
        self.assertEqual(report['totals'], {'station_count': 0, 'open_count': 0, 'resolved_count': 0, 'observed_station_seconds': 0})
        self.assertEqual(report['generated_at'], 'fixed')
        self.assertNotIn('availability', report['totals'])

    async def test_parallel_outages_are_station_seconds_not_wall_clock(self):
        await self.down('A'); self.tick = 5; await self.down('B'); self.tick = 10
        report = build_incident_report(self.registry.snapshot())
        self.assertEqual(report['totals']['observed_station_seconds'], 15)
        self.assertEqual(report['totals']['open_count'], 2)
        self.assertEqual(report['scope']['duration_unit'], 'station_seconds')

    async def test_resolved_and_open_durations_are_separate(self):
        await self.down('A'); self.tick = 4; await self.registry.upsert('A', online=True)
        self.tick = 5; await self.registry.upsert('A', online=False); self.tick = 8
        row = build_incident_report(self.registry.snapshot())['stations'][0]
        self.assertEqual(row['resolved_station_seconds'], 4)
        self.assertEqual(row['open_station_seconds'], 3)
        self.assertEqual(row['observed_station_seconds'], 7)

    async def test_bounded_history_is_not_reported_as_lifetime_history(self):
        for _ in range(3):
            await self.down('A'); self.tick += 2; await self.registry.upsert('A', online=True)
        report = build_incident_report(self.registry.snapshot())
        self.assertEqual(report['totals']['resolved_count'], 2)
        self.assertEqual(report['totals']['observed_station_seconds'], 4)
        self.assertEqual(report['scope']['closed_history_capacity'], 2)
        self.assertEqual(report['scope']['coverage'], 'current_process_retained_history')

    async def test_station_without_observed_incident_has_zero_not_fake_uptime(self):
        await self.registry.upsert('B', online=True)
        row = build_incident_report(self.registry.snapshot())['stations'][0]
        self.assertEqual(row['observed_station_seconds'], 0)
        self.assertNotIn('uptime', row)

    async def test_allowlist_and_no_mutation(self):
        await self.down('A')
        snapshot = self.registry.snapshot()
        snapshot['stations'][0]['tag'] = 'PRIVATE-TAG'
        snapshot['incidents']['items'][0]['raw_ocpp'] = 'PRIVATE-MESSAGE'
        original = copy.deepcopy(snapshot)
        report = build_incident_report(snapshot)
        self.assertEqual(snapshot, original)
        serialized = json.dumps(report)
        self.assertNotIn('PRIVATE', serialized)
        self.assertNotIn('_started_tick', serialized)
        report['incidents'][0]['station_id'] = 'changed'
        self.assertEqual(snapshot['incidents']['items'][0]['station_id'], 'A')

    async def test_nonfinite_or_negative_duration_rejected(self):
        await self.down('A')
        for value in (float('nan'), float('inf'), -1, True):
            snapshot = self.registry.snapshot()
            snapshot['incidents']['items'][0]['duration_seconds'] = value
            with self.assertRaises(ValueError):
                build_incident_report(snapshot)

    async def test_export_response_headers_and_single_snapshot(self):
        await self.down('Тестовая станция')
        with patch.object(dashboard, 'registry', self.registry), patch.object(self.registry, 'snapshot', wraps=self.registry.snapshot) as snapshot:
            response = await dashboard.export_incidents()
            snapshot.assert_called_once()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertIn('attachment', response.headers['content-disposition'])
        self.assertEqual(json.loads(response.body)['incidents'][0]['station_id'], 'Тестовая станция')

    async def test_export_route_precedes_static_mount(self):
        paths = [getattr(route, 'path', None) for route in dashboard.app.routes]
        self.assertLess(paths.index('/api/incidents/export'), paths.index(''))
