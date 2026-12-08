import type {Metadata, Viewport} from 'next';
import './globals.css';
import './dark.css';
import {Providers} from '@/components/providers';

export const metadata: Metadata = {
  title: '马来西亚找房助手',
  description: '吉隆坡地铁周边日租：一句话找房、收藏对比、问房东',
  manifest: '/manifest.webmanifest',
  icons: {icon: '/icons/icon-192.png', apple: '/icons/apple-touch-icon.png'},
  appleWebApp: {capable: true, title: '找房助手', statusBarStyle: 'default'},
};
export const viewport: Viewport = {themeColor: '#315efb', width: 'device-width', initialScale: 1};

/** Set the colour scheme before the first paint, so a dark-mode user never sees a white flash. */
const THEME_BOOT = `try{var m=localStorage.getItem('theme')||'auto';var d=m==='dark'||(m==='auto'&&matchMedia('(prefers-color-scheme: dark)').matches);document.documentElement.dataset.theme=d?'dark':'light'}catch(e){}`;

export default function RootLayout({children}: {children: React.ReactNode}) {
  return <html lang="zh-CN" suppressHydrationWarning>
    <head><script dangerouslySetInnerHTML={{__html: THEME_BOOT}}/></head>
    <body><Providers>{children}</Providers></body>
  </html>;
}
