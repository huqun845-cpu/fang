'use client';
import {useEffect, useRef, useState} from 'react';
import {PriceHistory, SameBuilding, StayDates} from './price-panels';
import dynamic from 'next/dynamic';
import {Bath, BedDouble, ChevronLeft, ChevronRight, ClipboardCopy, ExternalLink, Heart, Maximize2, Share2, MessageCircle, ShieldAlert, Navigation, Ruler, Train, X} from 'lucide-react';
import {Badge} from '@/components/ui/primitives';
import {safeUrl} from '@/lib/homes/types';
import {tagLabel} from '@/lib/i18n';
import {contactUrl, stayAsItem, stayUrl, useTranslatedTexts, type StayDetail} from '@/lib/stays/extra';
import {platformLabel, type Stay} from '@/lib/stays/types';
import {STAY_SCAM_TIPS, stayTags, totalWithTax} from '@/lib/stays/decide';
import {CONTACT_HINT, DEFAULT_STAY_ASKS, STAY_QUESTIONS, stayInquiry, stayTitleZh, titleTags} from '@/lib/stays/zh';

const ListingMap = dynamic(() => import('@/components/viewing/listing-map'), {ssr: false, loading: () => <div className="vw-map-small">地图加载中…</div>});
const rm = (n?: number | null) => (n == null ? '—' : `RM ${Math.round(n).toLocaleString('en-MY')}`);

/** Copy the message, then open the listing on its platform: the host can only be messaged there. */
export async function contactHost(text: string, url: string): Promise<boolean> {
  let copied = false;
  try { await navigator.clipboard.writeText(text); copied = true; } catch { /* clipboard blocked: the text stays on screen */ }
  const safe = safeUrl(url);
  if (safe) window.open(safe, '_blank', 'noopener,noreferrer');
  return copied;
}

