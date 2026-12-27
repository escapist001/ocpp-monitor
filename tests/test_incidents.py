import unittest
from app.registry import StationRegistry


class Incidents(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tick = 100
        self.r = StationRegistry(clock=lambda:self.tick,now=lambda:'2026-01-01T00:00:00+00:00',history_limit=2)
    async def down(self,key='CP_1'):
        await self.r.upsert(key,online=True)
        await self.r.upsert(key,online=False)
    async def test_first_connection_is_not_recovery(self):
        await self.r.upsert('CP_1',online=True)
        self.assertEqual(self.r.incidents()['items'],[])
    async def test_unknown_offline_is_not_invented_history(self):
        await self.r.upsert('CP_1',online=False)
        self.assertEqual(self.r.incidents()['items'],[])
    async def test_downtime_and_recovery(self):
        await self.down();self.tick+=12.5
        self.assertEqual(self.r.incidents()['items'][0]['duration_seconds'],12.5)
        await self.r.upsert('CP_1',online=True);self.tick+=50
        self.assertEqual(self.r.incidents()['items'][0]['duration_seconds'],12.5)
        self.assertEqual(self.r.incidents()['active_count'],0)
    async def test_duplicate_offline_keeps_start(self):
        await self.down();self.tick+=10;await self.r.upsert('CP_1',online=False)
        self.assertEqual(len(self.r.incidents()['items']),1)
        self.assertEqual(self.r.incidents()['items'][0]['duration_seconds'],10)
    async def test_meter_does_not_close_incident(self):
        await self.down();await self.r.upsert('CP_1',meter=0)
        self.assertEqual(self.r.incidents()['active_count'],1)
    async def test_parallel_incidents(self):
        await self.down('A');self.tick+=5;await self.down('B');self.tick+=2
        self.assertEqual([x['duration_seconds'] for x in self.r.incidents()['items']],[2,7])
    async def test_bounded_history_preserves_open_incident(self):
        await self.down('active')
        for _ in range(4):
            await self.down('B');self.tick+=1;await self.r.upsert('B',online=True)
        self.assertEqual(self.r.incidents()['resolved_count'],2)
        self.assertEqual(self.r.incidents()['active_count'],1)
    async def test_snapshot_and_events_are_not_mutated(self):
        await self.r.upsert('A',online=True);snapshot=self.r.snapshot()
        q=await self.r.subscribe();await q.get()
        await self.r.upsert('A',online=False);event=await q.get()
        await self.r.upsert('A',online=True)
        self.assertTrue(snapshot['stations'][0]['online'])
        self.assertFalse(event['data']['online'])
    async def test_subscriber_receives_incident_and_recovery(self):
        q=await self.r.subscribe();await q.get();await self.down()
        events=[await q.get() for _ in range(3)]
        self.assertEqual(events[-1]['type'],'incidents')
        await self.r.upsert('CP_1',online=True);await q.get()
        self.assertEqual((await q.get())['data']['resolved_count'],1)
    async def test_public_payload_hides_monotonic_clock(self):
        await self.down()
        self.assertNotIn('_started_tick',self.r.snapshot()['incidents']['items'][0])
    async def test_repeated_reconnect_opens_new_incident(self):
        await self.down();await self.r.upsert('CP_1',online=True);await self.r.upsert('CP_1',online=False)
        self.assertEqual(len(self.r.incidents()['items']),2)


if __name__=='__main__':unittest.main()
