'use client';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useFeatures} from '@/lib/features';

const LINKS: [string, string][] = [['/viewing', '一句话找房 · 看房'], ['/search', '长租买房'], ['/stays', '日租'], ['/stays/settings', '设置']];

/** Top navigation; on phones it becomes a scrollable row under the header. */
export function PublicLinks() {
  const path = usePathname() ?? '';
  const {rent} = useFeatures();
  const links = LINKS.filter(([href]) => rent || href !== '/search');
  const active = links.map(([href]) => href).filter(h => path === h || path.startsWith(`${h}/`)).sort((a, b) => b.length - a.length)[0];
  return <nav className="public-links">
    {links.map(([href, label]) => <Link key={href} href={href} className={href === active ? 'on' : ''}>{label}</Link>)}
  </nav>;
}
