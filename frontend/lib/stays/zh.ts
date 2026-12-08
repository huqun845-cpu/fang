/**
 * Chinese titles and host messages for short-stay listings, built by rules (no AI cost).
 * Platform titles stay as they are underneath; nothing here invents facts the listing does not carry.
 */

export interface StayLike {
  name: string; bedrooms?: number | null; station?: string | null; station_m?: number | null;
  free_cancellation?: boolean | null; platform?: string; source?: string;
}

const BUILDING = /([A-Z0-9][\w'’&.-]*(?:\s+(?:@|at|by|the|de|[A-Z0-9][\w'’&.-]*)){0,4}\s+(?:Residences?|Residensi|Suites?|Towers?|Condominium|Condo|Square|Avenue|Heights|Court|Place|Signature|Soho|SOHO|Sentral|Park|Mansion|Regency|Vista|Gardens?|City|Loft|Lofts|Villa|Apartments?|Serviced Apartments?))\b/;
const NOT_BUILDING = /^(cozy|cosy|luxury|lovely|modern|spacious|new|nice|comfy|homey|stylish|elegant|family|deluxe|premier|superior|the|a|an|\d+\s*(br|bed(room)?s?|pax))\b/i;
const FILLER = /\b(by|managed by|hosted by)\s+.*$/i;

export function buildingName(title: string): string | null {
  const head = title.split(/\s*[|｜•·,–—]\s*|\s+-\s+/)[0] ?? title;
  for (const text of [head, title]) {
    const m = text.replace(FILLER, '').match(BUILDING);
    if (m) {
      const words = m[1].split(/\s+/);
      while (words.length > 2 && NOT_BUILDING.test(words[0])) words.shift();  // drop "Cozy", "Luxury" in front
      const name = words.join(' ').replace(/\s+(at|@|by)$/i, '');
      if (!NOT_BUILDING.test(name) || words.length > 1) return name;
    }
  }
  return null;
}

/** Words in English or Malay titles that are worth a Chinese tag. */
const TAGS: [RegExp, string][] = [
  [/infinity\s*pool|rooftop\s*pool|sky\s*pool|kolam\s*renang\s*infiniti/i, '无边泳池'],
  [/\bpool\b|kolam\s*renang/i, '泳池'],
  [/klcc\s*view|twin\s*towers?\s*view|menara\s*berkembar/i, '双子塔景'],
  [/city\s*view|skyline|pemandangan\s*bandar/i, '城市景观'],
  [/netflix/i, 'Netflix'],
  [/wi-?fi|internet/i, '无线网络'],
  [/(free\s*)?parking|car\s*park|tempat\s*letak\s*kereta/i, '车位'],
  [/self[\s-]*check[\s-]*in|daftar\s*masuk\s*sendiri/i, '自助入住'],
  [/family|keluarga/i, '适合家庭'],
  [/duplex|loft/i, '复式'],
  [/\bstudio\b/i, '开间'],
  [/kitchen|dapur/i, '有厨房'],
  [/washer|washing\s*machine|mesin\s*basuh/i, '洗衣机'],
  [/bathtub|tab\s*mandi/i, '浴缸'],
  [/(near|walk|beside|next\s*to|dekat|berhampiran).{0,12}(lrt|mrt|monorail|station|stesen)/i, '近地铁'],
  [/pavilion|bukit\s*bintang/i, '近武吉免登'],
  [/klcc/i, '近 KLCC'],
  [/mid\s*valley/i, '近 Mid Valley'],
  [/muslim|halal/i, '穆斯林友好'],
];

export function titleTags(title: string, limit = 3): string[] {
  const out: string[] = [];
  for (const [re, tag] of TAGS) {
    if (re.test(title) && !out.includes(tag) && !(tag === '泳池' && out.includes('无边泳池'))) out.push(tag);
    if (out.length >= limit) break;
  }
  return out;
}

