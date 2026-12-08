import { apiFetch } from '@/lib/api/client';import type { SessionUser } from '@/types/domain';
export async function getSession():Promise<SessionUser|null>{try{return await apiFetch<SessionUser>('/api/v1/auth/session');}catch{return null;}}
