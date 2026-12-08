'use client';
import Link from 'next/link';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {Bell, TrendingDown, RefreshCw} from 'lucide-react';
import {apiFetch} from '@/lib/api/client';
import {Badge, Card} from '@/components/ui/primitives';
import {priceLabel, safeUrl, type HomeAlert, type HomeItem, type HomeStats} from '@/lib/homes/types';

const DEAL_ZH: Record<string, string> = {rent: '长租', buy: '买房'};
const CITY_ZH: Record<string, string> = {kl: '吉隆坡', sel: '雪兰莪', cyb: '赛城', pen: '槟城', jb: '新山', srb: '芙蓉', mlk: '马六甲', kk: '亚庇', kch: '古晋'};

/** Background collection status, with a button to start a full sweep. */
export function CollectionCard() {
  const qc = useQueryClient();
  const stats = useQuery({queryKey: ['home-stats'], queryFn: () => apiFetch<HomeStats>('/api/v1/homes/stats'), refetchInterval: 30_000});
  const sweep = useMutation({
    mutationFn: () => apiFetch('/api/v1/homes/sweeps', {method: 'POST', body: JSON.stringify({kind: 'full'})}),
    onSuccess: () => setTimeout(() => qc.invalidateQueries({queryKey: ['home-stats']}), 3000),
  });
  const total = stats.data?.active.reduce((s, x) => s + x.count, 0) ?? 0;
  const last = stats.data?.last_sweep;
  return <Card>
    <div className="card-heading"><strong>后台采集</strong></div>
    {stats.data && !stats.data.configured && <p className="stays-error">还没填 Firecrawl 密钥，<Link href="/stays/settings">去设置</Link>。</p>}
    {!stats.data ? <p className="stays-hint">{stats.isError ? `读取采集状态失败：${(stats.error as Error).message}` : '读取采集状态…'}</p>
      : <p className="stays-hint">库里在挂房源 {total.toLocaleString('en-MY')} 套（{Object.entries(DEAL_ZH).map(([k, v]) => [v, stats.data.active.filter(x => x.deal === k).reduce((s, x) => s + x.count, 0)] as const).filter(([, n]) => n > 0).map(([v, n]) => `${v} ${n.toLocaleString('en-MY')}`).join('，') || '暂无'}） · 城市 {stats.data.config.cities.map(c => CITY_ZH[c] ?? c).join('、')} · 每 {stats.data.config.full_hours} 小时全量、每 {stats.data.config.fresh_minutes} 分钟增量</p>}
    {last && <div className="stays-log">
      <div>上次{last.kind === 'full' ? '全量' : '增量'}：{new Date(last.started_at).toLocaleString('zh-CN', {timeZone: 'Asia/Kuala_Lumpur'})}{last.finished_at ? '' : '（进行中）'}</div>
      <div>读页 {last.fetches} · 房源 {last.read} · 新 {last.new} · 降价 {last.price_drops}</div>
      {Object.entries(last.sources).map(([site, s]) => <div key={site}>{site}：{s.read} 条{s.errors ? `，失败 ${s.errors}` : ''}{s.ai ? `，AI 提取 ${s.ai} 页` : ''}</div>)}
      {last.error && <div className="stays-error">{last.error}</div>}
    </div>}
    <button className="btn btn-ghost" type="button" disabled={sweep.isPending || !stats.data?.configured} onClick={() => sweep.mutate()}>
      <RefreshCw size={14}/> {sweep.isSuccess ? '已开始，几分钟后刷新' : '立即全量采集'}
    </button>
  </Card>;
}

/** New listings and price drops for saved questions, and source health warnings. */
export function AlertsCard() {
  const alerts = useQuery({queryKey: ['home-alerts'], queryFn: () => apiFetch<HomeAlert[]>('/api/v1/homes/alerts?limit=30'), refetchInterval: 60_000});
  return <Card>
    <div className="card-heading"><strong><Bell size={14}/> 最近提醒</strong><span>新房源、降价、采集异常</span></div>
    {!alerts.data?.length && <p className="stays-hint">还没有提醒。问一句之后点“有新房源或降价时提醒我”，之后的变化会出现在这里，也会推到 Telegram。</p>}
    {alerts.data?.map(a => <div key={a.id} className="stays-run">
      {a.kind === 'health' ? <span className="stays-error">⚠️ {a.note}</span>
        : <span>{a.kind === 'drop' ? <><TrendingDown size={12}/> RM{a.old_price?.toLocaleString('en-MY')} → RM{a.new_price?.toLocaleString('en-MY')}</> : `🆕 RM${a.new_price?.toLocaleString('en-MY')}`}{' '}
          {safeUrl(a.url) ? <a href={safeUrl(a.url)} target="_blank" rel="noreferrer">{a.name}</a> : a.name}</span>}
    </div>)}
  </Card>;
}

/** Short-stay answers from /ask: those come from the latest stay collection, not the listing database. */
export function StayAnswerCards({items}: {items: HomeItem[]}) {
  return <div className="stays-grid">
    {items.map(item => <article key={item.url} className="card stays-card">
      {safeUrl(item.photo) && <div className="stays-photo"><img src={safeUrl(item.photo)} alt="" loading="lazy" referrerPolicy="no-referrer"/></div>}
      <div className="stays-body">
        <div className="stay-price">{priceLabel(item, 'stay')}</div>
        <strong>{item.name}</strong>
        <div className="spec-row">
          {item.bedrooms != null && <span>{item.bedrooms} 房</span>}
          {item.station && <span>{item.station} 步行 {item.walk_min} 分钟</span>}
          {item.rating != null && <span>评分 {item.rating}</span>}
        </div>
        <div className="chip-row">
          {item.price_pct_30d != null && item.price_pct_30d <= 20 && <Badge tone="green">近 30 天低价</Badge>}
          {(item.extra_fees?.local_fee ?? 0) > 0 && <Badge>{item.extra_fees!.local_fee_name} RM{item.extra_fees!.local_fee}/晚</Badge>}
        </div>
        {safeUrl(item.url) && <a className="source-link" href={safeUrl(item.url)} target="_blank" rel="noreferrer">在 {item.source} 打开</a>}
      </div>
    </article>)}
  </div>;
}
