import type {Stay} from './types';

type RouteMode = 'transit' | 'walking' | 'driving';

function googleDirections(destination: string, travelmode: RouteMode, origin?: string) {
  const query = new URLSearchParams({api: '1', destination, travelmode});
  if (origin) query.set('origin', origin);
  else if (travelmode !== 'transit') query.set('dir_action', 'navigate');
  return `https://www.google.com/maps/dir/?${query}`;
}

export function stayNavigation(stay: Pick<Stay, 'lat' | 'lon' | 'address' | 'station' | 'station_line'>) {
  const {lat, lon} = stay;
  const coordinates = Number.isFinite(lat) && Number.isFinite(lon)
    && Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && (lat !== 0 || lon !== 0)
    ? `${lat},${lon}` : undefined;
  const destination = coordinates || stay.address?.trim();
  if (!destination) return {};

  const station = stay.station?.trim();
  const stationOrigin = station
    ? `${[station, stay.station_line?.trim(), 'Station'].filter(Boolean).join(' ')}, Klang Valley, Malaysia`
    : undefined;
  return {
    transit: googleDirections(destination, 'transit'),
    walking: googleDirections(destination, 'walking'),
    driving: googleDirections(destination, 'driving'),
    fromStation: stationOrigin ? googleDirections(destination, 'walking', stationOrigin) : undefined,
    waze: coordinates ? `https://www.waze.com/ul?${new URLSearchParams({ll: coordinates, navigate: 'yes'})}` : undefined,
  };
}
