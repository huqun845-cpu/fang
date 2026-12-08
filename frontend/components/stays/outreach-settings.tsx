'use client';
import {useState} from 'react';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {Bot, MessageCircle} from 'lucide-react';
import {apiFetch} from '@/lib/api/client';
import {Badge, Card} from '@/components/ui/primitives';

export const GUIDE_URL = 'https://github.com/huqun845-cpu/fang/blob/feat/listing-collector-frontend/docs/whatsapp-setup.md';

interface OutreachSettings {
  whatsapp: {configured: boolean; phone_number_id: string; token_hint: string; verify_token_set: boolean; app_secret_set: boolean;
    template: string; template_lang: string; template_params: number};
  ai: {configured: boolean; hint: string; model: string};
}

function webhookUrl(): string {
  return typeof window === 'undefined' ? '' : `${window.location.origin}/api/backend/api/v1/outreach/webhook`;
}

/** WhatsApp Cloud API from the user's own number, and the AI key that reads landlord replies. */
export function OutreachSettingsCards({firstTime}: {firstTime: boolean}) {
  const cfg = useQuery({queryKey: ['outreach-settings'], queryFn: () => apiFetch<OutreachSettings>('/api/v1/admin/integrations/outreach'), retry: false});
  if (!cfg.data) return null;
  return <>
    <WhatsAppCard data={cfg.data} firstTime={firstTime}/>
    <AiCard data={cfg.data} firstTime={firstTime}/>
  </>;
}

function AdminField({id, firstTime, value, setValue}: {id: string; firstTime: boolean; value: string; setValue: (v: string) => void}) {
  return firstTime
    ? <div className="field"><label htmlFor={id}>设置管理密码（至少 8 位）</label><input id={id} type="password" autoComplete="new-password" value={value} onChange={e => setValue(e.target.value)}/></div>
    : <div className="field"><label htmlFor={id}>管理密码（保存需要）</label><input id={id} type="password" autoComplete="current-password" value={value} onChange={e => setValue(e.target.value)}/></div>;
}

function WhatsAppCard({data, firstTime}: {data: OutreachSettings; firstTime: boolean}) {
  const qc = useQueryClient();
  const wa = data.whatsapp;
  const [f, setF] = useState({token: '', phone_number_id: '', verify_token: '', app_secret: '', template: '', template_lang: '', template_params: wa.template_params});
  const [admin, setAdmin] = useState('');
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({...f, [k]: k === 'template_params' ? Number(e.target.value) : e.target.value});
  const save = useMutation({
    mutationFn: () => apiFetch<OutreachSettings & {check: {display_phone?: string; name?: string} | null}>('/api/v1/admin/integrations/whatsapp', {
      method: 'PUT', body: JSON.stringify({...f, admin_password: firstTime ? '' : admin, new_admin_password: firstTime ? admin : ''})}),
    onSuccess: () => {
      setF({...f, token: '', phone_number_id: '', verify_token: '', app_secret: '', template: '', template_lang: ''}); setAdmin('');
      qc.invalidateQueries({queryKey: ['outreach-settings']}); qc.invalidateQueries({queryKey: ['outreach-status']});
    },
  });
  const changed = f.token || f.phone_number_id || f.verify_token || f.app_secret || f.template || f.template_lang || f.template_params !== wa.template_params;
  const [copied, setCopied] = useState(false);
  return <Card className="settings-card">
    <div className="card-heading"><b><MessageCircle size={14}/> WhatsApp 官方接口（用你自己的号码发）</b>
      <Badge tone={wa.configured ? 'green' : 'amber'}>{wa.configured ? '已接入' : '未接入'}</Badge></div>
    <p className="stays-hint">接入后，在“看房指挥台 → WhatsApp 问询台”勾选房源，预览后点一次“全部发送”，消息从你的商业号码发出；房东回复会自动读进对比表。没接入时照常用“打开 WhatsApp 发送”。每一项去哪里拿，见 <a href={GUIDE_URL} target="_blank" rel="noreferrer">开通指南</a>。</p>
    <div className="field"><label>Webhook 回调地址（填到 Meta 后台）</label>
      <div className="stays-form-row"><code className="settings-code">{webhookUrl()}</code>
        <button type="button" className="btn btn-ghost" onClick={async () => { await navigator.clipboard.writeText(webhookUrl()).catch(() => undefined); setCopied(true); }}>{copied ? '已复制' : '复制'}</button></div></div>
    <form className="settings-form" onSubmit={e => { e.preventDefault(); save.mutate(); }}>
      <div className="field"><label htmlFor="wat">永久访问令牌（System User Token）{wa.token_hint && <small> 已保存 {wa.token_hint}</small>}</label>
        <input id="wat" type="password" autoComplete="off" placeholder={wa.token_hint ? '不改就留空' : 'EAAG…'} value={f.token} onChange={set('token')}/></div>
      <div className="field"><label htmlFor="wap">电话号码编号（Phone number ID）</label>
        <input id="wap" inputMode="numeric" autoComplete="off" placeholder={wa.phone_number_id || '一串数字'} value={f.phone_number_id} onChange={set('phone_number_id')}/></div>
      <div className="field"><label htmlFor="was">应用密钥（App Secret，用来确认回复真是 Meta 发来的）{wa.app_secret_set && <small> 已保存</small>}</label>
        <input id="was" type="password" autoComplete="off" placeholder={wa.app_secret_set ? '不改就留空' : ''} value={f.app_secret} onChange={set('app_secret')}/></div>
      <div className="field"><label htmlFor="wav">Webhook 验证令牌（自己随便定一串，和 Meta 后台填一样的）{wa.verify_token_set && <small> 已保存</small>}</label>
        <input id="wav" type="password" autoComplete="off" placeholder={wa.verify_token_set ? '不改就留空' : '例如 fang-2026-abc'} value={f.verify_token} onChange={set('verify_token')}/></div>
      <div className="field"><label htmlFor="wan">问询模板名（审核通过的模板）</label>
        <input id="wan" autoComplete="off" placeholder={wa.template || 'fang_inquiry'} value={f.template} onChange={set('template')}/></div>
      <div className="stays-form-row">
        <div className="field"><label htmlFor="wal">模板语言代码</label>
          <input id="wal" autoComplete="off" placeholder={wa.template_lang || 'zh_CN'} value={f.template_lang} onChange={set('template_lang')}/></div>
        <div className="field"><label htmlFor="wpc">模板变量个数</label>
          <select id="wpc" value={f.template_params} onChange={set('template_params')}>
            <option value={2}>2 个：{'{{1}}'} 房源 + {'{{2}}'} 问题（推荐）</option>
            <option value={1}>1 个：{'{{1}}'} 房源（问题在对方回复后自动补发）</option>
            <option value={0}>没有变量（问题在对方回复后自动补发）</option>
          </select></div>
      </div>
      <AdminField id="waa" firstTime={firstTime} value={admin} setValue={setAdmin}/>
      {save.error && <p className="stays-error">{(save.error as Error).message}</p>}
      {save.isSuccess && <p className="settings-ok">已保存{save.data.check?.display_phone ? `，Meta 确认号码 ${save.data.check.display_phone}${save.data.check.name ? `（${save.data.check.name}）` : ''}` : ''}。</p>}
      <div className="stays-form-row">
        <button className="btn" type="submit" disabled={!changed || (firstTime ? admin.length < 8 : !admin) || save.isPending}>{save.isPending ? '验证中…' : '保存 WhatsApp 设置'}</button>
      </div>
    </form>
  </Card>;
}

