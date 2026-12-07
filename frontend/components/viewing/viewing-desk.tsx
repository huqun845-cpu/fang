'use client';
import {useEffect, useMemo, useState} from 'react';
import dynamic from 'next/dynamic';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {
  BedDouble, Car, ChevronLeft, ChevronRight, ClipboardCopy, ExternalLink, Footprints, Heart, ImageOff,
  Bell, Images, List, Map as MapIcon, MapPin, MessageCircle, Navigation, Phone, Route, Ruler, Search, Sofa,
  SlidersHorizontal, Sparkles, Star, Train, Video, View, X,
} from 'lucide-react';
import {AlertsCard, CollectionCard} from '@/components/homes/ask-box';
import {StayResults} from './stay-results';
import {useFeatures} from '@/lib/features';
import {apiFetch} from '@/lib/api/client';
import {Badge, Card, EmptyState} from '@/components/ui/primitives';
import {featureLabel, furnishingLabel} from '@/lib/i18n';
import {CITY_OPTIONS} from '@/lib/search/criteria';
import {EXAMPLES, STAY_EXAMPLES, safeUrl, type AskResult, type HomeItem, type HomeVideo} from '@/lib/homes/types';
import {
  CRITERIA_LABEL, QUESTIONS, STATUS_LABEL, inquiryMessage, legDistances, mapsDirections, mapsEmbed, matchScore,
  moveInCost, routeOrder, suggestedQuestions, waLink, wazeLink, type Criteria, type FavStatus, type Favorite,
} from '@/lib/viewing';

const ListingMap = dynamic(() => import('./listing-map'), {ssr: false, loading: () => <div className="vw-leaflet vw-map-loading">地图加载中…</div>});

type Deal = 'rent' | 'buy';
type Tab = 'list' | 'route' | 'map' | 'ask' | 'alerts';
const TABS: [Tab, string, typeof Search][] = [
  ['list', '找房', Search], ['route', '收藏与路线', Route], ['map', '地图导航', MapIcon],
  ['ask', 'WhatsApp 问询', MessageCircle], ['alerts', '提醒与采集', Bell],
];
const STATION_STEPS = [300, 500, 800, 1000, 5000];
const rm = (n?: number | null) => (n == null ? '—' : `RM ${Math.round(n).toLocaleString('en-MY')}`);
const km = (m: number) => (m < 1000 ? `${m} 米` : `${(m / 1000).toFixed(1)} 公里`);

interface Chat {item: HomeItem; text: string}

