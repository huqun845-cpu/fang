export type RoutePoint = {lat: number; lon: number};
export type RouteMode = 'pedestrian' | 'auto';
export type StayRoute = {
  distanceMeters: number;
  durationSeconds: number;
  points: [number, number][];
};

export function inRouteArea(lat: number, lon: number) {
  return lat >= 2.65 && lat <= 3.65 && lon >= 101.2 && lon <= 102;
}

export function movedMeters(a: RoutePoint, b: RoutePoint) {
  const longitudeScale = Math.cos((a.lat + b.lat) * Math.PI / 360);
  return 111_195 * Math.hypot(a.lat - b.lat, (a.lon - b.lon) * longitudeScale);
}
