'use client';
import dynamic from 'next/dynamic';
import {useMemo, useState} from 'react';
import {BedDouble, Check, ImageOff, List, Map as MapIcon, Star, Train} from 'lucide-react';
import type {HomeItem} from '@/lib/homes/types';
import {safeUrl} from '@/lib/homes/types';
import {useStayTitles} from '@/lib/stays/extra';
import {stayTitleZh} from '@/lib/stays/zh';

const ListingMap = dynamic(() => import('./listing-map'), {ssr: false, loading: () => <div className="vw-map-loading">地图加载中…</div>});

type Sort = 'price' | 'value' | 'rating' | 'distance';
const SORTS: [Sort, string][] = [['price', '每晚最便宜'], ['value', '性价比'], ['rating', '评分最高'], ['distance', '离地铁最近']];
const BANDS: [string, number, number][] = [['不限', 0, Infinity], ['RM150 以内', 0, 150], ['RM150–250', 150, 250], ['RM250–400', 250, 400], ['RM400 以上', 400, Infinity]];
const PLATFORM: Record<string, string> = {booking: 'Booking', airbnb: 'Airbnb', agoda: 'Agoda'};

export function ratingWord(r: number): string {
  return r >= 9 ? '超赞' : r >= 8.5 ? '很棒' : r >= 8 ? '很好' : r >= 7 ? '不错' : '一般';
}