export function ViewingDesk() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<Tab>('list');
  const [city, setCity] = useState('kl');
  const [deal, setDeal] = useState<Deal>('rent');
  const [bedrooms, setBedrooms] = useState('');
  const [maxPrice, setMaxPrice] = useState('');
  const [station, setStation] = useState(800);
  const [photos, setPhotos] = useState(true);
  const [videos, setVideos] = useState(false);
  const [furnished, setFurnished] = useState(false);
  const [keyword, setKeyword] = useState('');
  const [sort, setSort] = useState('distance');
  const [detail, setDetail] = useState<HomeItem | null>(null);
  const [mapItem, setMapItem] = useState<HomeItem | null>(null);
  const [chat, setChat] = useState<Chat | null>(null);
  const [text, setText] = useState('');
  const [askQ, setAskQ] = useState('');
  const [focus, setFocus] = useState<HomeItem | null>(null);
  const [mobileMap, setMobileMap] = useState(false);
  const [moreFilters, setMoreFilters] = useState(false);
  const [drop, setDrop] = useState<string[]>([]);
  const [modeChoice, setMode] = useState<'rent' | 'stay'>('rent');
  const {rent: rentOn} = useFeatures();  // monthly rent can be hidden from the settings page
  const mode = rentOn ? modeChoice : 'stay';
  const [stayIn, setStayIn] = useState(() => isoDay(1));
  const [stayOut, setStayOut] = useState(() => isoDay(3));
  const [stayBeds, setStayBeds] = useState('2');

  const params = new URLSearchParams({city, deal, sort, limit: '60'});
  if (bedrooms) params.set('bedrooms', bedrooms);
  if (maxPrice.replace(/\D/g, '')) params.set('max_price', maxPrice.replace(/\D/g, ''));
  if (station < 5000) params.set('max_station_m', String(station));
  if (photos) params.set('photos', 'true');
  if (videos) params.set('videos', 'true');
  if (furnished) params.set('furnished', 'true');
  if (keyword.trim()) params.set('q', keyword.trim());
  const listings = useQuery({
    queryKey: ['viewing-listings', params.toString()], enabled: rentOn,
    queryFn: () => apiFetch<{total: number; items: HomeItem[]}>(`/api/v1/homes/listings?${params}`),
  });
  const answer = useQuery({
    queryKey: ['ask', askQ, drop], enabled: !!askQ,
    queryFn: () => {
      const ps = new URLSearchParams({q: askQ, limit: '60'});
      drop.forEach(d => ps.append('drop', d));
      return apiFetch<AskResult>(`/api/v1/ask?${ps}`);
    },
  });
  const stayJob = useMutation({
    mutationFn: (d: {check_in: string; check_out: string; bedrooms: number[]}) => apiFetch<{id: string}>('/api/v1/stays/jobs', {
      method: 'POST', body: JSON.stringify({area: 'kuala-lumpur', check_in: d.check_in, check_outs: [d.check_out], bedrooms: d.bedrooms, max_calls: 60, agoda_max_pages: 5}),
    }),
  });
  const runningId = answer.data?.stay_dates?.running_job ?? stayJob.data?.id ?? null;
  const jobState = useQuery({
    queryKey: ['stay-job', runningId], enabled: !!runningId && !answer.data?.stay_dates?.have,
    queryFn: () => apiFetch<{status: string; progress: {calls: number; max_calls: number}; total: number; error: string}>(`/api/v1/stays/jobs/${runningId}`),
    refetchInterval: q => (q.state.data?.status === 'running' || !q.state.data ? 4000 : false),
  });
  useEffect(() => {
    if (jobState.data && jobState.data.status !== 'running') qc.invalidateQueries({queryKey: ['ask']});
  }, [jobState.data?.status, qc]);
  const watch = useMutation({
    mutationFn: () => apiFetch('/api/v1/homes/watches', {method: 'POST', body: JSON.stringify({q: askQ})}),
    onSuccess: () => qc.invalidateQueries({queryKey: ['home-alerts']}),
  });
  const ask = (value: string) => { const v = value.trim(); setText(v); setAskQ(v); setDrop([]); setTab('list'); watch.reset(); stayJob.reset(); };
  // Switching between monthly and nightly starts clean: the other mode's question, tags and results go.
  const switchMode = (m: 'rent' | 'stay') => { if (m === mode) return; setMode(m); setAskQ(''); setText(''); setDrop([]); stayJob.reset(); watch.reset(); };
  const askStay = () => {
    const [, m1, d1] = stayIn.split('-').map(Number), [, m2, d2] = stayOut.split('-').map(Number);
    ask(`${text.replace(/日租|\d{1,2}月\d{1,2}号到\d{1,2}月\d{1,2}号|\d房/g, '').trim() || '吉隆坡'} 日租 ${stayBeds}房 ${m1}月${d1}号到${m2}月${d2}号`);
  };
  const r = askQ ? answer.data : undefined;
  const shownDeal: Deal = r && r.parsed.deal !== 'stay' ? r.parsed.deal : deal;
  const favs = useQuery({queryKey: ['favorites'], queryFn: () => apiFetch<Favorite[]>('/api/v1/homes/favorites')});
  const favByUrl = useMemo(() => new Map((favs.data ?? []).map(f => [f.listing?.url ?? f.key, f])), [favs.data]);
  const isFav = (item: HomeItem) => (item.key && (favs.data ?? []).some(f => f.key === item.key)) || favByUrl.has(item.url);

  const refresh = () => qc.invalidateQueries({queryKey: ['favorites']});
  const add = useMutation({mutationFn: (url: string) => apiFetch('/api/v1/homes/favorites', {method: 'POST', body: JSON.stringify({url})}), onSuccess: refresh});
  const remove = useMutation({mutationFn: (id: number) => apiFetch(`/api/v1/homes/favorites/${id}`, {method: 'DELETE'}), onSuccess: refresh});
  const update = useMutation({
    mutationFn: ({id, ...body}: {id: number; status?: FavStatus; note?: string; score?: number}) =>
      apiFetch(`/api/v1/homes/favorites/${id}`, {method: 'PATCH', body: JSON.stringify(body)}),
    onSuccess: refresh,
  });
  const toggleFav = (item: HomeItem) => {
    const f = (favs.data ?? []).find(x => x.key === item.key || x.listing?.url === item.url);
    if (f) remove.mutate(f.id); else add.mutate(item.url);
  };
  const openChat = (item: HomeItem, ids?: string[]) => setChat({item, text: inquiryMessage(item, ids ?? suggestedQuestions(item), shownDeal)});
  const showMap = (item: HomeItem) => { setMapItem(item); setTab('map'); setDetail(null); };

  const savedCount = favs.data?.length ?? 0;
  const stayItems = useMemo(() => (r && r.parsed.deal === 'stay' ? r.items.map(i => ({...i, price: i.per_night != null ? Math.round(i.per_night) : undefined})) : []), [r]);
  // Monthly listings only belong to the rent mode; a short-stay question shows its own results.
  const shown = askQ ? (r && r.parsed.deal !== 'stay' ? r.items : []) : mode === 'rent' ? (listings.data?.items ?? []) : [];
  const shownCount = askQ ? (r?.total ?? 0) : (listings.data?.total ?? 0);
  const nearCount = shown.filter(i => i.station_m != null && i.station_m <= 800).length;
  const current = focus && shown.some(i => i.url === focus.url) ? focus : shown[0] ?? null;
  const cardProps = (item: HomeItem, d: Deal) => ({
    item, deal: d, saved: !!isFav(item), active: current?.url === item.url,
    onSave: () => toggleFav(item), onOpen: () => setDetail(item), onChat: () => openChat(item),
    onFocus: () => setFocus(item), onMap: () => { setFocus(item); setMobileMap(true); setTimeout(() => document.querySelector('.vw-split')?.scrollIntoView({behavior: 'smooth', block: 'start'}), 50); },
  });
  return <main className="public-content stays-page vw-page">
    <section className="vw-hero">
      <div className="vw-hero-text">
        <span className="vw-eyebrow"><Sparkles size={13}/> 地铁房 · 实拍看房 · WhatsApp 问房东</span>
        <h1>一句话找房，顺路看房</h1>
        <p>用中文说出你要的房子，马上从已采集的房源里挑出来；收藏后自动排看房路线、生成问房东的话术。</p>
      </div>
      {rentOn && <div className="vw-mode" role="group" aria-label="租房方式">
        <button type="button" className={mode === 'rent' ? 'on' : ''} onClick={() => switchMode('rent')}>长租</button>
        <button type="button" className={mode === 'stay' ? 'on' : ''} onClick={() => switchMode('stay')}>日租 · 选日期</button>
      </div>}
      <form className="vw-search" onSubmit={e => { e.preventDefault(); if (mode === 'stay') askStay(); else ask(text); }}>
        <Search size={18} className="vw-search-icon"/>
        <input aria-label="问题" value={text} onChange={e => setText(e.target.value)} placeholder={mode === 'stay' ? '区域或要求，比如：孟沙 近地铁 每晚300以内' : '比如：吉隆坡两房2500以内近地铁'}/>
        <button className="btn" type="submit">找房</button>
      </form>
      {mode === 'stay' && <div className="vw-stay-bar">
        <label className="seg"><small>入住</small><input type="date" value={stayIn} min={isoDay(0)} onChange={e => { setStayIn(e.target.value); if (e.target.value >= stayOut) setStayOut(addDays(e.target.value, 1)); }}/><em>{weekday(stayIn)}</em></label>
        <span className="vw-nights">{nights(stayIn, stayOut)} 晚</span>
        <label className="seg"><small>退房</small><input type="date" value={stayOut} min={addDays(stayIn, 1)} max={addDays(stayIn, 30)} onChange={e => setStayOut(e.target.value)}/><em>{weekday(stayOut)}</em></label>
        <label className="seg"><small>整套</small><select value={stayBeds} onChange={e => setStayBeds(e.target.value)}>{[1, 2, 3, 4].map(n => <option key={n} value={n}>{n} 房 · 约 {n * 2} 人</option>)}</select></label>
        <div className="vw-quick-dates">
          {quickDates().map(([label, a, b]) => <button type="button" key={label} className={stayIn === a && stayOut === b ? 'on' : ''} onClick={() => { setStayIn(a); setStayOut(b); }}>{label}</button>)}
        </div>
      </div>}
      <div className="vw-examples">
        {(rentOn ? EXAMPLES : STAY_EXAMPLES).map(x => <button type="button" key={x} onClick={() => ask(x)}>{x}</button>)}
      </div>
      {rentOn && <div className="vw-stats">
        <div><b>{shownCount.toLocaleString('en-MY')}</b><span>{askQ ? '符合这句话' : '符合筛选'}</span></div>
        <div><b>{nearCount}</b><span>步行 10 分钟内</span></div>
        <div><b>{savedCount}</b><span>已收藏</span></div>
      </div>}
    </section>

    <nav className="vw-tabs" aria-label="看房步骤">
      {TABS.map(([key, label, Icon]) => <button key={key} className={`vw-tab ${tab === key ? 'on' : ''}`} onClick={() => setTab(key)}>
        <Icon size={15}/><span>{label}</span>{key === 'route' && savedCount ? <i>{savedCount}</i> : null}
      </button>)}
    </nav>

    {tab === 'list' && <>
      {askQ ? <div className="vw-answer">
        {answer.isFetching && <p className="stays-hint">查询中…</p>}
        {answer.error && <p className="stays-error">{(answer.error as Error).message}</p>}
        {r && <>
          <div className="vw-answer-top"><Badge tone="blue">理解为</Badge>
            {(r.tags ?? []).map(t => <span key={t.key} className={`vw-tag ${t.soft ? 'soft' : ''}`}>{t.label}<button type="button" aria-label={`去掉 ${t.label}`} onClick={() => setDrop([...drop, t.key])}><X size={11}/></button></span>)}
            {!r.tags?.length && <b>{r.understood}</b>}
            {drop.length > 0 && <button type="button" className="vw-tag-reset" onClick={() => setDrop([])}>恢复全部条件</button>}
            <span className="stays-hint">· {r.took_ms} 毫秒</span></div>
          <p className="vw-answer-text">{r.answer}</p>
          {r.stay_dates && !r.stay_dates.have && <div className="vw-stay-job">
            {runningId && jobState.data?.status !== 'failed'
              ? <span><b>正在实时查价</b>：Booking、Airbnb、Agoda，已查 {jobState.data?.progress.calls ?? 0}/{jobState.data?.progress.max_calls ?? 60} 次，完成后自动显示结果。</span>
              : <>
                <button type="button" className="btn" disabled={stayJob.isPending} onClick={() => stayJob.mutate({check_in: r.stay_dates!.check_in, check_out: r.stay_dates!.check_out, bedrooms: r.parsed.bedrooms ? [Math.min(r.parsed.bedrooms, 4)] : [2, 3]})}>
                  {stayJob.isPending ? '启动中…' : '实时查价'}</button>
                <span className="stays-hint">会查 Booking、Airbnb、Agoda 这几晚的整套房价格，几分钟出结果。每次约用 300 个 Firecrawl 额度（官方接口，自建版不支持），所以只在你点的时候查。</span>
              </>}
            {(stayJob.error || jobState.data?.error) && <span className="stays-error">{(stayJob.error as Error)?.message || jobState.data?.error}</span>}
          </div>}
          <div className="vw-answer-actions">
            {r.parsed.deal !== 'stay' && <button className="btn btn-ghost" type="button" disabled={watch.isPending || watch.isSuccess} onClick={() => watch.mutate()}>
              <Bell size={14}/> {watch.isSuccess ? '已设提醒：有新房源或降价会推 Telegram' : '有新房源或降价时提醒我'}
            </button>}
            <button className="btn btn-ghost" type="button" onClick={() => { setAskQ(''); setText(''); }}><X size={14}/> 清除提问，改用筛选</button>
            {watch.error && <span className="stays-error">{(watch.error as Error).message}</span>}
          </div>
        </>}
      </div> : rentOn ? <div className="vw-toolbar">
        <div className="vw-pills" role="group" aria-label="房数">
          {['', '1', '2', '3', '4'].map(n => <button type="button" key={n} className={bedrooms === n ? 'on' : ''} onClick={() => setBedrooms(n)}>{n === '' ? '不限房数' : n === '4' ? '4 房+' : `${n} 房`}</button>)}
        </div>
        <div className="vw-pills" role="group" aria-label="离地铁">
          {STATION_STEPS.map(m => <button type="button" key={m} className={station === m ? 'on' : ''} onClick={() => setStation(m)}>{m >= 5000 ? '不限距离' : m < 1000 ? `${m} 米内` : '1 公里内'}</button>)}
        </div>
        <label className="vw-input"><span>RM</span><input inputMode="numeric" aria-label="最高价" placeholder="最高价" value={maxPrice} onChange={e => setMaxPrice(e.target.value)}/></label>
        <button type="button" className={`vw-toggle ${photos ? 'on' : ''}`} onClick={() => setPhotos(!photos)}><Images size={14}/> 有实拍图</button>
        <button type="button" className={`vw-toggle ${videos ? 'on' : ''}`} onClick={() => setVideos(!videos)}><Video size={14}/> 有视频</button>
        <button type="button" className={`vw-toggle ${furnished ? 'on' : ''}`} onClick={() => setFurnished(!furnished)}><Sofa size={14}/> 全家具</button>
        <button type="button" className={`vw-toggle ${moreFilters ? 'on' : ''}`} onClick={() => setMoreFilters(!moreFilters)}><SlidersHorizontal size={14}/> 更多</button>
        <select className="vw-sort" aria-label="排序" value={sort} onChange={e => setSort(e.target.value)}>
          <option value="distance">离地铁最近</option><option value="price">价格最低</option><option value="deal">捡漏优先</option><option value="newest">最新发布</option>
        </select>
        {moreFilters && <div className="vw-more">
          <div className="field"><label htmlFor="vc">城市</label>
            <select id="vc" value={city} onChange={e => setCity(e.target.value)}>{CITY_OPTIONS.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}</select></div>
          <div className="field"><label htmlFor="vd">租或买</label>
            <select id="vd" value={deal} onChange={e => setDeal(e.target.value as Deal)}><option value="rent">租房</option><option value="buy">买房</option></select></div>
          <div className="field"><label htmlFor="vk">区域、楼盘或车站</label>
            <input id="vk" placeholder="例如 Bangsar、KLCC、蕉赖" value={keyword} onChange={e => setKeyword(e.target.value)}/></div>
        </div>}
      </div> : null}

      {listings.error && !askQ && <p className="stays-error">{(listings.error as Error).message}</p>}
      {r && r.parsed.deal === 'stay' && <StayResults items={r.items} nights={r.stay_dates ? nights(r.stay_dates.check_in, r.stay_dates.check_out) : null}/>}
      {!rentOn && !askQ && <Card><EmptyState title="选好入住和退房日期，点“找房”" detail="会从最近一次日租采集里挑出这几晚的整套房；还没查过的日期可以一键实时查价。"/></Card>}
      {!rentOn && r && r.parsed.deal !== 'stay' && <Card><EmptyState title="月租暂时关闭了" detail="现在只显示日租。要看月租，到“设置 → 页面显示”里打开。"/></Card>}
      {rentOn && (!r || r.parsed.deal !== 'stay') && <div className={`vw-split ${mobileMap ? 'show-map' : ''}`}>
        <div className="vw-results">
          <div className="vw-results-head">
            <b>{askQ ? '为你找到' : '地铁周边房源'}</b>
            <span>{listings.isLoading && !askQ ? '加载中…' : `共 ${shownCount.toLocaleString('en-MY')} 套，显示 ${shown.length} 套`}</span>
          </div>
          <div className="vw-grid">
            {shown.map(item => <ListingCard key={item.url} {...cardProps(item, askQ && r ? r.parsed.deal as Deal : deal)}/>)}
          </div>
          {!askQ && listings.data && !listings.data.items.length && <Card><EmptyState title="没有符合条件的房源" detail="试试放宽离地铁距离、取消“有实拍图”，或提高预算。实拍图和地铁距离来自房源详情页，采集几轮后会越来越多。"/></Card>}
          {askQ && r && !r.items.length && <Card><EmptyState title="这句话没找到房源" detail="换个说法，或放宽预算和区域再试。"/></Card>}
        </div>
        <aside className="vw-side-map">
          <div className="vw-side-inner">
            <ListingMap items={shown} activeUrl={current?.url} saved={i => !!isFav(i)} fitKey={askQ || params.toString()}
              onSelect={i => { setFocus(i); document.getElementById(cardId(i))?.scrollIntoView({behavior: 'smooth', block: 'nearest'}); }}/>
            {current && <SideCard item={current} deal={askQ && r ? r.parsed.deal as Deal : deal} saved={!!isFav(current)}
              onSave={() => toggleFav(current)} onOpen={() => setDetail(current)} onChat={() => openChat(current)}/>}
          </div>
        </aside>
      </div>}
      {rentOn && shown.length > 0 && <button type="button" className="vw-switch" onClick={() => { setMobileMap(!mobileMap); setTimeout(() => document.querySelector('.vw-split')?.scrollIntoView({behavior: 'smooth', block: 'start'}), 50); }}>
        {mobileMap ? <><List size={16}/> 看列表</> : <><MapIcon size={16}/> 看地图</>}
      </button>}
    </>}

    {tab === 'alerts' && <div className="vw-two"><AlertsCard/><CollectionCard/></div>}

    {tab === 'route' && <RoutePanel favs={favs.data ?? []} deal={shownDeal} onUpdate={b => update.mutate(b)} onRemove={id => remove.mutate(id)}
      onOpen={setDetail} onChat={openChat} onMap={showMap} onGoList={() => setTab('list')}/>}

    {tab === 'map' && <MapPanel favs={favs.data ?? []} list={stayItems.length ? stayItems : shown.length ? shown : mode === 'rent' ? listings.data?.items ?? [] : []} item={mapItem} setItem={setMapItem} onOpen={setDetail} onChat={openChat}/>}

    {tab === 'ask' && <AskPanel favs={favs.data ?? []} deal={shownDeal} onChat={openChat} onGoList={() => setTab('list')}/>}

    {detail && <DetailDrawer item={detail} deal={shownDeal} saved={!!isFav(detail)} onClose={() => setDetail(null)}
      onSave={() => toggleFav(detail)} onChat={() => openChat(detail)} onMap={() => showMap(detail)}/>}

    <ChatWidget chat={chat} setChat={setChat}/>
  </main>;
}