export function StayDrawer({stay: s, zh, checkIn, checkOut, saved, onSave, onClose, detail, jobId, onOpenOther}: {
  stay: Stay; zh?: string; checkIn: string; checkOut: string; saved: boolean; onSave: () => void; onClose: () => void; detail?: StayDetail;
  jobId?: string; onOpenOther?: (s: Stay) => void;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => { closeRef.current?.focus(); }, [s.listing_id]);
  const share = async () => {
    const link = `${window.location.origin}/stays?${new URLSearchParams({...(jobId ? {job: jobId} : {}), stay: `${s.platform}:${s.listing_id}`, co: price?.check_out ?? checkOut})}`;
    const text = `${zh || stayTitleZh(s)}，${price ? `每晚 RM${Math.round(price.per_night)}` : ''}${s.station ? `，走到 ${s.station} 站约 ${s.walk_min} 分钟` : ''}`;
    if (navigator.share) { try { await navigator.share({title: '吉隆坡日租', text, url: link}); return; } catch { /* cancelled: fall back to copying */ } }
    const ok = await navigator.clipboard.writeText(`${text}\n${link}`).then(() => true, () => false);
    setNote(ok ? '链接已复制，发给别人点开就能看到这套房（需要能打开本站）。' : `请手动复制链接：${link}`);
  };
  const [i, setI] = useState(0);
  const [full, setFull] = useState(false);
  const [asks, setAsks] = useState(DEFAULT_STAY_ASKS);
  const [guests, setGuests] = useState(Math.max(2, (s.bedrooms ?? 1) * 2));
  const price = s.prices[checkOut] ?? Object.values(s.prices)[0];
  const title = zh || stayTitleZh(s);
  const [text, setText] = useState('');
  useEffect(() => { setText(stayInquiry({name: s.name, checkIn, checkOut: price?.check_out ?? checkOut, guests, station: s.station, asks})); }, [s.name, checkIn, checkOut, price?.check_out, guests, s.station, asks]);
  const [note, setNote] = useState('');
  const photos = s.photos.map(p => safeUrl(p)).filter((p): p is string => !!p);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { if (full) setFull(false); else onClose(); }
      if (full && photos.length > 1 && e.key === 'ArrowRight') setI(k => (k + 1) % photos.length);
      if (full && photos.length > 1 && e.key === 'ArrowLeft') setI(k => (k + photos.length - 1) % photos.length);
    };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [onClose, full, photos.length]);
  const tags = [...new Set([...titleTags(s.name, 4), ...s.tags.map(tagLabel).filter((t): t is string => !!t)])].slice(0, 6);
  const url = stayUrl(s, checkOut);
  const contact = async () => setNote(await contactHost(text, contactUrl(s, checkIn, price?.check_out ?? checkOut))
    ? `话术已复制。已在新窗口打开 ${platformLabel(s.platform)}，登录后找到联系房东，粘贴发送。`
    : `浏览器不让自动复制，请先手动复制上面的话术。已在新窗口打开 ${platformLabel(s.platform)}。`);

  return <div className="vw-overlay" onClick={onClose}>
    <aside className="vw-drawer st-drawer" role="dialog" aria-modal="true" aria-label={title} onClick={e => e.stopPropagation()}>
      <button ref={closeRef} type="button" className="vw-close" aria-label="关闭详情" onClick={onClose}><X size={18}/></button>
      <div className="st-gallery">
        <div className="st-gallery-none">{photos.length ? '照片加载失败' : '暂无照片'}</div>
        {photos.length > 0 && <img key={photos[i]} src={photos[i]} alt="" referrerPolicy="no-referrer" onClick={() => setFull(true)} onError={e => { e.currentTarget.style.display = 'none'; }}/>}
        {photos.length > 0 && <button type="button" className="st-full-btn" onClick={() => setFull(true)}><Maximize2 size={13}/> 全屏看图</button>}
        {photos.length > 1 && <>
          <button type="button" aria-label="上一张" className="stays-nav left" onClick={() => setI((i + photos.length - 1) % photos.length)}><ChevronLeft size={18}/></button>
          <button type="button" aria-label="下一张" className="stays-nav right" onClick={() => setI((i + 1) % photos.length)}><ChevronRight size={18}/></button>
          <span className="stays-count">{i + 1}/{photos.length}</span>
        </>}
      </div>
      {photos.length > 1 && <div className="st-thumbs">{photos.slice(0, 24).map((p, j) => <button type="button" key={p} className={j === i ? 'on' : ''} onClick={() => setI(j)}><img src={p} alt="" loading="lazy" referrerPolicy="no-referrer"/></button>)}</div>}

      <div className="vw-drawer-body">
        <div className="badge-row"><Badge tone="blue">{platformLabel(s.platform)}</Badge>
          {s.rating ? <Badge tone="green">{s.rating.toFixed(1)} 分{s.reviews ? ` · ${s.reviews} 条评价` : ''}</Badge> : null}</div>
        <h2>{title}</h2>
        <details className="st-original"><summary>平台原标题</summary><p>{s.name}</p></details>
        <small className="spec-row">
          <span><BedDouble size={13}/> {s.bedrooms === 0 ? '开间' : `${s.bedrooms ?? '?'} 房`}{s.beds ? ` · ${s.beds} 张床` : ''}</span>
          {s.bathrooms ? <span><Bath size={13}/> {s.bathrooms} 卫</span> : null}
          {s.size_sqm ? <span><Ruler size={13}/> {Math.round(s.size_sqm)} 平方米</span> : null}
        </small>
        {s.station ? <div className={`vw-walk ${(s.station_m ?? 9999) <= 500 ? 'near' : ''}`}><Train size={14}/> <b>步行约 {s.walk_min} 分钟</b><span>{s.station_line} {s.station} 站 · {s.station_m} 米（直线距离估算）</span></div>
          : <div className="vw-walk none"><Train size={14}/> 附近 3 公里内没有地铁站</div>}
        {(s.address || s.area) && <p className="stays-hint">位置：{s.address || s.area}</p>}

        <div className="st-prices">
          {Object.values(s.prices).sort((a, b) => a.check_out.localeCompare(b.check_out)).map(p => <div key={p.check_out} className={p.check_out === price?.check_out ? 'on' : ''}>
            <b>{rm(p.per_night)}</b><span> / 晚</span><small>{p.check_out.slice(5)} 退房 · {p.nights} 晚共 {rm(p.total)}</small>
          </div>)}
        </div>
        <div className="st-perks">
          {s.free_cancellation && <span className="ok">✓ 可免费取消</span>}
          {s.no_prepayment && <span className="ok">✓ 无需预付</span>}
          {s.free_cancellation === false && <span className="warn">不可免费取消</span>}
          {s.group && <span className={s.cheapest_in_group ? 'ok' : 'warn'}>{s.cheapest_in_group ? '同楼同户型里最便宜' : '别的平台有更便宜的同楼房源'}（{s.group_platforms.map(platformLabel).join('、')}）</span>}
        </div>
        <div className="st-tags">{stayTags(s).map(t => <span key={t.text} className={`st-tag ${t.tone}`}>{t.text}</span>)}</div>
        {tags.length > 0 && <div className="vw-chips">{tags.map(t => <span key={t} className="chip">{t}</span>)}</div>}
        {price && <div className="st-total"><b>预计总花费 {rm(totalWithTax(price).total)}</b><span>房费 {rm(price.total)}（{price.nights} 晚，含平台标示的税费）+ 旅游税约 {rm(totalWithTax(price).tax)}（外国游客每晚 RM10，马来西亚人免）。押金、清洁费若另收，以平台结账页为准。</span></div>}

        <SameBuilding stay={s} jobId={jobId} checkOut={price?.check_out ?? checkOut} onOpen={o => onOpenOther?.(o)}/>
        <StayDates stay={s} current={{checkIn, checkOut: price?.check_out ?? checkOut}}/>
        {price && <div className="st-trend"><b>这几天的价格走势</b><PriceHistory stay={s} checkIn={checkIn} checkOut={price.check_out}/></div>}

        <DetailSection stay={s} detail={detail}/>

        <div className="vw-actions wrap">
          <button type="button" className={`btn ${saved ? '' : 'btn-ghost'}`} onClick={onSave}><Heart size={13} fill={saved ? 'currentColor' : 'none'}/> {saved ? '已收藏' : '收藏'}</button>
          <a className="btn btn-ghost" href={`https://www.google.com/maps/dir/?api=1&destination=${s.lat},${s.lon}&travelmode=transit`} target="_blank" rel="noreferrer"><Navigation size={13}/> 谷歌地图导航</a>
          <button type="button" className="btn btn-ghost" onClick={share}><Share2 size={13}/> 分享这套</button>
          <a className="btn btn-ghost" href={`https://waze.com/ul?ll=${s.lat},${s.lon}&navigate=yes`} target="_blank" rel="noreferrer"><Navigation size={13}/> Waze</a>
        </div>
        <ListingMap items={[stayAsItem(s, checkOut)]} activeUrl={stayAsItem(s).url} saved={() => saved} onSelect={() => undefined} fitKey={stayAsItem(s).url} className="vw-map-small st-map"/>

        <div className="st-contact">
          <b><MessageCircle size={14}/> 问房东</b>
          <p className="stays-hint">{CONTACT_HINT[s.platform]} 平台不允许第三方代发站内信，所以这里帮你把问题准备好：点“联系房东”会先复制话术，再打开平台房源页（已带日期）。</p>
          <div className="stays-form-row">
            <label className="stays-label" htmlFor="sg">人数</label>
            <input id="sg" type="number" min={1} max={30} value={guests} onChange={e => setGuests(Math.max(1, +e.target.value || 1))} className="st-guests"/>
          </div>
          <div className="vw-questions">{STAY_QUESTIONS.map(q => <label key={q.id} className="deep-toggle"><input type="checkbox" checked={asks.includes(q.id)} onChange={() => setAsks(asks.includes(q.id) ? asks.filter(x => x !== q.id) : [...asks, q.id])}/> {q.zh.replace('{station}', s.station || '地铁')}</label>)}</div>
          <textarea rows={9} value={text} onChange={e => setText(e.target.value)}/>
          <div className="vw-actions wrap">
            <button type="button" className="btn vw-wa" onClick={contact}><MessageCircle size={13}/> 联系房东（复制并打开 {platformLabel(s.platform)}）</button>
            <button type="button" className="btn btn-ghost" onClick={async () => { await navigator.clipboard.writeText(text).catch(() => undefined); setNote('话术已复制。'); }}><ClipboardCopy size={13}/> 只复制话术</button>
            {safeUrl(url) && <a className="btn btn-ghost" href={safeUrl(url)} target="_blank" rel="noreferrer"><ExternalLink size={13}/> 去 {platformLabel(s.platform)} 预订</a>}
          </div>
          {note && <p className="settings-ok">{note}</p>}
          <small className="stays-hint">这类平台房源不公开房东电话，所以没有 WhatsApp 按钮。</small>
        </div>
        <details className="st-scam"><summary><ShieldAlert size={14}/> 防骗提醒</summary><ul>{STAY_SCAM_TIPS.map(t => <li key={t}>{t}</li>)}</ul></details>
      </div>
    </aside>
    {full && photos.length > 0 && <div className="st-lightbox" onClick={e => { e.stopPropagation(); setFull(false); }}>
      <img src={photos[i]} alt="" referrerPolicy="no-referrer" onClick={e => e.stopPropagation()}/>
      <button type="button" className="vw-close" aria-label="关闭全屏" onClick={e => { e.stopPropagation(); setFull(false); }}><X size={20}/></button>
      {photos.length > 1 && <>
        <button type="button" aria-label="上一张" className="stays-nav left" onClick={e => { e.stopPropagation(); setI((i + photos.length - 1) % photos.length); }}><ChevronLeft size={22}/></button>
        <button type="button" aria-label="下一张" className="stays-nav right" onClick={e => { e.stopPropagation(); setI((i + 1) % photos.length); }}><ChevronRight size={22}/></button>
      </>}
      <span className="stays-count">{i + 1}/{photos.length} · 左右键翻页，Esc 退出</span>
    </div>}
  </div>;
}

