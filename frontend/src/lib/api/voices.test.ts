import { describe, expect, it } from 'vitest';
import { duplicateOf, NEW_VOICE_MS, type VoiceMatch } from './voices';

const now = Date.parse('2026-12-22T12:00:00Z');
const savedAgo = (ms: number) => ({ created_at: new Date(now - ms).toISOString() });
const match = (similarity: number, name = 'Ada'): VoiceMatch => ({
  voice_id: name,
  name,
  similarity,
});

describe('duplicate hint', () => {
  it('names the closest voice when a new voice is the same speaker', () => {
    expect(duplicateOf(savedAgo(60_000), [match(0.8), match(0.6, 'Bo')], now)).toEqual(match(0.8));
  });

  it('uses the same 0.5 band as the similarity chips', () => {
    expect(duplicateOf(savedAgo(0), [match(0.5)], now)).not.toBeNull();
    expect(duplicateOf(savedAgo(0), [match(0.49)], now)).toBeNull();
  });

  it('is shown only while the voice is new', () => {
    expect(duplicateOf(savedAgo(NEW_VOICE_MS - 1), [match(0.9)], now)).not.toBeNull();
    expect(duplicateOf(savedAgo(NEW_VOICE_MS), [match(0.9)], now)).toBeNull();
  });

  it('is not shown before the voiceprint exists or with an empty library', () => {
    expect(duplicateOf(savedAgo(0), null, now)).toBeNull();
    expect(duplicateOf(savedAgo(0), [], now)).toBeNull();
  });
});
