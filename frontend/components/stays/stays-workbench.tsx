'use client';
import {useEffect, useMemo, useState} from 'react';
import Link from 'next/link';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {BedDouble, Bath, Bell, ChevronLeft, ChevronRight, Download, LineChart, Repeat, Train, Trash2} from 'lucide-react';
import {apiFetch} from '@/lib/api/client';
import {Badge, Card, EmptyState} from '@/components/ui/primitives';
import {
  estimateCalls, filterParams, nightsBetween, PLATFORMS, platformLabel, sparkline, watchFromFilters,
  type HistoryPoint, type Job, type Platform, type Schedule, type Stay, type StayAlert, type StayFilterState,
  type StaysPage, type Watch,
} from '@/lib/stays/types';

const PAGE = 60;
const rm = (n: number) => `RM ${Math.round(n).toLocaleString('en-MY')}`;
const safeUrl = (u?: string) => (u && /^https:\/\//.test(u) ? u : undefined);
const isoDay = (offset: number) => new Date(Date.now() + 8 * 3600_000 + offset * 86_400_000).toISOString().slice(0, 10);

function toggle<T>(list: T[], v: T): T[] {
  return list.includes(v) ? list.filter(x => x !== v) : [...list, v];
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
    check_out: '', bedrooms: [], max_station_m: 800, max_per_night: '', platform: [], cheapest_only: false, sort: 'price',
  });

  const checkOuts = [checkOut1, checkOut2].filter(Boolean);
  const queryBody = {area: 'kuala-lumpur', check_in: checkIn, check_outs: checkOuts, bedrooms, platforms,
    max_calls: maxCalls, agoda_max_pages: 20};
  const estimate = estimateCalls(queryBody);

  const jobs = useQuery({queryKey: ['stay-jobs'], queryFn: () => apiFetch<Job[]>('/api/v1/stays/jobs'), retry: false,
    refetchInterval: q => (q.state.data?.some(j => j.status === 'running') ? 4000 : 30_000)});
  const schedules = useQuery({queryKey: ['stay-schedules'], queryFn: () => apiFetch<Schedule[]>('/api/v1/stays/schedules'), retry: false});
  const watches = useQuery({queryKey: ['stay-watches'], queryFn: () => apiFetch<Watch[]>('/api/v1/stays/watches'), retry: false});
  const alerts = useQuery({queryKey: ['stay-alerts'], queryFn: () => apiFetch<StayAlert[]>('/api/v1/stays/alerts?limit=20'), retry: false, refetchInterval: 60_000});

  useEffect(() => {
    if (!jobId && jobs.data?.length) setJobId(jobs.data[0].id);
  }, [jobId, jobs.data]);
  const job = jobs.data?.find(j => j.id === jobId);
  useEffect(() => {
    if (job && !filters.check_out) setFilters(f => ({...f, check_out: job.query.check_outs[0] ?? ''}));
  }, [job, filters.check_out]);

  const results = useQuery({
    queryKey: ['stays', jobId, job?.status, filters, page],
    queryFn: () => apiFetch<StaysPage>(`/api/v1/stays/jobs/${jobId}/stays?${filterParams(filters, {limit: PAGE, offset: page * PAGE})}`),
    enabled: !!jobId && job?.status === 'done', retry: false,
  });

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

  const setF = (patch: Partial<StayFilterState>) => { setFilters(f => ({...f, ...patch})); setPage(0); };
  const exportUrl = (kind: 'xlsx' | 'html') => `/api/backend/api/v1/stays/jobs/${jobId}/export.${kind}?${filterParams(filters)}`;
  const formError = !checkOuts.length ? 'Pick a check-out date' : checkOuts.some(c => nightsBetween(checkIn, c) < 1) ? 'Check-out must be after check-in'
    : !bedrooms.length ? 'Pick at least one bedroom count' : !platforms.length ? 'Pick at least one platform' : '';

  return <main className="public-content stays-page">
    <div className="page-title">
      <div>
        <h1>Short stays near the rail</h1>
        <p>Collects every whole-home listing in Kuala Lumpur from Booking.com, Airbnb and Agoda at once, with photos, prices for each check-out date and the walk to the nearest LRT, MRT or Monorail station.</p>
      </div>
      <Link className="btn btn-ghost" href="/stays/settings">Settings · API key</Link>
    </div>

    <Card className="stays-form">
      <form onSubmit={e => { e.preventDefault(); if (!formError) start.mutate(); }}>
        <div className="stays-form-grid">
          <div className="field"><label htmlFor="ci">CHECK-IN</label><input id="ci" type="date" value={checkIn} onChange={e => setCheckIn(e.target.value)}/></div>
          <div className="field"><label htmlFor="co1">CHECK-OUT</label><input id="co1" type="date" value={checkOut1} onChange={e => setCheckOut1(e.target.value)}/></div>
          <div className="field"><label htmlFor="co2">OR CHECK-OUT (OPTIONAL)</label><input id="co2" type="date" value={checkOut2} onChange={e => setCheckOut2(e.target.value)}/></div>
          <div className="field"><label htmlFor="mc">CALL BUDGET</label><input id="mc" type="number" min={1} max={3000} value={maxCalls} onChange={e => setMaxCalls(+e.target.value || 1)}/></div>
        </div>
        <div className="stays-form-row">
          <span className="stays-label">Bedrooms</span>
          {[2, 3, 4].map(b => <button type="button" key={b} className={`chip ${bedrooms.includes(b) ? 'chip-on' : ''}`} onClick={() => setBedrooms(toggle(bedrooms, b))}>{b === 4 ? '4+' : b}</button>)}
          <span className="stays-label">Platforms</span>
          {PLATFORMS.map(p => <button type="button" key={p.key} className={`chip ${platforms.includes(p.key) ? 'chip-on' : ''}`} onClick={() => setPlatforms(toggle(platforms, p.key))}>{p.label}</button>)}
        </div>
        <div className="stays-form-row">
          <label className="deep-toggle"><input type="checkbox" checked={repeat} onChange={e => setRepeat(e.target.checked)}/> <Repeat size={13}/> Keep collecting every</label>
          <select aria-label="Repeat interval" value={everyHours} onChange={e => setEveryHours(+e.target.value)} disabled={!repeat}>
            <option value={0}>auto (12 h far out → 30 min near check-in)</option>
            {[6, 12, 24, 48].map(h => <option key={h} value={h}>{h} hours</option>)}
          </select>
          <span className="stays-hint">About {estimate} provider calls per run (capped at {maxCalls}).{repeat ? ' The first run starts within a minute; repeats stop once check-in has passed.' : ''}</span>
          <button className="btn" type="submit" disabled={!!formError || start.isPending}>{start.isPending ? 'Starting…' : repeat ? 'Save and start' : 'Collect now'}</button>
        </div>
        {(formError || start.error) && <p className="stays-error">{formError || (start.error as Error).message}{(start.error as {status?: number} | null)?.status === 503 && <> · <Link href="/stays/settings">add your Firecrawl key</Link></>}</p>}
      </form>
    </Card>

    <div className="stays-columns">
      <section>
        {job ? <JobPanel job={job}/> : null}
        {job?.status === 'done' && <>
          <div className="results-toolbar stays-filters">
            <select aria-label="Check-out" value={filters.check_out} onChange={e => setF({check_out: e.target.value})}>
              {job.query.check_outs.map(c => <option key={c} value={c}>Check out {c.slice(5)} ({nightsBetween(job.query.check_in, c)} nights)</option>)}
            </select>
            <div className="chip-row">
              {[2, 3, 4].map(b => <button key={b} className={`chip ${filters.bedrooms.includes(b) ? 'chip-on' : ''}`} onClick={() => setF({bedrooms: toggle(filters.bedrooms, b)})}>{b === 4 ? '4+' : b} BR</button>)}
              {PLATFORMS.map(p => <button key={p.key} className={`chip ${filters.platform.includes(p.key) ? 'chip-on' : ''}`} onClick={() => setF({platform: toggle(filters.platform, p.key)})}>{p.label}</button>)}
            </div>
            <select aria-label="Distance" value={filters.max_station_m} onChange={e => setF({max_station_m: +e.target.value})}>
              {[300, 500, 800, 1500, 100000].map(m => <option key={m} value={m}>{m >= 100000 ? 'Any distance' : `Within ${m} m of a station`}</option>)}
            </select>
            <input aria-label="Max per night" placeholder="Max RM / night" value={filters.max_per_night} onChange={e => setF({max_per_night: e.target.value})}/>
            <select aria-label="Sort" value={filters.sort} onChange={e => setF({sort: e.target.value as StayFilterState['sort']})}>
              <option value="price">Cheapest first</option><option value="value">Best value</option>
              <option value="distance">Closest to station</option><option value="rating">Highest rated</option>
            </select>
            <label className="deep-toggle"><input type="checkbox" checked={filters.cheapest_only} onChange={e => setF({cheapest_only: e.target.checked})}/> Cheapest per building</label>
            <button className="btn" onClick={() => watch.mutate(job)} disabled={watch.isPending}><Bell size={13}/> {watch.isSuccess ? 'Watching' : 'Alert me on changes'}</button>
            <a className="btn btn-ghost" href={exportUrl('xlsx')}><Download size={13}/> Excel</a>
            <a className="btn btn-ghost" href={exportUrl('html')}><Download size={13}/> Photo page</a>
          </div>
          <p className="stays-hint">{results.data ? `${results.data.total} matching stays` : 'Loading…'} · prices in MYR including the taxes each platform lists</p>
          {watch.isSuccess && <p className="settings-ok">Watching these filters. Prices are re-collected every 24 hours; drops and new listings go to Telegram once it is set up under Settings.</p>}
          {watch.error && <p className="stays-error">{(watch.error as Error).message}</p>}
          <div className="stays-grid">
            {(results.data?.items ?? []).map(s => <StayCard key={`${s.platform}:${s.listing_id}`} stay={s} checkOut={filters.check_out} checkIn={job.query.check_in}/>)}
          </div>
          {results.data && !results.data.items.length && <EmptyState title="No stays match" detail="Try a longer walk, more bedroom counts or a higher price."/>}
          {results.data && results.data.total > PAGE && <div className="stays-pager">
            <button className="chip" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
            <span>Page {page + 1} of {Math.ceil(results.data.total / PAGE)}</span>
            <button className="chip" disabled={(page + 1) * PAGE >= results.data.total} onClick={() => setPage(page + 1)}>Next</button>
          </div>}
        </>}
        {!job && <Card><EmptyState title={jobs.isError ? 'Stay service unavailable' : 'No collection yet'} detail={jobs.isError ? 'Check that the backend is running, then add your Firecrawl key under Settings.' : 'Pick your dates above and start a collection.'}/></Card>}
      </section>

      <aside className="stays-side">
        <Card>
          <div className="card-heading"><b>Runs</b><span>Saved on the server</span></div>
          {(jobs.data ?? []).map(j => <button key={j.id} className={`stays-run ${j.id === jobId ? 'active' : ''}`} onClick={() => { setJobId(j.id); setFilters(f => ({...f, check_out: j.query.check_outs[0] ?? ''})); setPage(0); }}>
            <b>{j.query.check_in.slice(5)} → {j.query.check_outs.map(c => c.slice(5)).join(' / ')}</b>
            <small>{new Date(j.started_at).toLocaleString()} · {j.status === 'done' ? `${j.total} stays` : j.status}</small>
          </button>)}
          {!jobs.data?.length && <small className="stays-hint">Runs appear here.</small>}
        </Card>
        <Card>
          <div className="card-heading"><b>Alerts</b><span>Latest changes</span></div>
          {(alerts.data ?? []).map(a => <a key={a.id} className="stays-run" href={a.url || undefined} target="_blank" rel="noreferrer">
            <b>{a.kind === 'drop' ? `Price drop RM ${Math.round(a.old_per_night ?? 0)} → ${Math.round(a.new_per_night ?? 0)}` : a.kind === 'new' ? `New · RM ${Math.round(a.new_per_night ?? 0)} / night` : 'Gone (likely booked)'}</b>
            <small>{a.name.slice(0, 40)} · {a.bedrooms ?? '?'} BR · {a.station} {a.station_m != null ? `${a.station_m} m` : ''}</small>
          </a>)}
          {!alerts.data?.length && <small className="stays-hint">Changes to watched searches appear here after the next collection.</small>}
        </Card>
        <Card>
          <div className="card-heading"><b>Watches</b><span>Alert on changes</span></div>
          {(watches.data ?? []).map(w => <div key={w.id} className="stays-run">
            <b>{w.name || `${w.check_in.slice(5)} watch`}</b>
            <small>{[w.notify_drop && `drops ≥${w.drop_pct}%`, w.notify_new && 'new', w.notify_gone && 'gone'].filter(Boolean).join(' · ')}{w.max_per_night ? ` · ≤ RM ${w.max_per_night}` : ''}</small>
            <button className="icon-btn" aria-label="Delete watch" onClick={() => unwatch.mutate(w.id)}><Trash2 size={14}/></button>
          </div>)}
          {!watches.data?.length && <small className="stays-hint">Filter the results, then press “Alert me on changes”.</small>}
        </Card>
        <Card>
          <div className="card-heading"><b>Repeating collections</b><span>Run by the server</span></div>
          {(schedules.data ?? []).map(s => <div key={s.id} className="stays-run">
            <b>{s.check_in ? `${s.check_in.slice(5)} → ${s.check_outs.map(c => c.slice(5)).join(' / ')}` : `${s.days_ahead} days ahead, ${s.nights.join('/')} nights`}</b>
            <small>Every {formatInterval(s.interval_minutes ?? s.every_hours * 60)}{s.adaptive ? ' (auto)' : ''} · last {s.last_run_at ? new Date(s.last_run_at).toLocaleString() : 'not yet'}</small>
            <button className="icon-btn" aria-label="Delete repeating collection" onClick={() => remove.mutate(s.id)}><Trash2 size={14}/></button>
          </div>)}
          {!schedules.data?.length && <small className="stays-hint">Tick “Keep collecting” to refresh prices on a timer.</small>}
        </Card>
      </aside>
    </div>
  </main>;
}

