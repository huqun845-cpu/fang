/** Helpers for deciding between short stays: highlight and risk tags, total cost, verdict and CSV. */
import {platformLabel, type Stay, type StayPrice} from './types';

export const ASKED_NOTE = '已问房东';
export const STAY_QUICK_NOTES = [ASKED_NOTE, '房东已回复', '与照片不符', '噪音大', '采光好', '安静', '离地铁真的近', '入住方便', '房东回复快', '价格还能谈', '有霉味', '设施旧'];

export const STAY_SCAM_TIPS = [
  '只在平台内付款，不要转账给房东私人账户，也不要接受“平台外更便宜”的提议。',
  '房东要你加 WhatsApp 后再付款、或发来陌生付款链接，基本是骗局。',
  '照片太完美、价格远低于同楼其他房源、评价很少或没有，要先问实拍视频。',
  '入住时先拍下房间现状（尤其损坏处），退房再拍一次，押金纠纷时用得上。',
  '押金、清洁费、旅游税是否已含在总价里，付款前在平台结账页确认。',
  '入住前一两天房东突然说“房子有问题，给你换一套”并要求补差价或改到站外付款，直接拒绝并联系平台客服。',
  '到了楼下才发现是“酒店式公寓中介代管”很正常，但入住要交现金押金时，先问清楚退还方式并拿收据。',
  '同一套照片在不同平台用不同名字出现、价格差很多，可能是盗图房源，以评价多的那个为准。',
];

export type Tag = {text: string; tone: 'good' | 'risk'};

/** Green highlights and orange risks, from what the listing itself says (free cancellation and same-building prices have their own badges). */
export function stayTags(s: Stay, others?: {median?: number; perNight?: number}): Tag[] {
  const t: Tag[] = [];
  if (s.station_m != null && s.station_m <= 400) t.push({text: `地铁步行 ${s.walk_min} 分钟`, tone: 'good'});
  if ((s.rating ?? 0) >= 9 && (s.reviews ?? 0) >= 20) t.push({text: '高分好评多', tone: 'good'});
  if (others?.median && others.perNight && others.perNight <= others.median * 0.8) t.push({text: '低于同类价格', tone: 'good'});
  if (!s.reviews) t.push({text: '没有评价', tone: 'risk'});
  else if (s.reviews < 5) t.push({text: `只有 ${s.reviews} 条评价`, tone: 'risk'});
  if (s.rating != null && s.rating < 7) t.push({text: `评分偏低 ${s.rating.toFixed(1)}`, tone: 'risk'});
  if (s.photos.length < 3) t.push({text: '照片很少', tone: 'risk'});
  if (s.free_cancellation === false) t.push({text: '不可免费取消', tone: 'risk'});
  if (s.station_m == null || s.station_m > 1500) t.push({text: '离地铁远', tone: 'risk'});
  if (others?.median && others.perNight && others.perNight < others.median * 0.5 && (s.reviews ?? 0) < 5) t.push({text: '价格低得反常，先问实拍', tone: 'risk'});
  const name = s.name.toLowerCase();
  if (/whats\s?app|wechat|telegram|line id|wa\.me|\+?60\s?1\d[\d\s-]{6,}|contact me|call me|direct (booking|deal)|cash only|bank transfer/.test(name))
    t.push({text: '标题里留联系方式或要私下交易，警惕', tone: 'risk'});
  if (s.rating != null && s.rating >= 9.8 && (s.reviews ?? 0) < 10) t.push({text: '满分但评价很少', tone: 'risk'});
  if (others?.median && others.perNight && others.perNight < others.median * 0.4) {
    if (!t.some(x => x.text.startsWith('价格低得反常'))) t.push({text: '价格不到同类一半，先问清楚', tone: 'risk'});
  }
  if ((s.bedrooms ?? 0) >= 3 && s.size_sqm != null && s.size_sqm < 45) t.push({text: `${s.bedrooms} 房却只有 ${Math.round(s.size_sqm)} 平方米`, tone: 'risk'});
  return t;
}

/** Tourism tax: RM10 per room (unit) per night for foreign guests, collected at checkout or on arrival. */
export const TOURISM_TAX = 10;
export function totalWithTax(p: Pick<StayPrice, 'total' | 'nights'>, foreigner = true) {
  const tax = foreigner ? TOURISM_TAX * p.nights : 0;
  return {tax, total: p.total + tax};
}

