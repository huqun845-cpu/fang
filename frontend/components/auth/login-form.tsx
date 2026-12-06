'use client';
import {useEffect, useState} from 'react';
import {useSearchParams} from 'next/navigation';
import {BedDouble, BellRing, Eye, EyeOff, Lock, MessageSquareText, TrainFront} from 'lucide-react';

const FEATURES = [
  {icon: MessageSquareText, title: '一句话找房', text: '“吉隆坡两房 2500 以内近地铁”，秒出答案'},
  {icon: BedDouble, title: '日租全网比价', text: 'Booking、Airbnb、Agoda 同一套房放在一起比'},
  {icon: BellRing, title: '降价和新房提醒', text: '符合条件的新房源、降价，第一时间推到 Telegram'},
  {icon: TrainFront, title: '362 个轨道站', text: 'MRT、LRT、LRT3、KTM，步行几分钟一目了然'},
];

/** Only same-site paths, so a crafted link cannot bounce a signed-in visitor to another site. */
function safeNext(raw: string | null) {
  return raw && raw.startsWith('/') && !raw.startsWith('//') && !raw.startsWith('/login') ? raw : '/ask';
}

export function LoginForm() {
  const next = safeNext(useSearchParams().get('next'));
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    fetch('/api/backend/api/v1/auth/me', {cache: 'no-store'}).then(r => r.ok ? r.json() : null).then(me => {
      if (!me) return;
      if (me.signed_in) window.location.replace(next);
    }).catch(() => undefined);
  }, [next]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const r = await fetch('/api/backend/api/v1/auth/login', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({username, password, remember}),
      });
      if (r.ok) { window.location.replace(next); return; }
      const body = await r.json().catch(() => null);
      setError(body?.detail && typeof body.detail === 'string' ? body.detail : '登录失败，请稍后再试');
      setPassword('');
    } catch {
      setError('连不上服务器，请检查网络');
    } finally {
      setBusy(false);
    }
  }

  return <div className="login-page">
    <aside className="login-hero">
      <div className="brand login-brand"><span className="brand-mark">K</span><span><b>KL Stay Finder</b><small>STAY SMARTER</small></span></div>
      <div className="login-pitch">
        <h1>马来西亚找房，<br/>一句话就够。</h1>
        <p>长租、买房、日租，各大网站的房源自动汇总，每小时更新。</p>
        <ul>
          {FEATURES.map(({icon: Icon, title, text}) => <li key={title}>
            <span className="login-icon"><Icon size={17}/></span>
            <span><b>{title}</b><small>{text}</small></span>
          </li>)}
        </ul>
      </div>
      <small className="login-foot">PropertyGuru · iProperty · Mudah · EdgeProp · Carousell · Booking · Airbnb · Agoda</small>
    </aside>

    <main className="login-main">
      <form className="login-card" onSubmit={submit}>
        <div className="brand login-brand-mobile"><span className="brand-mark">K</span><span><b>KL Stay Finder</b><small>STAY SMARTER</small></span></div>
        <span className="login-lock"><Lock size={20}/></span>
        <h2>欢迎回来</h2>
        <p className="login-sub">登录进入你的找房工作台</p>

        <label className="login-label" htmlFor="username">账号</label>
        <div className="login-input login-input-user">
          <input id="username" autoComplete="username" autoFocus required value={username}
                 onChange={e => { setUsername(e.target.value); setError(''); }} placeholder="账号"/>
        </div>

        <label className="login-label" htmlFor="password">密码</label>
        <div className={`login-input ${error ? 'has-error' : ''}`}>
          <input id="password" type={show ? 'text' : 'password'} autoComplete="current-password" required
                 value={password} onChange={e => { setPassword(e.target.value); setError(''); }} placeholder="••••••••"/>
          <button type="button" className="login-eye" aria-label={show ? '隐藏密码' : '显示密码'} onClick={() => setShow(!show)}>
            {show ? <EyeOff size={16}/> : <Eye size={16}/>}
          </button>
        </div>
        {error && <p role="alert" className="login-error">{error}</p>}

        <label className="login-remember">
          <input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)}/> 30 天内记住我
        </label>

        <button className="btn login-submit" disabled={busy || !password || !username}>{busy ? <span className="login-spinner"/> : '登录'}</button>
        <p className="login-hint">账号和密码可以在“日租 → 设置 → 网站登录”里修改。</p>
      </form>
    </main>
  </div>;
}
