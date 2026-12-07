'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {Eye, KeyRound, Lock, Send} from 'lucide-react';
import {apiFetch} from '@/lib/api/client';
import {Badge, Card} from '@/components/ui/primitives';
import {OutreachSettingsCards} from '@/components/stays/outreach-settings';

interface KeyCheck {ok: boolean | null; remaining_credits?: number | null; detail?: string}
interface Integrations {
  admin_password_set: boolean;
  firecrawl: {configured: boolean; source: 'saved' | 'env' | 'none'; hint: string; check?: KeyCheck};
  telegram?: {configured: boolean; chat_id: string};
}

const SOURCE_LABEL = {saved: '在本页保存', env: '来自服务器环境变量（FIRECRAWL_API_KEY）', none: '未设置'};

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
  const formError = key.trim() && !/^fc-[A-Za-z0-9]{8,}$/.test(key.trim()) ? 'Firecrawl 密钥以 fc- 开头' : firstTime && newPassword && newPassword.length < 8 ? '管理密码至少 8 位' : '';

  return <main className="public-content stays-page" style={{maxWidth: 760}}>
    <div className="page-title">
      <div><h1>设置</h1><p>采集器通过 Firecrawl 读取各网站。在这里填 Firecrawl 密钥，它只保存在服务器上，之后不会再显示。</p></div>
      <Link className="btn btn-ghost" href="/stays">返回日租</Link>
    </div>

    <Card>
      <div className="card-heading"><b><KeyRound size={14}/> Firecrawl 密钥</b>
        {fc ? <Badge tone={!fc.configured ? 'amber' : check?.ok ? 'green' : check?.ok === false ? 'red' : 'amber'}>{!fc.configured ? '未设置' : check?.ok ? '已连接' : check?.ok === false ? '密钥被拒' : '已保存，未验证'}</Badge> : null}
      </div>
      {status.isError && <p className="stays-error">连不上后端，请检查它是否在运行。</p>}
      {fc && <div className="settings-status">
        <span>当前密钥：<b>{fc.hint || '—'}</b></span>
        <span>{SOURCE_LABEL[fc.source]}</span>
        {check?.ok && check.remaining_credits != null && <span>剩余额度：<b>{Number(check.remaining_credits).toLocaleString('en-MY')}</b></span>}
        {check && check.ok !== true && check.detail && <span className="stays-error">{check.detail}</span>}
      </div>}

      <form onSubmit={e => { e.preventDefault(); if (!formError) save.mutate(); }} className="settings-form">
        <div className="field"><label htmlFor="fk">{fc?.configured ? '新密钥' : '密钥'}</label>
          <input id="fk" type="password" autoComplete="off" placeholder="fc-…" value={key} onChange={e => setKey(e.target.value)}/></div>
        {firstTime
          ? <div className="field"><label htmlFor="np">设置管理密码</label>
              <input id="np" type="password" autoComplete="new-password" value={newPassword} onChange={e => setNewPassword(e.target.value)}/>
              <small className="stays-hint">以后修改或删除密钥时要用，至少 8 位。</small></div>
          : <div className="field"><label htmlFor="ap">管理密码</label>
              <input id="ap" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)}/></div>}
        {(formError || save.error || remove.error) && <p className="stays-error">{formError || ((save.error || remove.error) as Error).message}</p>}
        {save.isSuccess && <p className="settings-ok">{save.data.check.ok ? '已保存，Firecrawl 验证通过。' : `已保存，但暂时没法验证（${save.data.check.detail}）。下次采集会用它。`}</p>}
        <div className="stays-form-row">
          <button className="btn" type="submit" disabled={!key.trim() || !!formError || save.isPending || (firstTime ? !newPassword : !password)}>{save.isPending ? '正在验证…' : '保存密钥'}</button>
          {fc?.source === 'saved' && !firstTime && <button type="button" className="btn btn-ghost" disabled={!password || remove.isPending} onClick={() => remove.mutate()}>删除已保存的密钥</button>}
        </div>
      </form>
      <p className="stays-hint">在 firecrawl.dev 的 API Keys 页面获取密钥。保存前会先向 Firecrawl 验证，不消耗额度。</p>
    </Card>
    {status.data && <FeaturesCard firstTime={firstTime}/>}
    {status.data && <LoginCard firstTime={firstTime}/>}
    {status.data && <TelegramCard data={status.data} firstTime={firstTime}/>}
    {status.data && <OutreachSettingsCards firstTime={firstTime}/>}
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
    <div className="card-heading"><b><Send size={14}/> Telegram 提醒</b><Badge tone={tg?.configured ? 'green' : 'amber'}>{tg?.configured ? '已连接' : '未设置'}</Badge></div>
    <ol className="settings-steps">
      <li>在 Telegram 里打开 @BotFather，发送 <code>/newbot</code>，复制它给你的令牌。</li>
      <li>打开你新建的机器人，随便发一句话，比如“你好”。</li>
      <li>把令牌粘贴到下面并保存，会自动找到对话。</li>
    </ol>
    <form className="settings-form" onSubmit={e => { e.preventDefault(); save.mutate(); }}>
      <div className="field"><label htmlFor="tg">机器人令牌</label><input id="tg" type="password" autoComplete="off" placeholder="123456:ABC…" value={token} onChange={e => setToken(e.target.value)}/></div>
      {firstTime
        ? <div className="field"><label htmlFor="tgnp">设置管理密码</label><input id="tgnp" type="password" autoComplete="new-password" value={newPassword} onChange={e => setNewPassword(e.target.value)}/></div>
        : <div className="field"><label htmlFor="tgap">管理密码</label><input id="tgap" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)}/></div>}
      {err && <p className="stays-error">{err.message}</p>}
      {save.isSuccess && <p className="settings-ok">已连接 @{save.data.bot}。点“发送测试消息”检查一下。</p>}
      {test.isSuccess && <p className="settings-ok">测试消息已发送，去 Telegram 看看。</p>}
      <div className="stays-form-row">
        <button className="btn" type="submit" disabled={!token.trim() || save.isPending || (firstTime ? newPassword.length < 8 : !password)}>{save.isPending ? '连接中…' : '保存机器人'}</button>
        {tg?.configured && <button type="button" className="btn btn-ghost" disabled={!password || test.isPending} onClick={() => test.mutate()}>发送测试消息</button>}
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

