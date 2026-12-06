/** Viewing desk helpers: maps links, a walking order for saved listings, comparison and WhatsApp messages. */
import type {HomeItem} from '@/lib/homes/types';

export type FavStatus = 'todo' | 'liked' | 'out';
export interface Favorite {
  id: number; key: string; status: FavStatus; note: string; score: number | null;
  created_at: string; updated_at: string; listing: HomeItem | null; gone: boolean;
}
export const STATUS_LABEL: Record<FavStatus, string> = {todo: '待看', liked: '已看满意', out: '淘汰'};

type Point = {lat: number; lon: number};
const hasPoint = (x: HomeItem | null | undefined): x is HomeItem & Point => x?.lat != null && x?.lon != null;

export function distanceM(a: Point, b: Point): number {
  const r = 6_371_000, rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad, dLon = (b.lon - a.lon) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(h));
}

/** Nearest-next order from a start point (or the first listing). Listings without coordinates go last. */
export function routeOrder<T extends {listing: HomeItem | null}>(items: T[], start?: Point | null): T[] {
  const located = items.filter(i => hasPoint(i.listing));
  const rest = items.filter(i => !hasPoint(i.listing));
  const out: T[] = [];
  let here: Point | null = start ?? null;
  const left = [...located];
  while (left.length) {
    let best = 0;
    if (here) {
      let bestD = Infinity;
      left.forEach((it, idx) => {
        const d = distanceM(here!, it.listing as Point);
        if (d < bestD) { bestD = d; best = idx; }
      });
    }
    const [next] = left.splice(best, 1);
    out.push(next);
    here = next.listing as Point;
  }
  return [...out, ...rest];
}

export function legDistances(items: {listing: HomeItem | null}[]): (number | null)[] {
  return items.map((it, i) => {
    const prev = items[i - 1]?.listing;
    return i > 0 && hasPoint(prev) && hasPoint(it.listing) ? Math.round(distanceM(prev, it.listing)) : null;
  });
}

const ll = (p: Point) => `${p.lat.toFixed(6)},${p.lon.toFixed(6)}`;

export function mapsEmbed(item: HomeItem, view: 'home' | 'station' = 'home'): string {
  if (view === 'station' && item.station) {
    return `https://maps.google.com/maps?q=${encodeURIComponent(`${item.station} station, Malaysia`)}&z=16&output=embed`;
  }
  const q = hasPoint(item) ? ll(item) : `${item.name} ${item.area ?? ''}`;
  return `https://maps.google.com/maps?q=${encodeURIComponent(q)}&z=16&output=embed`;
}

export type TravelMode = 'walking' | 'driving' | 'transit';

/** Google Maps directions to one listing, or through several in order (up to 9 stops in between). */
export function mapsDirections(stops: HomeItem[], mode: TravelMode = 'walking', origin?: Point | null): string {
  const pts = stops.filter(hasPoint);
  const fallback = stops.map(s => `${s.name} ${s.area ?? ''}`.trim());
  const where = pts.length === stops.length ? pts.map(ll) : fallback;
  if (!where.length) return 'https://www.google.com/maps';
  const q = new URLSearchParams({api: '1', destination: where.at(-1)!, travelmode: mode});
  if (origin) q.set('origin', ll(origin));
  const between = origin ? where.slice(0, -1) : where.slice(1, -1);
  if (!origin && where.length > 1) q.set('origin', where[0]);
  if (between.length) q.set('waypoints', between.slice(0, 9).join('|'));
  return `https://www.google.com/maps/dir/?${q.toString()}`;
}

export function wazeLink(item: HomeItem): string | null {
  return hasPoint(item) ? `https://waze.com/ul?ll=${ll(item)}&navigate=yes` : null;
}

/** Up-front cash for a Malaysian rental: two months' deposit, half a month utility deposit, first month. */
export function moveInCost(rent: number): number {
  return Math.round(rent * 3.5);
}