function Gallery({photos, height}: {photos: string[]; height?: number}) {
  const [i, setI] = useState(0);
  const list = photos.map(p => safeUrl(p)).filter((p): p is string => !!p);
  if (!list.length) return <div className="stays-photo" style={height ? {aspectRatio: 'auto', height} : undefined}><ImageOff size={18}/><span>暂无实拍图</span></div>;
  return <div className="stays-photo" style={height ? {aspectRatio: 'auto', height} : undefined}>
    <img src={list[i % list.length]} alt="" loading="lazy" referrerPolicy="no-referrer"/>
    {list.length > 1 && <>
      <button type="button" aria-label="上一张" className="stays-nav left" onClick={e => { e.stopPropagation(); setI((i + list.length - 1) % list.length); }}><ChevronLeft size={16}/></button>
      <button type="button" aria-label="下一张" className="stays-nav right" onClick={e => { e.stopPropagation(); setI((i + 1) % list.length); }}><ChevronRight size={16}/></button>
      <span className="stays-count">{(i % list.length) + 1}/{list.length}</span>
    </>}
  </div>;
}

function Facts({item, deal}: {item: HomeItem; deal: Deal}) {
  return <>
    <div className="stay-price">{rm(item.price)}{deal === 'rent' ? ' / 月' : ''}{item.psf ? <span className="psf"> · 每平方尺 RM{item.psf}</span> : null}</div>
    <small className="spec-row">
      {item.bedrooms != null && <span><BedDouble size={13}/> {item.bedrooms} 房{item.bathrooms ? ` ${item.bathrooms} 卫` : ''}</span>}
      {item.size_sqft != null && <span>{Math.round(item.size_sqft)} 平方尺</span>}
      {item.station && <span className="vw-station"><Train size={13}/> {item.station_line} {item.station} · {item.station_m} 米 · 步行 {item.walk_min} 分钟</span>}
    </small>
  </>;
}

