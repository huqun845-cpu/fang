'use client';
/** Prices from runs already collected: a listing's trend, its other dates, the same flat elsewhere, and a date calendar. */
import {useQuery} from '@tanstack/react-query';
import {apiFetch} from '@/lib/api/client';
import {nightsBetween, platformLabel, sparkline, type HistoryPoint, type Stay} from '@/lib/stays/types';

const rm = (n: number) => `RM ${Math.round(n).toLocaleString('en-MY')}`;
const WEEK = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
const md = (d: string) => `${+d.slice(5, 7)}月${+d.slice(8, 10)}日`;
const wd = (d: string) => WEEK[new Date(`${d}T00:00:00`).getDay()] ?? '';

export interface CalendarRow {check_in: string; check_out: string; nights: number; job_id: string; min_per_night: number; avg_per_night: number; count: number; observed_at: string}

export function PriceHistory({stay, checkIn, checkOut}: {stay: Stay; checkIn: string; checkOut: string}) {
  const q = useQuery({
    queryKey: ['stay-history', stay.platform, stay.listing_id, checkIn, checkOut],
    queryFn: () => apiFetch<HistoryPoint[]>(`/api/v1/stays/history?${new URLSearchParams({platform: stay.platform, listing_id: stay.listing_id, check_in: checkIn, check_out: checkOut})}`),
    retry: false,
  });
  const pts = (q.data ?? []).map(p => p.per_night);
  if (q.isLoading) return <small className="stays-hint">正在加载价格走势…</small>;
  if (q.isError) return <small className="stays-hint">价格走势暂时加载不了。</small>;
  if (pts.length < 2) return <small className="stays-hint">{pts.length ? `只记录过一次：${rm(pts[0])} / 晚。下次采集后会出现走势线。` : '还没有历史价格。'}</small>;
  const lo = Math.min(...pts), hi = Math.max(...pts), last = pts.at(-1)!;
  return <div className="stays-history">
    <svg viewBox="0 0 220 48" role="img" aria-label={`每晚价格走势：最低 ${rm(lo)}，最高 ${rm(hi)}，现在 ${rm(last)}`}><polyline points={sparkline(pts, 220, 48)} fill="none" stroke="var(--blue)" strokeWidth="2"/></svg>
    <small className="stays-hint">记录 {pts.length} 次 · 现在 {rm(last)} · 最低 {rm(lo)} · 最高 {rm(hi)}{last <= lo ? ' · 历史最低' : last >= hi ? ' · 比之前都贵，可以等等' : ''}</small>
  </div>;
}

/** This listing's latest price for every pair of dates any run has covered. */
export function StayDates({stay, current}: {stay: Stay; current: {checkIn: string; checkOut: string}}) {
  const q = useQuery({queryKey: ['stay-dates', stay.platform, stay.listing_id], retry: false, staleTime: 60_000,
    queryFn: () => apiFetch<CalendarRow[]>(`/api/v1/stays/calendar?${new URLSearchParams({platform: stay.platform, listing_id: stay.listing_id})}`)});
  const rows = q.data ?? [];
  if (rows.length < 2) return null;
  const lo = Math.min(...rows.map(r => r.min_per_night));
  return <div className="st-dates">
    <b>这套在其他日期的价格</b>
    <div className="st-date-grid">{rows.map(r => {
      const on = r.check_in === current.checkIn && r.check_out === current.checkOut;
      return <div key={r.check_in + r.check_out} className={`${on ? 'on' : ''} ${r.min_per_night === lo ? 'low' : ''}`}>
        <small>{md(r.check_in)}{wd(r.check_in)} 入住 · {r.nights} 晚</small>
        <b>{rm(r.min_per_night)}</b><small>/ 晚{r.min_per_night === lo ? ' · 最便宜' : ''}</small>
      </div>;
    })}</div>
    <small className="stays-hint">来自已经采集过的日期，不花额度；没采过的日期不会出现。</small>
  </div>;
}

