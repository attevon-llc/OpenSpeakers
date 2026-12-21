import { describe, expect, it } from 'vitest';
import type { BuiltinVoice, VoiceProfile } from './api/voices';
import { groupVoices, modelToUse, savedFor, voiceLabel } from './voices';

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

const saved = (works_with: string[], unfit: Record<string, string> = {}) =>
  ({ id: 'v', model_id: 'chatterbox', works_with, unfit }) as unknown as VoiceProfile;

describe('saved voices', () => {
  it('are offered to every model that clones or converts, fit or not', () => {
    const voices = [saved(['f5-tts'], { 'dia-1b': 'needs a transcript' })];
    expect(savedFor(voices, { cloning: true })).toEqual(voices);
    expect(savedFor(voices, { cloning: false })).toEqual([]);
    expect(savedFor(voices, undefined)).toEqual([]);
  });

  it('open in the model they were made with, else in one that can use them', () => {
    const enabled = (id: string) => id !== 'chatterbox';
    expect(modelToUse(saved(['chatterbox', 'f5-tts']), () => true)).toBe('chatterbox');
    expect(modelToUse(saved(['chatterbox', 'f5-tts']), enabled)).toBe('f5-tts');
    expect(modelToUse(saved([]), enabled)).toBeUndefined();
  });
});
