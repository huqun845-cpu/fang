'use client';
import {useEffect, useMemo, useRef, useState} from 'react';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import {keepPreviousData, useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {BedDouble, Bath, Bell, ChevronLeft, ChevronRight, ClipboardCopy, Download, Heart, LineChart, List, Map as MapIcon, MessageCircle, Navigation, Repeat, Train, Trash2} from 'lucide-react';
import {StayDrawer, contactHost} from './stay-drawer';
import {SmartBar} from './smart-bar';
import {MarketCalendar, PriceHistory} from './price-panels';
import {contactUrl, favId, stayAsItem, useDetailStatus, useJobDetails, useStayFavs, useStayTitles, type StayFav} from '@/lib/stays/extra';
import {DEFAULT_STAY_ASKS, STAY_QUESTIONS, stayInquiry, stayTitleZh} from '@/lib/stays/zh';
import {ASKED_NOTE, STAY_QUICK_NOTES, downloadText, staysShareText, stayTags, staysCsv, stayVerdict, totalWithTax, type DecideItem} from '@/lib/stays/decide';
import {apiFetch} from '@/lib/api/client';
import {stayNavigation} from '@/lib/stays/navigation';
import {inRouteArea} from '@/lib/stays/route';
import {tagLabel} from '@/lib/i18n';
import {Badge, Card, EmptyState} from '@/components/ui/primitives';
import {
  estimateCalls, filterParams, nightsBetween, PLATFORMS, platformLabel, sparkline, watchFromFilters,
  type HistoryPoint, type Job, type Platform, type Schedule, type Stay, type StayAlert, type StayFilterState,
  type StaysPage, type Watch,
} from '@/lib/stays/types';

const PAGE = 60;
const ListingMap = dynamic(() => import('@/components/viewing/listing-map'), {ssr: false, loading: () => <div className="st-results-map">地图加载中…</div>});
const STATUS_ZH: Record<string, string> = {running: '采集中', done: '完成', failed: '失败', queued: '排队中', cancelled: '已取消'};
const rm = (n: number) => `RM ${Math.round(n).toLocaleString('en-MY')}`;
const safeUrl = (u?: string) => (u && /^https:\/\//.test(u) ? u : undefined);
const isoDay = (offset: number) => new Date(Date.now() + 8 * 3600_000 + offset * 86_400_000).toISOString().slice(0, 10);

function toggle<T>(list: T[], v: T): T[] {
  return list.includes(v) ? list.filter(x => x !== v) : [...list, v];
}

const WEEK = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
function weekday(d: string): string { const t = new Date(`${d}T00:00:00`); return isNaN(t.getTime()) ? '' : WEEK[t.getDay()]; }
function plus(d: string, n: number): string { const t = new Date(`${d}T00:00:00`); t.setDate(t.getDate() + n); return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`; }
/** 今晚、明晚、本周末、下周末、住一周、住两周 — any other range can still be typed into the date boxes. */
function quickRanges(): [string, string, string][] {
  const today = isoDay(0);
  const dow = new Date(`${today}T00:00:00`).getDay();
  const sat = dow === 6;
  const fri = plus(today, sat ? 0 : (5 - dow + 7) % 7);
  return [['今晚', today, plus(today, 1)], ['明晚', plus(today, 1), plus(today, 2)], ['本周末', fri, plus(fri, sat ? 1 : 2)],
    ['下周末', plus(fri, sat ? 6 : 7), plus(fri, 9)], ['住一周', today, plus(today, 7)], ['住两周', today, plus(today, 14)]];
}

export function StaysWorkbench() {
  const qc = useQueryClient();
  const [checkIn, setCheckIn] = useState(isoDay(1));
  const [checkOut1, setCheckOut1] = useState(isoDay(4));
  const [checkOut2, setCheckOut2] = useState(isoDay(5));
  const [bedrooms, setBedrooms] = useState<number[]>([2, 3, 4]);
  const [platforms, setPlatforms] = useState<Platform[]>(['booking', 'airbnb', 'agoda']);
  const [maxCalls, setMaxCalls] = useState(400);
  const [repeat, setRepeat] = useState(false);
  const [everyHours, setEveryHours] = useState(0);  // 0 = automatic: more often as check-in gets closer
  const [jobId, setJobId] = useState('');
  const [page, setPage] = useState(0);
  const [filters, setFilters] = useState<StayFilterState>({
    check_out: '', bedrooms: [], max_station_m: 800, max_per_night: '', platform: [], cheapest_only: false, free_cancellation: false, no_prepayment: false, sort: 'best',
  });

  const [collectOpen, setCollectOpen] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const checkOuts = [checkOut1, checkOut2].filter(Boolean);
  const queryBody = {area: 'kuala-lumpur', check_in: checkIn, check_outs: checkOuts, bedrooms, platforms,
    max_calls: maxCalls, agoda_max_pages: 20};
  const estimate = estimateCalls(queryBody);

  const jobs = useQuery({queryKey: ['stay-jobs'], queryFn: () => apiFetch<Job[]>('/api/v1/stays/jobs'), retry: false,
    refetchInterval: q => (q.state.data?.some(j => j.status === 'running') ? 4000 : 30_000)});
  const auto = useQuery({queryKey: ['stay-auto'], queryFn: () => apiFetch<{remaining_credits: number | null; min_credits: number; paused: boolean}>('/api/v1/stays/auto-status'), retry: false, staleTime: 300_000});
  const schedules = useQuery({queryKey: ['stay-schedules'], queryFn: () => apiFetch<Schedule[]>('/api/v1/stays/schedules'), retry: false});
  const watches = useQuery({queryKey: ['stay-watches'], queryFn: () => apiFetch<Watch[]>('/api/v1/stays/watches'), retry: false});
  const alerts = useQuery({queryKey: ['stay-alerts'], queryFn: () => apiFetch<StayAlert[]>('/api/v1/stays/alerts?limit=20'), retry: false, refetchInterval: 60_000});

  useEffect(() => {
    if (!jobId && jobs.data?.length) setJobId(jobs.data[0].id);
  }, [jobId, jobs.data]);
  const job = jobs.data?.find(j => j.id === jobId);
  const hasJobs = !!jobs.data?.length;
  useEffect(() => {
    if (job && !filters.check_out) setFilters(f => ({...f, check_out: job.query.check_outs[0] ?? ''}));
  }, [job, filters.check_out]);

  const results = useQuery({
    queryKey: ['stays', jobId, job?.status, filters, page],
    queryFn: () => apiFetch<StaysPage>(`/api/v1/stays/jobs/${jobId}/stays?${filterParams(filters, {limit: PAGE, offset: page * PAGE})}`),
    enabled: !!jobId && job?.status === 'done', retry: false, placeholderData: keepPreviousData,
  });

  const favs = useStayFavs();
  const [open, setOpen] = useState<{stay: Stay; checkIn: string; checkOut: string; jobId?: string; planRoute?: boolean} | null>(null);
  const shownNames = [...(results.data?.items ?? []).map(s => s.name), ...favs.favs.map(f => f.stay.name)];
  const titles = useStayTitles(shownNames);
  const detailMap = useJobDetails(job?.status === 'done' ? job.id : undefined);
  const [view, setView] = useState<'list' | 'map'>('list');
  const sharedDone = useRef(false);
  // A shared link (?job=…&stay=platform:id&co=…) opens that listing straight away.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const [platform, ...rest] = (q.get('stay') ?? '').split(':');
    const sharedJob = q.get('job');
    if (!sharedJob || !platform || !rest.length || !jobs.data || sharedDone.current) return;
    sharedDone.current = true;
    const listing = rest.join(':');
    setJobId(sharedJob);
    apiFetch<Stay>(`/api/v1/stays/jobs/${sharedJob}/stay/${platform}/${encodeURIComponent(listing)}`).then(st => {
      const j = jobs.data?.find(x => x.id === sharedJob);
      const co = q.get('co') || Object.keys(st.prices)[0] || '';
      setFilters(f => ({...f, check_out: co}));
      const p = st.prices[co] ?? Object.values(st.prices)[0];
      setOpen({stay: st, checkIn: j?.query.check_in ?? (p ? plus(p.check_out, -p.nights) : co), checkOut: co, jobId: sharedJob});
    }).catch(() => setSharedError('分享的这套房在这次采集里找不到了，可能采集记录已清理。'));
  }, [jobs.data]);  // eslint-disable-line react-hooks/exhaustive-deps
  const [sharedError, setSharedError] = useState('');
  const median = useMemo(() => {
    const n = (results.data?.items ?? []).map(s => (s.prices[filters.check_out] ?? Object.values(s.prices)[0])?.per_night).filter((x): x is number => x != null).sort((a, b) => a - b);
    return n.length >= 5 ? n[Math.floor(n.length / 2)] : undefined;
  }, [results.data, filters.check_out]);

  const start = useMutation({
    mutationFn: async () => {
      if (repeat) {
        await apiFetch<Schedule>('/api/v1/stays/schedules', {method: 'POST', body: JSON.stringify({...queryBody, every_hours: everyHours || 24, adaptive: everyHours === 0})});
        return null;
      }
      return apiFetch<Job>('/api/v1/stays/jobs', {method: 'POST', body: JSON.stringify(queryBody)});
    },
    onSuccess: j => {
      if (j) {
        setJobId(j.id);
        setFilters(f => ({...f, check_out: j.query.check_outs[0] ?? ''}));
      }
      qc.invalidateQueries({queryKey: ['stay-jobs']});
      qc.invalidateQueries({queryKey: ['stay-schedules']});
    },
  });
  const watch = useMutation({
    mutationFn: (j: Job) => apiFetch<Watch>('/api/v1/stays/watches', {method: 'POST', body: JSON.stringify(watchFromFilters(filters, j.query.check_in, j.query.check_outs, 24))}),
    onSuccess: () => { qc.invalidateQueries({queryKey: ['stay-watches']}); qc.invalidateQueries({queryKey: ['stay-schedules']}); },
  });
  const unwatch = useMutation({
    mutationFn: (id: string) => apiFetch(`/api/v1/stays/watches/${id}`, {method: 'DELETE'}),
    onSuccess: () => qc.invalidateQueries({queryKey: ['stay-watches']}),
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiFetch(`/api/v1/stays/schedules/${id}`, {method: 'DELETE'}),
    onSuccess: () => qc.invalidateQueries({queryKey: ['stay-schedules']}),
  });

  const activeFilters = filters.bedrooms.length + filters.platform.length + (filters.max_station_m !== 800 ? 1 : 0) + (filters.max_per_night ? 1 : 0)
    + (filters.cheapest_only ? 1 : 0) + (filters.free_cancellation ? 1 : 0) + (filters.no_prepayment ? 1 : 0) + (filters.near ? 1 : 0) + (filters.max_total ? 1 : 0);
  const clearFilters = () => setF({bedrooms: [], platform: [], max_station_m: 100000, max_per_night: '', cheapest_only: false, free_cancellation: false, no_prepayment: false, near: null, max_total: ''});
  const setF = (patch: Partial<StayFilterState>) => { setFilters(f => ({...f, ...patch})); setPage(0); };
  const exportUrl = (kind: 'xlsx' | 'html') => `/api/backend/api/v1/stays/jobs/${jobId}/export.${kind}?${filterParams(filters)}`;
  const formError = !checkOuts.length ? '请选退房日期' : checkOuts.some(c => nightsBetween(checkIn, c) < 1) ? '退房日期要晚于入住日期'
    : !bedrooms.length ? '至少选一个房数' : !platforms.length ? '至少选一个平台' : '';

  return <main className="public-content stays-page">
    <div className="page-title">
      <div>
        <h1>地铁周边日租</h1>
        <p>一次采集吉隆坡 Booking.com、Airbnb 和 Agoda 上的全部整套房源，带照片、每个退房日期的价格，以及到最近 LRT、MRT 或单轨站的步行距离。</p>
      </div>
      <Link className="btn btn-ghost" href="/stays/settings">设置 · 密钥</Link>
    </div>

    {hasJobs && !collectOpen && <div className="st-collect-bar">
      <span>想查别的日期或平台？<small className="stays-hint">新采集会去三个平台实时查价，要花 Firecrawl 额度{auto.data?.remaining_credits != null ? `（现在剩 ${auto.data.remaining_credits.toLocaleString('en-MY')}）` : ''}。已有结果直接在下面筛选，不花钱。</small></span>
      <button type="button" className="btn btn-ghost" onClick={() => setCollectOpen(true)}><Repeat size={13}/> 新采集</button>
    </div>}
    {(!hasJobs || collectOpen) && <Card className="stays-form">
      {hasJobs && <button type="button" className="st-collect-close stays-link-btn" onClick={() => setCollectOpen(false)}>收起</button>}
      <form onSubmit={e => { e.preventDefault(); if (!formError) start.mutate(); }}>
        <div className="stays-form-grid">
          <div className="field"><label htmlFor="ci">入住</label><input id="ci" type="date" value={checkIn} min={isoDay(0)} onChange={e => setCheckIn(e.target.value)}/><small className="stays-hint">{weekday(checkIn)}</small></div>
          <div className="field"><label htmlFor="co1">退房</label><input id="co1" type="date" value={checkOut1} min={checkIn} onChange={e => setCheckOut1(e.target.value)}/><small className="stays-hint">{weekday(checkOut1)}{nightsBetween(checkIn, checkOut1) > 0 ? ` · 住 ${nightsBetween(checkIn, checkOut1)} 晚` : ''}</small></div>
          <div className="field"><label htmlFor="co2">或另一个退房日（可选）</label><input id="co2" type="date" value={checkOut2} min={checkIn} onChange={e => setCheckOut2(e.target.value)}/><small className="stays-hint">{checkOut2 ? `${weekday(checkOut2)}${nightsBetween(checkIn, checkOut2) > 0 ? ` · 住 ${nightsBetween(checkIn, checkOut2)} 晚` : ''}` : '不需要就清空'}</small></div>
          <div className="field"><label htmlFor="mc">调用上限</label><input id="mc" type="number" min={1} max={3000} value={maxCalls} onChange={e => setMaxCalls(+e.target.value || 1)}/></div>
        </div>
        <div className="stays-form-row">
          <span className="stays-label">快捷日期</span>
          {quickRanges().map(([label, a, b]) => <button type="button" key={label} className={`chip ${checkIn === a && checkOut1 === b ? 'chip-on' : ''}`} onClick={() => { setCheckIn(a); setCheckOut1(b); setCheckOut2(''); }}>{label}</button>)}
        </div>
        <div className="stays-form-row">
          <span className="stays-label">房数</span>
          {[1, 2, 3, 4].map(b => <button type="button" key={b} className={`chip ${bedrooms.includes(b) ? 'chip-on' : ''}`} onClick={() => setBedrooms(toggle(bedrooms, b))}>{b === 4 ? '4+' : b}</button>)}
          <span className="stays-label">平台</span>
          {PLATFORMS.map(p => <button type="button" key={p.key} className={`chip ${platforms.includes(p.key) ? 'chip-on' : ''}`} onClick={() => setPlatforms(toggle(platforms, p.key))}>{p.label}</button>)}
        </div>
        <div className="stays-form-row">
          <label className="deep-toggle"><input type="checkbox" checked={repeat} onChange={e => setRepeat(e.target.checked)}/> <Repeat size={13}/> 定时重复采集，间隔</label>
          <select aria-label="重复间隔" value={everyHours} onChange={e => setEveryHours(+e.target.value)} disabled={!repeat}>
            <option value={0}>自动（离入住远每 12 小时，临近每 30 分钟）</option>
            {[6, 12, 24, 48].map(h => <option key={h} value={h}>每 {h} 小时</option>)}
          </select>
          <span className="stays-hint">每次约调用 {estimate} 次（上限 {maxCalls}），约用 {(Math.min(estimate, maxCalls) * 5).toLocaleString('en-MY')} 个 Firecrawl 额度。{repeat ? '第一次一分钟内开始；过了入住日期自动停止。' : ''}{auto.data?.remaining_credits != null ? ` 现在剩 ${auto.data.remaining_credits.toLocaleString('en-MY')} 个额度。` : ''}</span>
          <button className="btn" type="submit" disabled={!!formError || start.isPending}>{start.isPending ? '启动中…' : repeat ? '保存并开始' : '立即采集'}</button>
        </div>
        {(formError || start.error) && <p className="stays-error">{formError || (start.error as Error).message}{(start.error as {status?: number} | null)?.status === 503 && <> · <Link href="/stays/settings">先填 Firecrawl 密钥</Link></>}</p>}
      </form>
    </Card>}

    {sharedError && <p className="stays-error" role="alert">{sharedError}</p>}
    <div className="stays-columns">
      <section>
        <SmartBar job={job} jobs={jobs.data ?? []} filters={filters} setF={setF} zh={titles.zh}
          onDates={(ci, co) => { setCheckIn(ci); setCheckOut1(co); setCheckOut2(''); setCollectOpen(true); window.scrollTo({top: 0, behavior: 'smooth'}); }}
          onSwitchJob={(id, co) => { setJobId(id); setFilters(f => ({...f, check_out: co})); setPage(0); }}
          estimate={(ci, co) => estimateCalls({check_outs: [co], bedrooms, platforms, agoda_max_pages: 20})}
          onOpen={st => job && setOpen({stay: st, checkIn: job.query.check_in, checkOut: filters.check_out || job.query.check_outs[0], jobId: job.id})}/>
        {job ? <JobPanel job={job}/> : null}
        {job?.status === 'done' && <>
          <button type="button" className="st-filter-toggle chip" onClick={() => setFiltersOpen(!filtersOpen)}>{filtersOpen ? '收起筛选' : `筛选和排序${activeFilters ? `（已选 ${activeFilters} 项）` : ''}`}</button>
          <div className={`results-toolbar stays-filters ${filtersOpen ? 'open' : ''}`}>
            <select aria-label="退房日" value={filters.check_out} onChange={e => setF({check_out: e.target.value})}>
              {job.query.check_outs.map(c => <option key={c} value={c}>{c.slice(5)} 退房（{nightsBetween(job.query.check_in, c)} 晚）</option>)}
            </select>
            <div className="chip-row">
              {[2, 3, 4].map(b => <button key={b} className={`chip ${filters.bedrooms.includes(b) ? 'chip-on' : ''}`} onClick={() => setF({bedrooms: toggle(filters.bedrooms, b)})}>{b === 4 ? '4+' : b} 房</button>)}
              {PLATFORMS.map(p => <button key={p.key} className={`chip ${filters.platform.includes(p.key) ? 'chip-on' : ''}`} onClick={() => setF({platform: toggle(filters.platform, p.key)})}>{p.label}</button>)}
            </div>
            <select aria-label="距离" value={filters.max_station_m} onChange={e => setF({max_station_m: +e.target.value})}>
              {[300, 500, 800, 1500, 100000].map(m => <option key={m} value={m}>{m >= 100000 ? '距离不限' : `离车站 ${m} 米以内`}</option>)}
            </select>
            <input aria-label="每晚最高价" placeholder="每晚最高 RM" value={filters.max_per_night} onChange={e => setF({max_per_night: e.target.value})}/>
            <select aria-label="排序" value={filters.sort} onChange={e => setF({sort: e.target.value as StayFilterState['sort']})}>
              <option value="best">综合推荐（价格 + 地铁 + 评分）</option><option value="price">最便宜优先</option><option value="value">性价比最高</option>
              <option value="distance">离车站最近</option><option value="rating">评分最高</option>
            </select>
            <button type="button" className={`chip ${filters.cheapest_only ? 'chip-on' : ''}`} onClick={() => setF({cheapest_only: !filters.cheapest_only})}>同楼只看最便宜</button>
            <button type="button" className={`chip ${filters.free_cancellation ? 'chip-on' : ''}`} onClick={() => setF({free_cancellation: !filters.free_cancellation})}>可免费取消</button>
            <button type="button" className={`chip ${filters.no_prepayment ? 'chip-on' : ''}`} onClick={() => setF({no_prepayment: !filters.no_prepayment})}>无需预付</button>
            {filters.near && <button type="button" className="chip chip-on" title="点一下取消" onClick={() => setF({near: null})}>{filters.near.name} 附近 ×</button>}
            {filters.max_total && <button type="button" className="chip chip-on" title="点一下取消" onClick={() => setF({max_total: ''})}>总价 ≤ RM{filters.max_total} ×</button>}
            <button className="btn" onClick={() => watch.mutate(job)} disabled={watch.isPending}><Bell size={13}/> {watch.isSuccess ? '已在监控' : '有变化时提醒我'}</button>
            <a className="btn btn-ghost" href={exportUrl('xlsx')}><Download size={13}/> Excel</a>
            <a className="btn btn-ghost" href={exportUrl('html')}><Download size={13}/> 带照片网页</a>
          </div>
          <p className="stays-hint">{results.data ? `共 ${results.data.total} 套符合${results.isFetching ? '（更新中…）' : ''}` : '加载中…'} · 价格为马币，含各平台标示的税费 · 标题{titles.ai ? '已由 AI 翻译成中文' : '按房源信息生成中文（在设置里填 AI 密钥可翻译原标题）'}，点房源看详情{filters.sort === 'best' ? ' · 综合推荐：评分低于 7 分或评价少于 5 条的排在后面' : ''}</p>
          {watch.isSuccess && <p className="settings-ok">已开始监控这组条件。每 24 小时重新采集一次价格，降价和新房源会推送到 Telegram（需先在设置里接好）。</p>}
          {watch.error && <p className="stays-error">{(watch.error as Error).message}</p>}
          <div className="st-viewtoggle">
            <button type="button" className={`chip ${view === 'list' ? 'chip-on' : ''}`} onClick={() => setView('list')}><List size={13}/> 列表</button>
            <button type="button" className={`chip ${view === 'map' ? 'chip-on' : ''}`} onClick={() => setView('map')}><MapIcon size={13}/> 地图</button>
            {view === 'map' && <span className="stays-hint">地图上是这一页的 {results.data?.items.length ?? 0} 套，标签是每晚价格，点一下看详情；红心是收藏的。</span>}
          </div>
          {view === 'map' && results.data && <ListingMap items={results.data.items.map(s => stayAsItem(s, filters.check_out))} activeUrl={open ? favId(open.stay) : undefined}
            saved={it => favs.favs.some(f => f.id === it.url)} fitKey={`${jobId}|${page}|${JSON.stringify(filters)}`} className="st-results-map"
            onSelect={it => { const s = results.data!.items.find(x => favId(x) === it.url); if (s) setOpen({stay: s, checkIn: job.query.check_in, checkOut: filters.check_out || job.query.check_outs[0], jobId: job.id}); }}/>}
          {view === 'list' && <div className="stays-grid">
            {(results.data?.items ?? []).map(s => <StayCard key={`${s.platform}:${s.listing_id}`} stay={s} checkOut={filters.check_out} checkIn={job.query.check_in} median={median}
              zh={titles.zh[s.name]} saved={favs.has(s)} onSave={() => favs.toggle(s, job.id, filters.check_out || job.query.check_outs[0])}
              onOpen={planRoute => setOpen({stay: s, checkIn: job.query.check_in, checkOut: filters.check_out || job.query.check_outs[0], jobId: job.id, planRoute})}/>)}
          </div>}
          {results.isLoading && <div className="stays-grid">{[0, 1, 2, 3, 4, 5].map(k => <div key={k} className="card stays-card st-skeleton"><div className="stays-photo"/><div className="stays-body"><i/><i/><i className="short"/></div></div>)}</div>}
          {results.isError && !results.data && <div className="st-empty"><b>结果没加载出来</b><span>{(results.error as Error).message || '服务器暂时没响应'}。</span><button type="button" className="btn btn-ghost" onClick={() => results.refetch()}>重试</button></div>}
          {results.data && !results.data.items.length && <div className="st-empty"><b>没有符合条件的房源</b>
            <span>这次采集共 {job.total} 套。{activeFilters ? `你现在选了 ${activeFilters} 个条件，` : ''}试试放宽步行距离、多选几个房数，或提高价格上限。</span>
            {activeFilters > 0 && <button type="button" className="btn btn-ghost" onClick={clearFilters}>清除所有筛选</button>}</div>}
          {results.data && results.data.total > PAGE && <div className="stays-pager">
            <button className="chip" disabled={page === 0} onClick={() => setPage(page - 1)}>上一页</button>
            <span>第 {page + 1} / {Math.ceil(results.data.total / PAGE)} 页</span>
            <button className="chip" disabled={(page + 1) * PAGE >= results.data.total} onClick={() => setPage(page + 1)}>下一页</button>
          </div>}
        </>}
        {!job && <Card><EmptyState title={jobs.isError ? '日租服务暂不可用' : '还没有采集'} detail={jobs.isError ? '请检查后端是否在运行，然后在设置里填 Firecrawl 密钥。' : '在上面选好日期，开始采集。'}/></Card>}
      </section>

      <aside className="stays-side">
        {job?.status === 'done' && <DetailCard jobId={job.id} onDone={() => detailMap.refetch()}/>}
        <MarketCalendar activeJob={jobId} onPick={(id, co) => { setJobId(id); setFilters(f => ({...f, check_out: co})); setPage(0); window.scrollTo({top: 0, behavior: 'smooth'}); }}/>
        <div id="st-favs"/>
        <FavsCard favs={favs.favs} zh={titles.zh} onOpen={f => setOpen({stay: f.stay, checkIn: f.checkIn, checkOut: f.checkOut})} onRemove={favs.remove} onUpdate={favs.update}/>
        <Card>
          <div className="card-heading"><b>采集记录</b><span>保存在服务器</span></div>
          {(jobs.data ?? []).map(j => <button key={j.id} className={`stays-run ${j.id === jobId ? 'active' : ''}`} onClick={() => { setJobId(j.id); setFilters(f => ({...f, check_out: j.query.check_outs[0] ?? ''})); setPage(0); }}>
            <b>{j.query.check_in.slice(5)} → {j.query.check_outs.map(c => c.slice(5)).join(' / ')}</b>
            <small>{new Date(j.started_at).toLocaleString('zh-CN')} · {j.status === 'done' ? `${j.total} 套` : STATUS_ZH[j.status] ?? j.status}</small>
          </button>)}
          {!jobs.data?.length && <small className="stays-hint">采集记录会显示在这里。</small>}
        </Card>
        <Card>
          <div className="card-heading"><b>提醒</b><span>最新变化</span></div>
          {(alerts.data ?? []).map(a => <a key={a.id} className="stays-run" href={a.url || undefined} target="_blank" rel="noreferrer">
            <b>{a.kind === 'drop' ? `降价 RM ${Math.round(a.old_per_night ?? 0)} → ${Math.round(a.new_per_night ?? 0)}` : a.kind === 'new' ? `新房源 · RM ${Math.round(a.new_per_night ?? 0)} / 晚` : '下架了（可能已被订）'}</b>
            <small>{a.name.slice(0, 40)} · {a.bedrooms ?? '?'} 房 · {a.station} {a.station_m != null ? `${a.station_m} 米` : ''}</small>
          </a>)}
          {!alerts.data?.length && <small className="stays-hint">监控条件的变化会在下次采集后显示在这里。</small>}
        </Card>
        <Card>
          <div className="card-heading"><b>监控</b><span>有变化就提醒</span></div>
          {(watches.data ?? []).map(w => <div key={w.id} className="stays-run">
            <b>{w.name || `${w.check_in.slice(5)} 入住的监控`}</b>
            <small>{[w.notify_drop && `降价 ≥${w.drop_pct}%`, w.notify_new && '新房源', w.notify_gone && '下架'].filter(Boolean).join(' · ')}{w.max_per_night ? ` · ≤ RM ${w.max_per_night}` : ''}</small>
            <button className="icon-btn" aria-label="删除监控" onClick={() => unwatch.mutate(w.id)}><Trash2 size={14}/></button>
          </div>)}
          {!watches.data?.length && <small className="stays-hint">先筛选结果，再点“有变化时提醒我”。</small>}
        </Card>
        <Card>
          <div className="card-heading"><b>定时采集</b><span>服务器自动运行</span></div>
          {auto.data?.paused && <p className="stays-error">Firecrawl 额度只剩 {auto.data.remaining_credits?.toLocaleString('en-MY')}，低于保护线 {auto.data.min_credits.toLocaleString('en-MY')}，定时采集已暂停。充值或换新密钥后会自动恢复。</p>}
          {(schedules.data ?? []).map(s => <div key={s.id} className="stays-run">
            <b>{s.check_in ? `${s.check_in.slice(5)} → ${s.check_outs.map(c => c.slice(5)).join(' / ')}` : `${s.days_ahead} 天后入住，住 ${s.nights.join('/')} 晚`}</b>
            <small>每 {formatInterval(s.interval_minutes ?? s.every_hours * 60)}{s.adaptive ? '（自动）' : ''} · 上次 {s.last_run_at ? new Date(s.last_run_at).toLocaleString('zh-CN') : '还没运行'}</small>
            <button className="icon-btn" aria-label="删除定时采集" onClick={() => remove.mutate(s.id)}><Trash2 size={14}/></button>
          </div>)}
          {!schedules.data?.length && <small className="stays-hint">勾选“定时重复采集”就会按时刷新价格。</small>}
        </Card>
      </aside>
    </div>
    {job?.status === 'done' && <nav className="st-mobilebar" aria-label="快捷操作">
      <button type="button" onClick={() => document.getElementById('st-favs')?.scrollIntoView({behavior: 'smooth'})}><Heart size={16}/> 收藏 {favs.favs.filter(f => f.status !== 'out').length}</button>
      <button type="button" onClick={() => { setView(view === 'map' ? 'list' : 'map'); document.querySelector('.st-viewtoggle')?.scrollIntoView({behavior: 'smooth'}); }}>{view === 'map' ? <><List size={16}/> 列表</> : <><MapIcon size={16}/> 地图</>}</button>
      <button type="button" onClick={() => document.querySelector('.st-smart')?.scrollIntoView({behavior: 'smooth'})}><MessageCircle size={16}/> 说一句</button>
    </nav>}
    {open && <StayDrawer planRoute={open.planRoute} stay={open.stay} zh={titles.zh[open.stay.name]} checkIn={open.checkIn} checkOut={open.checkOut}
      detail={detailMap.data?.[`${open.stay.platform}:${open.stay.listing_id}`]} jobId={open.jobId} onOpenOther={o => setOpen({...open, stay: o, planRoute: false})} saved={favs.has(open.stay)} onSave={() => (favs.has(open.stay) ? favs.remove(`${open.stay.platform}:${open.stay.listing_id}`) : open.jobId && favs.toggle(open.stay, open.jobId, open.checkOut))} onClose={() => setOpen(null)}/>}
  </main>;
}

/** Saved stays: status, stars and notes, price changes since saving, a verdict, CSV and one route through them all. */
function FavsCard({favs, zh, onOpen, onRemove, onUpdate}: {favs: StayFav[]; zh: Record<string, string>; onOpen: (f: StayFav) => void; onRemove: (id: string) => void;
  onUpdate: (id: string, body: {note?: string; status?: 'todo' | 'liked' | 'out'; score?: number}) => void}) {
  const [compare, setCompare] = useState(false);
  const [showOut, setShowOut] = useState(false);
  const [editing, setEditing] = useState('');
  const [askAll, setAskAll] = useState(false);
  const [shared, setShared] = useState('');
  const priceOf = (f: StayFav) => f.stay.prices[f.checkOut] ?? Object.values(f.stay.prices)[0];
  const night = (f: StayFav) => f.last_per_night ?? priceOf(f)?.per_night ?? null;
  const active = favs.filter(f => f.status !== 'out');
  const shown = showOut ? favs : active;
  const outCount = favs.length - active.length;
  const located = active.filter(f => f.stay.lat && f.stay.lon);
  const route = located.length ? `https://www.google.com/maps/dir/?${new URLSearchParams({api: '1', travelmode: 'transit',
    destination: `${located.at(-1)!.stay.lat},${located.at(-1)!.stay.lon}`,
    ...(located.length > 1 ? {waypoints: located.slice(0, -1).slice(0, 9).map(f => `${f.stay.lat},${f.stay.lon}`).join('|')} : {})}).toString()}` : '';
  const prices = active.map(night).filter((n): n is number => n != null);
  const cheapest = prices.length ? Math.min(...prices) : null;
  const dists = active.map(f => f.stay.station_m).filter((n): n is number => n != null);
  const nearest = dists.length > 1 ? Math.min(...dists) : null;
  const ratings = active.map(f => f.stay.rating).filter((n): n is number => n != null);
  const top = ratings.length > 1 ? Math.max(...ratings) : null;
  const title = (f: StayFav) => zh[f.stay.name] || stayTitleZh(f.stay);
  const items: DecideItem[] = favs.map(f => ({id: f.id, stay: f.stay, price: priceOf(f) && {...priceOf(f)!, per_night: night(f) ?? priceOf(f)!.per_night},
    status: f.status, score: f.score, note: f.note, gone: f.gone}));
  const v = stayVerdict(items);
  const nameOf = (id: string) => { const f = favs.find(x => x.id === id); return f ? title(f) : id; };
  const csv = () => downloadText(`日租收藏对比-${new Date().toISOString().slice(0, 10)}.csv`, staysCsv(items, s => zh[s.name] || stayTitleZh(s)));
  return <Card>
    <div className="card-heading"><b><Heart size={14}/> 我的收藏</b><span>{favs.length ? `${active.length} 套在考虑 · 降价或下架会提醒` : '点房源上的心收藏'}</span></div>
    {shown.map(f => {
      const n = night(f);
      const diff = f.saved_per_night != null && n != null ? n - f.saved_per_night : 0;
      const notes = f.note ? f.note.split(/[，,、]\s*/).filter(Boolean) : [];
      return <div key={f.id} className={`stays-run st-fav ${f.status === 'out' ? 'out' : ''}`}>
        <div className="st-fav-main">
          <button type="button" className="st-fav-open" onClick={() => onOpen(f)}>
            <b>{f.status === 'liked' ? '★ ' : ''}{title(f)}</b>
            <small>{platformLabel(f.stay.platform)} · {n != null ? `${rm(n)} / 晚` : '—'}{n != null && n === cheapest && active.length > 1 ? ' · 最便宜' : ''} · {f.checkIn.slice(5)} → {f.checkOut.slice(5)}{f.stay.station ? ` · ${f.stay.station} ${f.stay.station_m} 米` : ''}</small>
            {f.gone ? <small className="stays-error">最近一次采集查不到了，可能已被订走</small>
              : Math.abs(diff) >= 1 ? <small className={diff < 0 ? 'settings-ok' : 'stays-hint'}>{diff < 0 ? `比收藏时便宜 RM ${Math.round(-diff)}` : `比收藏时贵 RM ${Math.round(diff)}`}</small> : null}
          </button>
          <div className="st-fav-tools">
            {(['todo', 'liked', 'out'] as const).map(st => <button key={st} type="button" className={`chip mini ${(f.status ?? 'todo') === st ? 'chip-on' : ''}`} onClick={() => onUpdate(f.id, {status: st})}>{FAV_STATUS[st]}</button>)}
            <span className="st-stars" aria-label="我的评分">{[1, 2, 3, 4, 5].map(k => <button key={k} type="button" aria-label={`${k} 星`} className={(f.score ?? 0) >= k ? 'on' : ''} onClick={() => onUpdate(f.id, {score: f.score === k ? 0 : k})}>★</button>)}</span>
            <button type="button" className="chip mini" onClick={() => setEditing(editing === f.id ? '' : f.id)}>笔记{notes.length ? ` ${notes.length}` : ''}</button>
          </div>
          {notes.length > 0 && editing !== f.id && <div className="vw-chips">{notes.map(t => <span key={t} className="chip mini">{t}</span>)}</div>}
          {editing === f.id && <div className="st-note-edit">
            <div className="vw-chips">{STAY_QUICK_NOTES.map(t => <button key={t} type="button" className={`chip mini ${notes.includes(t) ? 'chip-on' : ''}`}
              onClick={() => onUpdate(f.id, {note: (notes.includes(t) ? notes.filter(x => x !== t) : [...notes, t]).join('，')})}>{t}</button>)}</div>
            <input defaultValue={f.note} placeholder="自己写笔记，回车保存" onKeyDown={e => { if (e.key === 'Enter') { onUpdate(f.id, {note: (e.target as HTMLInputElement).value}); setEditing(''); } }}/>
          </div>}
        </div>
        <button className="icon-btn" aria-label="取消收藏" onClick={() => onRemove(f.id)}><Trash2 size={14}/></button>
      </div>;
    })}
    {outCount > 0 && <button type="button" className="stays-link-btn st-route" onClick={() => setShowOut(!showOut)}>{showOut ? '隐藏已淘汰' : `显示已淘汰（${outCount}）`}</button>}
    {v && active.length > 1 && <div className="st-verdict">
      <b>帮你拿主意</b>
      <p>综合推荐：<button type="button" className="stays-link-btn" onClick={() => onOpen(favs.find(f => f.id === v.best.id)!)}>{nameOf(v.best.id)}</button></p>
      <small>最便宜：{nameOf(v.cheapest.id)} · 离地铁最近：{nameOf(v.nearest.id)}</small>
      {v.risks.length > 0 && <small className="stays-hint">要先确认：{v.risks.slice(0, 4).map(r => `${nameOf(r.id).slice(0, 12)}（${r.text}）`).join('；')}</small>}
    </div>}
    {active.length > 1 && <button type="button" className="btn btn-ghost st-route" onClick={() => setCompare(!compare)}>{compare ? '收起对比' : `对比这 ${active.length} 套`}</button>}
    {active.length > 0 && <button type="button" className="btn btn-ghost st-route" onClick={() => setAskAll(true)}><MessageCircle size={13}/> 一次准备好问所有房东</button>}
    {active.length > 0 && <button type="button" className="btn btn-ghost st-route" onClick={async () => {
      const text = staysShareText(items, s => zh[s.name] || stayTitleZh(s));
      setShared(await navigator.clipboard.writeText(text).then(() => '已复制，可以直接粘贴到微信或 WhatsApp 群。', () => text));
    }}><ClipboardCopy size={13}/> 复制摘要发给同行的人</button>}
    {shared && <p className={shared.startsWith('已复制') ? 'settings-ok' : 'stays-hint st-share-text'}>{shared.startsWith('已复制') ? shared : <>浏览器不让自动复制，请手动复制：<textarea readOnly rows={6} value={shared}/></>}</p>}
    {favs.length > 0 && <button type="button" className="btn btn-ghost st-route" onClick={csv}><Download size={13}/> 导出对比表（CSV）</button>}
    {located.length > 0 && <a className="btn btn-ghost st-route" href={route} target="_blank" rel="noreferrer"><Navigation size={13}/> 谷歌地图串起收藏的房源{located.length > 10 ? '（前 10 套）' : ''}</a>}
    {!favs.length && <small className="stays-hint">收藏后可以标“满意/淘汰”、打星、记笔记，对比价格，一次性导航过去；之后的采集如果降价或下架，会在“提醒”里告诉你（接了 Telegram 也会推送）。</small>}
    {askAll && <AskAllModal favs={active} title={title} onClose={() => setAskAll(false)} onAsked={f => {
      const notes = f.note ? f.note.split(/[，,、]\s*/).filter(Boolean) : [];
      if (!notes.includes(ASKED_NOTE)) onUpdate(f.id, {note: [...notes, ASKED_NOTE].join('，')});
    }}/>}
    {compare && <div className="vw-overlay" onClick={() => setCompare(false)}><div className="st-compare" onClick={e => e.stopPropagation()}>
      <div className="card-heading"><b>收藏对比</b><span><button type="button" className="btn btn-ghost" onClick={csv}><Download size={13}/> CSV</button> <button type="button" className="btn btn-ghost" onClick={() => setCompare(false)}>关闭</button></span></div>
      {v && <p className="st-verdict-line">综合推荐 <b>{nameOf(v.best.id)}</b>；最便宜 {nameOf(v.cheapest.id)}；离地铁最近 {nameOf(v.nearest.id)}。</p>}
      <div className="data-table-wrap"><table className="data-table vw-compare">
        <thead><tr><th>房源</th><th>每晚</th><th>总价（含旅游税估算）</th><th>房型</th><th>地铁</th><th>评分</th><th>取消 / 预付</th><th>我的</th><th>风险</th></tr></thead>
        <tbody>{active.map(f => {
          const p = priceOf(f);
          const n = night(f);
          const risks = stayTags(f.stay).filter(t => t.tone === 'risk');
          return <tr key={f.id}>
            <td><button type="button" className="stays-link-btn" onClick={() => { setCompare(false); onOpen(f); }}><b>{title(f)}</b></button><br/><small className="stays-hint">{platformLabel(f.stay.platform)} · {f.checkIn.slice(5)} → {f.checkOut.slice(5)}{f.gone ? ' · 已查不到' : ''}</small></td>
            <td className={n != null && n === cheapest ? 'best' : ''}>{n != null ? rm(n) : '—'}</td>
            <td>{p ? `${rm(p.total)} → ${rm(totalWithTax(p).total)}（${p.nights} 晚）` : '—'}</td>
            <td>{f.stay.bedrooms ?? '?'} 房{f.stay.beds ? ` ${f.stay.beds} 床` : ''}{f.stay.bathrooms ? ` ${f.stay.bathrooms} 卫` : ''}</td>
            <td className={nearest != null && f.stay.station_m === nearest ? 'best' : ''}>{f.stay.station ? `${f.stay.station} · 步行 ${f.stay.walk_min} 分钟` : '3 公里内无站'}</td>
            <td className={top != null && f.stay.rating === top ? 'best' : ''}>{f.stay.rating ? `${f.stay.rating.toFixed(1)}（${f.stay.reviews ?? 0} 条）` : '暂无'}</td>
            <td>{cancelText(f.stay)}</td>
            <td>{FAV_STATUS[f.status ?? 'todo']}{f.score ? ` · ${'★'.repeat(f.score)}` : ''}{f.note ? <><br/><small className="stays-hint">{f.note}</small></> : null}</td>
            <td>{risks.length ? <small className="st-risk-text">{risks.map(r => r.text).join('、')}</small> : <small className="settings-ok">无明显风险</small>}</td>
          </tr>;
        })}</tbody>
      </table></div>
      <p className="stays-hint">绿色是最便宜、离地铁最近、评分最高的。综合推荐按价格、步行距离、评分和你打的星算；淘汰的不参与。旅游税按外国游客每晚 RM10 估算。</p>
    </div></div>}
  </Card>;
}

/** Same words as the cards: only say "不可" when the platform said so. */
function cancelText(s: Stay) {
  const c = s.free_cancellation === true ? '可免费取消' : s.free_cancellation === false ? '不可免费取消' : '取消政策看平台页面';
  const p = s.no_prepayment === true ? '无需预付' : s.no_prepayment === false ? '需预付' : '预付要求看平台页面';
  return `${c} · ${p}`;
}

const FAV_STATUS: Record<string, string> = {todo: '待定', liked: '满意', out: '淘汰'};

/** One set of questions for every saved stay: copy each message and open that platform, then it is marked as asked. */
function AskAllModal({favs, title, onClose, onAsked}: {favs: StayFav[]; title: (f: StayFav) => string; onClose: () => void; onAsked: (f: StayFav) => void}) {
  const [asks, setAsks] = useState([...DEFAULT_STAY_ASKS, 'video']);
  const [guests, setGuests] = useState(2);
  const [done, setDone] = useState<Record<string, string>>({});
  const msg = (f: StayFav) => stayInquiry({name: f.stay.name, checkIn: f.checkIn, checkOut: f.checkOut, guests, station: f.stay.station, asks});
  return <div className="vw-overlay" onClick={onClose}><div className="st-compare st-askall" onClick={e => e.stopPropagation()}>
    <div className="card-heading"><b>一次准备好问所有房东</b><button type="button" className="btn btn-ghost" onClick={onClose}>关闭</button></div>
    <p className="stays-hint">选好要问的问题，每套房会生成中英双语话术。点“复制并打开”会复制这套的话术并打开平台页面，你登录后粘贴发送；点过的会在收藏笔记里记上“{ASKED_NOTE}”。平台不允许第三方代发，所以需要你自己点发送。</p>
    <div className="stays-form-row"><label className="stays-label" htmlFor="aag">人数</label>
      <input id="aag" type="number" min={1} max={30} value={guests} onChange={e => setGuests(Math.max(1, +e.target.value || 1))} className="st-guests"/></div>
    <div className="vw-questions">{STAY_QUESTIONS.map(q => <label key={q.id} className="deep-toggle"><input type="checkbox" checked={asks.includes(q.id)} onChange={() => setAsks(asks.includes(q.id) ? asks.filter(x => x !== q.id) : [...asks, q.id])}/> {q.zh.replace(' {station} 站', '最近的地铁站').replace('{station}', '地铁')}</label>)}</div>
    <div className="st-askall-list">{favs.map(f => {
      const asked = done[f.id] || (f.note ?? '').includes(ASKED_NOTE);
      return <div key={f.id} className={`st-askall-item ${asked ? 'asked' : ''}`}>
        <div><b>{title(f)}</b><small className="stays-hint">{platformLabel(f.stay.platform)} · {f.checkIn.slice(5)} → {f.checkOut.slice(5)}{asked ? ' · 已问过' : ''}</small></div>
        <button type="button" className="btn" onClick={async () => {
          const copied = await contactHost(msg(f), contactUrl(f.stay, f.checkIn, f.checkOut));
          setDone(d => ({...d, [f.id]: copied ? '已复制' : '请手动复制'}));
          onAsked(f);
        }}><MessageCircle size={13}/> {done[f.id] ? '再复制一次' : '复制并打开'}</button>
        {done[f.id] === '请手动复制' && <textarea readOnly rows={5} value={msg(f)}/>}
      </div>;
    })}</div>
    <small className="stays-hint">Airbnb 会直接打开发消息页；Booking 和 Agoda 预订前一般只能在房源页的问答里提问。</small>
  </div></div>;
}

/** Fuller details through the official providers, within a budget the user sets. */
function DetailCard({jobId, onDone}: {jobId: string; onDone: () => void}) {
  const [budget, setBudget] = useState(300);
  const st = useDetailStatus();
  const planQ = useQuery({queryKey: ['stay-detail-plan', jobId, budget, st.data?.cached], retry: false,
    queryFn: () => apiFetch<{count: number; credits: number; booking: number; agoda: number}>('/api/v1/stays/details/plan', {method: 'POST', body: JSON.stringify({job_id: jobId, budget})})});
  const run = useMutation({
    mutationFn: () => apiFetch<{started: boolean; count: number; credits?: number; detail?: string}>('/api/v1/stays/details/run', {method: 'POST', body: JSON.stringify({job_id: jobId, budget, confirm: true})}),
    onSuccess: () => st.refetch(),
  });
  const s = st.data;
  const running = s?.status === 'running';
  useEffect(() => { if (s && s.status !== 'running' && s.done) onDone(); }, [s?.status, s?.done]);  // eslint-disable-line react-hooks/exhaustive-deps
  const p = planQ.data;
  return <Card>
    <div className="card-heading"><b>补详情</b><span>官方接口 · 已补 {s?.cached ?? 0} 套</span></div>
    <p className="stays-hint">用 Booking 和 Agoda 官方数据补介绍、设施、入住须知、房型和取消条款。先补收藏的，再补离地铁 500 米内、评分 8 分以上的。补过的存下来，不会重复花钱。Airbnb 没有详情接口。</p>
    <div className="stays-form-row"><label className="stays-label" htmlFor="dbud">这次最多花</label>
      <input id="dbud" type="number" min={5} max={1000} step={5} value={budget} onChange={e => setBudget(Math.max(5, Math.min(1000, +e.target.value || 5)))} className="st-guests"/> <span className="stays-hint">个额度</span></div>
    {p && <p className="stays-hint">{p.count ? `预计补 ${p.count} 套（Booking ${p.booking}、Agoda ${p.agoda}），约花 ${p.credits} 个额度。` : '这次采集里需要补的都补过了。'}</p>}
    {running && s && <p className="stays-hint">补详情中：{s.done + s.failed} / {s.planned}，已花约 {s.credits} 个额度</p>}
    {s?.status === 'done' && !running && s.planned > 0 && <p className="settings-ok">上一轮补了 {s.done} 套{s.failed ? `，失败 ${s.failed} 套` : ''}，花了约 {s.credits} 个额度。</p>}
    {s?.status === 'failed' && <p className="stays-error">{s.error}</p>}
    {(run.error as Error | null) && <p className="stays-error">{(run.error as Error).message}</p>}
    <button type="button" className="btn" disabled={running || run.isPending || !p?.count} onClick={() => run.mutate()}>{running ? '补详情中…' : `开始补详情${p?.count ? `（约 ${p.credits} 额度）` : ''}`}</button>
  </Card>;
}

function JobPanel({job}: {job: Job}) {
  const p = job.progress;
  return <Card className="stays-job">
    <div className="card-heading">
      <b>采集 {job.query.check_in} → {job.query.check_outs.join(' / ')}</b>
      <Badge tone={job.status === 'done' ? 'green' : job.status === 'failed' ? 'red' : 'amber'}>{STATUS_ZH[job.status] ?? job.status}</Badge>
    </div>
    <div className="stays-job-stats">
      <span>调用 {p.calls} / {p.max_calls} 次{p.failed_calls ? ` · 失败 ${p.failed_calls}` : ''}</span>
      {PLATFORMS.map(x => <span key={x.key}>{x.label}: {p.found[x.key] ?? 0}</span>)}
      {job.status === 'done' && <span>合并后 <b>{job.total}</b> 套</span>}
    </div>
    {job.status === 'running' && <div className="stays-bar"><i style={{width: `${Math.min(100, (p.calls / Math.max(1, p.max_calls)) * 100)}%`}}/></div>}
    {job.error && <p className="stays-error">{job.error}</p>}
    {p.log.length > 0 && <details><summary>日志</summary><pre className="stays-log">{p.log.slice(-30).join('\n')}</pre></details>}
  </Card>;
}

function StayCard({stay: s, checkOut, checkIn, zh, saved, onSave, onOpen, median}: {stay: Stay; checkOut: string; checkIn: string; zh?: string; saved: boolean; onSave: () => void; onOpen: (planRoute?: boolean) => void; median?: number}) {
  const [copied, setCopied] = useState('');
  const [i, setI] = useState(0);
  const [showHistory, setShowHistory] = useState(false);
  const price = s.prices[checkOut] ?? Object.values(s.prices)[0];
  const others = useMemo(() => Object.values(s.prices).filter(p => p.check_out !== price?.check_out), [s.prices, price]);
  const photo = safeUrl(s.photos[i]);
  const {transit, fromStation} = stayNavigation(s);
  const canRoute = inRouteArea(s.lat, s.lon);
  return <Card className="stays-card">
    <div className="stays-photo">
      <span onClick={() => onOpen()}>{photo ? '照片加载失败' : '暂无照片'}</span>
      {photo && <img key={photo} src={photo} alt={zh || stayTitleZh(s)} loading="lazy" decoding="async" referrerPolicy="no-referrer" onClick={() => onOpen()} onError={e => { e.currentTarget.style.display = 'none'; }}/>}
      <button type="button" className={`st-heart ${saved ? 'on' : ''}`} aria-label={saved ? '取消收藏' : '收藏'} onClick={onSave}><Heart size={16} fill={saved ? 'currentColor' : 'none'}/></button>
      <span className={`stays-platform ${s.platform}`}>{platformLabel(s.platform)}</span>
      {s.photos.length > 1 && <>
        <button aria-label="上一张" className="stays-nav left" onClick={() => setI((i + s.photos.length - 1) % s.photos.length)}><ChevronLeft size={16}/></button>
        <button aria-label="下一张" className="stays-nav right" onClick={() => setI((i + 1) % s.photos.length)}><ChevronRight size={16}/></button>
        <span className="stays-count">{i + 1}/{s.photos.length}</span>
      </>}
    </div>
    <div className="stays-body">
      <h3 className="st-title" onClick={() => onOpen()}>{zh || stayTitleZh(s)}</h3>
      <small className="st-orig" title={s.name}>原标题：{s.name}</small>
      <small className="spec-row">
        <span><BedDouble size={13}/> {s.bedrooms ?? '?'} 房{s.beds ? ` · ${s.beds} 张床` : ''}</span>
        {s.bathrooms ? <span><Bath size={13}/> {s.bathrooms}</span> : null}
        {s.station && <span><Train size={13}/> {s.station_line} {s.station} · {s.station_m} 米（步行约 {s.walk_min} 分钟）</span>}
      </small>
      {price && <div className="stay-price">{rm(price.per_night)} <span className="psf">/ 晚 · {nightsBetween(checkIn, price.check_out)} 晚共 {rm(price.total)}</span></div>}
      {price && <small className="stays-hint">加旅游税约 {rm(totalWithTax(price).total)}（外国游客每晚 RM10）</small>}
      {others.map(p => <small key={p.check_out} className="stays-hint">{p.check_out.slice(5)} 退房：{rm(p.per_night)} / 晚</small>)}
      <div className="badge-row">
        {s.rating ? <Badge tone="blue">{s.rating.toFixed(1)} / 10{s.reviews ? ` · ${s.reviews} 条评价` : ''}</Badge> : null}
        {s.free_cancellation && <Badge tone="green">免费取消</Badge>}
        {s.no_prepayment && <Badge tone="green">无需预付</Badge>}
        {s.group && <Badge tone={s.cheapest_in_group ? 'green' : 'amber'}>{s.cheapest_in_group ? '同楼最便宜' : '别的平台更便宜'} · {s.group_platforms.map(platformLabel).join(' / ')}</Badge>}
        {[...new Set(s.tags.map(tagLabel).filter((t): t is string => !!t))].slice(0, 2).map(t => <Badge key={t}>{t}</Badge>)}
      </div>
      <div className="st-tags">{stayTags(s, {median, perNight: price?.per_night}).slice(0, 5).map(t => <span key={t.text} className={`st-tag ${t.tone}`}>{t.text}</span>)}</div>
      <div className="stays-card-links">
        <button className="source-link stays-link-btn" onClick={() => onOpen()}>看详情</button>
        {transit && <a className="source-link stays-link-btn" href={transit} target="_blank" rel="noreferrer"><Navigation size={12}/> 导航到房源</a>}
        {canRoute && <button type="button" className="source-link stays-link-btn" onClick={() => onOpen(true)}><Train size={12}/> 站内路线</button>}
        {fromStation && !canRoute && <a className="source-link stays-link-btn" href={fromStation} target="_blank" rel="noreferrer"><Train size={12}/> 地铁站步行路线</a>}
        <button className="source-link stays-link-btn" onClick={async () => setCopied(await contactHost(stayInquiry({name: s.name, checkIn, checkOut: price?.check_out ?? checkOut, guests: Math.max(2, (s.bedrooms ?? 1) * 2), station: s.station, asks: DEFAULT_STAY_ASKS}), contactUrl(s, checkIn, price?.check_out ?? checkOut)) ? '话术已复制，登录平台后粘贴发送' : '请在详情里手动复制话术')}><MessageCircle size={12}/> 联系房东</button>
        {safeUrl(price?.url) && <a className="source-link" href={safeUrl(price?.url)} target="_blank" rel="noreferrer">去 {platformLabel(s.platform)} 预订 ↗</a>}
        {price && <button className="source-link stays-link-btn" onClick={() => setShowHistory(!showHistory)}><LineChart size={12}/> 价格走势</button>}
      </div>
      {copied && <small className="settings-ok">{copied}</small>}
      {showHistory && price && <PriceHistory stay={s} checkIn={checkIn} checkOut={price.check_out}/>}
    </div>
  </Card>;
}

function formatInterval(minutes: number) {
  return minutes < 60 ? `${minutes} 分钟` : `${Math.round(minutes / 60)} 小时`;
}
