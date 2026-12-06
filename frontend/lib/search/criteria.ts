export const CITY_OPTIONS = [
  {key: 'kl', label: 'Kuala Lumpur'},
  {key: 'sel', label: 'Selangor (whole state)'},
  {key: 'cyb', label: 'Cyberjaya / Putrajaya'},
  {key: 'pen', label: 'Penang'},
  {key: 'jb', label: 'Johor Bahru'},
  {key: 'srb', label: 'Seremban'},
  {key: 'mlk', label: 'Melaka'},
  {key: 'kk', label: 'Kota Kinabalu'},
  {key: 'kch', label: 'Kuching'},
] as const;

export function cityLabel(key: string | null): string {
  return CITY_OPTIONS.find(c => c.key === key)?.label ?? 'Kuala Lumpur';
}

export interface ListingItem {
  source: string;
  name: string;
  title: string;
  area: string;
  price: number;
  bedrooms: string;
  bathrooms: string;
  size_sqft: number | null;
  listed: string;
  url: string;
  features: string[];
}

export interface SourceStatus {
  site: string;
  url: string;
  scraped: boolean;
  server_filters: string;
  read: number;
  matched: number;
  error: string | null;
}

export interface SearchResponse {
  items: ListingItem[];
  sources: SourceStatus[];
}

export function pricePerSqft(item: ListingItem): number | null {
  return item.size_sqft ? item.price / item.size_sqft : null;
}

export function median(values: number[]): number | null {
  if (!values.length) return null;
  const s = [...values].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}
