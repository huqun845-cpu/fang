'use client';
import {useEffect, useState} from 'react';
import {LogOut} from 'lucide-react';

/** Shown only when the site has sign-in turned on. */
export function LogoutButton() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    fetch('/api/backend/api/v1/auth/me', {cache: 'no-store'}).then(r => r.ok ? r.json() : null)
      .then(me => setOn(Boolean(me?.required && me?.signed_in))).catch(() => undefined);
  }, []);
  if (!on) return null;
  async function out() {
    await fetch('/api/backend/api/v1/auth/logout', {method: 'POST'}).catch(() => undefined);
    window.location.href = '/login';
  }
  return <button type="button" className="btn btn-ghost" onClick={out}><LogOut size={13}/> 退出</button>;
}
