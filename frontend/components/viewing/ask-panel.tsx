'use client';
import {useMemo, useState} from 'react';
import Link from 'next/link';
import {useMutation, useQueryClient} from '@tanstack/react-query';
import {Bot, CheckCircle2, ChevronDown, ChevronUp, Clock, MessageCircle, Send, TriangleAlert} from 'lucide-react';
import {Badge, Card, EmptyState} from '@/components/ui/primitives';
import {furnishingLabel} from '@/lib/i18n';
import type {HomeItem} from '@/lib/homes/types';
import {
  THREAD_LABEL, latestByKey, sendInquiries, useOutreachStatus, useOutreachThreads, yesNo,
  type OutreachThread, type SendResult,
} from '@/lib/outreach';
import {CRITERIA_LABEL, QUESTIONS, inquiryMessage, matchScore, moveInCost, type Criteria, type Favorite} from '@/lib/viewing';

type Deal = 'rent' | 'buy';
const rm = (n?: number | null) => (n == null ? '—' : `RM ${Math.round(n).toLocaleString('en-MY')}`);
const keyOf = (f: Favorite) => f.listing?.key ?? f.key;
const TONE = {sent: 'amber', replied: 'green', failed: 'red'} as const;

function depositText(item: HomeItem, t?: OutreachThread): string {
  if (t?.facts.deposit) return t.facts.deposit;
  return (item.features ?? []).includes('zero deposit') ? '免押金' : '待问';
}