function JobPanel({job}: {job: Job}) {
  const p = job.progress;
  return <Card className="stays-job">
    <div className="card-heading">
      <b>Run {job.query.check_in} → {job.query.check_outs.join(' / ')}</b>
      <Badge tone={job.status === 'done' ? 'green' : job.status === 'failed' ? 'red' : 'amber'}>{job.status === 'running' ? 'COLLECTING' : job.status.toUpperCase()}</Badge>
    </div>
    <div className="stays-job-stats">
      <span>{p.calls} / {p.max_calls} calls{p.failed_calls ? ` · ${p.failed_calls} failed` : ''}</span>
      {PLATFORMS.map(x => <span key={x.key}>{x.label}: {p.found[x.key] ?? 0}</span>)}
      {job.status === 'done' && <span><b>{job.total}</b> after merging</span>}
    </div>
    {job.status === 'running' && <div className="stays-bar"><i style={{width: `${Math.min(100, (p.calls / Math.max(1, p.max_calls)) * 100)}%`}}/></div>}
    {job.error && <p className="stays-error">{job.error}</p>}
    {p.log.length > 0 && <details><summary>Log</summary><pre className="stays-log">{p.log.slice(-30).join('\n')}</pre></details>}
  </Card>;
}

function StayCard({stay: s, checkOut, checkIn}: {stay: Stay; checkOut: string; checkIn: string}) {
  const [i, setI] = useState(0);
  const [showHistory, setShowHistory] = useState(false);
  const price = s.prices[checkOut] ?? Object.values(s.prices)[0];
  const others = useMemo(() => Object.values(s.prices).filter(p => p.check_out !== price?.check_out), [s.prices, price]);
  const photo = safeUrl(s.photos[i]);
  return <Card className="stays-card">
    <div className="stays-photo">
      {photo ? <img src={photo} alt="" loading="lazy" referrerPolicy="no-referrer"/> : <span>No photo</span>}
      <span className={`stays-platform ${s.platform}`}>{platformLabel(s.platform)}</span>
      {s.photos.length > 1 && <>
        <button aria-label="Previous photo" className="stays-nav left" onClick={() => setI((i + s.photos.length - 1) % s.photos.length)}><ChevronLeft size={16}/></button>
        <button aria-label="Next photo" className="stays-nav right" onClick={() => setI((i + 1) % s.photos.length)}><ChevronRight size={16}/></button>
        <span className="stays-count">{i + 1}/{s.photos.length}</span>
      </>}
    </div>
    <div className="stays-body">
      <h3>{s.name}</h3>
      <small className="spec-row">
        <span><BedDouble size={13}/> {s.bedrooms ?? '?'} BR{s.beds ? ` · ${s.beds} beds` : ''}</span>
        {s.bathrooms ? <span><Bath size={13}/> {s.bathrooms}</span> : null}
        {s.station && <span><Train size={13}/> {s.station_line} {s.station} · {s.station_m} m (~{s.walk_min} min)</span>}
      </small>
      {price && <div className="stay-price">{rm(price.per_night)} <span className="psf">/ night · {rm(price.total)} for {nightsBetween(checkIn, price.check_out)} nights</span></div>}
      {others.map(p => <small key={p.check_out} className="stays-hint">Check out {p.check_out.slice(5)}: {rm(p.per_night)} / night</small>)}
      <div className="badge-row">
        {s.rating ? <Badge tone="blue">{s.rating.toFixed(1)} / 10{s.reviews ? ` · ${s.reviews}` : ''}</Badge> : null}
        {s.free_cancellation && <Badge tone="green">Free cancellation</Badge>}
        {s.no_prepayment && <Badge tone="green">No prepayment</Badge>}
        {s.group && <Badge tone={s.cheapest_in_group ? 'green' : 'amber'}>{s.cheapest_in_group ? 'Cheapest in building' : 'Cheaper elsewhere'} · {s.group_platforms.map(platformLabel).join(' / ')}</Badge>}
        {s.tags.slice(0, 2).map(t => <Badge key={t}>{t}</Badge>)}
      </div>
      <div className="stays-card-links">
        {safeUrl(price?.url) && <a className="source-link" href={safeUrl(price?.url)} target="_blank" rel="noreferrer">Book on {platformLabel(s.platform)} ↗</a>}
        {price && <button className="source-link stays-link-btn" onClick={() => setShowHistory(!showHistory)}><LineChart size={12}/> Price history</button>}
      </div>
      {showHistory && price && <PriceHistory stay={s} checkIn={checkIn} checkOut={price.check_out}/>}
    </div>
  </Card>;
}

