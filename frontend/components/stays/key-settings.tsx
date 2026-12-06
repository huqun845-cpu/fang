'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {KeyRound, Lock, Send} from 'lucide-react';
import {apiFetch} from '@/lib/api/client';
import {Badge, Card} from '@/components/ui/primitives';

interface KeyCheck {ok: boolean | null; remaining_credits?: number | null; detail?: string}
interface Integrations {
  admin_password_set: boolean;
  firecrawl: {configured: boolean; source: 'saved' | 'env' | 'none'; hint: string; check?: KeyCheck};
  telegram?: {configured: boolean; chat_id: string};
}

const SOURCE_LABEL = {saved: 'Saved on this page', env: 'From the server environment (FIRECRAWL_API_KEY)', none: 'Not set'};

export function KeySettings() {
  const qc = useQueryClient();
  const [key, setKey] = useState('');
  const [password, setPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const status = useQuery({
    queryKey: ['integrations'],
    queryFn: () => apiFetch<Integrations>('/api/v1/admin/integrations?check=true'),
    retry: false,
  });
  const firstTime = status.data ? !status.data.admin_password_set : false;
  const save = useMutation({
    mutationFn: () => apiFetch<{hint: string; check: KeyCheck}>('/api/v1/admin/integrations/firecrawl', {
      method: 'PUT',
      body: JSON.stringify({key: key.trim(), admin_password: password, new_admin_password: firstTime ? newPassword : ''}),
    }),
    onSuccess: () => { setKey(''); setPassword(''); setNewPassword(''); qc.invalidateQueries({queryKey: ['integrations']}); },
  });
  const remove = useMutation({
    mutationFn: () => apiFetch('/api/v1/admin/integrations/firecrawl/delete', {method: 'POST', body: JSON.stringify({admin_password: password})}),
    onSuccess: () => { setPassword(''); qc.invalidateQueries({queryKey: ['integrations']}); },
  });
  const fc = status.data?.firecrawl;
  const check = fc?.check;
  const formError = key.trim() && !/^fc-[A-Za-z0-9]{8,}$/.test(key.trim()) ? 'A Firecrawl key starts with fc-' : firstTime && newPassword && newPassword.length < 8 ? 'Use at least 8 characters for the admin password' : '';

  return <main className="public-content stays-page" style={{maxWidth: 760}}>
    <div className="page-title">
      <div><h1>Settings</h1><p>The collectors read Booking.com, Airbnb and Agoda through Firecrawl. Add your Firecrawl key here; it is kept on the server and never shown again.</p></div>
      <Link className="btn btn-ghost" href="/stays">Back to short stays</Link>
    </div>

    <Card>
      <div className="card-heading"><b><KeyRound size={14}/> Firecrawl API key</b>
        {fc ? <Badge tone={!fc.configured ? 'amber' : check?.ok ? 'green' : check?.ok === false ? 'red' : 'amber'}>{!fc.configured ? 'NOT SET' : check?.ok ? 'CONNECTED' : check?.ok === false ? 'KEY REJECTED' : 'SAVED, NOT CHECKED'}</Badge> : null}
      </div>
      {status.isError && <p className="stays-error">Could not reach the backend. Check that it is running.</p>}
      {fc && <div className="settings-status">
        <span>Current key: <b>{fc.hint || '—'}</b></span>
        <span>{SOURCE_LABEL[fc.source]}</span>
        {check?.ok && check.remaining_credits != null && <span>Remaining credits: <b>{Number(check.remaining_credits).toLocaleString('en-MY')}</b></span>}
        {check && check.ok !== true && check.detail && <span className="stays-error">{check.detail}</span>}
      </div>}

      <form onSubmit={e => { e.preventDefault(); if (!formError) save.mutate(); }} className="settings-form">
        <div className="field"><label htmlFor="fk">{fc?.configured ? 'NEW KEY' : 'KEY'}</label>
          <input id="fk" type="password" autoComplete="off" placeholder="fc-…" value={key} onChange={e => setKey(e.target.value)}/></div>
        {firstTime
          ? <div className="field"><label htmlFor="np">CHOOSE AN ADMIN PASSWORD</label>
              <input id="np" type="password" autoComplete="new-password" value={newPassword} onChange={e => setNewPassword(e.target.value)}/>
              <small className="stays-hint">Needed to change or remove the key later. At least 8 characters.</small></div>
          : <div className="field"><label htmlFor="ap">ADMIN PASSWORD</label>
              <input id="ap" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)}/></div>}
        {(formError || save.error || remove.error) && <p className="stays-error">{formError || ((save.error || remove.error) as Error).message}</p>}
        {save.isSuccess && <p className="settings-ok">{save.data.check.ok ? 'Saved. Firecrawl accepted the key.' : `Saved, but it could not be checked yet (${save.data.check.detail}). It will be used for the next collection.`}</p>}
        <div className="stays-form-row">
          <button className="btn" type="submit" disabled={!key.trim() || !!formError || save.isPending || (firstTime ? !newPassword : !password)}>{save.isPending ? 'Checking key…' : 'Save key'}</button>
          {fc?.source === 'saved' && !firstTime && <button type="button" className="btn btn-ghost" disabled={!password || remove.isPending} onClick={() => remove.mutate()}>Remove saved key</button>}
        </div>
      </form>
      <p className="stays-hint">Get a key at firecrawl.dev → API Keys. The key is checked with Firecrawl before it is saved, which costs no credits.</p>
    </Card>
    {status.data && <LoginCard firstTime={firstTime}/>}
    {status.data && <TelegramCard data={status.data} firstTime={firstTime}/>}
  </main>;
}