export function AskPanel({favs, deal, onChat, onGoList}: {favs: Favorite[]; deal: Deal; onChat: (i: HomeItem, ids?: string[]) => void; onGoList: () => void}) {
  const [criteria, setCriteria] = useState<Criteria>({nodeposit: false, near: true, furnished: false, owner: false, phone: false});
  const [ids, setIds] = useState<string[]>(['available', 'real', 'deposit', 'walk', 'access', 'viewing']);
  const status = useOutreachStatus();
  const official = !!status.data?.whatsapp;
  const threads = useOutreachThreads(true);
  const byKey = useMemo(() => latestByKey(threads.data), [threads.data]);
  const rows = favs.filter(f => f.status !== 'out' && f.listing).map(f => ({key: keyOf(f), item: f.listing!}));
  const ranked = rows.map(r => ({...r, m: matchScore(r.item, criteria)})).sort((a, b) => b.m.score - a.m.score || (a.item.price ?? 0) - (b.item.price ?? 0));
  const [picked, setPicked] = useState<string[] | null>(null);
  // By default: every saved listing that has a phone and has not been asked yet.
  const chosen = picked ?? ranked.filter(r => r.item.phone && !byKey.has(r.key)).map(r => r.key);
  const [preview, setPreview] = useState<{key: string; item: HomeItem; text: string}[] | null>(null);

  if (!rows.length) return <Card><EmptyState title="先收藏几套房源" detail="收藏 2 套以上，这里会自动对比地铁距离、价格、入住前要准备的钱，并生成问房东的 WhatsApp 问题。"/><div className="vw-center"><button className="btn" onClick={onGoList}>去挑房源</button></div></Card>;
  const items = rows.map(r => r.item);
  const cheapest = Math.min(...items.map(i => i.price ?? Infinity));
  const known = items.filter(i => i.station_m != null);
  const nearest = known.length >= 2 ? Math.min(...known.map(i => i.station_m!)) : null;  // only compare what we know
  const toggle = (key: string) => setPicked(chosen.includes(key) ? chosen.filter(k => k !== key) : [...chosen, key]);
  const openPreview = () => setPreview(ranked.filter(r => chosen.includes(r.key)).slice(0, status.data?.max_batch ?? 20)
    .map(r => ({key: r.key, item: r.item, text: inquiryMessage(r.item, ids, deal)})));
  const replied = (threads.data ?? []).filter(t => t.status === 'replied').length;

  return <>
    {rows.length >= 2 && <Card>
      <div className="card-heading"><b>看房对比</b><span>自动生成 · {rows.length} 套{replied ? ` · ${replied} 位房东已回复` : ''}</span></div>
      <div className="data-table-wrap"><table className="data-table vw-compare">
        <thead><tr><th>房源</th><th>价格</th>{deal === 'rent' && <th>入住前约需</th>}<th>房型</th><th>面积</th><th>地铁</th><th>家具</th><th>押金</th><th>看房</th><th>房东回复 · 下一步</th></tr></thead>
        <tbody>{rows.map(({key, item: i}) => {
          const t = byKey.get(key);
          const f = t?.facts ?? {};
          return <tr key={key} className={f.available === false ? 'vw-gone' : ''}>
            <td><b>{i.name}</b><br/><small className="stays-hint">{i.source}{i.phone ? ' · 有电话' : ''}</small></td>
            <td className={i.price === cheapest ? 'best' : ''}>{rm(i.price)}{f.rent && f.rent !== i.price ? <><br/><small>房东说 {rm(f.rent)}</small></> : null}</td>
            {deal === 'rent' && <td>{i.price ? rm(moveInCost(f.rent ?? i.price)) : '—'}</td>}
            <td>{i.bedrooms != null ? `${i.bedrooms} 房${i.bathrooms ? ` ${i.bathrooms} 卫` : ''}` : '房数待问'}</td>
            <td>{i.size_sqft ? `${Math.round(i.size_sqft)} 平方尺` : '—'}</td>
            <td className={nearest != null && i.station_m === nearest ? 'best' : ''}>{i.station_m != null ? `${i.station || i.station_line || '地铁站'} · 步行 ${i.walk_min ?? Math.max(1, Math.round(i.station_m / 80))} 分钟（${i.station_m} 米）` : '待补全'}</td>
            <td>{furnishingLabel(i.furnishing) || '待问'}</td>
            <td className={t?.facts.deposit ? 'vw-ai' : ''}>{depositText(i, t)}</td>
            <td className={f.viewing_ok != null ? 'vw-ai' : ''}>{yesNo(f.viewing_ok, '可以看', '不方便看')}{f.viewing_times ? <><br/><small>{f.viewing_times}</small></> : null}</td>
            <td>{t ? <><Badge tone={f.available === false ? 'red' : TONE[t.status]}>{f.available === false ? '已租出' : THREAD_LABEL[t.status]}</Badge><br/><small>{t.next_step}</small></> : <small className="stays-hint">还没问</small>}</td>
          </tr>;
        })}</tbody>
      </table></div>
      <p className="stays-hint">绿色是这几套里最便宜的{nearest != null ? '，以及已知地铁距离里最近的' : ''}。蓝底的格子是从房东回复里读出来的{status.data?.ai ? '（AI 读取）' : '（简单规则读取，设置 AI 密钥后更准）'}。</p>
    </Card>}

    {(threads.data?.length ?? 0) > 0 && <RepliesCard threads={threads.data!} names={new Map(rows.map(r => [r.key, r.item.name]))}/>}

    <Card>
      <div className="card-heading"><b>WhatsApp 智能筛选问询台</b>
        {official ? <Badge tone="green">官方接口 · 你的号码发送</Badge> : <span>按条件挑出最合适的房东</span>}</div>
      <div className="stays-form-row">
        <span className="stays-label">筛选条件</span>
        {(Object.keys(CRITERIA_LABEL) as (keyof Criteria)[]).map(k => <button type="button" key={k} className={`chip ${criteria[k] ? 'chip-on' : ''}`} onClick={() => setCriteria({...criteria, [k]: !criteria[k]})}>{CRITERIA_LABEL[k]}</button>)}
      </div>
      <div className="stays-form-row vw-questions">
        <span className="stays-label">要问的问题</span>
        {QUESTIONS.map(q => <label key={q.id} className="deep-toggle"><input type="checkbox" checked={ids.includes(q.id)} onChange={() => setIds(ids.includes(q.id) ? ids.filter(x => x !== q.id) : [...ids, q.id])}/> {q.zh}</label>)}
      </div>
      <div className="vw-ask-list">
        {ranked.map(({key, item, m}) => {
          const t = byKey.get(key);
          return <div key={key} className="vw-ask-row">
            {official && <input type="checkbox" aria-label={`选中 ${item.name}`} disabled={!item.phone} checked={chosen.includes(key)} onChange={() => toggle(key)}/>}
            <div className="vw-ask-main"><b>{item.name}</b><small className="stays-hint"> · {rm(item.price)}{item.station ? ` · ${item.station} ${item.station_m} 米` : ''}</small>
              {t && <> <Badge tone={TONE[t.status]}>{THREAD_LABEL[t.status]}</Badge></>}<br/>
              <small>{m.total ? `符合 ${m.score}/${m.total}` : '未选条件'}{m.met.length ? `：${m.met.join('、')}` : ''}{official && !item.phone ? ' · 没有公开手机号，只能手动联系' : ''}</small></div>
            <button type="button" className={official ? 'btn btn-ghost' : 'btn vw-wa'} onClick={() => onChat(item, ids)}><MessageCircle size={13}/> {official ? '手动问' : item.phone ? '生成话术并问询' : '生成话术'}</button>
          </div>;
        })}
      </div>
      {official
        ? <div className="vw-send-bar">
            <span>已选 {chosen.length} 套{chosen.length > (status.data?.max_batch ?? 20) ? `（一次最多 ${status.data?.max_batch} 套）` : ''}</span>
            <button type="button" className="btn vw-wa" disabled={!chosen.length || !ids.length} onClick={openPreview}><Bot size={13}/> 生成中英双语问题并预览</button>
          </div>
        : <p className="stays-hint">点按钮后，右下角的 WhatsApp 浮窗会带上这位房东的电话和中英双语话术，确认后一键打开 WhatsApp 发送。想一次发给多位房东、并让 AI 自动读回复，可以在 <Link href="/stays/settings">设置</Link> 接入 WhatsApp 官方接口。</p>}
    </Card>

    {preview && <PreviewCard preview={preview} setPreview={setPreview} status={status.data!} onDone={() => setPicked([])}/>}
  </>;
}