function PriceHistory({stay, checkIn, checkOut}: {stay: Stay; checkIn: string; checkOut: string}) {
  const q = useQuery({
    queryKey: ['stay-history', stay.platform, stay.listing_id, checkIn, checkOut],
    queryFn: () => apiFetch<HistoryPoint[]>(`/api/v1/stays/history?${new URLSearchParams({platform: stay.platform, listing_id: stay.listing_id, check_in: checkIn, check_out: checkOut})}`),
    retry: false,
  });
  const pts = (q.data ?? []).map(p => p.per_night);
  if (q.isLoading) return <small className="stays-hint">Loading price history…</small>;
  if (pts.length < 2) return <small className="stays-hint">{pts.length ? `Seen once at ${rm(pts[0])} / night. A line appears after the next collection.` : 'No history yet.'}</small>;
  const lo = Math.min(...pts), hi = Math.max(...pts), last = pts.at(-1)!;
  return <div className="stays-history">
    <svg viewBox="0 0 220 48" role="img" aria-label="Price per night over time"><polyline points={sparkline(pts, 220, 48)} fill="none" stroke="var(--blue)" strokeWidth="2"/></svg>
    <small className="stays-hint">{pts.length} checks · now {rm(last)} · low {rm(lo)} · high {rm(hi)}{last <= lo ? ' · lowest seen' : ''}</small>
  </div>;
}

function formatInterval(minutes: number) {
  return minutes < 60 ? `${minutes} min` : `${Math.round(minutes / 60)} h`;
}
