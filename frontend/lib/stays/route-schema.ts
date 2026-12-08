import {z} from 'zod';
import {inRouteArea} from './route';

const point = z.object({lat: z.number(), lon: z.number()})
  .refine(({lat, lon}) => inRouteArea(lat, lon));
export const routeRequest = z.object({origin: point, destination: point, mode: z.enum(['pedestrian', 'auto'])});
export const routeResult = z.object({
  distanceMeters: z.number().nonnegative(),
  durationSeconds: z.number().nonnegative(),
  points: z.array(z.tuple([z.number().min(-90).max(90), z.number().min(-180).max(180)])).min(2).max(25000),
});