/** Which parts of the site show. Hiding monthly rent keeps its data and collection running. */
function FeaturesCard({firstTime}: {firstTime: boolean}) {
  const qc = useQueryClient();
  const cfg = useQuery({queryKey: ['features'], queryFn: () => apiFetch<{rent: boolean}>('/api/v1/admin/features')});
  const [rent, setRent] = useState<boolean | null>(null);
  const [admin, setAdmin] = useState('');
  const on = rent ?? cfg.data?.rent ?? false;
  const save = useMutation({
    mutationFn: () => apiFetch<{rent: boolean}>('/api/v1/admin/features', {method: 'PUT', body: JSON.stringify({rent: on, admin_password: admin})}),
    onSuccess: data => { qc.setQueryData(['features'], data); setRent(null); setAdmin(''); },
  });
  return <Card className="settings-card">
    <div className="card-heading"><b><Eye size={14}/> 页面显示</b>
      {cfg.data && <Badge tone={cfg.data.rent ? 'green' : 'amber'}>{cfg.data.rent ? '月租显示中' : '月租已隐藏'}</Badge>}</div>
    {cfg.data && <form className="settings-form" onSubmit={e => { e.preventDefault(); save.mutate(); }}>
      <label className="login-switch">
        <input type="checkbox" checked={on} onChange={e => setRent(e.target.checked)}/>
        <span className="login-switch-track"><i/></span>
        <span><b>显示月租（长租）</b><small>关闭时首页只显示日租，导航里也不显示“长租买房”。月租房源照常采集，打开后马上能用。</small></span>
      </label>
      {firstTime ? <p className="login-note">先在上面设置管理密码，才能保存。</p>
        : <div className="field"><label htmlFor="fap">管理密码（保存设置需要）</label>
            <input id="fap" type="password" autoComplete="current-password" value={admin} onChange={e => setAdmin(e.target.value)}/></div>}
      {save.error && <p className="stays-error">{(save.error as Error).message}</p>}
      {save.isSuccess && <p className="settings-ok">已保存。</p>}
      <div className="stays-form-row">
        <button className="btn" type="submit" disabled={on === cfg.data.rent || !admin || save.isPending}>{save.isPending ? '保存中…' : '保存'}</button>
      </div>
    </form>}
  </Card>;
}
