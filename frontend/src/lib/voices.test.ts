import { describe, expect, it } from 'vitest';
import type { BuiltinVoice } from './api/voices';
import { groupVoices, voiceLabel } from './voices';

const voice = (id: string, language: string, over: Partial<BuiltinVoice> = {}): BuiltinVoice => ({
  id,
  name: id,
  language,
  gender: null,
  description: null,
  model_id: 'm',
  ...over,
});

describe('voices', () => {
  it('groups by language in the order the server lists them', () => {
    const groups = groupVoices([voice('a', 'en'), voice('b', 'fr'), voice('c', 'en')]);
    expect(groups.map((g) => [g.label, g.voices.map((v) => v.id)])).toEqual([
      ['English', ['a', 'c']],
      ['French', ['b']],
    ]);
  });

  it('labels a voice with its gender and a short description', () => {
    expect(voiceLabel(voice('Emma', 'en', { gender: 'female', description: 'British' }))).toBe(
      'Emma (female, British)'
    );
    const long = 'Warm female voice with rich emotion';
    expect(voiceLabel(voice('Sohee', 'ko', { description: long }))).toBe('Sohee');
  });
});
