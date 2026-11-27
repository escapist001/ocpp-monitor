const STATUS_CYCLE = [
  { status: 'Charging', meter: 11 },
  { status: 'Charging', meter: 13.4 },
  { status: 'Available', meter: null },
  { status: 'Available', meter: null },
  { status: 'Faulted', meter: null },
  { status: 'Offline', meter: null },
];

export function startDemo(applySnapshot) {
  let tick = 0;
  let timer;
  const update = () => {
    const lastHeartbeat = new Date().toISOString();
    const stations = Array.from({ length: 6 }, (_, index) => {
      const { status, meter } = STATUS_CYCLE[(index + tick) % STATUS_CYCLE.length];
      return {
        id: 'DEMO-' + String(index + 1).padStart(2, '0'),
        vendor: 'PortfolioSim',
        model: index % 2 === 0 ? 'Demo AC' : 'Demo DC',
        connector_id: 1,
        status,
        online: status !== 'Offline',
        meter: meter === null ? null : meter + ((index + tick * 2) % 5) / 2,
        meter_unit: 'kW',
        last_heartbeat: status === 'Offline' ? null : lastHeartbeat,
      };
    });
    applySnapshot(stations);
    tick += 1;
  };

  function resume() {
    if (timer !== undefined) return;
    update();
    timer = setInterval(update, 2400);
  }

  resume();
  return {
    pause() {
      clearInterval(timer);
      timer = undefined;
    },
    resume,
  };
}
