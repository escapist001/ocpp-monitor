export function powerInKw(station) {
  const reading = Number(station.meter);
  if (!Number.isFinite(reading) || reading < 0) return 0;
  if (station.meter_unit === 'kW') return reading;
  if (station.meter_unit === 'W') return reading / 1000;
  return 0;
}

export function summarize(stations) {
  const totals = { total: stations.length, charging: 0, available: 0, offline: 0, power: 0 };
  for (const station of stations) {
    if (!station.online) {
      totals.offline += 1;
    } else if (station.status === 'Charging') {
      totals.charging += 1;
      totals.power += powerInKw(station);
    } else if (station.status === 'Available') {
      totals.available += 1;
    }
  }
  return totals;
}