function Badges({item, compact}: {item: HomeItem; compact?: boolean}) {
  const feats = (item.features ?? []).filter(f => !/^auction|^estimate|below estimate|furnished/i.test(f) && !(compact && /near (rail|lrt|mrt)/i.test(f)));
  if (compact && !feats.length && !item.phone && !(item.below_building_pct ?? 0)) return null;
  return <div className="badge-row">
    {!compact && item.furnishing && <Badge>{furnishingLabel(item.furnishing)}</Badge>}
    {feats.slice(0, 3).map(f => <Badge key={f} tone="green">{featureLabel(f)}</Badge>)}
    {item.phone && <Badge tone="blue">有联系电话</Badge>}
    {(item.below_building_pct ?? 0) > 0 && <Badge tone="green">比同楼盘便宜 {item.below_building_pct}%</Badge>}
  </div>;
}

const WEEK = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
function weekday(d: string): string { const t = new Date(`${d}T00:00:00`); return isNaN(t.getTime()) ? '' : WEEK[t.getDay()]; }
/** 今晚、本周末、下周末、住一周 — the shortcuts booking sites offer next to the date picker. */
function quickDates(): [string, string, string][] {
  const today = isoDay(0);
  const dow = new Date(`${today}T00:00:00`).getDay();
  const fri = (5 - dow + 7) % 7;
  const thisFri = addDays(today, dow === 6 ? 0 : fri);
  return [['今晚', today, addDays(today, 1)], ['本周末', thisFri, addDays(thisFri, dow === 6 ? 1 : 2)],
    ['下周末', addDays(thisFri, 7), addDays(thisFri, 9)], ['住一周', today, addDays(today, 7)]];
}
function isoDay(offset: number): string {
  const d = new Date(Date.now() + 8 * 3600_000);  // Malaysia time
  d.setUTCDate(d.getUTCDate() + offset);
  return d.toISOString().slice(0, 10);
}
function addDays(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
function nights(a: string, b: string): number {
  return Math.max(0, Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86_400_000));
}

function cardId(item: HomeItem): string {
  let h = 0;
  for (const c of item.url) h = (h * 31 + c.charCodeAt(0)) | 0;
  return `card-${(h >>> 0).toString(36)}`;
}

function walkLabel(item: HomeItem): string | null {
  if (item.station_m == null || !item.station) return null;
  return `步行 ${item.walk_min ?? '?'} 分钟到 ${item.station}`;
}