/** The same building and size on the other platforms in this run. */
export function SameBuilding({stay, jobId, checkOut, onOpen}: {stay: Stay; jobId?: string; checkOut: string; onOpen: (s: Stay) => void}) {
  const q = useQuery({queryKey: ['stay-group', jobId, stay.group, checkOut], enabled: !!(jobId && stay.group), retry: false,
    queryFn: () => apiFetch<Stay[]>(`/api/v1/stays/jobs/${jobId}/group/${encodeURIComponent(stay.group)}?check_out=${checkOut}`)});
  const rows = q.data ?? [];
  if (rows.length < 2) return null;
  const night = (s: Stay) => (s.prices[checkOut] ?? Object.values(s.prices)[0])?.per_night;
  const mine = night(stay);
  return <div className="st-group">
    <b>同楼同户型，各平台比价</b>
    <table className="data-table"><tbody>{rows.map(s => {
      const n = night(s);
      const me = s.platform === stay.platform && s.listing_id === stay.listing_id;
      return <tr key={`${s.platform}:${s.listing_id}`} className={me ? 'me' : ''}>
        <td><span className={`stays-platform inline ${s.platform}`}>{platformLabel(s.platform)}</span></td>
        <td>{n != null ? <b>{rm(n)}</b> : '—'}<small className="stays-hint">/ 晚{!me && n != null && mine != null && Math.abs(n - mine) >= 1 ? `（${n < mine ? '便宜' : '贵'} RM ${Math.round(Math.abs(n - mine))}）` : ''}</small></td>
        <td>{s.rating ? `${s.rating.toFixed(1)} 分` : '暂无评分'}</td>
        <td>{me ? <small className="stays-hint">正在看</small> : <button type="button" className="stays-link-btn" onClick={() => onOpen(s)}>看这套</button>}</td>
      </tr>;
    })}</tbody></table>
    <small className="stays-hint">按楼名、位置和房数匹配，不一定是同一户，房内情况以照片和房东回复为准。</small>
  </div>;
}

/** Cheapest and average nightly price for every pair of dates collected so far. */
export function MarketCalendar({activeJob, onPick}: {activeJob?: string; onPick: (jobId: string, checkOut: string) => void}) {
  const q = useQuery({queryKey: ['stay-calendar'], retry: false, staleTime: 60_000,
    queryFn: () => apiFetch<CalendarRow[]>(`/api/v1/stays/calendar?since=${new Date(Date.now() + 8 * 3600_000).toISOString().slice(0, 10)}`)});
  const rows = q.data ?? [];
  if (!rows.length) return null;
  const avgs = rows.map(r => r.avg_per_night);
  const lo = Math.min(...avgs), hi = Math.max(...avgs);
  return <div className="card">
    <div className="card-heading"><b>价格日历</b><span>已采集的日期 · 不花额度</span></div>
    <div className="st-cal">{rows.map(r => {
      const t = hi > lo ? (r.avg_per_night - lo) / (hi - lo) : 0;
      return <button type="button" key={r.check_in + r.check_out} className={`st-cal-cell ${r.job_id === activeJob ? 'on' : ''}`} style={{['--heat' as string]: t}}
        onClick={() => onPick(r.job_id, r.check_out)} aria-label={`${md(r.check_in)}入住${r.nights}晚，均价${rm(r.avg_per_night)}，最低${rm(r.min_per_night)}`}>
        <small>{md(r.check_in)} {wd(r.check_in)} · {nightsBetween(r.check_in, r.check_out)} 晚</small>
        <b>均 {rm(r.avg_per_night)}</b>
        <small>最低 {rm(r.min_per_night)} · {r.count} 套</small>
      </button>;
    })}</div>
    <small className="stays-hint">颜色越绿越便宜，越橙越贵。点一下切换到那次采集。</small>
  </div>;
}
