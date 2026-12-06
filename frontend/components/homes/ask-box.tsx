'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {Bell, Search, TrendingDown, RefreshCw} from 'lucide-react';
import {apiFetch} from '@/lib/api/client';
import {Badge, Card, EmptyState} from '@/components/ui/primitives';
import {EXAMPLES, priceLabel, safeUrl, type AskResult, type HomeAlert, type HomeStats} from '@/lib/homes/types';

const DEAL_ZH: Record<string, string> = {rent: '长租', buy: '买房'};
const CITY_ZH: Record<string, string> = {kl: '吉隆坡', sel: '雪兰莪', cyb: '赛城', pen: '槟城', jb: '新山', srb: '芙蓉', mlk: '马六甲', kk: '亚庇', kch: '古晋'};

export function AskBox() {
  const qc = useQueryClient();
  const [text, setText] = useState('');
  const [q, setQ] = useState('');
  const result = useQuery({
    queryKey: ['ask', q], enabled: !!q,
    queryFn: () => apiFetch<AskResult>(`/api/v1/ask?${new URLSearchParams({q, limit: '30'})}`),
  });
  const stats = useQuery({queryKey: ['home-stats'], queryFn: () => apiFetch<HomeStats>('/api/v1/homes/stats'), refetchInterval: 30_000});
  const alerts = useQuery({queryKey: ['home-alerts'], queryFn: () => apiFetch<HomeAlert[]>('/api/v1/homes/alerts?limit=15')});
  const watch = useMutation({
    mutationFn: () => apiFetch('/api/v1/homes/watches', {method: 'POST', body: JSON.stringify({q})}),
    onSuccess: () => qc.invalidateQueries({queryKey: ['home-alerts']}),
  });
  const sweep = useMutation({
    mutationFn: () => apiFetch('/api/v1/homes/sweeps', {method: 'POST', body: JSON.stringify({kind: 'full'})}),
    onSuccess: () => setTimeout(() => qc.invalidateQueries({queryKey: ['home-stats']}), 3000),
  });

  const ask = (value: string) => { const v = value.trim(); if (v) { setText(v); setQ(v); watch.reset(); } };
  const r = result.data;
  const total = stats.data?.active.reduce((s, x) => s + x.count, 0) ?? 0;
  const last = stats.data?.last_sweep;

  return <main className="public-content stays-page">
    <div className="page-title">
      <div>
        <h1>一句话找房</h1>
        <p>用中文说你要什么，直接从后台已经采集好的房源里秒回。长租、买房每天全量扫一遍、每小时扫一遍最新房源；日租用最近一次采集。</p>
      </div>
      <Link className="btn btn-ghost" href="/stays/settings">设置 · Key / Telegram</Link>
    </div>

    <Card className="stays-form">
      <form className="ask-form" onSubmit={e => { e.preventDefault(); ask(text); }}>
        <input aria-label="问题" className="ask-input" value={text} onChange={e => setText(e.target.value)}
          placeholder="比如：吉隆坡两房2500以内近地铁" autoFocus/>
        <button className="btn" type="submit"><Search size={15}/> 问</button>
      </form>
      <div className="chip-row ask-examples">
        {EXAMPLES.map(x => <button type="button" key={x} className="chip" onClick={() => ask(x)}>{x}</button>)}
      </div>
    </Card>

    <div className="stays-columns">
      <div>
        {result.isFetching && <p className="stays-hint">查询中…</p>}
        {result.error && <p className="stays-error">{(result.error as Error).message}</p>}
        {r && <Card className="ask-answer">
          <div className="ask-understood"><Badge tone="blue">理解为</Badge> {r.understood} <span className="stays-hint">· {r.took_ms} 毫秒</span></div>
          <p className="ask-text">{r.answer}</p>
          {r.parsed.deal !== 'stay' && <div className="stays-form-row">
            <button className="btn btn-ghost" type="button" disabled={watch.isPending || watch.isSuccess} onClick={() => watch.mutate()}>
              <Bell size={14}/> {watch.isSuccess ? '已设提醒：有新房源或降价会推 Telegram' : '有新房源或降价时提醒我'}
            </button>
            {watch.error && <span className="stays-error">{(watch.error as Error).message}</span>}
          </div>}
        </Card>}
        {r && r.items.length > 0 && <div className="stays-grid">
          {r.items.map(item => <article key={item.url} className="card stays-card">
            {safeUrl(item.photo) && <div className="stays-photo"><img src={safeUrl(item.photo)} alt="" loading="lazy" referrerPolicy="no-referrer"/></div>}
            <div className="stays-body">
              <div className="stay-price">{priceLabel(item, r.parsed.deal)}</div>
              <strong>{item.name || item.title}</strong>
              {item.area && <span className="stays-hint">{item.area}</span>}
              <div className="spec-row">
                {item.bedrooms != null && <span>{item.bedrooms} 房</span>}
                {item.bathrooms != null && <span>{item.bathrooms} 卫</span>}
                {item.size_sqft != null && <span>{Math.round(item.size_sqft)} 平方尺</span>}
                {item.psf != null && <span className="psf">RM{item.psf}/尺</span>}
                {item.station && <span>{item.station} 步行 {item.walk_min} 分钟</span>}
              </div>
              <div className="chip-row">
                {item.auction_date && <Badge tone="red">银行拍卖 · {item.auction_date} 开拍{item.auction_estimate ? ` · 估值 ${item.auction_estimate}` : ''}</Badge>}
                {(item.below_building_pct ?? 0) > 0 && <Badge tone="green">比同楼盘便宜 {item.below_building_pct}%</Badge>}
                {(item.cheaper_than_pct ?? 0) >= 50 && <Badge tone="green">比同条件 {item.cheaper_than_pct}% 的房源便宜</Badge>}
                {item.price_pct_30d != null && item.price_pct_30d <= 20 && <Badge tone="green">近 30 天低价</Badge>}
                {(item.extra_fees?.local_fee ?? 0) > 0 && <Badge>{item.extra_fees!.local_fee_name} RM{item.extra_fees!.local_fee}/晚</Badge>}
                {(item.price_cuts ?? 0) > 0 && <Badge tone="amber"><TrendingDown size={11}/> 降过 {item.price_cuts} 次（原 RM{item.first_price?.toLocaleString('en-MY')}）</Badge>}
                {item.furnishing && <Badge>{({'fully furnished': '全家具', 'partially furnished': '部分家具', unfurnished: '无家具'} as Record<string, string>)[item.furnishing] ?? item.furnishing}</Badge>}
                {item.days_listed != null && <Badge>挂了 {item.days_listed} 天</Badge>}
                {(item.other_sites ?? 0) > 0 && <Badge tone="blue">另有 {item.other_sites} 个网站在挂</Badge>}
              </div>
              {safeUrl(item.url) && <a className="source-link" href={safeUrl(item.url)} target="_blank" rel="noreferrer">在 {item.source} 打开</a>}
            </div>
          </article>)}
        </div>}
        {!q && <EmptyState title="问一句试试" detail="城市、长租/买房/日租、几房、预算、区域、近地铁、带家具、捡漏，都能说。"/>}
      </div>

      <aside className="stays-side">
        <Card>
          <div className="card-heading"><strong>后台采集</strong></div>
          {stats.data && !stats.data.configured && <p className="stays-error">还没填 Firecrawl key，<Link href="/stays/settings">去设置</Link>。</p>}
          <p className="stays-hint">库里在挂房源 {total.toLocaleString('en-MY')} 套 · 城市 {stats.data?.config.cities.map(c => CITY_ZH[c] ?? c).join('、')} · 每 {stats.data?.config.full_hours} 小时全量、每 {stats.data?.config.fresh_minutes} 分钟增量</p>
          {last && <div className="stays-log">
            <div>上次{last.kind === 'full' ? '全量' : '增量'}：{new Date(last.started_at).toLocaleString('zh-CN', {timeZone: 'Asia/Kuala_Lumpur'})}{last.finished_at ? '' : '（进行中）'}</div>
            <div>读页 {last.fetches} · 房源 {last.read} · 新 {last.new} · 降价 {last.price_drops}</div>
            {Object.entries(last.sources).map(([site, s]) => <div key={site}>{site}：{s.read} 条{s.errors ? `，失败 ${s.errors}` : ''}{s.ai ? `，AI 提取 ${s.ai} 页` : ''}</div>)}
            {last.error && <div className="stays-error">{last.error}</div>}
          </div>}
          <button className="btn btn-ghost" type="button" disabled={sweep.isPending || !stats.data?.configured} onClick={() => sweep.mutate()}>
            <RefreshCw size={14}/> {sweep.isSuccess ? '已开始，几分钟后刷新' : '立即全量采集'}
          </button>
        </Card>
        <Card>
          <div className="card-heading"><strong>最近提醒</strong></div>
          {!alerts.data?.length && <p className="stays-hint">还没有提醒。</p>}
          {alerts.data?.map(a => <div key={a.id} className="stays-run">
            {a.kind === 'health' ? <span className="stays-error">⚠️ {a.note}</span>
              : <span>{a.kind === 'drop' ? `⬇️ RM${a.old_price?.toLocaleString('en-MY')} → RM${a.new_price?.toLocaleString('en-MY')}` : `🆕 RM${a.new_price?.toLocaleString('en-MY')}`}{' '}
                {safeUrl(a.url) ? <a href={safeUrl(a.url)} target="_blank" rel="noreferrer">{a.name}</a> : a.name}</span>}
          </div>)}
        </Card>
        <p className="stays-hint">{Object.entries(DEAL_ZH).map(([k, v]) => `${v} ${stats.data?.active.filter(x => x.deal === k).reduce((s, x) => s + x.count, 0) ?? 0} 套`).join(' · ')}</p>
      </aside>
    </div>
  </main>;
}