function ListingCard({item, deal, saved, active, onSave, onOpen, onChat, onMap, onFocus}: {item: HomeItem; deal: Deal; saved: boolean; active: boolean; onSave: () => void; onOpen: () => void; onChat: () => void; onMap: () => void; onFocus: () => void}) {
  const walk = walkLabel(item);
  const photos = item.photos?.length ? item.photos : item.photo ? [item.photo] : [];
  return <article id={cardId(item)} className={`vw-card ${active ? 'active' : ''}`} onMouseEnter={onFocus} onFocus={onFocus}>
    <div className="vw-photo-wrap" onClick={onOpen}>
      <Gallery photos={photos}/>
      <span className="vw-source">{item.source}</span>
      <MediaBadge videos={item.videos}/>
      <button type="button" className={`vw-heart ${saved ? 'on' : ''}`} aria-label={saved ? '取消收藏' : '收藏'} onClick={e => { e.stopPropagation(); onSave(); }}><Heart size={17}/></button>
      <div className="vw-price-tag"><b>{rm(item.price)}</b>{deal === 'rent' ? <span> / 月</span> : null}</div>
      {item.match && <span className={`vw-match ${item.match.pct >= 80 ? 'hi' : item.match.pct >= 50 ? 'mid' : 'lo'}`}>匹配 {item.match.pct}%</span>}
    </div>
    <div className="vw-card-body">
      <h3 onClick={onOpen}>{item.name || item.title}</h3>
      {item.area && <small className="vw-area"><MapPin size={12}/> {item.area}</small>}
      {walk ? <div className={`vw-walk ${(item.station_m ?? 9999) <= 500 ? 'near' : ''}`}><Train size={14}/> <b>{walk}</b><span>{item.station_line} · {km(item.station_m!)}</span></div>
        : <div className="vw-walk none"><Train size={14}/> 地铁距离待补全</div>}
      <div className="vw-specs">
        {item.bedrooms != null && <span><BedDouble size={13}/> {item.bedrooms} 房{item.bathrooms ? ` ${item.bathrooms} 卫` : ''}</span>}
        {item.size_sqft != null && <span><Ruler size={13}/> {Math.round(item.size_sqft)} 平方尺</span>}
        {item.furnishing && <span><Sofa size={13}/> {furnishingLabel(item.furnishing)}</span>}
      </div>
      {item.match ? <div className="vw-fit">
        {item.match.met.slice(0, 3).map(x => <span key={x} className="ok">✓ {x}</span>)}
        {item.match.risks.slice(0, 2).map(x => <span key={x} className="warn">! {x}</span>)}
      </div> : <Badges item={item} compact/>}
      <div className="vw-card-actions">
        <button type="button" className="vw-icon-btn" onClick={onOpen}>详情</button>
        <button type="button" className="vw-icon-btn" onClick={onMap}><MapPin size={14}/> 地图</button>
        <button type="button" className="vw-icon-btn wa" onClick={onChat}><MessageCircle size={14}/> 问房东</button>
      </div>
    </div>
  </article>;
}

function MediaBadge({videos}: {videos?: HomeVideo[]}) {
  if (!videos?.length) return null;
  const tour = videos.some(v => v.kind === 'tour');
  const clip = videos.some(v => v.kind !== 'tour');
  return <span className="vw-media-badge">
    {clip && <><Video size={12}/> 视频</>}{clip && tour && ' · '}{tour && <><View size={12}/> 360° 看房</>}
  </span>;
}

function videoSrc(v: HomeVideo): string | undefined {
  const u = safeUrl(v.url);
  if (!u) return undefined;
  if (v.kind === 'youtube') return /^https:\/\/www\.youtube-nocookie\.com\/embed\/[\w-]{11}$/.test(u) ? u : undefined;
  return u;
}

function Media({item}: {item: HomeItem}) {
  const vids = (item.videos ?? []).filter(v => videoSrc(v));
  const [tab, setTab] = useState<number>(-1);  // -1 = photos
  const v = tab >= 0 ? vids[tab] : null;
  return <div className="vw-media">
    {v ? <div className="vw-video">
      {v.kind === 'mp4'
        ? <video src={videoSrc(v)} controls playsInline preload="metadata"/>
        : <iframe src={videoSrc(v)} title={v.kind === 'tour' ? '360° 看房' : '房源视频'} allow="fullscreen; xr-spatial-tracking; accelerometer; gyroscope; autoplay" allowFullScreen loading="lazy" referrerPolicy="strict-origin-when-cross-origin"/>}
    </div> : <Gallery photos={item.photos ?? []} height={300}/>}
    {vids.length > 0 && <div className="vw-media-tabs">
      <button type="button" className={tab < 0 ? 'on' : ''} onClick={() => setTab(-1)}><Images size={13}/> 实拍图 {item.photos?.length ?? 0}</button>
      {vids.map((x, i) => <button type="button" key={x.url} className={tab === i ? 'on' : ''} onClick={() => setTab(i)}>
        {x.kind === 'tour' ? <><View size={13}/> 360° 看房</> : <><Video size={13}/> 视频{vids.filter(y => y.kind !== 'tour').length > 1 ? ` ${i + 1}` : ''}</>}
      </button>)}
    </div>}
  </div>;
}

function SideCard({item, deal, saved, onSave, onOpen, onChat}: {item: HomeItem; deal: Deal; saved: boolean; onSave: () => void; onOpen: () => void; onChat: () => void}) {
  const walk = walkLabel(item);
  const photo = safeUrl(item.photos?.[0] ?? item.photo);
  return <div className="vw-side-card">
    <div className="vw-side-thumb" onClick={onOpen}>{photo ? <img src={photo} alt="" referrerPolicy="no-referrer"/> : <ImageOff size={16}/>}</div>
    <div className="vw-side-text">
      <b onClick={onOpen}>{item.name || item.title}</b>
      <span>{rm(item.price)}{deal === 'rent' ? ' / 月' : ''}{walk ? ` · ${walk}` : ''}</span>
      <div className="vw-side-actions">
        <a className="vw-icon-btn" href={mapsDirections([item], 'walking')} target="_blank" rel="noreferrer"><Footprints size={14}/> 导航</a>
        <button type="button" className={`vw-heart-sm ${saved ? 'on' : ''}`} aria-label={saved ? '取消收藏' : '收藏'} onClick={onSave}><Heart size={16}/></button>
        <button type="button" className="vw-icon-btn wa" onClick={onChat}><MessageCircle size={14}/> 问房东</button>
      </div>
    </div>
  </div>;
}