/** Short-stay answers the way booking sites lay them out: filter chips, sort, cards with total price, and a price-pin map. */
export function StayResults({items, nights}: {items: HomeItem[]; nights: number | null}) {
  const [sort, setSort] = useState<Sort>('price');
  const titles = useStayTitles(items.map(i => i.name));
  const [band, setBand] = useState(0);
  const [nearRail, setNearRail] = useState(false);
  const [freeCancel, setFreeCancel] = useState(false);
  const [good, setGood] = useState(false);
  const [active, setActive] = useState<string | null>(null);
  const [showMap, setShowMap] = useState(false);

  const shown = useMemo(() => {
    const [, lo, hi] = BANDS[band];
    const list = items.filter(i => {
      const p = i.per_night ?? 0;
      if (p < lo || p > hi) return false;
      if (nearRail && !((i.station_m ?? 99999) <= 800)) return false;
      if (freeCancel && !i.free_cancellation) return false;
      if (good && !((i.rating ?? 0) >= 8)) return false;
      return true;
    });
    const by: Record<Sort, (a: HomeItem, b: HomeItem) => number> = {
      price: (a, b) => (a.per_night ?? 1e9) - (b.per_night ?? 1e9),
      value: (a, b) => (b.rating ?? 0) / (b.per_night ?? 1e9) - (a.rating ?? 0) / (a.per_night ?? 1e9),
      rating: (a, b) => (b.rating ?? 0) - (a.rating ?? 0) || (b.reviews ?? 0) - (a.reviews ?? 0),
      distance: (a, b) => (a.station_m ?? 1e9) - (b.station_m ?? 1e9),
    };
    return [...list].sort(by[sort]);
  }, [items, sort, band, nearRail, freeCancel, good]);
  const pins = shown.map(i => ({...i, price: i.per_night != null ? Math.round(i.per_night) : undefined}));
  const open = (i: HomeItem) => { const u = safeUrl(i.url); if (u) window.open(u, '_blank', 'noopener'); };

  if (!items.length) return null;
  return <div className="st-wrap">
    <div className="st-filters">
      <button type="button" className={nearRail ? 'on' : ''} onClick={() => setNearRail(!nearRail)}><Train size={13}/> 地铁 800 米内</button>
      <button type="button" className={freeCancel ? 'on' : ''} onClick={() => setFreeCancel(!freeCancel)}><Check size={13}/> 免费取消</button>
      <button type="button" className={good ? 'on' : ''} onClick={() => setGood(!good)}><Star size={13}/> 评分 8 分以上</button>
      <span className="st-sep"/>
      {BANDS.map(([label], n) => <button type="button" key={label} className={band === n ? 'on' : ''} onClick={() => setBand(n)}>{label}</button>)}
    </div>
    <div className="st-head">
      <b>找到 {shown.length} 套整套房源</b>
      <span>价格是平台显示的房价{nights ? `，${nights} 晚总价另列` : ''}；外国人另付旅游税 RM10/晚</span>
      <label>排序 <select value={sort} onChange={e => setSort(e.target.value as Sort)}>{SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
    </div>
    <div className={`vw-split ${showMap ? 'show-map' : ''}`}>
      <div className="vw-results">
        <div className="vw-grid">
          {shown.map(i => <StayCard key={i.url} item={i} zh={titles.zh[i.name]} active={active === i.url} onHover={() => setActive(i.url)} onOpen={() => open(i)}/>)}
        </div>
        {!shown.length && <p className="stays-hint">没有符合这些筛选的房源，去掉一两个条件试试。</p>}
      </div>
      <aside className="vw-side-map"><div className="vw-side-inner">
        <ListingMap items={pins} activeUrl={active} saved={() => false} fitKey={`${items.length}-${band}-${nearRail}-${freeCancel}-${good}`}
          onSelect={i => { setActive(i.url); document.getElementById(`st-${i.url}`)?.scrollIntoView({behavior: 'smooth', block: 'nearest'}); }}/>
      </div></aside>
    </div>
    <button type="button" className="vw-switch" onClick={() => setShowMap(!showMap)}>
      {showMap ? <><List size={16}/> 看列表</> : <><MapIcon size={16}/> 看地图</>}
    </button>
  </div>;
}

function StayCard({item, zh, active, onHover, onOpen}: {item: HomeItem; zh?: string; active: boolean; onHover: () => void; onOpen: () => void}) {
  const photo = safeUrl(item.photos?.[0] ?? item.photo);
  const fee = item.extra_fees?.local_fee ?? 0;
  return <article id={`st-${item.url}`} className={`vw-card st-card ${active ? 'active' : ''}`} onMouseEnter={onHover}>
    <div className="vw-photo-wrap" onClick={onOpen}>
      {photo ? <img className="st-photo" src={photo} alt="" loading="lazy" referrerPolicy="no-referrer"/> : <div className="st-photo none"><ImageOff size={20}/></div>}
      <span className="vw-source">{PLATFORM[item.source] ?? item.source}</span>
      {item.price_pct_30d != null && item.price_pct_30d <= 20 && <span className="st-low">近 30 天低价</span>}
    </div>
    <div className="vw-card-body">
      <div className="st-top">
        <h3 onClick={onOpen}>{zh || stayTitleZh(item)}</h3>
        <small className="st-orig" title={item.name}>原标题：{item.name}</small>
        {item.rating != null && <span className="st-rating"><b>{item.rating.toFixed(1)}</b><small>{ratingWord(item.rating)}{item.reviews ? ` · ${item.reviews} 条` : ''}</small></span>}
      </div>
      <div className="vw-specs">
        {item.bedrooms != null && <span><BedDouble size={13}/> {item.bedrooms} 房{item.beds ? ` ${item.beds} 床` : ''}{item.bathrooms ? ` ${item.bathrooms} 卫` : ''}</span>}
        {item.size_sqm != null && <span>{Math.round(item.size_sqm)} 平方米</span>}
      </div>
      {item.station ? <div className={`vw-walk ${(item.station_m ?? 9999) <= 500 ? 'near' : ''}`}><Train size={14}/> <b>步行 {item.walk_min} 分钟</b><span>{item.station}{item.station_line ? ` · ${item.station_line}` : ''}</span></div>
        : <div className="vw-walk none"><Train size={14}/> 附近 3 公里内没有地铁站</div>}
      <div className="st-perks">
        {item.free_cancellation && <span className="ok">✓ 免费取消</span>}
        {item.no_prepayment && <span className="ok">✓ 无需预付</span>}
        {fee > 0 && <span className="warn">{item.extra_fees!.local_fee_name} RM{fee}/晚</span>}
        {item.also_on?.length ? <span>{item.also_on.map(p => PLATFORM[p] ?? p).join('、')} 也有</span> : null}
      </div>
      <div className="st-price">
        <div><b>RM {item.per_night != null ? Math.round(item.per_night).toLocaleString('en-MY') : '—'}</b><span> / 晚</span></div>
        {item.total != null && item.nights ? <small>{item.nights} 晚共 RM {Math.round(item.total).toLocaleString('en-MY')}</small> : null}
        <button type="button" className="btn" onClick={onOpen}>去 {PLATFORM[item.source] ?? item.source} 订</button>
      </div>
    </div>
  </article>;
}
