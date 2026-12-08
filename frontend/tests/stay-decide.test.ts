import {describe, expect, it} from 'vitest';
import {stayTags, staysCsv, staysShareText, stayVerdict, totalWithTax, type DecideItem} from '@/lib/stays/decide';
import type {Stay} from '@/lib/stays/types';

const stay = (o: Partial<Stay>): Stay => ({platform: 'booking', listing_id: '1', name: 'Unit', url: 'https://x', lat: 3.1, lon: 101.7,
  bedrooms: 2, beds: 2, bathrooms: 1, unit: '', address: '', area: '', rating: 9, reviews: 50, photos: ['a', 'b', 'c'],
  free_cancellation: true, no_prepayment: false, tags: [], size_sqm: null, prices: {}, station: 'KLCC', station_line: 'LRT',
  station_m: 300, walk_min: 4, group: '', cheapest_in_group: false, group_platforms: [], ...o});
const price = (n: number) => ({check_out: '2026-12-23', nights: 3, total: n * 3, per_night: n, currency: 'MYR', url: 'https://x'});

describe('stay decision helpers', () => {
  it('tags highlights and risks', () => {
    const good = stayTags(stay({})).map(t => t.text);
    expect(good).toContain('高分好评多');
    const risky = stayTags(stay({reviews: 0, rating: null, photos: [], station_m: null}), {median: 400, perNight: 150});
    expect(risky.filter(t => t.tone === 'risk').map(t => t.text)).toEqual(expect.arrayContaining(['没有评价', '照片很少', '离地铁远', '价格低得反常，先问实拍']));
  });
  it('flags contact details in the title and tiny 3-bedroom flats', () => {
    const t = stayTags(stay({name: 'KLCC 3BR WhatsApp +60 12-345 6789', bedrooms: 3, size_sqm: 30})).map(x => x.text);
    expect(t).toContain('标题里留联系方式或要私下交易，警惕');
    expect(t).toContain('3 房却只有 30 平方米');
  });
  it('adds RM10 tourism tax per night', () => {
    expect(totalWithTax({total: 600, nights: 3})).toEqual({tax: 30, total: 630});
  });
  it('picks a verdict, skipping rejected and gone stays', () => {
    const items: DecideItem[] = [
      {id: 'a', stay: stay({station_m: 900}), price: price(200)},
      {id: 'b', stay: stay({station_m: 100}), price: price(260)},
      {id: 'c', stay: stay({}), price: price(50), status: 'out'},
      {id: 'd', stay: stay({}), price: price(40), gone: true},
    ];
    const v = stayVerdict(items)!;
    expect(v.cheapest.id).toBe('a');
    expect(v.nearest.id).toBe('b');
    expect(['a', 'b']).toContain(v.best.id);
  });
  it('exports CSV with a BOM and quoted cells', () => {
    const csv = staysCsv([{id: 'a', stay: stay({}), price: price(200), note: '安静, 采光好'}], () => '双子塔 2 房');
    expect(csv.startsWith('﻿房源,')).toBe(true);
    expect(csv).toContain('"安静, 采光好"');
    expect(csv).toContain('630');
  });
  it('writes a share summary without rejected stays', () => {
    const text = staysShareText([
      {id: 'a', stay: stay({}), price: price(200), note: '安静'},
      {id: 'b', stay: stay({}), price: price(90), status: 'out'},
    ], () => '双子塔 2 房');
    expect(text).toContain('候选 1 套');
    expect(text).toContain('每晚 RM200');
    expect(text).toContain('笔记：安静');
    expect(text).not.toContain('RM90');
  });
});
