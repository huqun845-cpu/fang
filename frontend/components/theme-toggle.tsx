'use client';
import {useEffect, useState} from 'react';
import {Monitor, Moon, Sun} from 'lucide-react';

type Mode = 'auto' | 'light' | 'dark';
const NEXT: Record<Mode, Mode> = {auto: 'dark', dark: 'light', light: 'auto'};
const LABEL: Record<Mode, string> = {auto: '跟随系统', dark: '深色', light: '浅色'};

export function applyTheme(mode: Mode) {
  const dark = mode === 'dark' || (mode === 'auto' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#0f1726' : '#315efb');
}

/** Light, dark or follow the system; remembered on this device. */
export function ThemeToggle() {
  const [mode, setMode] = useState<Mode>('auto');
  useEffect(() => {
    const saved = (localStorage.getItem('theme') as Mode | null) ?? 'auto';
    setMode(saved);
    applyTheme(saved);
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = () => applyTheme((localStorage.getItem('theme') as Mode | null) ?? 'auto');
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);
  const next = () => { const m = NEXT[mode]; setMode(m); localStorage.setItem('theme', m); applyTheme(m); };
  const Icon = mode === 'dark' ? Moon : mode === 'light' ? Sun : Monitor;
  return <button type="button" className="theme-toggle" onClick={next} aria-label={`界面颜色：${LABEL[mode]}，点一下切换`} title={`界面颜色：${LABEL[mode]}`}><Icon size={16}/></button>;
}
