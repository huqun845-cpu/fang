import {describe, expect, it} from 'vitest';
import {latestByKey, yesNo, type OutreachThread} from '@/lib/outreach';

const t = (id: number, key: string) => ({id, key, status: 'sent', facts: {}, messages: []}) as unknown as OutreachThread;

describe('outreach helpers', () => {
  it('keeps the newest conversation per listing', () => {
    const m = latestByKey([t(3, 'a'), t(2, 'b'), t(1, 'a')]);
    expect(m.get('a')?.id).toBe(3);
    expect(m.size).toBe(2);
  });
  it('shows unknown answers as still to ask', () => {
    expect(yesNo(true, '可以看', '不方便')).toBe('可以看');
    expect(yesNo(false, '可以看', '不方便')).toBe('不方便');
    expect(yesNo(null, '可以看', '不方便')).toBe('待问');
  });
});