/** e.g. "2房整套 · Regalia Residence · 近 Putra 站 184 米 · 可免费取消". */
export function stayTitleZh(s: StayLike): string {
  const parts: string[] = [];
  parts.push(s.bedrooms === 0 ? '开间整套' : s.bedrooms ? `${s.bedrooms}房整套` : '整套房源');
  const b = buildingName(s.name);
  if (b) parts.push(b);
  if (s.station && s.station_m != null) parts.push(`近 ${s.station} 站 ${s.station_m} 米`);
  if (s.free_cancellation) parts.push('可免费取消');
  return parts.join(' · ');
}

export type Platform = 'booking' | 'airbnb' | 'agoda';
export const PLATFORM_ZH: Record<string, string> = {booking: 'Booking', airbnb: 'Airbnb', agoda: 'Agoda'};

/** Where the "contact host" button lives on each platform, as the user will see it. */
export const CONTACT_HINT: Record<string, string> = {
  airbnb: 'Airbnb 预订前就能给房东发消息：按钮会直接打开 Airbnb 的发消息页（需要先登录 Airbnb）。',
  booking: 'Booking 一般预订后才能在“我的预订”里给住宿方发消息；预订前可以在房源页的“问答 / 提个问题”（Ask a question）里问。',
  agoda: 'Agoda 一般预订后才能在“我的预订”里联系住宿方；预订前可以先看房源页的问答和住宿须知。',
};

export function stayInquiry(o: {name: string; checkIn?: string | null; checkOut?: string | null; guests: number; station?: string | null; asks: string[]}): string {
  const dates = o.checkIn && o.checkOut ? `${o.checkIn} 入住，${o.checkOut} 退房` : '日期待定';
  const datesEn = o.checkIn && o.checkOut ? `check-in ${o.checkIn}, check-out ${o.checkOut}` : 'dates to be confirmed';
  const pick = STAY_QUESTIONS.filter(q => o.asks.includes(q.id));
  const fill = (s: string) => s.replace('{station}', o.station || '地铁站').replace('{stationEn}', o.station || 'the station');
  const zh = [`您好！我想订您的房源“${o.name}”：${dates}，共 ${o.guests} 人。想先确认：`, ...pick.map((q, i) => `${i + 1}. ${fill(q.zh)}`), '谢谢！'];
  const en = [`Hi! I'd like to book "${o.name}" (${datesEn}, ${o.guests} guests). Could you confirm:`, ...pick.map((q, i) => `${i + 1}. ${fill(q.en)}`), 'Thank you!'];
  return `${zh.join('\n')}\n\n${en.join('\n')}`;
}

export const STAY_QUESTIONS = [
  {id: 'avail', zh: '这几天还能订吗？总价是多少（含清洁费和税）？', en: 'Is it available on these dates, and what is the total price including cleaning fee and taxes?'},
  {id: 'early', zh: '可以提前入住或延迟退房吗？', en: 'Is early check-in or late check-out possible?'},
  {id: 'walk', zh: '从房子走到 {station} 站大概几分钟？有有盖走廊吗？', en: 'How many minutes is the walk to {stationEn} station? Is the walkway covered?'},
  {id: 'beds', zh: '每间房是什么床？能睡得下这么多人吗？', en: 'What beds are in each room? Is it comfortable for this many guests?'},
  {id: 'checkin', zh: '怎么入住？自助密码锁还是要见面拿钥匙？', en: 'How does check-in work: self check-in or key handover?'},
  {id: 'deposit', zh: '要交押金吗？多少？怎么退？', en: 'Is there a security deposit? How much, and how is it refunded?'},
  {id: 'parking', zh: '有车位吗？要另外付钱吗？', en: 'Is parking available, and is it extra?'},
  {id: 'video', zh: '能发一段房间的实拍视频吗（客厅、卧室、浴室和窗外）？', en: 'Could you send a short real video of the unit (living room, bedrooms, bathroom and the view)?'},
  {id: 'visitor', zh: '大楼访客要登记吗？泳池、健身房能用吗？', en: 'Do visitors need to register at the building? Can we use the pool and gym?'},
];
export const DEFAULT_STAY_ASKS = ['avail', 'early', 'walk', 'checkin'];
