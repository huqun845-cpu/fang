import {describe, expect, it} from 'vitest';
import {estimateCalls, filterParams, nightsBetween} from '@/lib/stays/types';

describe('stays helpers', () => {
  it('builds repeated filter params', () => {
    const q = new URLSearchParams(filterParams({check_out: '2026-12-12', bedrooms: [2, 3], max_station_m: 800,
      max_per_night: 'RM 400', platform: ['airbnb'], cheapest_only: true, sort: 'value'}, {limit: 60}));
    expect(q.getAll('bedrooms')).toEqual(['2', '3']);
    expect(q.get('max_per_night')).toBe('400');
    expect(q.get('cheapest_only')).toBe('true');
    expect(q.get('limit')).toBe('60');
  });
  it('counts nights', () => {
    expect(nightsBetween('2026-12-08', '2026-12-12')).toBe(4);
    expect(nightsBetween('bad', '2026-12-12')).toBe(0);
  });
  it('estimates more calls for more dates and platforms', () => {
    const one = estimateCalls({check_outs: ['a'], bedrooms: [2], platforms: ['booking'], agoda_max_pages: 20});
    const two = estimateCalls({check_outs: ['a', 'b'], bedrooms: [2, 3, 4], platforms: ['booking', 'airbnb', 'agoda'], agoda_max_pages: 20});
    expect(two).toBeGreaterThan(one);
  });
});

import {sparkline, watchFromFilters} from '@/lib/stays/types';
describe('watch helpers', () => {
  it('builds a watch from filters', () => {
    const w = watchFromFilters({check_out: '2026-12-12', bedrooms: [2, 4], max_station_m: 500, max_per_night: '300',
      platform: [], cheapest_only: false, sort: 'price'}, '2026-12-08', ['2026-12-11', '2026-12-12'], 24);
    expect(w.check_outs).toEqual(['2026-12-12']);
    expect(w.max_per_night).toBe(300);
    expect(w.platforms).toHaveLength(3);
    expect(w.name).toContain('2/4+ 房');
  });
  it('draws a sparkline with the cheapest point lowest', () => {
    const pts = sparkline([300, 200], 100, 40).split(' ').map(p => p.split(',').map(Number));
    expect(pts[0][1]).toBeLessThan(pts[1][1]);
    expect(sparkline([1], 100, 40)).toBe('');
  });
});
