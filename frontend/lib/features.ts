'use client';
import {useQuery} from '@tanstack/react-query';
import {apiFetch} from '@/lib/api/client';

export type Features = {rent: boolean};

/** Which parts of the site are switched on (settings → 页面显示). Monthly rent is off until turned on. */
export function useFeatures(): Features & {loaded: boolean} {
  const q = useQuery({queryKey: ['features'], staleTime: 60_000, retry: false,
    queryFn: () => apiFetch<Features>('/api/v1/admin/features')});
  return {rent: q.data?.rent ?? false, loaded: q.isSuccess};
}