function DetailDrawer({item, deal, saved, onClose, onSave, onChat, onMap}: {item: HomeItem; deal: Deal; saved: boolean; onClose: () => void; onSave: () => void; onChat: () => void; onMap: () => void}) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [onClose]);
  const waze = wazeLink(item);
  return <div className="vw-overlay" onClick={onClose}>
    <aside className="vw-drawer" role="dialog" aria-label="房源详情" onClick={e => e.stopPropagation()}>
      <button type="button" className="vw-close" aria-label="关闭" onClick={onClose}><X size={18}/></button>
      <Media item={item}/>
      <div className="vw-drawer-body">
        <span className="stays-hint">{item.source} · 挂了 {item.days_listed ?? '?'} 天{item.price_cuts ? ` · 降过 ${item.price_cuts} 次价` : ''}</span>
        <h2>{item.name || item.title}</h2>
        {item.title && item.title !== item.name && <p className="stays-hint">{item.title}</p>}
        {item.area && <p className="stays-hint"><MapPin size={12}/> {item.area}</p>}
        <Facts item={item} deal={deal}/>
        <Badges item={item}/>
        {deal === 'rent' && item.price ? <p className="vw-note">入住前大约要准备 <b>{rm(moveInCost(item.price))}</b>（按马来西亚常见的 2 个月押金 + 半个月水电押金 + 首月租金估算，以房东实际要求为准）。</p> : null}
        <div className="vw-contact">
          <b>联系方式</b>
          {item.phone ? <span><Phone size={13}/> {item.phone}</span> : <span className="stays-hint">房源页没有公开电话，可以在原帖里联系房东或中介，或者复制问询话术发过去。</span>}
        </div>
        {item.lat != null && item.lon != null
          ? <div className="vw-map-small"><ListingMap items={[item]} activeUrl={item.url} saved={() => saved} onSelect={() => undefined} fitKey={item.url}/></div>
          : <p className="stays-hint vw-map-none"><MapPin size={13}/> 这套房还没有坐标，点下面的“大地图”按小区名在谷歌地图里找。</p>}
        <div className="vw-actions wrap">
          <button type="button" className={`btn ${saved ? 'btn-ghost' : ''}`} onClick={onSave}><Heart size={13}/> {saved ? '已收藏' : '收藏'}</button>
          <button type="button" className="btn vw-wa" onClick={onChat}><MessageCircle size={13}/> WhatsApp 问询</button>
          <button type="button" className="btn btn-ghost" onClick={onMap}><MapPin size={13}/> 大地图</button>
          <a className="btn btn-ghost" href={mapsDirections([item], 'walking')} target="_blank" rel="noreferrer"><Footprints size={13}/> 步行导航</a>
          <a className="btn btn-ghost" href={mapsDirections([item], 'driving')} target="_blank" rel="noreferrer"><Car size={13}/> 驾车导航</a>
          {waze && <a className="btn btn-ghost" href={waze} target="_blank" rel="noreferrer"><Navigation size={13}/> Waze</a>}
          {safeUrl(item.url) && <a className="btn btn-ghost" href={safeUrl(item.url)} target="_blank" rel="noreferrer"><ExternalLink size={13}/> 打开原帖</a>}
        </div>
      </div>
    </aside>
  </div>;
}

function Stars({value, onChange}: {value: number | null; onChange: (v: number) => void}) {
  return <span className="vw-stars" aria-label="现场打分">
    {[1, 2, 3, 4, 5].map(n => <button type="button" key={n} aria-label={`${n} 星`} className={(value ?? 0) >= n ? 'on' : ''} onClick={() => onChange(value === n ? 0 : n)}><Star size={15}/></button>)}
  </span>;
}

function RoutePanel({favs, deal, onUpdate, onRemove, onOpen, onChat, onMap, onGoList}: {
  favs: Favorite[]; deal: Deal; onUpdate: (b: {id: number; status?: FavStatus; note?: string; score?: number}) => void;
  onRemove: (id: number) => void; onOpen: (i: HomeItem) => void; onChat: (i: HomeItem) => void; onMap: (i: HomeItem) => void; onGoList: () => void;
}) {
  const [here, setHere] = useState<{lat: number; lon: number} | null>(null);
  const [locating, setLocating] = useState(false);
  const active = favs.filter(f => f.status !== 'out' && f.listing);
  const ordered = routeOrder(active, here);
  const legs = legDistances(here ? [{listing: {...here, name: '', source: '', url: ''}}, ...ordered] : ordered);
  const out = favs.filter(f => f.status === 'out');
  const stops = ordered.filter(f => f.status === 'todo').map(f => f.listing!);
  const locate = () => {
    if (!navigator.geolocation) return;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(p => { setHere({lat: p.coords.latitude, lon: p.coords.longitude}); setLocating(false); }, () => setLocating(false), {timeout: 10000});
  };
  if (!favs.length) return <Card><EmptyState title="还没有收藏" detail="在“找房”里点房源照片右上角的心形收藏，这里会自动排出顺路看房路线。"/><div className="vw-center"><button className="btn" onClick={onGoList}>去挑房源</button></div></Card>;
  const counts = {todo: favs.filter(f => f.status === 'todo').length, liked: favs.filter(f => f.status === 'liked').length, out: out.length};
  return <>
    <Card className="vw-route-head">
      <div><b>顺路看房顺序</b><span className="stays-hint"> · 待看 {counts.todo} · 满意 {counts.liked} · 淘汰 {counts.out}</span></div>
      <div className="vw-actions wrap">
        <button type="button" className="btn btn-ghost" onClick={locate} disabled={locating}><Navigation size={13}/> {here ? '已按我的位置排序' : locating ? '定位中…' : '从我现在的位置出发'}</button>
        {stops.length > 0 && <>
          <a className="btn" href={mapsDirections(stops, 'walking', here)} target="_blank" rel="noreferrer"><Footprints size={13}/> 全程步行导航</a>
          <a className="btn btn-ghost" href={mapsDirections(stops, 'driving', here)} target="_blank" rel="noreferrer"><Car size={13}/> 全程驾车 / Grab</a>
          <a className="btn btn-ghost" href={mapsDirections(stops, 'transit', here)} target="_blank" rel="noreferrer"><Train size={13}/> 全程公共交通</a>
        </>}
      </div>
      <p className="stays-hint">按距离自动排成最顺路的顺序（淘汰的不算）。“全程导航”只串起还没看的房源，最多 10 站，会在 Google Maps 里打开。</p>
    </Card>
    <ol className="vw-route">
      {ordered.map((f, i) => <RouteStop key={f.id} fav={f} index={i + 1} leg={legs[here ? i + 1 : i]} deal={deal}
        onUpdate={onUpdate} onRemove={onRemove} onOpen={onOpen} onChat={onChat} onMap={onMap}/>)}
    </ol>
    {out.length > 0 && <details className="vw-out"><summary>已淘汰 {out.length} 套</summary>
      {out.map(f => <div key={f.id} className="stays-run"><b>{f.listing?.name ?? '已下架的房源'}</b><small>{f.note || '没有笔记'}</small>
        <button className="chip" onClick={() => onUpdate({id: f.id, status: 'todo'})}>恢复</button></div>)}
    </details>}
  </>;
}

