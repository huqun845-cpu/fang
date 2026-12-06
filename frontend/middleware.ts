import {NextRequest, NextResponse} from 'next/server';

// With SITE_LOGIN=true every page needs the sign-in cookie. This only checks that the cookie is
// there; the API checks its signature on every call, and a 401 there sends the browser to /login.
const COOKIE = 'fang_session';

export function middleware(req: NextRequest) {
  if (process.env.SITE_LOGIN !== 'true' || req.cookies.get(COOKIE)?.value) return NextResponse.next();
  const url = new URL('/login', req.url);
  const next = req.nextUrl.pathname + req.nextUrl.search;
  if (next !== '/') url.searchParams.set('next', next);
  return NextResponse.redirect(url);
}

export const config = {matcher: ['/((?!login|api/|_next/|favicon|icon|robots).*)']};
