import {describe, expect, it} from 'vitest';
import {routeRequest, routeResult} from '@/lib/stays/route-schema';
import {movedMeters} from '@/lib/stays/route';

const origin = {lat: 3.14, lon: 101.705};
const destination = {lat: 3.15, lon: 101.71};

describe('Kuala Lumpur stay routing', () => {
  it('accepts only supported travel modes and local finite coordinates', () => {
    expect(routeRequest.safeParse({origin, destination, mode: 'pedestrian'}).success).toBe(true);
    expect(routeRequest.safeParse({origin, destination, mode: 'fly'}).success).toBe(false);
    expect(routeRequest.safeParse({origin, destination: {...destination, lat: 0}, mode: 'auto'}).success).toBe(false);
    expect(routeRequest.safeParse({origin, destination: {...destination, lon: Infinity}, mode: 'auto'}).success).toBe(false);
  });

  it('validates a route and rejects invalid geometry', () => {
    expect(routeResult.safeParse({distanceMeters: 2300, durationSeconds: 1100, points: [[3.14, 101.705], [3.15, 101.71]]}).success).toBe(true);
    expect(routeResult.safeParse({distanceMeters: 20, durationSeconds: 10, points: [[101.705, 3.14]]}).success).toBe(false);
  });

  it('detects movement in meters without mixing latitude and longitude', () => {
    expect(movedMeters(origin, origin)).toBe(0);
    expect(movedMeters(origin, {...origin, lon: 101.706})).toBeCloseTo(111, 0);
  });
});
