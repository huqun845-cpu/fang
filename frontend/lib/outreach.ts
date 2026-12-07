/** WhatsApp official-API inquiries: status, conversations and the facts AI read from replies. */
import {useQuery} from '@tanstack/react-query';
import {apiFetch} from '@/lib/api/client';

export interface OutreachStatus {whatsapp: boolean; webhook: boolean; template: string; template_params: number; ai: boolean; max_batch: number; daily_cap: number}
export interface ReplyFacts {
  available?: boolean | null; move_in?: string | null; rent?: number | null; deposit?: string | null;
  viewing_ok?: boolean | null; viewing_times?: string | null; photos_real?: boolean | null; bills?: string | null;
  lease?: string | null; notes?: string | null; summary?: string | null;
}
export interface OutreachMessage {direction: 'in' | 'out'; kind: string; body: string; status: string; error: string; at: string}
export interface OutreachThread {
  id: number; key: string; phone: string; name: string; status: 'sent' | 'replied' | 'failed';
  facts: ReplyFacts; parsed_by: string; error: string; last_sent_at: string | null; last_reply_at: string | null;
  waiting_questions: boolean; next_step: string; messages: OutreachMessage[];
}
export interface SendResult {sent: number; results: {key: string; ok: boolean; skipped?: boolean; detail?: string; kind?: string}[]}

export function useOutreachStatus() {
  return useQuery({queryKey: ['outreach-status'], queryFn: () => apiFetch<OutreachStatus>('/api/v1/outreach/status'), staleTime: 60_000, retry: false});
}

/** Conversations, refreshed every 20 seconds while there is one waiting for a reply. */
export function useOutreachThreads(enabled: boolean) {
  return useQuery({
    queryKey: ['outreach-threads'], enabled, retry: false,
    queryFn: () => apiFetch<OutreachThread[]>('/api/v1/outreach/threads'),
    refetchInterval: q => (q.state.data ?? []).some(t => t.status === 'sent') ? 20_000 : 60_000,
  });
}

/** The latest conversation for each listing key. */
export function latestByKey(threads: OutreachThread[] | undefined): Map<string, OutreachThread> {
  const out = new Map<string, OutreachThread>();
  for (const t of threads ?? []) if (!out.has(t.key)) out.set(t.key, t);  // newest first from the API
  return out;
}

export const THREAD_LABEL: Record<OutreachThread['status'], string> = {sent: '已发，等回复', replied: '房东已回复', failed: '发送失败'};

export function yesNo(v: boolean | null | undefined, yes: string, no: string, unknown = '待问'): string {
  return v === true ? yes : v === false ? no : unknown;
}

export async function sendInquiries(items: {key: string; text: string}[], adminPassword: string, resend = false): Promise<SendResult> {
  return apiFetch<SendResult>('/api/v1/outreach/send', {method: 'POST', body: JSON.stringify({confirm: true, admin_password: adminPassword, resend, items})});
}
