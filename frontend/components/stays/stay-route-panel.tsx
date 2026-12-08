'use client';

import dynamic from 'next/dynamic';
import {useEffect, useRef, useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {Navigation, Train} from 'lucide-react';
import {apiFetch} from '@/lib/api/client';
import {stayAsItem} from '@/lib/stays/extra';
import {stayNavigation} from '@/lib/stays/navigation';
import {inRouteArea, movedMeters, type RouteMode, type RoutePoint, type StayRoute} from '@/lib/stays/route';
import type {Stay} from '@/lib/stays/types';

const ListingMap = dynamic(() => import('@/components/viewing/listing-map'), {
  ssr: false, loading: () => <div className="vw-map-small">地图加载中…</div>,
});
type Station = RoutePoint & {line: string; name: string};

export function StayRoutePanel({stay, checkOut, saved, planRoute}: {
  stay: Stay; checkOut: string; saved: boolean; planRoute?: boolean;
}) {
  const destination = {lat: stay.lat, lon: stay.lon};
  const canRoute = inRouteArea(stay.lat, stay.lon);
  const [source, setSource] = useState<'station' | 'gps' | null>(planRoute && stay.station ? 'station' : null);
  const [mode, setMode] = useState<RouteMode>('pedestrian');
  const [position, setPosition] = useState<RoutePoint>();
  const [start, setStart] = useState<{point: RoutePoint; at: number}>();
  const [locationMessage, setLocationMessage] = useState('');
  const routes = stayNavigation(stay);
  const item = stayAsItem(stay, checkOut);
  const panel = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!planRoute) return;
    const frame = requestAnimationFrame(() => panel.current?.focus());
    return () => cancelAnimationFrame(frame);
  }, [planRoute]);

  const stations = useQuery({
    queryKey: ['stations'], queryFn: () => apiFetch<Station[]>('/api/v1/homes/stations'),
    staleTime: Infinity, enabled: source === 'station' && canRoute,
  });
  const station = stations.data?.find(entry => entry.name === stay.station && entry.line === stay.station_line);
  const origin = source === 'gps' ? start?.point : source === 'station' ? station : undefined;
  const costing = source === 'station' ? 'pedestrian' : mode;
  const route = useQuery<StayRoute, Error>({
    queryKey: ['stay-route', source, costing, origin?.lat, origin?.lon, stay.lat, stay.lon],
    enabled: canRoute && !!origin,
    retry: false,
    refetchOnWindowFocus: false,
    gcTime: 0,
    placeholderData: (previous, query) => (
      source === 'gps' && query?.queryKey[1] === source && query.queryKey[2] === costing
        ? previous : undefined
    ),
    queryFn: async ({signal}) => {
      const response = await fetch('/api/stay-route', {
        method: 'POST', signal, headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({origin: origin && {lat: origin.lat, lon: origin.lon}, destination, mode: costing}),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.message ?? '暂时无法规划路线。');
      return result as StayRoute;
    },
  });

  useEffect(() => {
    if (source !== 'gps' || !canRoute || !navigator.geolocation) return;
    const id = navigator.geolocation.watchPosition(({coords, timestamp}) => {
      if (coords.accuracy > 80) {
        setLocationMessage('正在等待更准确的定位…');
        return;
      }
      const point = {lat: coords.latitude, lon: coords.longitude};
      if (!inRouteArea(point.lat, point.lon)) {
        setPosition(undefined);
        setStart(undefined);
        setLocationMessage('你当前在大吉隆坡服务范围之外。');
        return;
      }
      setLocationMessage('');
      setPosition(point);
      setStart(previous => {
        if (previous && (timestamp - previous.at < 8000 || movedMeters(previous.point, point) < 35)) return previous;
        return {point, at: timestamp};
      });
    }, error => {
      setLocationMessage(error.code === 1 ? '请在浏览器允许定位，或选择从地铁站出发。' : '暂时无法定位，正在等待位置…');
    }, {enableHighAccuracy: true, timeout: 15000, maximumAge: 0});
    return () => navigator.geolocation.clearWatch(id);
  }, [source, canRoute]);

  const choose = (next: typeof source) => {
    setPosition(undefined);
    setStart(undefined);
    setLocationMessage(next === 'gps'
      ? navigator.geolocation ? '正在获取当前位置…' : '当前浏览器不支持定位。'
      : '');
    setSource(next);
  };
  const distance = route.data?.distanceMeters ?? 0;
  const message = locationMessage
    || (source === 'station' && stations.isError ? '地铁站位置暂时无法读取。' : '')
    || (source === 'station' && stations.isSuccess && !station ? '未找到该地铁站的坐标。' : '')
    || (route.isError ? route.error.message : '')
    || (route.isFetching || source === 'station' && stations.isLoading ? '正在计算路线…' : '');

  return <section ref={panel} tabIndex={-1} aria-label="实时导航路线" className="st-live-route">
    {canRoute && <>
      <div className="vw-actions wrap">
        {stay.station && <button type="button" className={source === 'station' ? 'btn' : 'btn btn-ghost'}
          aria-pressed={source === 'station'} onClick={() => choose('station')}><Train size={14}/> 从 {stay.station} 站步行</button>}
        <button type="button" className={source === 'gps' ? 'btn' : 'btn btn-ghost'}
          aria-pressed={source === 'gps'} onClick={() => choose(source === 'gps' ? null : 'gps')}>
          <Navigation size={14}/> {source === 'gps' ? '停止定位导航' : '从当前位置导航'}
        </button>
        {source === 'gps' && <select aria-label="站内出行方式" value={mode} onChange={event => setMode(event.target.value === 'auto' ? 'auto' : 'pedestrian')}>
          <option value="pedestrian">步行</option><option value="auto">驾车</option>
        </select>}
      </div>
      {message && <p className="stays-hint" role="status">{message}</p>}
      {route.isError && <button type="button" className="chip" onClick={() => void route.refetch()}>重试路线</button>}
      {source === 'station' && stations.isError && <button type="button" className="chip" onClick={() => void stations.refetch()}>重试车站位置</button>}
      {route.data && !route.isError && <p className="st-route-summary" role="status">
        <b>{distance < 1000 ? `${Math.round(distance)} 米` : `${(distance / 1000).toFixed(1)} 公里`} · 约 {Math.max(1, Math.ceil(route.data.durationSeconds / 60))} 分钟</b>
        {costing === 'auto' && <small>预计时间未计入实时路况</small>}
      </p>}
    </>}
    {routes.transit ? <div className="vw-actions wrap">
      <a className="btn btn-ghost" href={routes.transit} target="_blank" rel="noreferrer">Google 地图 · 公交</a>
      <a className="btn btn-ghost" href={routes.walking} target="_blank" rel="noreferrer">Google 地图 · 步行</a>
      <a className="btn btn-ghost" href={routes.driving} target="_blank" rel="noreferrer">Google 地图 · 驾车</a>
      {routes.waze && <a className="btn btn-ghost" href={routes.waze} target="_blank" rel="noreferrer">Waze</a>}
    </div> : <small className="stays-hint">暂无房源坐标或地址，无法规划路线。</small>}
    {!canRoute && routes.transit && <small className="stays-hint">站内路线需要大吉隆坡范围内的房源坐标，可在 Google 地图中搜索地址。</small>}
    {canRoute && <ListingMap items={[item]} activeUrl={item.url} saved={() => saved} onSelect={() => {}}
      fitKey={item.url} className="vw-map-small st-map" routePoints={route.isError ? undefined : route.data?.points} position={position}/>}
  </section>;
}
