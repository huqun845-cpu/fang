/** Chinese titles from the server cache, and saved short stays. */
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {apiFetch} from '@/lib/api/client';
import type {HomeItem} from '@/lib/homes/types';
import type {Stay} from './types';

/** AI translations for the titles on screen; each title is translated once on the server. */
export function useStayTitles(names: string[]): {zh: Record<string, string>; ai: boolean} {
  const unique = [...new Set(names.filter(Boolean))].sort();
  const q = useQuery({
    queryKey: ['stay-titles', unique], enabled: unique.length > 0, staleTime: Infinity, retry: false,
    queryFn: () => apiFetch<{ai: boolean; zh: Record<string, string>}>('/api/v1/stays/translate', {method: 'POST', body: JSON.stringify({texts: unique.slice(0, 100)})}),
  });
  return {zh: q.data?.zh ?? {}, ai: q.data?.ai ?? false};
}

export interface StayFav {
  id: string; stay: Stay; checkIn: string; checkOut: string; note: string; added: string;
  saved_per_night: number | null; last_per_night: number | null; gone: boolean;
  status?: 'todo' | 'liked' | 'out'; score?: number | null;
}
export const favId = (s: Pick<Stay, 'platform' | 'listing_id'>) => `${s.platform}:${s.listing_id}`;

/** Saved short stays, kept on the server: every device sees them, and new runs update their prices. */
export function useStayFavs() {
  const qc = useQueryClient();
  const q = useQuery({queryKey: ['stay-favs'], queryFn: () => apiFetch<StayFav[]>('/api/v1/stays/favorites'), retry: false});
  const favs = q.data ?? [];
  const refresh = () => qc.invalidateQueries({queryKey: ['stay-favs']});
  const add = useMutation({mutationFn: (b: {job_id: string; platform: string; listing_id: string; check_out: string}) =>
    apiFetch('/api/v1/stays/favorites', {method: 'POST', body: JSON.stringify(b)}), onSuccess: refresh});
  const del = useMutation({mutationFn: (id: string) => apiFetch(`/api/v1/stays/favorites/${encodeURIComponent(id)}`, {method: 'DELETE'}), onSuccess: refresh});
  const patch = useMutation({mutationFn: ({id, ...body}: {id: string; note?: string; status?: string; score?: number}) =>
    apiFetch(`/api/v1/stays/favorites/${encodeURIComponent(id)}`, {method: 'PATCH', body: JSON.stringify(body)}), onSuccess: refresh});
  return {
    favs,
    error: (add.error || del.error || patch.error) as Error | null,
    has: (s: Pick<Stay, 'platform' | 'listing_id'>) => favs.some(f => f.id === favId(s)),
    toggle: (stay: Stay, jobId: string, checkOut: string) => {
      const id = favId(stay);
      if (favs.some(f => f.id === id)) del.mutate(id);
      else add.mutate({job_id: jobId, platform: stay.platform, listing_id: stay.listing_id, check_out: checkOut});
    },
    setNote: (id: string, text: string) => patch.mutate({id, note: text}),
    update: (id: string, body: {note?: string; status?: 'todo' | 'liked' | 'out'; score?: number}) => patch.mutate({id, ...body}),
    remove: (id: string) => del.mutate(id),
  };
}

/** The map component works on listing items; a stay has everything it needs. */
export function stayAsItem(s: Stay, checkOut?: string): HomeItem {
  const p = (checkOut && s.prices[checkOut]) || Object.values(s.prices)[0];
  return {url: favId(s), name: s.name, source: s.platform, price: p ? Math.round(p.per_night) : undefined,
    lat: s.lat, lon: s.lon, bedrooms: s.bedrooms, station: s.station, station_m: s.station_m} as unknown as HomeItem;
}

export function stayUrl(s: Stay, checkOut?: string): string {
  return ((checkOut && s.prices[checkOut]) || Object.values(s.prices)[0])?.url || s.url;
}

/** Where "联系房东" goes: Airbnb has a message page before booking; the others only the listing page. */
export function contactUrl(s: Stay, checkIn?: string, checkOut?: string): string {
  if (s.platform === 'airbnb' && /^\d+$/.test(s.listing_id)) {
    const q = new URLSearchParams();
    if (checkIn) q.set('check_in', checkIn);
    if (checkOut) q.set('check_out', checkOut);
    return `https://www.airbnb.com/contact_host/${s.listing_id}/send_message${q.size ? `?${q}` : ''}`;
  }
  return stayUrl(s, checkOut);
}

export interface DetailRoom {
  name: string; beds: string; max_occupancy: number | null; amenities: string[]; image: string;
  per_night: number | null; total: number | null; currency: string; free_cancellation: boolean | null;
  cancellation: string; cancellation_text: string; taxes: string[]; breakfast: boolean | null;
}
export interface StayDetail {
  platform: string; description: string; facilities: string[]; checkin: string; checkout: string;
  rules: string[]; languages: string[]; address: string; license: string[]; rooms: DetailRoom[]; fetched_at: string;
}

/** Details already fetched for a run's stays (no credits spent here). */
export function useJobDetails(jobId: string | undefined) {
  return useQuery({queryKey: ['stay-details', jobId], enabled: !!jobId, retry: false, staleTime: 30_000,
    queryFn: () => apiFetch<Record<string, StayDetail>>(`/api/v1/stays/jobs/${jobId}/details`)});
}

/** Longer texts (descriptions, facility lists) in Chinese, each translated once on the server. */
export function useTranslatedTexts(texts: string[]) {
  const list = [...new Set(texts.filter(t => t && t.trim()))];
  const q = useQuery({
    queryKey: ['stay-texts', list], enabled: list.length > 0, staleTime: Infinity, retry: false,
    queryFn: () => apiFetch<{ai: boolean; zh: Record<string, string>}>('/api/v1/stays/translate', {method: 'POST', body: JSON.stringify({texts: list.slice(0, 20), kind: 'text'})}),
  });
  return {zh: q.data?.zh ?? {}, ai: q.data?.ai ?? false, loading: q.isLoading};
}

export interface DetailRunState {status: 'idle' | 'running' | 'done' | 'failed'; planned: number; done: number; failed: number; credits: number; error: string; cached: number; cost_per_listing: number}
export function useDetailStatus() {
  return useQuery({queryKey: ['stay-detail-status'], retry: false,
    queryFn: () => apiFetch<DetailRunState>('/api/v1/stays/details/status'),
    refetchInterval: q => (q.state.data?.status === 'running' ? 3000 : false)});
}
