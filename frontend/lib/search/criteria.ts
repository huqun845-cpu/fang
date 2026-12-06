export const CITY_OPTIONS = [
  {key: 'kl', label: '吉隆坡'},
  {key: 'sel', label: '雪兰莪（全州）'},
  {key: 'cyb', label: '赛城 / 布城'},
  {key: 'pen', label: '槟城'},
  {key: 'jb', label: '新山'},
  {key: 'srb', label: '芙蓉'},
  {key: 'mlk', label: '马六甲'},
  {key: 'kk', label: '亚庇'},
  {key: 'kch', label: '古晋'},
] as const;

export function cityLabel(key: string | null): string {
  return CITY_OPTIONS.find(c => c.key === key)?.label ?? '吉隆坡';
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
