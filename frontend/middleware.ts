import {NextRequest, NextResponse} from 'next/server';

// When the site login is switched on (settings page), every page needs the sign-in cookie.
// This only checks that the cookie is there; the API checks its signature on every call, and a
// 401 there sends the browser to /login.
const COOKIE = 'fang_session';
let cached: {required: boolean; at: number} | null = null;

async function loginRequired(): Promise<boolean> {
  if (cached && Date.now() - cached.at < 5000) return cached.required;
  try {
    const base = process.env.API_BASE_URL ?? 'http://localhost:8000';
    const r = await fetch(new URL('/api/v1/auth/me', base), {cache: 'no-store'});
    const required = r.ok ? Boolean((await r.json()).required) : false;
    cached = {required, at: Date.now()};
    return required;
  } catch {
    return cached?.required ?? false;
  }
}

export async function middleware(req: NextRequest) {
  if (req.cookies.get(COOKIE)?.value || !(await loginRequired())) return NextResponse.next();
  const url = new URL('/login', req.url);
  const next = req.nextUrl.pathname + req.nextUrl.search;
  if (next !== '/') url.searchParams.set('next', next);
  return NextResponse.redirect(url);
}

export const config = {matcher: ['/((?!login|api/|_next/|favicon|icon|robots|manifest.webmanifest|sw.js).*)']};
