import { describe, expect, it } from 'vitest';
import { groupByTier, mergeStatus, normalizeModel } from './models';

describe('normalizeModel', () => {
  it('reads the older field names and has no tier', () => {
    const m = normalizeModel({
      id: 'a',
      name: 'A',
      status: 'available',
      supports_voice_cloning: true,
      supported_languages: ['en'],
      vram_gb_estimate: 3,
    });
    expect(m).toMatchObject({
      state: 'idle',
      tier: null,
      cloning: true,
      languages: ['en'],
      vramGb: 3,
    });
  });

  it('prefers the newer field names', () => {
    const m = normalizeModel({
      id: 'a',
      name: 'A',
      tier: 'live',
      status: 'loaded',
      supports_cloning: true,
      languages: ['de'],
      vram_gb: 5,
      vram_gb_estimate: 3,
    });
    expect(m).toMatchObject({
      state: 'loaded',
      tier: 'live',
      cloning: true,
      languages: ['de'],
      vramGb: 5,
    });
  });
});

describe('mergeStatus', () => {
  const models = [normalizeModel({ id: 'a', name: 'A' })];

  it('takes the state from the status endpoint', () => {
    const merged = mergeStatus(models, {
      gpu: null,
      idle_unload_seconds: 300,
      models: [{ id: 'a', state: 'loading' }],
    });
    expect(merged[0].state).toBe('loading');
  });

  it('keeps the list when there is no status endpoint', () => {
    expect(mergeStatus(models, null)).toBe(models);
  });
});

describe('groupByTier', () => {
  it('lists live before quality and drops empty groups', () => {
    const groups = groupByTier([
      normalizeModel({ id: 'q', name: 'Q', tier: 'quality' }),
      normalizeModel({ id: 'l', name: 'L', tier: 'live' }),
    ]);
    expect(groups.map((g) => g.models[0].id)).toEqual(['l', 'q']);
  });
});