export interface DecideItem {id: string; stay: Stay; price?: StayPrice; status?: string; score?: number | null; note?: string; gone?: boolean}

/** A score for comparing saved stays: cheaper, nearer, better rated, plus the user's own stars. Lower is better. */
function rank(i: DecideItem): number {
  const n = i.price?.per_night ?? 9e9;
  const walk = 1 + Math.min(i.stay.station_m ?? 3000, 3000) / 1500;
  const rating = (10 / Math.max(i.stay.rating ?? 6, 5)) ** 1.5;
  const stars = i.score ? 1.3 - i.score * 0.08 : 1;
  return n * walk * rating * stars * (i.status === 'liked' ? 0.9 : 1);
}

export function stayVerdict(items: DecideItem[]) {
  const live = items.filter(i => i.status !== 'out' && !i.gone && i.price);
  if (!live.length) return null;
  const by = (f: (i: DecideItem) => number) => [...live].sort((a, b) => f(a) - f(b))[0];
  const best = by(rank);
  const cheapest = by(i => i.price!.per_night);
  const nearest = by(i => i.stay.station_m ?? 9e9);
  const risks = live.flatMap(i => stayTags(i.stay).filter(t => t.tone === 'risk').map(t => ({id: i.id, text: t.text})));
  return {best, cheapest, nearest, risks};
}

const cell = (v: unknown) => {
  const s = v == null ? '' : String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};
const STATUS_ZH: Record<string, string> = {todo: '待定', liked: '满意', out: '淘汰'};

/** CSV with a BOM so Excel opens the Chinese correctly. */
export function staysCsv(items: DecideItem[], title: (s: Stay) => string): string {
  const head = ['房源', '平台', '每晚 RM', '总价 RM', '晚数', '含旅游税总价 RM', '房数', '床', '卫', '最近地铁站', '步行分钟', '评分', '评价数', '免费取消', '无需预付', '状态', '我的星级', '笔记', '链接'];
  const rows = items.map(i => {
    const p = i.price;
    return [title(i.stay), platformLabel(i.stay.platform), p ? Math.round(p.per_night) : '', p ? Math.round(p.total) : '', p?.nights ?? '',
      p ? Math.round(totalWithTax(p).total) : '', i.stay.bedrooms ?? '', i.stay.beds ?? '', i.stay.bathrooms ?? '', i.stay.station, i.stay.walk_min ?? '',
      i.stay.rating ?? '', i.stay.reviews ?? '', i.stay.free_cancellation === true ? '是' : i.stay.free_cancellation === false ? '否' : '未知', i.stay.no_prepayment === true ? '是' : i.stay.no_prepayment === false ? '否' : '未知',
      STATUS_ZH[i.status ?? 'todo'] ?? '', i.score ?? '', i.note ?? '', p?.url || i.stay.url];
  });
  return '﻿' + [head, ...rows].map(r => r.map(cell).join(',')).join('\n');
}

export function downloadText(name: string, text: string, type = 'text/csv;charset=utf-8') {
  const url = URL.createObjectURL(new Blob([text], {type}));
  const a = document.createElement('a');
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** A plain-text summary to paste into WeChat or WhatsApp for the people travelling together. */
export function staysShareText(items: DecideItem[], title: (s: Stay) => string): string {
  const live = items.filter(i => i.status !== 'out' && !i.gone);
  const v = stayVerdict(live);
  const lines = live.map((i, k) => {
    const p = i.price;
    const bits = [p ? `每晚 RM${Math.round(p.per_night)}，${p.nights} 晚共 RM${Math.round(p.total)}` : '',
      i.stay.station ? `走到 ${i.stay.station} 站约 ${i.stay.walk_min} 分钟` : '离地铁较远',
      i.stay.rating ? `评分 ${i.stay.rating.toFixed(1)}` : '暂无评分', i.stay.free_cancellation ? '可免费取消' : ''].filter(Boolean);
    return `${k + 1}. ${title(i.stay)}（${platformLabel(i.stay.platform)}）\n   ${bits.join('，')}${i.note ? `\n   笔记：${i.note}` : ''}\n   ${p?.url || i.stay.url}`;
  });
  const head = `吉隆坡日租候选 ${live.length} 套${v ? `，综合推荐第 ${live.indexOf(v.best) + 1} 套` : ''}：`;
  return [head, ...lines, '价格不含旅游税（外国游客每晚约 RM10），以平台页面为准。'].join('\n');
}