function RouteStop({fav, index, leg, deal, onUpdate, onRemove, onOpen, onChat, onMap}: {
  fav: Favorite; index: number; leg: number | null; deal: Deal;
  onUpdate: (b: {id: number; status?: FavStatus; note?: string; score?: number}) => void; onRemove: (id: number) => void;
  onOpen: (i: HomeItem) => void; onChat: (i: HomeItem) => void; onMap: (i: HomeItem) => void;
}) {
  const item = fav.listing!;
  const [note, setNote] = useState(fav.note);
  useEffect(() => setNote(fav.note), [fav.note]);
  return <li className={`card vw-stop ${fav.status}`}>
    <div className="vw-stop-num">{index}{leg != null && <small>{km(leg)}</small>}</div>
    <div className="vw-stop-photo" onClick={() => onOpen(item)}><Gallery photos={item.photos ?? []}/></div>
    <div className="vw-stop-body">
      <div className="vw-stop-top">
        <h3 onClick={() => onOpen(item)}>{item.name}</h3>
        {fav.gone && <Badge tone="red">原帖已下架</Badge>}
      </div>
      <Facts item={item} deal={deal}/>
      <div className="vw-status" role="group" aria-label="看房状态">
        {(Object.keys(STATUS_LABEL) as FavStatus[]).map(s => <button type="button" key={s} className={`vw-seg ${s} ${fav.status === s ? 'on' : ''}`} onClick={() => onUpdate({id: fav.id, status: s})}>{STATUS_LABEL[s]}</button>)}
        <Stars value={fav.score} onChange={v => onUpdate({id: fav.id, score: v})}/>
      </div>
      <textarea className="vw-notes" rows={2} placeholder="现场小记：采光、噪音、楼下设施、房东印象…" value={note}
        onChange={e => setNote(e.target.value)} onBlur={() => note !== fav.note && onUpdate({id: fav.id, note})}/>
      <div className="vw-actions wrap">
        <a className="btn btn-ghost" href={mapsDirections([item], 'walking')} target="_blank" rel="noreferrer"><Footprints size={13}/> 导航到这里</a>
        <button type="button" className="btn btn-ghost" onClick={() => onMap(item)}><MapPin size={13}/> 地图</button>
        <button type="button" className="btn vw-wa" onClick={() => onChat(item)}><MessageCircle size={13}/> 问询</button>
        <button type="button" className="btn btn-ghost" onClick={() => onRemove(fav.id)}>取消收藏</button>
      </div>
    </div>
  </li>;
}

function MapPanel({favs, list, item, setItem, onOpen, onChat}: {favs: Favorite[]; list: HomeItem[]; item: HomeItem | null; setItem: (i: HomeItem) => void; onOpen: (i: HomeItem) => void; onChat: (i: HomeItem) => void}) {
  const [view, setView] = useState<'all' | 'home' | 'station'>('all');
  const [only, setOnly] = useState<'all' | 'saved'>('all');
  const savedItems = favs.map(f => f.listing).filter((x): x is HomeItem => !!x);
  const savedUrls = new Set(savedItems.map(i => i.url));
  const options = only === 'saved' ? savedItems : [...savedItems, ...list.filter(l => !savedUrls.has(l.url))];
  const current = item ?? options[0] ?? null;
  if (!current) return <Card><EmptyState title="还没有可以看的房源" detail="先在“找房”里挑房源，或收藏几套。"/></Card>;
  const waze = wazeLink(current);
  return <div className="vw-map-layout">
    <div className="vw-map-side">
      <div className="vw-seg-group full">
        <button type="button" className={only === 'all' ? 'on' : ''} onClick={() => setOnly('all')}>全部 {savedItems.length + list.filter(l => !savedUrls.has(l.url)).length}</button>
        <button type="button" className={only === 'saved' ? 'on' : ''} onClick={() => setOnly('saved')}>只看收藏 {savedItems.length}</button>
      </div>
      <div className="vw-map-list">
        {options.slice(0, 120).map(o => <button type="button" key={o.url} className={`vw-map-row ${o.url === current.url ? 'on' : ''}`} onClick={() => setItem(o)}>
          {savedUrls.has(o.url) && <Heart size={12} className="vw-map-row-heart"/>}
          <b>{o.name}</b>
          <span>{rm(o.price)}{o.station ? ` · ${o.station} 步行 ${o.walk_min} 分钟` : ''}</span>
        </button>)}
      </div>
    </div>
    <div className="vw-map-main">
      <div className="vw-map-bar">
        <div className="vw-seg-group">
          <button type="button" className={view === 'all' ? 'on' : ''} onClick={() => setView('all')}>全部房源</button>
          <button type="button" className={view === 'home' ? 'on' : ''} onClick={() => setView('home')}>谷歌地图</button>
          <button type="button" className={view === 'station' ? 'on' : ''} onClick={() => setView('station')} disabled={!current.station}>附近地铁站</button>
        </div>
      </div>
      {view === 'all'
        ? <ListingMap className="big" items={options} activeUrl={current.url} saved={i => savedUrls.has(i.url)} onSelect={setItem} fitKey={`${only}-${options.length}`}/>
        : <iframe key={`${current.url}-${view}`} className="vw-map-big" title="谷歌地图" src={mapsEmbed(current, view)} loading="lazy" referrerPolicy="no-referrer-when-downgrade"/>}
      <div className="vw-map-info">
        <div className="vw-side-thumb" onClick={() => onOpen(current)}>{safeUrl(current.photos?.[0] ?? current.photo) ? <img src={safeUrl(current.photos?.[0] ?? current.photo)} alt="" referrerPolicy="no-referrer"/> : <ImageOff size={16}/>}</div>
        <div className="vw-side-text">
          <b onClick={() => onOpen(current)}>{current.name}</b>
          <span>{rm(current.price)}{current.station ? ` · 离 ${current.station_line ?? ''} ${current.station} 约 ${current.station_m} 米，步行约 ${current.walk_min} 分钟` : ' · 还没有地铁距离'}</span>
        </div>
        <div className="vw-side-actions">
          <a className="vw-icon-btn" href={mapsDirections([current], 'walking')} target="_blank" rel="noreferrer"><Footprints size={14}/> 步行</a>
          <a className="vw-icon-btn" href={mapsDirections([current], 'driving')} target="_blank" rel="noreferrer"><Car size={14}/> 驾车 / Grab</a>
          {waze && <a className="vw-icon-btn" href={waze} target="_blank" rel="noreferrer"><Navigation size={14}/> Waze</a>}
          <button type="button" className="vw-icon-btn wa" onClick={() => onChat(current)}><MessageCircle size={14}/> 问房东</button>
        </div>
      </div>
    </div>
  </div>;
}

