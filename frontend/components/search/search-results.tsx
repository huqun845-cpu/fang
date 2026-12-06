'use client';
import {useMemo, useState} from 'react';
import {useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {BedDouble, Bath, Maximize2, MapPin} from 'lucide-react';
import {apiFetch} from '@/lib/api/client';
import {ConnectionState} from '@/components/data/connection-state';
import {Card, EmptyState, Badge} from '@/components/ui/primitives';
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
        <h1>{buy ? 'Homes for sale' : 'Homes for rent'} in {cityLabel(params.get('city'))}</h1>
        <p>{[params.get('min_price') && `from ${rm(+params.get('min_price')!)}`, params.get('max_price') && `up to ${rm(+params.get('max_price')!)}`, params.get('bedrooms') && `${params.get('bedrooms')}+ bedrooms`, params.get('keyword')].filter(Boolean).join(' · ') || 'Any budget · any layout'}</p>
      </div>
      <Badge tone="blue">LIVE FROM PORTALS</Badge>
    </div>
    {q.isError && <ConnectionState resource="live search API"/>}
    <div className="stats-grid">
      <Card><span className="stat-label">Matching listings</span><div className="stat-value">{q.data ? items.length : '—'}</div><div className="stat-foot">{q.data ? `from ${new Set(items.map(x => x.source)).size} portals` : 'Waiting for results'}</div></Card>
      <Card><span className="stat-label">Lowest price</span><div className="stat-value">{prices.length ? rm(Math.min(...prices)) : '—'}</div><div className="stat-foot">{buy ? 'Asking price' : 'Per month'}</div></Card>
      <Card><span className="stat-label">Median price</span><div className="stat-value">{med != null ? rm(med) : '—'}</div><div className="stat-foot">Half the listings are below this</div></Card>
      <Card><span className="stat-label">Average per sq ft</span><div className="stat-value">{psfs.length ? `RM ${(psfs.reduce((a, b) => a + b, 0) / psfs.length).toFixed(buy ? 0 : 2)}` : '—'}</div><div className="stat-foot">{psfs.length} listings show floor area</div></Card>
    </div>
    <div className="results-layout">
      <section className="results-list">
        <div className="results-toolbar">
          <div className="chip-row">
            <button className={`chip ${area ? '' : 'chip-on'}`} onClick={() => setArea('')}>All</button>
            {districts.map(([d, n]) => <button key={d} className={`chip ${area === d ? 'chip-on' : ''}`} onClick={() => setArea(area === d ? '' : d)}>{d} <i>{n}</i></button>)}
          </div>
          <select aria-label="Sort" value={sort} onChange={e => setSort(e.target.value as typeof sort)}>
            <option value="price">Price: low to high</option><option value="price_desc">Price: high to low</option>
            <option value="psf">Lowest price per sq ft</option><option value="size">Largest floor area</option>
          </select>
        </div>
        {items.length ? items.map(s => {
          const psf = pricePerSqft(s);
          return <Card key={s.url} className="stay-card">
            <div className="stay-image"><span>{s.source}</span></div>
            <div className="stay-info">
              <div className="badge-row">{s.features.map(f => <Badge key={f} tone="green">{f}</Badge>)}<Badge>{s.source}</Badge></div>
              <h3>{s.name}</h3>
              {s.area && s.area !== s.name && <p><MapPin size={13}/> {s.area}</p>}
              <small className="spec-row">
                {s.bedrooms && <span><BedDouble size={13}/> {s.bedrooms} bed</span>}
                {s.bathrooms && <span><Bath size={13}/> {s.bathrooms} bath</span>}
                {s.size_sqft && <span><Maximize2 size={13}/> {Math.round(s.size_sqft).toLocaleString('en-MY')} sq ft</span>}
              </small>
              <div className="stay-price">{rm(s.price)}{buy ? '' : ' / month'}{psf ? <span className="psf"> · RM {psf.toFixed(buy ? 0 : 2)} psf</span> : null}</div>
              {s.listed && <small>{s.listed}</small>}
              {safeUrl(s.url) && <a className="source-link" href={safeUrl(s.url)} target="_blank" rel="noreferrer">Open original listing ↗</a>}
            </div>
          </Card>;
        }) : <EmptyState title={q.isLoading ? 'Reading the property portals…' : q.isError ? 'Search service unavailable' : 'No matching listings'} detail={q.isLoading ? 'All sites are read at the same time, at most about 45 seconds. Repeat searches are instant for 10 minutes.' : q.isError ? 'Check that the backend is running and FIRECRAWL_API_KEY is set.' : 'Try a wider budget, fewer bedrooms or no area keyword.'}/>}
      </section>
      <Card className="map-panel">
        <div className="card-heading"><b>Source status</b><span>This search</span></div>
        <table className="data-table">
          <thead><tr><th>Portal</th><th>Matched</th><th></th></tr></thead>
          <tbody>{(q.data?.sources ?? []).map(src => <tr key={src.site}>
            <td><b>{src.site}</b><br/><small style={{color: '#8d99aa'}}>{src.scraped ? (src.server_filters ? `Filtered by ${src.server_filters}` : 'Filtered after reading') : 'Login required, link only'}</small></td>
            <td>{!src.scraped ? <Badge>link</Badge> : src.error ? <Badge tone="red">not read</Badge> : <Badge tone="green">{`${src.matched} of ${src.read}`}</Badge>}</td>
            <td><a className="source-link" href={src.url} target="_blank" rel="noreferrer">Open ↗</a></td>
          </tr>)}</tbody>
        </table>
        {!q.data && <div className="empty"><strong>{q.isLoading ? 'Searching…' : 'No search yet'}</strong></div>}
      </Card>
    </div>
  </main>;
}