function PreviewCard({preview, setPreview, status, onDone}: {
  preview: {key: string; item: HomeItem; text: string}[]; setPreview: (p: {key: string; item: HomeItem; text: string}[] | null) => void;
  status: {template_params: number; ai: boolean}; onDone: () => void;
}) {
  const qc = useQueryClient();
  const [admin, setAdmin] = useState('');
  const send = useMutation({
    mutationFn: () => sendInquiries(preview.map(p => ({key: p.key, text: p.text})), admin),
    onSuccess: () => { qc.invalidateQueries({queryKey: ['outreach-threads']}); onDone(); },
  });
  const result: SendResult | undefined = send.data;
  const names = new Map(preview.map(p => [p.key, p.item.name]));
  return <Card className="vw-preview">
    <div className="card-heading"><b><Send size={14}/> 发送前预览 · {preview.length} 位房东</b><button type="button" className="btn btn-ghost" onClick={() => setPreview(null)}>关闭</button></div>
    {!result && <>
      <p className="stays-hint">每条都可以改。第一条消息用你在 Meta 审核通过的模板发出{status.template_params >= 2 ? '，问题放在模板变量里' : '，房东回复后自动补发下面的问题'}；房东回复后 {status.ai ? 'AI' : '规则'} 会读出押金、能否看房、可看时间，填进上面的对比表。</p>
      <div className="vw-preview-list">
        {preview.map((p, idx) => <div key={p.key} className="vw-preview-item">
          <div><b>{p.item.name}</b> <small className="stays-hint">{p.item.phone}</small></div>
          <textarea rows={6} value={p.text} onChange={e => setPreview(preview.map((x, j) => j === idx ? {...x, text: e.target.value} : x))}/>
        </div>)}
      </div>
      <p className="login-note"><TriangleAlert size={12}/> WhatsApp 要求商家只给愿意接收的人发消息。房东在网上公开了号码求租，一般能接受，但被多人举报会降低号码质量甚至被限制。建议每次少量发送，同一套房一周内不会重复发。</p>
      <div className="field"><label htmlFor="sap">管理密码（防止别人用你的号码发消息）</label>
        <input id="sap" type="password" autoComplete="current-password" value={admin} onChange={e => setAdmin(e.target.value)}/></div>
      {send.error && <p className="stays-error">{(send.error as Error).message}</p>}
      <div className="stays-form-row">
        <button type="button" className="btn vw-wa" disabled={!admin || send.isPending || preview.some(p => p.text.trim().length < 5)} onClick={() => send.mutate()}>
          <Send size={13}/> {send.isPending ? '发送中…' : `全部发送（${preview.length} 条）`}</button>
      </div>
    </>}
    {result && <>
      <p className="settings-ok"><CheckCircle2 size={13}/> 已发出 {result.sent} 条。房东回复后会自动更新对比表{status.ai ? '' : ''}，设置了 Telegram 的话也会推送提醒。</p>
      <ul className="vw-send-results">{result.results.map(r => <li key={r.key} className={r.ok ? 'ok' : 'bad'}>{r.ok ? '✓' : r.skipped ? '·' : '✗'} {names.get(r.key) ?? r.key}{r.detail ? `：${r.detail}` : ''}</li>)}</ul>
    </>}
  </Card>;
}

