/** Chinese titles from the server cache, and short-stay favorites kept in this browser. */
import {useEffect, useState} from 'react';
import {useQuery} from '@tanstack/react-query';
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

export interface StayFav {id: string; stay: Stay; checkIn: string; checkOut: string; note: string; added: string}
const KEY = 'fang-stay-favs';
export const favId = (s: Pick<Stay, 'platform' | 'listing_id'>) => `${s.platform}:${s.listing_id}`;

function read(): StayFav[] {
  if (typeof window === 'undefined') return [];
  try { return JSON.parse(window.localStorage.getItem(KEY) ?? '[]') as StayFav[]; } catch { return []; }
}

/** Saved short stays, shared by every component on the page and across tabs. */
export function useStayFavs() {
  const [favs, setFavs] = useState<StayFav[]>([]);
  useEffect(() => {
    setFavs(read());
    const sync = () => setFavs(read());
    window.addEventListener('storage', sync);
    window.addEventListener('fang-favs', sync);
    return () => { window.removeEventListener('storage', sync); window.removeEventListener('fang-favs', sync); };
  }, []);
  const write = (next: StayFav[]) => { window.localStorage.setItem(KEY, JSON.stringify(next)); window.dispatchEvent(new Event('fang-favs')); };
  return {
    favs,
    has: (s: Pick<Stay, 'platform' | 'listing_id'>) => favs.some(f => f.id === favId(s)),
    toggle: (stay: Stay, checkIn: string, checkOut: string) => {
      const id = favId(stay);
      write(read().some(f => f.id === id) ? read().filter(f => f.id !== id)
        : [...read(), {id, stay, checkIn, checkOut, note: '', added: new Date().toISOString()}]);
    },
    setNote: (id: string, note: string) => write(read().map(f => f.id === id ? {...f, note} : f)),
    remove: (id: string) => write(read().filter(f => f.id !== id)),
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