/** "From 15:00" → "15:00 后"; anything without a time stays as it is. */
function hhmm(text: string, suffix: string): string {
  const times = text.match(/\d{1,2}[:.]\d{2}/g);
  if (!times) return text || '—';
  return times.length > 1 ? `${times[0]}–${times[1]}` : `${times[0]} ${suffix}`;
}

function DetailSection({stay: s, detail: d}: {stay: Stay; detail?: StayDetail}) {
  const facilities = d?.facilities.join('\n') ?? '';
  const rules = d?.rules.join('\n') ?? '';
  const rooms = (d?.rooms ?? []).map(r => [r.name, r.beds, r.cancellation].filter(Boolean).join(' | ')).join('\n');
  const t = useTranslatedTexts(d ? [d.description, facilities, rules, rooms] : []);
  const zh = (text: string) => t.zh[text.trim()] ?? text;
  if (s.platform === 'airbnb') return <p className="vw-note">Airbnb 没有提供详情接口，这里只有搜索结果里的照片和信息。更多介绍、设施和房屋守则请点“联系房东”或去 Airbnb 看。</p>;
  if (!d) return <p className="vw-note">这套还没补详情。在页面右侧“补详情”里用官方接口补（每套约 5 个 Firecrawl 额度，补过的会存下来，不再花钱）。</p>;
  const roomLines = rooms ? zh(rooms).split('\n') : [];
  return <div className="st-detail">
    <b>房源详情{t.ai ? '' : '（平台原文，设置 AI 密钥后显示中文）'}</b>
    {(d.checkin || d.checkout) && <p className="stays-hint">入住 {hhmm(d.checkin, '后')} · 退房 {hhmm(d.checkout, '前')}</p>}
    {d.description && <details open><summary>介绍</summary><p className="st-desc">{zh(d.description)}</p></details>}
    {facilities && <details><summary>设施（{d.facilities.length} 项）</summary><div className="vw-chips">{zh(facilities).split('\n').filter(Boolean).map((f, i) => <span key={i} className="chip">{f}</span>)}</div></details>}
    {rules && <details><summary>入住须知与政策</summary><ul className="st-rules">{zh(rules).split('\n').filter(Boolean).map((r, i) => <li key={i}>{r}</li>)}</ul></details>}
    {d.rooms.length > 0 && <div className="st-rooms">{d.rooms.map((r, i) => <div key={i} className="st-room">
      <b>{(roomLines[i] ?? r.name).split(' | ')[0]}</b>
      <small>{(roomLines[i] ?? '').split(' | ')[1] || r.beds}{r.max_occupancy ? ` · 最多 ${r.max_occupancy} 人` : ''}</small>
      {r.per_night != null && <span>{rm(r.per_night)} / 晚（含税）{r.total != null ? ` · 共 ${rm(r.total)}` : ''}</span>}
      {r.cancellation && <small className={r.free_cancellation ? 'settings-ok' : 'stays-hint'}>{(roomLines[i] ?? '').split(' | ')[2] || r.cancellation}</small>}
    </div>)}</div>}
    <small className="stays-hint">详情来自 {platformLabel(s.platform)} 官方数据，{d.fetched_at ? new Date(d.fetched_at).toLocaleDateString('zh-CN') : ''} 获取。</small>
  </div>;
}