function TelegramCard({data, firstTime}: {data: Integrations; firstTime: boolean}) {
  const qc = useQueryClient();
  const [token, setToken] = useState('');
  const [password, setPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const tg = data.telegram;
  const save = useMutation({
    mutationFn: () => apiFetch<{bot: string; chat_id: string}>('/api/v1/admin/integrations/telegram', {
      method: 'PUT', body: JSON.stringify({bot_token: token.trim(), admin_password: password, new_admin_password: firstTime ? newPassword : ''}),
    }),
    onSuccess: () => { setToken(''); qc.invalidateQueries({queryKey: ['integrations']}); },
  });
  const test = useMutation({
    mutationFn: () => apiFetch('/api/v1/admin/integrations/telegram/test', {method: 'POST', body: JSON.stringify({admin_password: password})}),
  });
  const err = (save.error || test.error) as Error | null;
  return <Card className="settings-card">
    <div className="card-heading"><b><Send size={14}/> Telegram alerts</b><Badge tone={tg?.configured ? 'green' : 'amber'}>{tg?.configured ? 'CONNECTED' : 'NOT SET'}</Badge></div>
    <ol className="settings-steps">
      <li>In Telegram, open @BotFather, send <code>/newbot</code> and copy the token it gives you.</li>
      <li>Open your new bot and send it any message, such as “hi”.</li>
      <li>Paste the token below and save. The chat is found automatically.</li>
    </ol>
    <form className="settings-form" onSubmit={e => { e.preventDefault(); save.mutate(); }}>
      <div className="field"><label htmlFor="tg">BOT TOKEN</label><input id="tg" type="password" autoComplete="off" placeholder="123456:ABC…" value={token} onChange={e => setToken(e.target.value)}/></div>
      {firstTime
        ? <div className="field"><label htmlFor="tgnp">CHOOSE AN ADMIN PASSWORD</label><input id="tgnp" type="password" autoComplete="new-password" value={newPassword} onChange={e => setNewPassword(e.target.value)}/></div>
        : <div className="field"><label htmlFor="tgap">ADMIN PASSWORD</label><input id="tgap" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)}/></div>}
      {err && <p className="stays-error">{err.message}</p>}
      {save.isSuccess && <p className="settings-ok">Connected to @{save.data.bot}. Press “Send test message” to check.</p>}
      {test.isSuccess && <p className="settings-ok">Test message sent. Check Telegram.</p>}
      <div className="stays-form-row">
        <button className="btn" type="submit" disabled={!token.trim() || save.isPending || (firstTime ? newPassword.length < 8 : !password)}>{save.isPending ? 'Connecting…' : 'Save bot'}</button>
        {tg?.configured && <button type="button" className="btn btn-ghost" disabled={!password || test.isPending} onClick={() => test.mutate()}>Send test message</button>}
      </div>
    </form>
  </Card>;
}

interface LoginConfig {enabled: boolean; username: string; default_password: boolean}

