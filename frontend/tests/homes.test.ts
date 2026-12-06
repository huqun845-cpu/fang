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
