"""Экспорт только наблюдённых инцидентов, без телеметрии и OCPP-полей станции."""
from datetime import datetime, timezone
import math


def build_incident_report(snapshot, *, generated_at=None):
    journal = snapshot['incidents']
    rows = {}
    for station in snapshot['stations']:
        rows[station['id']] = _station_row(station['id'])
    incidents = []
    for source in journal['items']:
        duration = source['duration_seconds']
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration < 0:
            raise ValueError('incident duration must be finite and non-negative')
        # Белый список не даёт новым полям реестра незаметно попасть в отчёт.
        item = {key: source[key] for key in ('id', 'station_id', 'started_at', 'ended_at', 'duration_seconds')}
        incidents.append(item)
        row = rows.setdefault(item['station_id'], _station_row(item['station_id']))
        state = 'open' if item['ended_at'] is None else 'resolved'
        row[state + '_count'] += 1
        row[state + '_station_seconds'] += duration
    stations = [rows[key] for key in sorted(rows)]
    for row in stations:
        row['open_station_seconds'] = round(row['open_station_seconds'], 1)
        row['resolved_station_seconds'] = round(row['resolved_station_seconds'], 1)
        row['observed_station_seconds'] = round(row['open_station_seconds'] + row['resolved_station_seconds'], 1)
    return {
        'schema_version': 1,
        'generated_at': generated_at or datetime.now(timezone.utc).isoformat(),
        'scope': {
            'coverage': 'current_process_retained_history',
            'closed_history_capacity': journal['history_limit'],
            'duration_unit': 'station_seconds',
            'open_durations': 'as_of_snapshot',
            'limitations': [
                'Only observed WebSocket disconnects; not physical faults or heartbeat timeouts.',
                'Closed history is bounded; older incidents may have been discarded.',
                'Open incidents are included through the snapshot time, not predicted until recovery.',
                'Durations across stations are summed; simultaneous outages overlap in wall-clock time.',
                'No availability percentage: the complete observation period is not recorded.',
            ],
        },
        'totals': {
            'station_count': len(stations),
            'open_count': sum(row['open_count'] for row in stations),
            'resolved_count': sum(row['resolved_count'] for row in stations),
            'observed_station_seconds': round(sum(row['observed_station_seconds'] for row in stations), 1),
        },
        'stations': stations,
        'incidents': sorted(incidents, key=lambda item: item['id']),
    }


def _station_row(station_id):
    return {'station_id': station_id, 'open_count': 0, 'resolved_count': 0,
            'open_station_seconds': 0, 'resolved_station_seconds': 0}
