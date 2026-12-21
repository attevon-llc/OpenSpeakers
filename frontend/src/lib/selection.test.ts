import { describe, expect, it } from 'vitest';
import { Selection } from './selection.svelte';

describe('Selection', () => {
  it('toggles an id on and off', () => {
    const s = new Selection();
    s.toggle('a');
    expect(s.has('a')).toBe(true);
    s.toggle('a');
    expect(s.count).toBe(0);
  });

  it('forgets ids that left the list', () => {
    const s = new Selection();
    s.selectAll(['a', 'b']);
    s.keep(['b', 'c']);
    expect([...s.ids]).toEqual(['b']);
  });
});