function RepliesCard({threads, names}: {threads: OutreachThread[]; names: Map<string, string>}) {
  const [open, setOpen] = useState<number | null>(null);
  return <Card>
    <div className="card-heading"><b><MessageCircle size={14}/> 房东回复与下一步</b><span>{threads.length} 段对话 · 自动刷新</span></div>
    <div className="vw-threads">{threads.map(t => {
      const f = t.facts;
      const chips = [
        f.available != null && (f.available ? '还在' : '已租出'),
        f.deposit && `押金 ${f.deposit}`,
        f.viewing_ok != null && (f.viewing_ok ? `可看房${f.viewing_times ? ` · ${f.viewing_times}` : ''}` : '不方便看房'),
        f.move_in && `入住 ${f.move_in}`,
        f.photos_real != null && (f.photos_real ? '实拍照片' : '照片不是实拍'),
        f.lease && `租期 ${f.lease}`,
        f.bills && `含 ${f.bills}`,
      ].filter(Boolean) as string[];
      return <div key={t.id} className="vw-thread">
        <div className="vw-thread-head">
          <div><b>{names.get(t.key) ?? t.name ?? t.phone}</b> <Badge tone={TONE[t.status]}>{THREAD_LABEL[t.status]}</Badge>
            {t.parsed_by === 'ai' && <small className="stays-hint"> · AI 已读</small>}</div>
          <button type="button" className="btn btn-ghost" onClick={() => setOpen(open === t.id ? null : t.id)}>{open === t.id ? <ChevronUp size={13}/> : <ChevronDown size={13}/>} 对话</button>
        </div>
        {f.summary && <p className="vw-thread-sum">“{f.summary}”</p>}
        {chips.length > 0 && <div className="vw-chips">{chips.map(c => <span key={c} className="chip chip-on">{c}</span>)}</div>}
        <p className="vw-next"><Clock size={12}/> 下一步：{t.next_step}{t.error ? `（${t.error}）` : ''}</p>
        {open === t.id && <div className="vw-msgs">{t.messages.map((m, i) => <div key={i} className={`vw-msg ${m.direction}`}>
          <pre>{m.body}</pre><small>{new Date(m.at).toLocaleString('zh-CN', {timeZone: 'Asia/Kuala_Lumpur', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'})}{m.direction === 'out' ? ` · ${({sent: '已发出', delivered: '已送达', read: '已读', failed: '失败'} as Record<string, string>)[m.status] ?? m.status}` : ''}{m.error ? ` · ${m.error}` : ''}</small>
        </div>)}</div>}
      </div>;
    })}</div>
  </Card>;
}
