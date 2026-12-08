import {describe, expect, it} from 'vitest';
import {stayNavigation} from '@/lib/stays/navigation';

const stay = {lat: 3.1402, lon: 101.706, address: 'Jalan Hang Tuah', station: 'Hang Tuah', station_line: 'LRT'};

describe('stay navigation', () => {
  it('uses the listing coordinates and leaves the starting point to the map app', () => {
    const routes = stayNavigation(stay);
    for (const [route, mode] of [[routes.transit, 'transit'], [routes.driving, 'driving'], [routes.walking, 'walking']]) {
      const url = new URL(route!);
      expect(url.origin).toBe('https://www.google.com');
      expect(url.pathname).toBe('/maps/dir/');
      expect(url.searchParams.get('api')).toBe('1');
      expect(url.searchParams.get('destination')).toBe('3.1402,101.706');
      expect(url.searchParams.get('travelmode')).toBe(mode);
      expect(url.searchParams.has('origin')).toBe(false);
      expect(url.searchParams.get('dir_action')).toBe(mode === 'transit' ? null : 'navigate');
    }
    expect(new URL(routes.waze!).searchParams.get('ll')).toBe('3.1402,101.706');
  });

  it('uses a named station as the origin for a separate walking preview', () => {
    const url = new URL(stayNavigation(stay).fromStation!);
    expect(url.searchParams.get('origin')).toBe('Hang Tuah LRT Station, Klang Valley, Malaysia');
    expect(url.searchParams.get('destination')).toBe('3.1402,101.706');
    expect(url.searchParams.get('travelmode')).toBe('walking');
    expect(url.searchParams.has('dir_action')).toBe(false);
  });

  it('uses the address if coordinates are missing and omits unavailable routes', () => {
    const routes = stayNavigation({...stay, lat: 0, lon: 0, station: ''});
    expect(new URL(routes.transit!).searchParams.get('destination')).toBe('Jalan Hang Tuah');
    expect(routes.waze).toBeUndefined();
    expect(routes.fromStation).toBeUndefined();
    expect(stayNavigation({...stay, lat: 91, address: ' '})).toEqual({});
  });
});
