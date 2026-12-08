'use client';
import {useMemo, useState} from 'react';
import {useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {BedDouble, Bath, Maximize2, MapPin} from 'lucide-react';
import {apiFetch} from '@/lib/api/client';
import {ConnectionState} from '@/components/data/connection-state';
import {Card, EmptyState, Badge} from '@/components/ui/primitives';
import {featureLabel, listedLabel} from '@/lib/i18n';
import {cityLabel, median, pricePerSqft, type ListingItem, type SearchResponse} from '@/lib/search/criteria';

const rm = (n: number) => `RM ${Math.round(n).toLocaleString('en-MY')}`;
const safeUrl = (u: string) => (/^https:\/\//.test(u) ? u : undefined);

export function SearchResults() {
  const params = useSearchParams();
  const query = Object.fromEntries(params.entries());
  const [sort, setSort] = useState<'price' | 'price_desc' | 'psf' | 'size'>('price');
  const [area, setArea] = useState('');
  const q = useQuery({
    queryKey: ['live-search', query],
    queryFn: () => apiFetch<SearchResponse>('/api/v1/search?' + new URLSearchParams(query).toString()),
    enabled: !!params.get('city'),
    retry: false,
    staleTime: 5 * 60_000,
  });
  const buy = params.get('deal') === 'buy';
  const all = useMemo(() => q.data?.items ?? [], [q.data]);
  const districts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const x of all) {
      const d = x.area.split(',').map(s => s.trim()).filter(Boolean).at(-2) ?? x.area.split(',')[0]?.trim();
      if (d) counts.set(d, (counts.get(d) ?? 0) + 1);
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10);
  }, [all]);
  const items = useMemo(() => {
    const list = area ? all.filter(x => x.area.includes(area)) : [...all];
    const by: Record<typeof sort, (a: ListingItem, b: ListingItem) => number> = {
      price: (a, b) => a.price - b.price,
      price_desc: (a, b) => b.price - a.price,
      psf: (a, b) => (pricePerSqft(a) ?? 1e9) - (pricePerSqft(b) ?? 1e9),
      size: (a, b) => (b.size_sqft ?? 0) - (a.size_sqft ?? 0),
    };
    return list.sort(by[sort]);
  }, [all, area, sort]);
  const prices = items.map(x => x.price);
  const psfs = items.map(pricePerSqft).filter((v): v is number => v != null);
  const med = median(prices);

  return <main className="public-content">
    <div className="page-title">
      <div>
        <h1>{cityLabel(params.get('city'))}{buy ? '买房' : '租房'}</h1>
        <p>{[params.get('min_price') && `${rm(+params.get('min_price')!)} 起`, params.get('max_price') && `最高 ${rm(+params.get('max_price')!)}`, params.get('bedrooms') && `${params.get('bedrooms')} 房及以上`, params.get('keyword')].filter(Boolean).join(' · ') || '预算不限 · 房型不限'}</p>
      </div>
      <Badge tone="blue">各网站实时数据</Badge>
    </div>
    {q.isError && <ConnectionState resource="实时搜索接口"/>}
    <div className="stats-grid">
      <Card><span className="stat-label">符合条件</span><div className="stat-value">{q.data ? items.length : '—'}</div><div className="stat-foot">{q.data ? `来自 ${new Set(items.map(x => x.source)).size} 个网站` : '等待结果'}</div></Card>
      <Card><span className="stat-label">最低价</span><div className="stat-value">{prices.length ? rm(Math.min(...prices)) : '—'}</div><div className="stat-foot">{buy ? '叫价' : '每月'}</div></Card>
      <Card><span className="stat-label">中位价</span><div className="stat-value">{med != null ? rm(med) : '—'}</div><div className="stat-foot">一半房源比这个便宜</div></Card>
      <Card><span className="stat-label">平均每平方尺</span><div className="stat-value">{psfs.length ? `RM ${(psfs.reduce((a, b) => a + b, 0) / psfs.length).toFixed(buy ? 0 : 2)}` : '—'}</div><div className="stat-foot">{psfs.length} 套标了面积</div></Card>
    </div>
    <div className="results-layout">
      <section className="results-list">
        <div className="results-toolbar">
          <div className="chip-row">
            <button className={`chip ${area ? '' : 'chip-on'}`} onClick={() => setArea('')}>全部</button>
            {districts.map(([d, n]) => <button key={d} className={`chip ${area === d ? 'chip-on' : ''}`} onClick={() => setArea(area === d ? '' : d)}>{d} <i>{n}</i></button>)}
          </div>
          <select aria-label="排序" value={sort} onChange={e => setSort(e.target.value as typeof sort)}>
            <option value="price">价格从低到高</option><option value="price_desc">价格从高到低</option>
            <option value="psf">每平方尺最便宜</option><option value="size">面积最大</option>
          </select>
        </div>
        {items.length ? items.map(s => {
          const psf = pricePerSqft(s);
          return <Card key={s.url} className="stay-card">
            <div className="stay-image"><span>{s.source}</span></div>
            <div className="stay-info">
              <div className="badge-row">{s.features.map(f => <Badge key={f} tone="green">{featureLabel(f)}</Badge>)}<Badge>{s.source}</Badge></div>
              <h3>{s.name}</h3>
              {s.area && s.area !== s.name && <p><MapPin size={13}/> {s.area}</p>}
              <small className="spec-row">
                {s.bedrooms && <span><BedDouble size={13}/> {s.bedrooms} 房</span>}
                {s.bathrooms && <span><Bath size={13}/> {s.bathrooms} 卫</span>}
                {s.size_sqft && <span><Maximize2 size={13}/> {Math.round(s.size_sqft).toLocaleString('en-MY')} 平方尺</span>}
              </small>
              <div className="stay-price">{rm(s.price)}{buy ? '' : ' / 月'}{psf ? <span className="psf"> · 每平方尺 RM {psf.toFixed(buy ? 0 : 2)}</span> : null}</div>
              {s.listed && <small>{listedLabel(s.listed)}</small>}
              {safeUrl(s.url) && <a className="source-link" href={safeUrl(s.url)} target="_blank" rel="noreferrer">打开原帖 ↗</a>}
            </div>
          </Card>;
        }) : <EmptyState title={q.isLoading ? '正在读取各房产网站…' : q.isError ? '搜索服务暂不可用' : '没有符合条件的房源'} detail={q.isLoading ? '所有网站同时读取，最多约 45 秒。10 分钟内重复搜索会秒出。' : q.isError ? '请检查后端是否在运行，以及是否设置了 Firecrawl 密钥。' : '试试放宽预算、减少卧室数，或去掉区域关键词。'}/>}
      </section>
      <Card className="map-panel">
        <div className="card-heading"><b>各网站情况</b><span>本次搜索</span></div>
        <table className="data-table">
          <thead><tr><th>网站</th><th>符合</th><th></th></tr></thead>
          <tbody>{(q.data?.sources ?? []).map(src => <tr key={src.site}>
            <td><b>{src.site}</b><br/><small style={{color: '#8d99aa'}}>{src.scraped ? (src.server_filters ? `网站端筛选：${src.server_filters}` : '读取后筛选') : '需要登录，只给链接'}</small></td>
            <td>{!src.scraped ? <Badge>链接</Badge> : src.error ? <Badge tone="red">没读到</Badge> : <Badge tone="green">{`${src.read} 套里 ${src.matched} 套`}</Badge>}</td>
            <td><a className="source-link" href={src.url} target="_blank" rel="noreferrer">打开 ↗</a></td>
          </tr>)}</tbody>
        </table>
        {!q.data && <div className="empty"><strong>{q.isLoading ? '搜索中…' : '还没有搜索'}</strong></div>}
      </Card>
    </div>
  </main>;
}
