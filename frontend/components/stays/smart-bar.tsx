'use client';
import {useState} from 'react';
import {useMutation} from '@tanstack/react-query';
import {Bot, Search, Sparkles} from 'lucide-react';
import {apiFetch} from '@/lib/api/client';
import {Badge, Card} from '@/components/ui/primitives';
import {filterParams, nightsBetween, platformLabel, type Job, type Stay, type StayFilterState} from '@/lib/stays/types';
import {stayTitleZh} from '@/lib/stays/zh';

interface Understood {
  mode: 'ai' | 'rules'; check_in: string | null; check_out: string | null; bedrooms: number[]; place: string | null;
  near_lat: number | null; near_lon: number | null; near_m: number | null; max_per_night: number | null; max_total: number | null;
  max_station_m: number | null; free_cancellation: boolean; no_prepayment: boolean; sort: StayFilterState['sort'];
}
interface Picks {mode: 'ai' | 'rules'; picks: {key: string; reason: string; stay: Stay}[]}

const EXAMPLES = ['12月8到12号，KLCC附近，2房，4晚总价2000以内，近地铁，能免费取消', '武吉免登 3房 每晚300以内 步行5分钟', 'Pasar Seni 附近两房，评分最高'];

/** "说一句话找日租" and "帮我挑". Never starts a paid search by itself. */
export function SmartBar({job, jobs, filters, setF, onDates, onSwitchJob, estimate, onOpen, zh}: {
  job: Job | undefined; jobs: Job[]; filters: StayFilterState; setF: (p: Partial<StayFilterState>) => void;
  onDates: (checkIn: string, checkOut: string) => void; onSwitchJob: (id: string, checkOut: string) => void;
  estimate: (checkIn: string, checkOut: string) => number; onOpen: (s: Stay) => void; zh: Record<string, string>;
}) {
  const [q, setQ] = useState('');
  const [u, setU] = useState<Understood | null>(null);
  const ask = useMutation({
    mutationFn: (text: string) => apiFetch<Understood>('/api/v1/stays/understand', {method: 'POST', body: JSON.stringify({q: text})}),
    onSuccess: r => {
      setU(r);
      setF({
        bedrooms: r.bedrooms, max_per_night: r.max_per_night ? String(r.max_per_night) : '', max_total: r.max_total ? String(r.max_total) : '',
        max_station_m: r.max_station_m ?? (r.near_m ? 100000 : filters.max_station_m),
        free_cancellation: r.free_cancellation, no_prepayment: r.no_prepayment, sort: r.sort || 'best',
        near: r.near_lat != null && r.near_lon != null ? {name: r.place ?? '', lat: r.near_lat, lon: r.near_lon, m: r.near_m ?? 1500} : null,
        ...(job && r.check_out && job.query.check_in === r.check_in && job.query.check_outs.includes(r.check_out) ? {check_out: r.check_out} : {}),
      });
    },
  });
  const pick = useMutation({
    mutationFn: () => apiFetch<Picks>(`/api/v1/stays/jobs/${job!.id}/pick?${filterParams(filters)}`),
  });

  const wantDates = u?.check_in && u.check_out ? {ci: u.check_in, co: u.check_out} : null;
  const covered = wantDates && job && job.query.check_in === wantDates.ci && job.query.check_outs.includes(wantDates.co);
  const other = wantDates && !covered ? jobs.find(j => j.status === 'done' && j.query.check_in === wantDates.ci && j.query.check_outs.includes(wantDates.co)) : undefined;
  const calls = wantDates ? estimate(wantDates.ci, wantDates.co) : 0;
  const chips = u ? [
    wantDates && `${wantDates.ci.slice(5)} → ${wantDates.co.slice(5)}（${nightsBetween(wantDates.ci, wantDates.co)} 晚）`,
    u.place && `${u.place} 附近 ${((u.near_m ?? 1500) / 1000).toFixed(1)} 公里`,
    u.bedrooms.length && `${u.bedrooms.map(b => (b === 4 ? '4+' : b)).join('/')} 房`,
    u.max_per_night && `每晚 ≤ RM${u.max_per_night}`,
    u.max_total && `总价 ≤ RM${u.max_total}`,
    u.max_station_m && `离地铁 ≤ ${u.max_station_m} 米`,
    u.free_cancellation && '可免费取消', u.no_prepayment && '无需预付',
    u.sort !== 'best' && ({price: '最便宜优先', distance: '离地铁最近', rating: '评分最高'} as Record<string, string>)[u.sort],
  ].filter(Boolean) as string[] : [];

  return <Card className="st-smart">
    <form className="st-smart-row" onSubmit={e => { e.preventDefault(); if (q.trim()) ask.mutate(q.trim()); }}>
      <Sparkles size={16}/>
      <input value={q} onChange={e => setQ(e.target.value)} placeholder="说一句话找日租，例如：12月8到12号，KLCC附近，2房，4晚总价2000以内，能免费取消" aria-label="说一句话找日租"/>
      <button className="btn" type="submit" disabled={!q.trim() || ask.isPending}><Search size={13}/> {ask.isPending ? '理解中…' : '找'}</button>
      <button className="btn btn-ghost" type="button" disabled={!job || job.status !== 'done' || pick.isPending} onClick={() => pick.mutate()}><Bot size={13}/> {pick.isPending ? '挑选中…' : '帮我挑 3 套'}</button>
    </form>
    {!u && <div className="chip-row">{EXAMPLES.map(x => <button type="button" key={x} className="chip" onClick={() => { setQ(x); ask.mutate(x); }}>{x}</button>)}</div>}
    {ask.error && <p className="stays-error">{(ask.error as Error).message}</p>}
    {u && <div className="st-smart-got">
      <Badge tone={u.mode === 'ai' ? 'green' : 'amber'}>{u.mode === 'ai' ? 'AI 理解' : '规则理解'}</Badge>
      {chips.length ? chips.map(c => <span key={c} className="chip chip-on">{c}</span>) : <span className="stays-hint">没读出具体条件，换个说法试试</span>}
      {u.mode === 'rules' && <small className="stays-hint">在设置页填 Anthropic 密钥后由 AI 理解，说法更随意也能懂。</small>}
    </div>}
    {wantDates && !covered && <div className="st-smart-dates">
      {other ? <>已有 {wantDates.ci.slice(5)} → {wantDates.co.slice(5)} 的采集结果。 <button type="button" className="btn btn-ghost" onClick={() => onSwitchJob(other.id, wantDates.co)}>切换过去</button></>
        : <>当前结果是 {job ? `${job.query.check_in.slice(5)} → ${job.query.check_outs.map(c => c.slice(5)).join(' / ')}` : '空的'}，你要的 {wantDates.ci.slice(5)} → {wantDates.co.slice(5)} 需要重新搜，预计约 {calls} 次调用、约 {(calls * 5).toLocaleString('en-MY')} 个 Firecrawl 额度。不会自动开始。
          <button type="button" className="btn btn-ghost" onClick={() => onDates(wantDates.ci, wantDates.co)}>把日期填到上面的搜索表单</button></>}
    </div>}
    {pick.error && <p className="stays-error">{(pick.error as Error).message}</p>}
    {pick.data && <div className="st-picks">
      <div className="card-heading"><b><Bot size={14}/> 帮你挑的 {pick.data.picks.length} 套</b><Badge tone={pick.data.mode === 'ai' ? 'green' : 'amber'}>{pick.data.mode === 'ai' ? 'AI 挑选' : '规则挑选'}</Badge></div>
      {pick.data.picks.length === 0 && <p className="stays-hint">当前筛选下没有房源，放宽条件再试。</p>}
      {pick.data.picks.map((p, i) => <button type="button" key={p.key} className="st-pick" onClick={() => onOpen(p.stay)}>
        <span className="st-pick-n">{i + 1}</span>
        <span><b>{zh[p.stay.name] || stayTitleZh(p.stay)}</b><small>{platformLabel(p.stay.platform)}</small><em>{p.reason}</em></span>
      </button>)}
      <small className="stays-hint">按当前筛选条件挑；评价少或不能取消的会写明风险。</small>
    </div>}
  </Card>;
}
