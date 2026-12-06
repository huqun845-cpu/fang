import {describe,expect,it} from 'vitest';
import {cityLabel,median,pricePerSqft} from '@/lib/search/criteria';

describe('search criteria helpers',()=>{
  it('labels known cities and falls back to Kuala Lumpur',()=>{
    expect(cityLabel('pen')).toBe('Penang');
    expect(cityLabel('nowhere')).toBe('Kuala Lumpur');
  });
  it('computes price per sqft only when both values exist',()=>{
    expect(pricePerSqft({price:2000,size_sqft:1000} as never)).toBe(2);
    expect(pricePerSqft({price:2000,size_sqft:null} as never)).toBeNull();
  });
  it('takes the median of an odd and even list',()=>{
    expect(median([3,1,2])).toBe(2);
    expect(median([1,2,3,4])).toBe(2.5);
    expect(median([])).toBeNull();
  });
});
