export type Platform = 'booking' | 'airbnb' | 'agoda';
export const PLATFORMS: {key: Platform; label: string}[] = [
  {key: 'booking', label: 'Booking.com'},
  {key: 'airbnb', label: 'Airbnb'},
  {key: 'agoda', label: 'Agoda'},
];
export const platformLabel = (p: Platform) => PLATFORMS.find(x => x.key === p)?.label ?? p;

export interface StayPrice {check_out: string; nights: number; total: number; per_night: number; currency: string; url: string}
export interface Stay {
  platform: Platform; listing_id: string; name: string; url: string; lat: number; lon: number;
  bedrooms: number | null; beds: number | null; bathrooms: number | null; unit: string; address: string; area: string;
  rating: number | null; reviews: number | null; photos: string[]; free_cancellation: boolean | null;
  no_prepayment: boolean | null; tags: string[]; size_sqm: number | null; prices: Record<string, StayPrice>;
  station: string; station_line: string; station_m: number | null; walk_min: number | null;
  group: string; cheapest_in_group: boolean; group_platforms: Platform[];
}
export interface StayQuery {
  area: string; check_in: string; check_outs: string[]; bedrooms: number[]; platforms: Platform[];
  max_calls: number; agoda_max_pages: number;
}
export interface Job {
  id: string; status: 'running' | 'done' | 'failed'; query: StayQuery; started_at: string; finished_at: string | null;
  error: string; total: number;
  progress: {calls: number; failed_calls: number; max_calls: number; by_provider: Record<string, number>; found: Record<string, number>; log: string[]};
}
export interface StaysPage {job: Job; total: number; items: Stay[]}
export interface Schedule extends Partial<StayQuery> {
  id: string; name: string; every_hours: number; adaptive?: boolean; interval_minutes?: number; check_in: string; check_outs: string[]; days_ahead: number | null;
  nights: number[]; active: boolean; last_run_at: string | null; last_job_id: string;
}

export interface StayFilterState {
  check_out: string; bedrooms: number[]; max_station_m: number; max_per_night: string; platform: Platform[];
  cheapest_only: boolean; free_cancellation?: boolean; no_prepayment?: boolean; max_total?: string;
  near?: {name: string; lat: number; lon: number; m: number} | null; sort: 'best' | 'price' | 'value' | 'distance' | 'rating' | 'price_desc';
}

/** Query string for the backend's filtered views and exports. */
export function filterParams(f: StayFilterState, extra: Record<string, string | number> = {}): string {
  const q = new URLSearchParams();
  if (f.check_out) q.set('check_out', f.check_out);
  f.bedrooms.forEach(b => q.append('bedrooms', String(b)));
  q.set('max_station_m', String(f.max_station_m));
  const max = f.max_per_night.replace(/[^\d.]/g, '');
  if (max) q.set('max_per_night', max);
  f.platform.forEach(p => q.append('platform', p));
  if (f.cheapest_only) q.set('cheapest_only', 'true');
  if (f.free_cancellation) q.set('free_cancellation', 'true');
  if (f.no_prepayment) q.set('no_prepayment', 'true');
  const total = (f.max_total ?? '').replace(/[^\d.]/g, '');
  if (total) q.set('max_total', total);
  if (f.near) { q.set('near_lat', String(f.near.lat)); q.set('near_lon', String(f.near.lon)); q.set('near_m', String(f.near.m)); }
  q.set('sort', f.sort);
  for (const [k, v] of Object.entries(extra)) q.set(k, String(v));
  return q.toString();
}

/** Nights between two YYYY-MM-DD dates. */
export function nightsBetween(checkIn: string, checkOut: string): number {
  const a = Date.parse(checkIn + 'T00:00:00Z');
  const b = Date.parse(checkOut + 'T00:00:00Z');
  return Number.isFinite(a) && Number.isFinite(b) ? Math.round((b - a) / 86_400_000) : 0;
}

/** Rough provider-call estimate shown before a run, so the cost is not a surprise. */
export function estimateCalls(q: Pick<StayQuery, 'check_outs' | 'bedrooms' | 'platforms' | 'agoda_max_pages'>): number {
  const dates = q.check_outs.length;
  let per = 0;
  if (q.platforms.includes('booking')) per += 8 * q.bedrooms.length;
  if (q.platforms.includes('airbnb')) per += 120;
  if (q.platforms.includes('agoda')) per += q.agoda_max_pages;
  return per * dates;
}

export interface Watch {
  id: string; name: string; check_in: string; check_outs: string[]; bedrooms: number[]; platforms: Platform[];
  max_station_m: number | null; max_per_night: number | null; min_rating: number | null;
  notify_new: boolean; notify_drop: boolean; notify_gone: boolean; drop_pct: number; active: boolean;
}
export interface StayAlert {
  id: string; watch_id: string; kind: 'new' | 'drop' | 'gone'; key: string; check_out: string;
  old_per_night: number | null; new_per_night: number | null; sent: boolean; send_error: string; created_at: string;
  name: string; url: string; photo: string; platform: Platform; bedrooms: number | null; station: string; station_m: number | null;
}
export interface HistoryPoint {observed_at: string; per_night: number; total: number}

/** Body for a watch built from the filters a person is looking at. */
export function watchFromFilters(f: StayFilterState, checkIn: string, checkOuts: string[], everyHours: number | null) {
  const max = parseFloat(f.max_per_night.replace(/[^\d.]/g, ''));
  return {
    name: `${checkIn.slice(5)} ${f.bedrooms.length ? f.bedrooms.map(b => (b === 4 ? '4+' : b)).join('/') + ' 房' : '房数不限'} · ${f.max_station_m >= 100000 ? '距离不限' : `≤${f.max_station_m} 米`}`,
    check_in: checkIn, check_outs: f.check_out ? [f.check_out] : checkOuts, bedrooms: f.bedrooms,
    platforms: f.platform.length ? f.platform : ['booking', 'airbnb', 'agoda'],
    max_station_m: f.max_station_m >= 100000 ? null : f.max_station_m,
    max_per_night: Number.isFinite(max) ? max : null, every_hours: everyHours,
  };
}

/** Points for a small price line: x across the width, y inverted so cheaper is lower. */
export function sparkline(points: number[], width: number, height: number, pad = 4): string {
  if (points.length < 2) return '';
  const lo = Math.min(...points), hi = Math.max(...points), span = hi - lo || 1;
  return points.map((v, i) => `${(pad + (i / (points.length - 1)) * (width - 2 * pad)).toFixed(1)},${(pad + (1 - (v - lo) / span) * (height - 2 * pad)).toFixed(1)}`).join(' ');
}