function LoginCard({firstTime}: {firstTime: boolean}) {
  const qc = useQueryClient();
  const cfg = useQuery({queryKey: ['login-settings'], queryFn: () => apiFetch<LoginConfig>('/api/v1/admin/login'), retry: false});
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [username, setUsername] = useState('');
  const [newPw, setNewPw] = useState('');
  const [confirm, setConfirm] = useState('');
  const [admin, setAdmin] = useState('');
  const [newAdmin, setNewAdmin] = useState('');
  const on = enabled ?? cfg.data?.enabled ?? false;
  const save = useMutation({
    mutationFn: () => apiFetch<LoginConfig>('/api/v1/admin/login', {method: 'PUT', body: JSON.stringify({
      enabled: on, username: username.trim(), new_password: newPw,
      admin_password: admin, new_admin_password: firstTime ? newAdmin : '',
    })}),
    onSuccess: data => {
      qc.setQueryData(['login-settings'], data);
      setEnabled(null); setUsername(''); setNewPw(''); setConfirm(''); setAdmin(''); setNewAdmin('');
      // Changing the login signs everyone out, this browser included.
      if (data.enabled) window.location.href = '/login?next=/stays/settings';
    },
  });
  const error = newPw && newPw.length < 6 ? '新密码至少 6 位' : newPw !== confirm && confirm ? '两次输入的新密码不一样' : '';
  const changed = cfg.data && (on !== cfg.data.enabled || username.trim() || newPw);
  const authOk = firstTime ? newAdmin.length >= 8 : !!admin;

  return <Card className="settings-card">
    <div className="card-heading"><b><Lock size={14}/> 网站登录</b>
      {cfg.data && <Badge tone={cfg.data.enabled ? 'green' : 'amber'}>{cfg.data.enabled ? '已开启' : '已关闭'}</Badge>}</div>
    {cfg.data && <form className="settings-form" onSubmit={e => { e.preventDefault(); if (!error) save.mutate(); }}>
      <label className="login-switch">
        <input type="checkbox" checked={on} onChange={e => setEnabled(e.target.checked)}/>
        <span className="login-switch-track"><i/></span>
        <span><b>打开网站前要先登录</b><small>当前账号：{cfg.data.username}{cfg.data.default_password ? '（还是默认密码 123456）' : ''}</small></span>
      </label>
      {!on && <p className="login-note">登录关闭时，任何知道网址的人都能打开网站、搜索和发起采集，会消耗你的 Firecrawl 额度。建议开启。</p>}
      {on && cfg.data.default_password && !newPw && <p className="login-note">默认密码 123456 很容易被猜到。开启登录时请顺便改一个新密码。</p>}
      <div className="field"><label htmlFor="lu">账号（不改就留空）</label>
        <input id="lu" autoComplete="off" placeholder={cfg.data.username} value={username} onChange={e => setUsername(e.target.value)}/></div>
      <div className="field"><label htmlFor="lp">新密码（不改就留空）</label>
        <input id="lp" type="password" autoComplete="new-password" value={newPw} onChange={e => setNewPw(e.target.value)}/></div>
      {newPw && <div className="field"><label htmlFor="lc">再输一次新密码</label>
        <input id="lc" type="password" autoComplete="new-password" value={confirm} onChange={e => setConfirm(e.target.value)}/></div>}
      {firstTime
        ? <div className="field"><label htmlFor="lnap">设置管理密码（以后改设置要用，至少 8 位）</label>
            <input id="lnap" type="password" autoComplete="new-password" value={newAdmin} onChange={e => setNewAdmin(e.target.value)}/></div>
        : <div className="field"><label htmlFor="lap">管理密码（保存设置需要）</label>
            <input id="lap" type="password" autoComplete="current-password" value={admin} onChange={e => setAdmin(e.target.value)}/></div>}
      {(error || save.error) && <p className="stays-error">{error || (save.error as Error).message}</p>}
      {save.isSuccess && <p className="settings-ok">已保存。</p>}
      <div className="stays-form-row">
        <button className="btn" type="submit" disabled={!changed || !!error || (newPw !== '' && newPw !== confirm) || !authOk || save.isPending}>{save.isPending ? '保存中…' : '保存登录设置'}</button>
      </div>
    </form>}
  </Card>;
}
