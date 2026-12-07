export type Match = {pct: number; met: string[]; risks: string[]};
export type AskTag = {key: string; label: string; soft?: boolean};
export type HomeVideo = {kind: 'youtube' | 'tour' | 'mp4'; url: string};
export type HomeItem = {
  source: string; name: string; title?: string; area?: string; url: string;
  price?: number; first_price?: number; price_cuts?: number; bedrooms?: number | null; bathrooms?: number | null;
  size_sqft?: number | null; psf?: number | null; features?: string[]; days_listed?: number;
  below_building_pct?: number | null; other_sites?: number;
  cheaper_than_pct?: number | null; price_pct_30d?: number | null;
  extra_fees?: {tourism_tax_foreigners: number; local_fee: number; local_fee_name: string};
  per_night?: number | null; auction_date?: string | null; auction_estimate?: string | null; furnishing?: string | null; station_m?: number | null; photos?: string[]; rating?: number | null; station?: string | null; walk_min?: number | null; photo?: string | null;
  key?: string; phone?: string | null; videos?: HomeVideo[]; match?: Match; lat?: number | null; lon?: number | null; station_line?: string | null;
  total?: number | null; nights?: number | null; reviews?: number | null; beds?: number | null; size_sqm?: number | null;
  free_cancellation?: boolean | null; no_prepayment?: boolean | null; also_on?: string[];
};
export type AskParsed = {deal: 'rent' | 'buy' | 'stay'; city: string; bedrooms: number | null; min_price: number | null; max_price: number | null};
export type AskResult = {query: string; parsed: AskParsed; understood: string; tags?: AskTag[]; stay_dates?: {check_in: string; check_out: string; have: boolean; running_job: string | null}; answer: string; total: number; items: HomeItem[]; took_ms: number};
export type SweepInfo = {id: number; kind: 'full' | 'fresh'; started_at: string; finished_at: string | null; fetches: number; read: number; new: number; price_drops: number; sources: Record<string, {read: number; kept: number; errors: number; ai?: number}>; error: string};
export type HomeStats = {active: {city: string; deal: string; source: string; count: number}[]; last_sweep: SweepInfo | null; configured: boolean; config: {cities: string[]; deals: string[]; full_hours: number; fresh_minutes: number}};
export type HomeAlert = {id: number; kind: 'new' | 'drop' | 'health'; old_price: number | null; new_price: number | null; note: string; name: string | null; url: string | null; source: string | null; created_at: string};

export const STAY_EXAMPLES = ['吉隆坡日租两房 近地铁', '武吉免登日租三房每晚400以内', 'KLCC 日租一房 评分高', '孟沙日租两房每晚300'];
export const EXAMPLES = ['吉隆坡两房2500以内近地铁', '八打灵 3房 3000到4000 公寓', '槟城买三房80万以内 捡漏', '吉隆坡拍卖房60万以内', '孟沙日租两房每晚300'];

export function priceLabel(item: HomeItem, deal: AskParsed['deal']): string {
  if (deal === 'stay') return item.per_night != null ? `RM ${Math.round(item.per_night).toLocaleString('en-MY')}/晚` : '—';
  if (item.price == null) return '—';
  return `RM ${item.price.toLocaleString('en-MY')}${deal === 'rent' ? '/月' : ''}`;
}

export function safeUrl(u?: string | null): string | undefined {
  return u && /^https:\/\//.test(u) ? u : undefined;
}
