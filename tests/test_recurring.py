import copy
import json
import unittest
from unittest.mock import patch
from app.recurring import build_recurring_report
from app import dashboard

def sample(gaps=(5,5),name='A'):
    from datetime import datetime,timedelta,timezone
    t=datetime(2026,1,1,tzinfo=timezone.utc);items=[]
    for n,gap in enumerate((0,*gaps),1):
        t+=timedelta(seconds=gap);start=t;t+=timedelta(seconds=10)
        items.append({'id':n,'station_id':name,'started_at':start.isoformat(),'ended_at':t.isoformat(),'duration_seconds':10,'private':'SECRET'})
    return {'stations':[{'id':name,'tag':'SECRET'}],'incidents':{'items':items,'history_limit':100}}

class RecurringTests(unittest.IsolatedAsyncioTestCase):
    def test_inclusive_threshold_and_station_seconds(self):
        r=build_recurring_report(sample((5,5)),reconnect_window_seconds=5)
        self.assertEqual(r['stations_to_review'],1);self.assertEqual(r['stations'][0]['longest_chain'],3);self.assertEqual(r['stations'][0]['observed_station_seconds'],30)
    def test_long_gap_breaks_chain(self):
        self.assertFalse(build_recurring_report(sample((6,5)),reconnect_window_seconds=5)['stations'][0]['needs_review'])
    def test_open_final_counts_but_open_previous_breaks(self):
        s=sample();s['incidents']['items'][-1]['ended_at']=None
        self.assertEqual(build_recurring_report(s)['stations'][0]['open_incidents'],1)
        s['incidents']['items'][0]['ended_at']=None
        self.assertEqual(build_recurring_report(s)['stations'][0]['longest_chain'],2)
    def test_clock_reversal_is_visible_and_not_repeat(self):
        s=sample();s['incidents']['items'][1]['started_at']='2025-01-01T00:00:00+00:00'
        r=build_recurring_report(s)['stations'][0];self.assertGreater(r['clock_or_overlap_anomalies'],0);self.assertFalse(r['needs_review'])
    def test_no_mutation_and_no_extra_fields(self):
        s=sample();before=copy.deepcopy(s);r=build_recurring_report(s);self.assertEqual(s,before);self.assertNotIn('SECRET',json.dumps(r))
    def test_stations_do_not_form_a_shared_chain(self):
        s=sample();s['incidents']['items'][1]['station_id']='B'
        self.assertEqual(build_recurring_report(s)['stations_to_review'],0)
    def test_reversed_interval_breaks_neighboring_links(self):
        s=sample();s['incidents']['items'][1]['ended_at']=s['incidents']['items'][0]['started_at']
        r=build_recurring_report(s)['stations'][0];self.assertEqual(r['longest_chain'],1);self.assertEqual(r['clock_or_overlap_anomalies'],1)
    def test_empty_and_bad_thresholds(self):
        s={'stations':[],'incidents':{'items':[],'history_limit':100}}
        self.assertEqual(build_recurring_report(s)['stations_to_review'],0)
        for n in (1,101,True):
            with self.assertRaises(ValueError):build_recurring_report(s,min_occurrences=n)
    def test_duplicates_rejected(self):
        s=sample();s['incidents']['items'].append(s['incidents']['items'][0])
        with self.assertRaises(ValueError):build_recurring_report(s)
    async def test_export_headers_and_one_snapshot(self):
        with patch.object(dashboard.registry,'snapshot',return_value=sample()) as snap:
            response=await dashboard.export_recurring();snap.assert_called_once()
        self.assertEqual(response.headers['cache-control'],'no-store');self.assertIn('ocpp-recurring.json',response.headers['content-disposition'])
        paths=[getattr(r,'path',None) for r in dashboard.app.routes];self.assertLess(paths.index('/api/incidents/recurring/export'),paths.index(''))
    async def test_bad_parameters_return_400(self):
        with self.assertRaises(dashboard.HTTPException) as error:await dashboard.export_recurring(min_occurrences=0)
        self.assertEqual(error.exception.status_code,400)

if __name__=='__main__':unittest.main()