function AiCard({data, firstTime}: {data: OutreachSettings; firstTime: boolean}) {
  const qc = useQueryClient();
  const [key, setKey] = useState('');
  const [admin, setAdmin] = useState('');
  const save = useMutation({
    mutationFn: () => apiFetch<{hint: string; check: {ok: boolean | null; detail?: string}}>('/api/v1/admin/integrations/anthropic', {
      method: 'PUT', body: JSON.stringify({key: key.trim(), admin_password: firstTime ? '' : admin, new_admin_password: firstTime ? admin : ''})}),
    onSuccess: () => { setKey(''); setAdmin(''); qc.invalidateQueries({queryKey: ['outreach-settings']}); qc.invalidateQueries({queryKey: ['outreach-status']}); },
  });
  return <Card className="settings-card">
    <div className="card-heading"><b><Bot size={14}/> AI 读懂房东回复</b>
      <Badge tone={data.ai.configured ? 'green' : 'amber'}>{data.ai.configured ? `已设置 ${data.ai.hint}` : '未设置（用简单规则）'}</Badge></div>
    <p className="stays-hint">房东用中文、英文或马来文回复，AI（{data.ai.model}）会读出押金、能不能看房、哪天有空、照片是不是实拍，填进对比表。没填密钥时用简单规则识别，准确度低一些。密钥在 console.anthropic.com 的 API Keys 页面创建，按用量计费，读一条回复只用很少的量。</p>
    <form className="settings-form" onSubmit={e => { e.preventDefault(); save.mutate(); }}>
      <div className="field"><label htmlFor="aik">Anthropic API 密钥</label>
        <input id="aik" type="password" autoComplete="off" placeholder="sk-ant-…" value={key} onChange={e => setKey(e.target.value)}/></div>
      <AdminField id="aia" firstTime={firstTime} value={admin} setValue={setAdmin}/>
      {save.error && <p className="stays-error">{(save.error as Error).message}</p>}
      {save.isSuccess && <p className="settings-ok">已保存 {save.data.hint}{save.data.check.ok === null ? `（${save.data.check.detail}）` : ''}。</p>}
      <div className="stays-form-row">
        <button className="btn" type="submit" disabled={key.trim().length < 20 || (firstTime ? admin.length < 8 : !admin) || save.isPending}>{save.isPending ? '验证中…' : '保存 AI 密钥'}</button>
      </div>
    </form>
  </Card>;
}
