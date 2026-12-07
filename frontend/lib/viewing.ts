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
  {id: 'linkway', zh: '去地铁站的有盖连廊或天桥全天开放吗？晚上几点关？', en: 'Is the covered walkway or bridge to the station open all day? When does it close at night?'},
  {id: 'cash', zh: '押金可以付现金吗？会开收据吗？', en: 'Can the deposit be paid in cash, and will you give a receipt?'},
  {id: 'card', zh: '门禁卡押金多少？退租时全额退还吗？', en: 'How much is the access card deposit, and is it fully refunded when I move out?'},
  {id: 'video', zh: '可以发一段这套房的实拍视频吗？', en: 'Could you send a short video of this actual unit?'},
  {id: 'pet', zh: '可以养宠物吗（猫或小狗）？', en: 'Are pets (a cat or a small dog) allowed?'},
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


/** Money for a lease: what the rent adds up to, what comes back, and the cash needed on the first day. */
export const ACCESS_CARD_DEPOSIT = 150;  // a typical KL access card deposit (RM), an estimate
export function leaseCost(rent: number, months: number) {
  const security = rent * 2, utility = Math.round(rent * 0.5), card = ACCESS_CARD_DEPOSIT;
  const refundable = security + utility + card;
  return {total: rent * months, security, utility, card, refundable, moveIn: refundable + rent};
}

/** A ready-to-send bilingual message asking for real photos or a video of the unit. */
export function videoRequest(item: HomeItem): string {
  return [`您好，我对您的房源 ${item.name} 很感兴趣。网上的照片不多，方便发几张实拍照片或一段实拍视频吗？谢谢！`, '',
    `Hi, I am interested in your listing ${item.name}. Could you send a few real photos or a short video of the unit? Thank you!`,
    item.url ? `\n${item.url}` : ''].join('\n').trim();
}

export const QUICK_NOTES = ['采光好', '安静', '水压弱', '噪音大', '信号差', '有霉味', '与照片不符', '楼下设施好', '房东好沟通'];
export const SCAM_TIPS = ['看房前不要付任何定金或“预约费”', '押金和租金都要拿收据，签正式租约（Tenancy Agreement）',
  '核对房东身份：看身份证和房产税单（Cukai Taitanah）上的名字是否一致', '价格明显低于同楼盘、催你马上转账的，多半是骗局'];

/** The comparison's verdict: best overall, cheapest, nearest, and what to check before deciding. */
export function verdict(items: {item: HomeItem; score: number | null}[]) {
  if (!items.length) return null;
  const by = <T,>(f: (x: {item: HomeItem; score: number | null}) => T, asc = true) =>
    [...items].sort((a, b) => ((f(a) as number) - (f(b) as number)) * (asc ? 1 : -1))[0];
  const cheapest = by(x => x.item.price ?? Infinity);
  const nearest = by(x => x.item.station_m ?? Infinity);
  const rank = (x: {item: HomeItem; score: number | null}) => {
    const stars = x.score ?? 0;
    const walk = x.item.walk_min ?? 20, price = x.item.price ?? 1e9;
    const minPrice = cheapest.item.price ?? price;
    return stars * 3 + Math.max(0, 10 - walk) / 2 + (minPrice / price) * 3 + (x.item.photos?.length ? 1 : 0) + (x.item.phone ? 0.5 : 0);
  };
  const best = by(rank, false);
  const risks: string[] = [];
  for (const {item} of items) {
    const r: string[] = [];
    if (!item.photos?.length) r.push('没有实拍图');
    if (!item.phone) r.push('没有公开电话');
    if (item.station_m == null) r.push('地铁距离未知');
    if (!(item.features ?? []).includes('linkway') && item.station_m != null && item.station_m > 300) r.push('连廊待确认');
    if (r.length) risks.push(`${item.name}：${r.join('、')}`);
  }
  return {best: best.item, cheapest: cheapest.item, nearest: nearest.item, risks};
}

/** Fields as rows and listings as columns, for a spreadsheet. */
export function compareCsv(items: HomeItem[]): string {
  const rows: [string, (i: HomeItem) => string | number | null | undefined][] = [
    ['房源', i => i.name], ['来源', i => i.source], ['月租 RM', i => i.price], ['入住前约需 RM', i => i.price ? leaseCost(i.price, 12).moveIn : ''],
    ['房', i => i.bedrooms], ['卫', i => i.bathrooms], ['面积 平方尺', i => i.size_sqft ? Math.round(i.size_sqft) : ''],
    ['最近地铁站', i => i.station], ['距离 米', i => i.station_m], ['步行 分钟', i => i.walk_min], ['家具', i => i.furnishing],
    ['特点', i => (i.features ?? []).join('; ')], ['电话', i => i.phone], ['实拍图', i => i.photos?.length ?? 0],
    ['视频', i => i.videos?.length ?? 0], ['原帖', i => i.url],
  ];
  const cell = (v: unknown) => { const t = v == null ? '' : String(v); return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
  return '\ufeff' + rows.map(([label, f]) => [label, ...items.map(f)].map(cell).join(',')).join('\n');
}
