import {NextResponse} from 'next/server';
import {z} from 'zod';
import {env} from '@/lib/config/env';
import {routeRequest, routeResult} from '@/lib/stays/route-schema';

const upstreamRoute = z.object({
  routes: z.array(z.object({
    distance: z.number(),
    duration: z.number(),
    geometry: z.object({
      coordinates: z.array(z.tuple([z.number(), z.number()])).min(2).max(25000),
    }),
  })).min(1),
});
let activeRequests = 0;
const headers = {'Cache-Control': 'no-store'};
const error = (status: number, message: string) => NextResponse.json({message}, {status, headers});

async function readSmallJson(request: Request): Promise<unknown> {
  const reader = request.body?.getReader();
  if (!reader) return null;
  const decoder = new TextDecoder();
  let size = 0;
  let content = '';
  while (true) {
    const {value, done} = await reader.read();
    if (done) return JSON.parse(content + decoder.decode());
    size += value.byteLength;
    if (size > 1024) {
      await reader.cancel();
      return null;
    }
    content += decoder.decode(value, {stream: true});
  }
}

export async function POST(request: Request) {
  if (request.headers.get('sec-fetch-site') === 'cross-site') return error(403, '请在本站发起路线查询。');
  if (!request.headers.get('content-type')?.toLowerCase().startsWith('application/json')) return error(415, '无效的路线请求。');
  const service = process.env.VALHALLA_URL;
  if (!service) return error(503, '站内路线服务暂不可用。');
  const parsed = routeRequest.safeParse(await readSmallJson(request).catch(() => null));
  if (!parsed.success) return error(400, '请选择大吉隆坡范围内的起点和终点。');
  if (activeRequests >= 8) return error(429, '路线查询较多，请稍后重试。');
  activeRequests++;
  try {
    const {origin, destination, mode} = parsed.data;
    const auth = await fetch(new URL('/api/v1/auth/me', env.apiBaseUrl), {
      headers: {cookie: request.headers.get('cookie') ?? ''}, cache: 'no-store', signal: AbortSignal.timeout(3000),
    });
    if (!auth.ok) return error(503, '暂时无法验证会话。');
    if ((await auth.json()).signed_in !== true) return error(401, '请先登录再使用站内导航。');
    const response = await fetch(new URL('/route', service), {
      method: 'POST',
      body: JSON.stringify({locations: [origin, destination], costing: mode, format: 'osrm', shape_format: 'geojson'}),
      headers: {'Content-Type': 'application/json'}, cache: 'no-store', signal: AbortSignal.timeout(7000),
    });
    if (response.status === 400 || response.status === 404) return error(422, '这两个地点之间没有找到可通行的路线。');
    if (!response.ok) return error(503, '站内路线服务暂不可用。');
    const route = upstreamRoute.parse(await response.json()).routes[0];
    return NextResponse.json(routeResult.parse({
      distanceMeters: route.distance, durationSeconds: route.duration,
      points: route.geometry.coordinates.map(([lon, lat]) => [lat, lon]),
    }), {headers});
  } catch {
    return error(503, '路线查询失败，请稍后再试。');
  } finally {
    activeRequests--;
  }
}
