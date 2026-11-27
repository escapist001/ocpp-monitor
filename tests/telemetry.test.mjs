import assert from 'node:assert/strict';
import test from 'node:test';
import { summarize } from '../web/telemetry.js';

test('summary uses kW consistently and excludes offline stations', () => {
  const stations = [
    { status: 'Charging', online: true, meter: '4200', meter_unit: 'W' },
    { status: 'Charging', online: true, meter: '3.5', meter_unit: 'kW' },
    { status: 'Available', online: true, meter: '2000', meter_unit: 'W' },
    { status: 'Charging', online: false, meter: '4', meter_unit: 'kW' },
  ];

  assert.deepEqual(summarize(stations), {
    total: 4, charging: 2, available: 1, offline: 1, power: 7.7,
  });
});
