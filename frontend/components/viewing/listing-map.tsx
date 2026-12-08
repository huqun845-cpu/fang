'use client';
import 'leaflet/dist/leaflet.css';
import {useEffect, useRef} from 'react';
import L from 'leaflet';
import {useQuery} from '@tanstack/react-query';
import {apiFetch} from '@/lib/api/client';
import type {HomeItem} from '@/lib/homes/types';
import type {RoutePoint} from '@/lib/stays/route';

type Station = {line: string; name: string; lat: number; lon: number};
const KL: L.LatLngTuple = [3.139, 101.6869];
const LINE_COLOR: Record<string, string> = {LRT: '#e2231a', LRT3: '#7d2d8c', MRT: '#047940', Monorail: '#8dc63f', BRT: '#115740', KTM: '#1964b7'};
const STATION_ZOOM = 13;
// CARTO's free basemaps now answer “API KEY REQUIRED”. OpenStreetMap's own tiles need no key (light use,
// with credit); set NEXT_PUBLIC_MAP_TILES to another {z}/{x}/{y} URL, key included, to switch provider.
const TILES = process.env.NEXT_PUBLIC_MAP_TILES || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const TILE_CREDIT = process.env.NEXT_PUBLIC_MAP_CREDIT || '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> 贡献者';  // stations appear once the map is zoomed in this far

export function priceShort(n?: number | null): string {
  if (n == null) return '—';
  if (n >= 1_000_000) return `RM${(n / 1_000_000).toFixed(n >= 10_000_000 ? 0 : 1)}m`;
  if (n >= 10_000) return `RM${Math.round(n / 1000)}k`;
  if (n >= 1000) return `RM${(n / 1000).toFixed(1).replace(/\.0$/, '')}k`;
  return `RM${n}`;
}

const esc = (s: string) => s.replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]!));

/** Every listing with coordinates as a price pin, plus rail stations, on one OpenStreetMap map. */
export default function ListingMap({items, activeUrl, saved, onSelect, fitKey, className, routePoints, position}: {
  items: HomeItem[]; activeUrl?: string | null; saved: (item: HomeItem) => boolean;
  onSelect: (item: HomeItem) => void; fitKey: string; className?: string;
  routePoints?: L.LatLngTuple[]; position?: RoutePoint;
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const pins = useRef<L.LayerGroup | null>(null);
  const routeLayer = useRef<L.LayerGroup | null>(null);
  const positionLayer = useRef<L.LayerGroup | null>(null);
  const stationLayer = useRef<L.LayerGroup | null>(null);
  const select = useRef(onSelect);
  select.current = onSelect;
  const stations = useQuery({queryKey: ['stations'], staleTime: Infinity,
    queryFn: () => apiFetch<Station[]>('/api/v1/homes/stations')});

  useEffect(() => {
    if (!box.current || map.current) return;
    const m = L.map(box.current, {center: KL, zoom: 12, zoomControl: false, attributionControl: true});
    L.control.zoom({position: 'bottomright'}).addTo(m);
    L.tileLayer(TILES, {maxZoom: 19, attribution: TILE_CREDIT}).addTo(m);
    pins.current = L.layerGroup().addTo(m);
    routeLayer.current = L.layerGroup().addTo(m);
    positionLayer.current = L.layerGroup().addTo(m);
    stationLayer.current = L.layerGroup();
    const toggle = () => {
      if (!stationLayer.current) return;
      if (m.getZoom() >= STATION_ZOOM) stationLayer.current.addTo(m); else stationLayer.current.remove();
    };
    m.on('zoomend', toggle);
    map.current = m;
    const ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(box.current);
    return () => { ro.disconnect(); m.remove(); map.current = null; };
  }, []);

  useEffect(() => {
    const layer = stationLayer.current;
    if (!layer || !stations.data) return;
    layer.clearLayers();
    for (const s of stations.data) {
      L.circleMarker([s.lat, s.lon], {radius: 5, weight: 2, color: '#fff', fillColor: LINE_COLOR[s.line] ?? '#555', fillOpacity: 1})
        .bindTooltip(`${esc(s.line)} ${esc(s.name)}`, {direction: 'top', offset: [0, -4]}).addTo(layer);
    }
    if (map.current && map.current.getZoom() >= STATION_ZOOM) layer.addTo(map.current);
  }, [stations.data]);

  const located = items.filter(i => i.lat != null && i.lon != null);
  useEffect(() => {
    const layer = pins.current;
    if (!layer) return;
    layer.clearLayers();
    for (const item of located) {
      const on = item.url === activeUrl;
      const icon = L.divIcon({
        className: 'vw-pin-wrap',
        html: `<div class="vw-pin${on ? ' on' : ''}${saved(item) ? ' saved' : ''}">${saved(item) ? '♥ ' : ''}${esc(priceShort(item.price))}</div>`,
        iconSize: [0, 0],
      });
      L.marker([item.lat!, item.lon!], {icon, zIndexOffset: on ? 1000 : 0, title: item.name || ''})
        .on('click', () => select.current(item)).addTo(layer);
    }
  });

  useEffect(() => {
    const m = map.current;
    if (!m || !located.length) return;
    const bounds = L.latLngBounds(located.map(i => [i.lat!, i.lon!] as L.LatLngTuple));
    m.fitBounds(bounds.pad(0.15), {maxZoom: 15, animate: false});
  }, [fitKey, located.length > 0]);

  useEffect(() => {
    const m = map.current;
    const item = located.find(i => i.url === activeUrl);
    if (m && item && !m.getBounds().pad(-0.1).contains([item.lat!, item.lon!])) m.panTo([item.lat!, item.lon!]);
  }, [activeUrl]);

  useEffect(() => {
    const layer = routeLayer.current;
    if (!layer) return;
    layer.clearLayers();
    if (!routePoints?.length) return;
    L.polyline(routePoints, {color: '#fff', weight: 9, interactive: false}).addTo(layer);
    const line = L.polyline(routePoints, {color: '#245dfa', weight: 5, interactive: false}).addTo(layer);
    map.current?.fitBounds(line.getBounds().pad(0.15), {maxZoom: 17, animate: false});
  }, [routePoints]);

  useEffect(() => {
    const layer = positionLayer.current;
    if (!layer) return;
    layer.clearLayers();
    if (position) L.circleMarker([position.lat, position.lon], {
      radius: 7, color: '#fff', weight: 2, fillColor: '#1d4ed8', fillOpacity: 1,
    }).bindTooltip('当前位置').addTo(layer);
  }, [position]);

  return <div className={`vw-leaflet ${className ?? ''}`}>
    <div ref={box} className="vw-leaflet-map"/>
    {items.length > located.length && <span className="vw-map-note">{items.length - located.length} 套还没有坐标，暂不在地图上</span>}
    <span className="vw-map-legend">放大地图可看地铁站</span>
  </div>;
}
