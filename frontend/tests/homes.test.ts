import {describe, expect, it} from 'vitest';
import {priceLabel, safeUrl} from '@/lib/homes/types';

describe('homes helpers', () => {
  it('labels prices by deal', () => {
    expect(priceLabel({source: 'x', name: 'a', url: '', price: 2500}, 'rent')).toBe('RM 2,500/月');
    expect(priceLabel({source: 'x', name: 'a', url: '', price: 800000}, 'buy')).toBe('RM 800,000');
    expect(priceLabel({source: 'x', name: 'a', url: '', per_night: 299.6}, 'stay')).toBe('RM 300/晚');
  });
  it('only links https', () => {
    expect(safeUrl('javascript:alert(1)')).toBeUndefined();
    expect(safeUrl('https://a.my/x')).toBe('https://a.my/x');
  });
});

import {inquiryMessage, mapsDirections, matchScore, moveInCost, routeOrder, waLink} from '@/lib/viewing';

describe('viewing desk helpers', () => {
  const a = {source: 'PropertyGuru', name: 'A', url: 'https://x/a', price: 2000, bedrooms: 2, lat: 3.10, lon: 101.60, phone: '+60123456789', station_m: 300, features: ['zero deposit']};
  const b = {source: 'Mudah', name: 'B', url: 'https://x/b', price: 1800, lat: 3.20, lon: 101.70, features: []};
  const c = {source: 'iProperty', name: 'C', url: 'https://x/c', price: 2100, lat: 3.11, lon: 101.61, features: []};
  it('orders saved listings nearest-next', () => {
    const out = routeOrder([{listing: a}, {listing: b}, {listing: c}, {listing: null}]);
    expect(out.map(x => x.listing?.name ?? '-')).toEqual(['A', 'C', 'B', '-']);
  });
  it('builds Google Maps directions through the stops', () => {
    const url = mapsDirections([a, c, b], 'walking');
    expect(url).toContain('origin=3.100000%2C101.600000');
    expect(url).toContain('destination=3.200000%2C101.700000');
    expect(url).toContain('waypoints=3.110000%2C101.610000');
    expect(url).toContain('travelmode=walking');
  });
  it('writes a bilingual WhatsApp message', () => {
    const text = inquiryMessage(a, ['available', 'deposit']);
    expect(text).toContain('您好');
    expect(text).toContain('Hi, I saw your listing');
    expect(waLink(a.phone, text)).toMatch(/^https:\/\/wa\.me\/60123456789\?text=/);
    expect(moveInCost(2000)).toBe(7000);
  });
  it('scores listings against the chosen conditions', () => {
    const s = matchScore(a, {nodeposit: true, near: true, furnished: true, owner: false, phone: true});
    expect(s).toEqual({score: 3, total: 4, met: ['免押金', '离地铁 500 米内', '有联系电话']});
  });
});
