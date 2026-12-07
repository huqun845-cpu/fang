'use client';
import Link from 'next/link';
import {usePathname} from 'next/navigation';

const LINKS: [string, string][] = [['/viewing', '一句话找房 · 看房'], ['/search', '长租买房'], ['/stays', '日租'], ['/stays/settings', '设置']];

/** Top navigation; on phones it becomes a scrollable row under the header. */
export function PublicLinks() {
  const path = usePathname() ?? '';
  const active = LINKS.map(([href]) => href).filter(h => path === h || path.startsWith(`${h}/`)).sort((a, b) => b.length - a.length)[0];
  return <nav className="public-links">
    {LINKS.map(([href, label]) => <Link key={href} href={href} className={href === active ? 'on' : ''}>{label}</Link>)}
  </nav>;
}
