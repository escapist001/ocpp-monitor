import assert from 'node:assert/strict';
import test from 'node:test';
import { createRecorder, incidents } from '../web/recorder.js';

const charging = { id: 'CP_01', online: true, status: 'Charging', meter: 4.2, meter_unit: 'kW' };
const free = { id: 'CP_02', online: true, status: 'Available', meter: null };

test('heartbeats, reordering and equivalent units leave the original frame untouched', () => {
  const recorder = createRecorder();
  assert.equal(recorder.capture([charging, free], 0), true);
  assert.equal(recorder.capture([free, { ...charging, last_heartbeat: 'new', updated_at: 'new' }], 1), false);
  assert.equal(recorder.capture([{ ...charging, meter: '4200', meter_unit: 'W' }, free], 2), false);
  assert.deepEqual(recorder.frames(), [{ at: 0, stations: [charging, free], changes: [] }]);
});

test('a change in kW records a frame without inventing a status transition', () => {
  const recorder = createRecorder();
  for (const [at, meter] of [4.2, 4.21, 0, null, null, 4.2].entries()) {
    recorder.capture([{ ...charging, meter }], at);
  }
  const frames = recorder.frames();
  assert.deepEqual(frames.map(frame => frame.at), [0, 1, 2, 3, 5]);
  assert.deepEqual(frames.map(frame => frame.stations[0].meter), [4.2, 4.21, 0, null, 4.2]);
  assert.ok(frames.every(frame => frame.changes.length === 0));
});

test('loss of connectivity overrides stale Charging and recovery is recorded once', () => {
  const recorder = createRecorder();
  const offline = { ...charging, online: false };
  recorder.capture([charging], 4);
  recorder.capture([offline], 5);
  recorder.capture([offline], 6);
  recorder.capture([charging], 7);
  recorder.capture([{ ...charging, status: 'Faulted' }], 8);
  assert.deepEqual(recorder.frames().map(frame => frame.changes), [
    [],
    [{ id: 'CP_01', before: 'Charging', after: 'Offline' }],
    [{ id: 'CP_01', before: 'Offline', after: 'Charging' }],
    [{ id: 'CP_01', before: 'Charging', after: 'Faulted' }],
  ]);
});

test('full snapshots distinguish a new station, a missing one and an offline one', () => {
  const recorder = createRecorder();
  recorder.capture([], 0);
  recorder.capture([free], 1);
  recorder.capture([{ id: 'CP_03', online: true }, { ...charging, online: false }], 2);
  recorder.capture([], 3);
  assert.deepEqual(recorder.frames().map(frame => frame.changes), [
    [],
    [{ id: 'CP_02', before: null, after: 'Available' }],
    [
      { id: 'CP_03', before: null, after: 'Connected' },
      { id: 'CP_01', before: null, after: 'Offline' },
      { id: 'CP_02', before: 'Available', after: null },
    ],
    [
      { id: 'CP_03', before: 'Connected', after: null },
      { id: 'CP_01', before: 'Offline', after: null },
    ],
  ]);
});

test('input edits, replay and export cannot change recorded snapshots', () => {
  const recorder = createRecorder();
  const stations = [{ ...charging }];
  recorder.capture(stations, 1);
  stations[0].status = 'Finishing';
  recorder.capture(stations, 2);
  stations.length = 0;
  const replay = recorder.frames();
  replay[0].stations[0].status = 'Offline';
  replay[1].changes[0].before = null;
  replay.pop();
  const [first, second] = recorder.frames();
  assert.deepEqual(first.stations, [charging]);
  assert.deepEqual(second.changes, [{ id: 'CP_01', before: 'Charging', after: 'Finishing' }]);
});

test('late and same-millisecond events keep adjacent transitions in chronological order', () => {
  const recorder = createRecorder();
  const fault = { ...charging, status: 'Faulted' };
  recorder.capture([charging], 10);
  recorder.capture([fault], 40);
  recorder.capture([fault], 30);
  recorder.capture([{ ...charging, online: false }], 20);
  recorder.capture([charging], 30);
  const frames = recorder.frames();
  assert.deepEqual(frames.map(frame => frame.at), [10, 20, 30, 30]);
  assert.deepEqual(frames.map(frame => frame.changes[0]?.before), [undefined, 'Charging', 'Offline', 'Faulted']);
});

test('the first retained frame is a fresh baseline, including after clearing', () => {
  const recorder = createRecorder(2);
  recorder.capture([charging], 0);
  recorder.capture([free], 1);
  recorder.capture([charging], 2);
  assert.equal(recorder.capture([], 0), false);
  assert.deepEqual(recorder.frames().map(frame => frame.at), [1, 2]);
  assert.deepEqual(recorder.frames()[0].changes, []);
  recorder.clear();
  assert.deepEqual(recorder.frames(), []);
  recorder.capture([charging], 3);
  assert.deepEqual(recorder.frames(), [{ at: 3, stations: [charging], changes: [] }]);
});

test('the default history retains 180 frames and rejects invalid limits or timestamps', () => {
  const recorder = createRecorder();
  for (let at = 0; at <= 180; at++) recorder.capture([{ ...charging, meter: at }], at);
  assert.equal(recorder.frames().length, 180);
  assert.equal(recorder.frames()[0].at, 1);
  assert.throws(() => recorder.capture([], NaN), RangeError);
  for (const limit of [0, -1, 2.5, Infinity]) assert.throws(() => createRecorder(limit), RangeError);
});

test('интервалы отличают смену статуса, отсутствие станции и начало до записи', () => {
  const shot = (at, ...stations) => ({ at, stations });
  const loss = { ...charging, online: false };
  const error = { ...charging, status: 'Faulted' };
  const initial = { ...free, online: false };
  const rows = incidents([shot(10, initial, charging), shot(11, initial, loss),
    shot(12, initial, loss), shot(13, error), shot(14, charging)]);
  assert.deepEqual(rows.map(({id,start,last,end,next,power}) => [id,start,last,end,next,power]), [
    ['CP_01', 3, 3, 4, 'Charging', null], ['CP_01', 1, 2, 3, 'Faulted', 4.2],
    ['CP_02', 0, 2, 3, null, null],
  ]);
  assert.equal(rows.at(-1).prior, null);
  assert.deepEqual(incidents([]), []);
});
test('пропуск показаний не превращается в ноль и сбой последнего кадра остаётся открытым', () => {
  for (const [meter, expected] of [[null,null],[0,0],[1250,1.25]]) {
    const { end,power } = incidents([{stations:[{...charging,meter,meter_unit:'W'}]},
      {stations:[{...charging, online:false}]}])[0];
    assert.equal(power,expected);
    assert.equal(end,undefined);
  }
});