function AskPanel({favs, deal, onChat, onGoList}: {favs: Favorite[]; deal: Deal; onChat: (i: HomeItem, ids?: string[]) => void; onGoList: () => void}) {
  const [criteria, setCriteria] = useState<Criteria>({nodeposit: false, near: true, furnished: false, owner: false, phone: false});
  const [ids, setIds] = useState<string[]>(['available', 'real', 'deposit', 'walk', 'access', 'viewing']);
  const items = favs.filter(f => f.status !== 'out' && f.listing).map(f => f.listing!);
  const ranked = items.map(item => ({item, m: matchScore(item, criteria)})).sort((a, b) => b.m.score - a.m.score || (a.item.price ?? 0) - (b.item.price ?? 0));
  if (!items.length) return <Card><EmptyState title="先收藏几套房源" detail="收藏 2 套以上，这里会自动对比地铁距离、价格、入住前要准备的钱，并生成问房东的 WhatsApp 问题。"/><div className="vw-center"><button className="btn" onClick={onGoList}>去挑房源</button></div></Card>;
  const cheapest = Math.min(...items.map(i => i.price ?? Infinity));
  const known = items.filter(i => i.station_m != null);
  const nearest = known.length >= 2 ? Math.min(...known.map(i => i.station_m!)) : null;  // only compare what we know
  return <>
    {items.length >= 2 && <Card>
      <div className="card-heading"><b>看房对比</b><span>自动生成 · {items.length} 套</span></div>
      <div className="data-table-wrap"><table className="data-table vw-compare">
        <thead><tr><th>房源</th><th>价格</th>{deal === 'rent' && <th>入住前约需</th>}<th>房型</th><th>面积</th><th>地铁</th><th>家具</th><th>押金</th><th>电话</th></tr></thead>
        <tbody>{items.map(i => <tr key={i.url}>
          <td><b>{i.name}</b><br/><small className="stays-hint">{i.source}</small></td>
          <td className={i.price === cheapest ? 'best' : ''}>{rm(i.price)}</td>
          {deal === 'rent' && <td>{i.price ? rm(moveInCost(i.price)) : '—'}</td>}
          <td>{i.bedrooms != null ? `${i.bedrooms} 房${i.bathrooms ? ` ${i.bathrooms} 卫` : ''}` : '房数待问'}</td>
          <td>{i.size_sqft ? `${Math.round(i.size_sqft)} 平方尺` : '—'}</td>
          <td className={nearest != null && i.station_m === nearest ? 'best' : ''}>{i.station_m != null ? `${i.station || i.station_line || '地铁站'} · 步行 ${i.walk_min ?? Math.max(1, Math.round(i.station_m / 80))} 分钟（${i.station_m} 米）` : '待补全'}</td>
          <td>{furnishingLabel(i.furnishing) || '待问'}</td>
          <td>{(i.features ?? []).includes('zero deposit') ? '免押金' : '待问'}</td>
          <td>{i.phone ? '有' : '无'}</td>
        </tr>)}</tbody>
      </table></div>
      <p className="stays-hint">绿色是这几套里最便宜的{nearest != null ? '，以及已知地铁距离里最近的' : ''}。天桥或有盖走廊、访客通行、押金方式这些房源页通常不写，已放进下面的问询清单。</p>
    </Card>}

    <Card>
      <div className="card-heading"><b>WhatsApp 智能筛选问询台</b><span>按条件挑出最合适的房东</span></div>
      <div className="stays-form-row">
        <span className="stays-label">筛选条件</span>
        {(Object.keys(CRITERIA_LABEL) as (keyof Criteria)[]).map(k => <button type="button" key={k} className={`chip ${criteria[k] ? 'chip-on' : ''}`} onClick={() => setCriteria({...criteria, [k]: !criteria[k]})}>{CRITERIA_LABEL[k]}</button>)}
      </div>
      <div className="stays-form-row vw-questions">
        <span className="stays-label">要问的问题</span>
        {QUESTIONS.map(q => <label key={q.id} className="deep-toggle"><input type="checkbox" checked={ids.includes(q.id)} onChange={() => setIds(ids.includes(q.id) ? ids.filter(x => x !== q.id) : [...ids, q.id])}/> {q.zh}</label>)}
      </div>
      <div className="vw-ask-list">
        {ranked.map(({item, m}) => <div key={item.url} className="vw-ask-row">
          <div><b>{item.name}</b><small className="stays-hint"> · {rm(item.price)}{item.station ? ` · ${item.station} ${item.station_m} 米` : ''}</small><br/>
            <small>{m.total ? `符合 ${m.score}/${m.total}` : '未选条件'}{m.met.length ? `：${m.met.join('、')}` : ''}</small></div>
          <button type="button" className="btn vw-wa" onClick={() => onChat(item, ids)}><MessageCircle size={13}/> {item.phone ? '生成话术并问询' : '生成话术'}</button>
        </div>)}
      </div>
      <p className="stays-hint">点按钮后，右下角的 WhatsApp 浮窗会带上这位房东的电话和中英双语话术，确认后一键打开 WhatsApp 发送。没有公开电话的房源，可以复制话术到原帖里联系。</p>
    </Card>
  </>;
}

function ChatWidget({chat, setChat}: {chat: Chat | null; setChat: (c: Chat | null) => void}) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  useEffect(() => { if (chat) { setOpen(true); setCopied(false); } }, [chat]);
  const copy = async () => { if (chat) { await navigator.clipboard.writeText(chat.text).catch(() => undefined); setCopied(true); } };
  return <div className={`vw-chat ${open ? 'open' : ''}`}>
    {open && <div className="vw-chat-box" role="dialog" aria-label="WhatsApp 问询">
      <div className="vw-chat-head"><MessageCircle size={16}/> <b>WhatsApp 问询</b><button type="button" aria-label="收起" onClick={() => setOpen(false)}><X size={16}/></button></div>
      {chat ? <>
        <div className="vw-chat-to"><b>{chat.item.name}</b><small>{chat.item.phone ? <><Phone size={11}/> {chat.item.phone}</> : '房源页没有公开电话'}</small></div>
        <textarea value={chat.text} rows={12} onChange={e => setChat({...chat, text: e.target.value})}/>
        <div className="vw-actions wrap">
          {chat.item.phone
            ? <a className="btn vw-wa" href={waLink(chat.item.phone, chat.text)} target="_blank" rel="noreferrer"><MessageCircle size={13}/> 打开 WhatsApp 发送</a>
            : <a className="btn vw-wa" href={waLink(null, chat.text)} target="_blank" rel="noreferrer"><MessageCircle size={13}/> 打开 WhatsApp 选联系人</a>}
          <button type="button" className="btn btn-ghost" onClick={copy}><ClipboardCopy size={13}/> {copied ? '已复制' : '复制话术'}</button>
          {safeUrl(chat.item.url) && <a className="btn btn-ghost" href={safeUrl(chat.item.url)} target="_blank" rel="noreferrer"><ExternalLink size={13}/> 原帖</a>}
        </div>
        <small className="stays-hint">话术可以直接改。发送前会打开 WhatsApp 让你确认，不会自动代发。</small>
      </> : <p className="stays-hint vw-chat-empty">在房源上点“问询”，这里会带上房东电话和问询话术。</p>}
    </div>}
    <button type="button" className="vw-chat-fab" aria-label="WhatsApp 问询" onClick={() => setOpen(!open)}><MessageCircle size={24}/></button>
  </div>;
}
