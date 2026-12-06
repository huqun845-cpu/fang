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
  id: string; name: string; every_hours: number; check_in: string; check_outs: string[]; days_ahead: number | null;
  nights: number[]; active: boolean; last_run_at: string | null; last_job_id: string;
}

export interface StayFilterState {
  check_out: string; bedrooms: number[]; max_station_m: number; max_per_night: string; platform: Platform[];
  cheapest_only: boolean; sort: 'price' | 'value' | 'distance' | 'rating' | 'price_desc';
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