export interface Question {id: string; zh: string; en: string}
export const QUESTIONS: Question[] = [
  {id: 'available', zh: '这套房现在还在吗？最早什么时候可以入住？', en: 'Is the unit still available? When is the earliest move-in date?'},
  {id: 'real', zh: '照片是实拍吗？现场和照片一样吗？', en: 'Are the photos of this actual unit, and does it look the same now?'},
  {id: 'deposit', zh: '押金怎么收（几个月押金加水电押金）？可以付现金或转账吗？', en: 'What deposit is required (months of rent plus utilities), and can I pay by cash or bank transfer?'},
  {id: 'nodeposit', zh: '可以免押金或减押金吗？', en: 'Is a zero or reduced deposit possible?'},
  {id: 'lease', zh: '最短租多久？可以签半年或一年吗？', en: 'What is the minimum lease? Is 6 or 12 months possible?'},
  {id: 'walk', zh: '到最近的地铁站怎么走？有天桥或有盖走廊吗？大概几分钟？', en: 'How do I walk to the nearest station? Is there a covered walkway or bridge, and how many minutes?'},
  {id: 'access', zh: '访客进出要登记吗？有访客通行码或门禁卡吗？', en: 'How do visitors get in? Is there a visitor pass or access card?'},
  {id: 'bills', zh: '租金包含哪些费用（管理费、网络、水电）？', en: 'What does the rent include (maintenance fee, internet, utilities)?'},
  {id: 'parking', zh: '有车位吗？要另外付钱吗？', en: 'Is there a parking bay, and is it extra?'},
  {id: 'viewing', zh: '我想线下看房，这几天什么时候方便？', en: 'I would like to view the unit in person. When is a good time in the next few days?'},
];
export const DEFAULT_QUESTIONS = ['available', 'real', 'deposit', 'walk', 'viewing'];

export function inquiryMessage(item: HomeItem, ids: string[], deal: 'rent' | 'buy' = 'rent'): string {
  const qs = QUESTIONS.filter(q => ids.includes(q.id));
  const what = `${item.name}${item.bedrooms ? ` ${item.bedrooms}房` : ''}${item.price ? ` RM${item.price.toLocaleString('en-MY')}${deal === 'rent' ? '/月' : ''}` : ''}`;
  const zh = [`您好，我在 ${item.source} 上看到您的房源：${what}。想了解一下：`, ...qs.map((q, i) => `${i + 1}. ${q.zh}`)].join('\n');
  const en = [`Hi, I saw your listing on ${item.source}: ${item.name}${item.price ? ` (RM${item.price.toLocaleString('en-MY')})` : ''}. May I ask:`,
    ...qs.map((q, i) => `${i + 1}. ${q.en}`)].join('\n');
  return `${zh}\n\n${en}${item.url ? `\n\n${item.url}` : ''}`;
}

export function waLink(phone: string | null | undefined, text: string): string {
  const digits = (phone ?? '').replace(/\D/g, '');
  return `https://wa.me/${digits}?text=${encodeURIComponent(text)}`;
}

export interface Criteria {nodeposit: boolean; near: boolean; furnished: boolean; owner: boolean; phone: boolean}
export const CRITERIA_LABEL: Record<keyof Criteria, string> = {
  nodeposit: '免押金', near: '离地铁 500 米内', furnished: '全家具', owner: '屋主直租', phone: '有联系电话',
};

/** How many of the chosen conditions a listing meets, so the best matches can be messaged first. */
export function matchScore(item: HomeItem, c: Criteria): {score: number; total: number; met: string[]} {
  const f = (item.features ?? []).map(x => x.toLowerCase());
  const checks: [keyof Criteria, boolean][] = [
    ['nodeposit', f.includes('zero deposit')],
    ['near', item.station_m != null && item.station_m <= 500],
    ['furnished', item.furnishing === 'fully furnished' || f.includes('fully furnished')],
    ['owner', f.includes('owner listing')],
    ['phone', !!item.phone],
  ];
  const chosen = checks.filter(([k]) => c[k]);
  const met = chosen.filter(([, ok]) => ok).map(([k]) => CRITERIA_LABEL[k]);
  return {score: met.length, total: chosen.length, met};
}

/** Questions worth asking about this listing in particular, given what the listing leaves out. */
export function suggestedQuestions(item: HomeItem): string[] {
  const ids = new Set(DEFAULT_QUESTIONS);
  const f = (item.features ?? []).map(x => x.toLowerCase());
  if (!f.includes('zero deposit')) ids.add('nodeposit');
  if (!item.furnishing) ids.add('bills');
  if (!item.photos?.length) ids.add('real');
  ids.add('access');
  return QUESTIONS.filter(q => ids.has(q.id)).map(q => q.id);
}
