import {describe,it,expect,vi,afterEach} from 'vitest';import {apiFetch,ApiError} from '../lib/api/client';
afterEach(()=>vi.unstubAllGlobals());
describe('apiFetch',()=>{it('returns parsed JSON',async()=>{vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response('{"ok":true}',{status:200})));await expect(apiFetch('/health')).resolves.toEqual({ok:true});});it('throws a typed error for failed requests',async()=>{vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response('{"detail":"denied"}',{status:403})));await expect(apiFetch('/private')).rejects.toBeInstanceOf(ApiError);});});
