/** Chinese labels for the English keys the backend stores (features, furnishing, platforms). */
const FEATURES: Record<string, string> = {
  'fully furnished': '全家具', 'partially furnished': '部分家具', 'near rail': '近地铁',
  'owner listing': '屋主直租', 'zero deposit': '免押金', 'bank auction': '银行拍卖',
  freehold: '永久产权', leasehold: '租赁产权',
};

export function featureLabel(f: string): string {
  const key = f.toLowerCase();
  if (FEATURES[key]) return FEATURES[key];
  let m = key.match(/^auction (\d{4}-\d{2}-\d{2})$/);
  if (m) return `${m[1]} 开拍`;
  m = key.match(/^estimate rm([\d,]+)$/);
  if (m) return `估值 RM${m[1]}`;
  m = key.match(/^(\d+)% below estimate$/);
  if (m) return `低于估值 ${m[1]}%`;
  return f;
}

const FURNISHING: Record<string, string> = {
  'fully furnished': '全家具', 'partially furnished': '部分家具', 'partly furnished': '部分家具', unfurnished: '无家具',
  'fully': '全家具', 'partial': '部分家具', 'none': '无家具',
};
export function furnishingLabel(f: string | null | undefined): string {
  if (!f) return '';
  return FURNISHING[f.toLowerCase()] ?? f;
}

/** The listed date the portals give in English, such as "Listed on 3 Dec 2026" or "2 days ago". */
export function listedLabel(s: string): string {
  return s.replace(/^listed on\s*/i, '发布于 ').replace(/(\d+)\s*days? ago/i, '$1 天前').replace(/(\d+)\s*hours? ago/i, '$1 小时前')
    .replace(/(\d+)\s*weeks? ago/i, '$1 周前').replace(/(\d+)\s*months? ago/i, '$1 个月前').replace(/^auction /i, '开拍 ');
}

/** Platform badges. Unknown ones are hidden rather than shown in English. */
const TAGS: Array<[RegExp, string]> = [
  [/guest favou?rite/i, '房客推荐'], [/superhost/i, '超赞房东'], [/preferred partner/i, '优选合作'],
  [/genius/i, 'Genius 折扣'], [/early.?booker|early booking/i, '早订优惠'], [/last.?minute/i, '最后一分钟优惠'],
  [/limited.?time|deal/i, '限时优惠'], [/getaway/i, '假期优惠'], [/mobile/i, '手机专享价'],
  [/^apartment|serviced apartment/i, '公寓'], [/condo/i, '公寓'], [/^house|entire home/i, '整栋'],
  [/villa/i, '别墅'], [/hotel/i, '酒店'], [/homestay/i, '民宿'], [/rare find/i, '难得空房'],
];
export function tagLabel(t: string): string | null {
  return TAGS.find(([re]) => re.test(t))?.[1] ?? null;
}
