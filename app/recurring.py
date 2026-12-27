"""Повторные разрывы в ограниченной истории; исходный реестр не изменяется."""
from collections import defaultdict
from datetime import datetime
from .report import build_incident_report

def _time(value):
    stamp=datetime.fromisoformat(value.replace('Z','+00:00'))
    if stamp.tzinfo is None:raise ValueError('incident timestamps need timezone')
    return stamp

def build_recurring_report(snapshot, *, min_occurrences=3, reconnect_window_seconds=600):
    if type(min_occurrences)is not int or not 2<=min_occurrences<=100:raise ValueError('min_occurrences must be 2..100')
    if type(reconnect_window_seconds)is not int or not 0<=reconnect_window_seconds<=86400:raise ValueError('reconnect_window_seconds must be 0..86400')
    source=build_incident_report(snapshot);groups=defaultdict(list);ids=set()
    for item in source['incidents']:
        if item['id'] in ids:raise ValueError('duplicate incident id')
        ids.add(item['id']);groups[item['station_id']].append(item)
    rows=[]
    for station,items in groups.items():
        # Серийный ID сохраняет порядок событий даже при переводе системных часов.
        items.sort(key=lambda i:i['id']);chain=longest=1;short=anomalies=0;invalid=set()
        for item in items:
            start=_time(item['started_at'])
            if item['ended_at'] is not None and _time(item['ended_at'])<start:anomalies+=1;invalid.add(item['id'])
        for previous,current in zip(items,items[1:]):
            if previous['id'] in invalid or current['id'] in invalid:
                chain=1;continue
            if previous['ended_at'] is None:
                anomalies+=1;chain=1;continue
            gap=(_time(current['started_at'])-_time(previous['ended_at'])).total_seconds()
            if gap<0:
                anomalies+=1;chain=1
            elif gap<=reconnect_window_seconds:
                short+=1;chain+=1;longest=max(longest,chain)
            else:chain=1
        rows.append({'station_id':station,'retained_incidents':len(items),'open_incidents':sum(i['ended_at'] is None for i in items),'short_reconnect_cycles':short,'longest_chain':longest,'needs_review':longest>=min_occurrences,'clock_or_overlap_anomalies':anomalies,'observed_station_seconds':round(sum(i['duration_seconds'] for i in items),1),'incident_ids':[i['id'] for i in items]})
    rows.sort(key=lambda r:(-r['longest_chain'],-r['retained_incidents'],r['station_id']))
    return {'schema_version':1,'generated_at':source['generated_at'],'criteria':{'min_occurrences':min_occurrences,'reconnect_window_seconds':reconnect_window_seconds,'window_definition':'gap from previous recovery to next disconnect, inclusive'},'scope':{**source['scope'],'privacy':'Station identifiers remain; report is not anonymous. No tags, messages or telemetry included.','recurrence_limits':['Chains count only retained incidents, not lifetime frequency.','Gaps use UTC wall-clock timestamps; negative gaps and overlaps break a chain. Clock changes may affect classification.','A short reconnect gap is a review signal, not a diagnosis of a physical fault.']},'stations_to_review':sum(r['needs_review'] for r in rows),'stations':rows}
