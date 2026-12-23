import { describe, expect, it } from 'vitest';
import {
  groupByTier,
  mergeStatus,
  normalizeModel,
  offlineNote,
  optionLabel,
  STATE_LABEL,
  type RawModel,
} from './models';
import { modelStore } from './stores/models.svelte';

const raw = (over: Partial<RawModel>): RawModel => ({
  id: 'a',
  name: 'A',
  description: '',
  help_text: '',
  license: 'MIT',
  tier: 'live',
  status: 'available',
  supports_cloning: false,
  supports_streaming: false,
  supports_speed: false,
  supports_pitch: false,
  supports_dialogue: false,
  dialogue_format: '',
  languages: ['en'],
  vram_gb: 3,
  load_seconds: null,
  max_speakers: 4,
  max_text_chars: 20000,
  speaker_note: '',
  hf_repo: '',
  params: [],
  tags: [],
  tag_hint: '',
  seed: true,
  reference_max_seconds: null,
  reference_min_seconds: null,
  ...over,
});

describe('normalizeModel', () => {
  it('calls an available model idle', () => {
    expect(normalizeModel(raw({})).state).toBe('idle');
    expect(normalizeModel(raw({ status: 'loaded' })).state).toBe('loaded');
  });
});

describe('mergeStatus', () => {
  it('takes the state from the status endpoint', () => {
    const merged = mergeStatus([normalizeModel(raw({}))], {
      gpu: { index: 0, vram_used_gb: null, vram_total_gb: null },
      idle_unload_seconds: 300,
      models: [{ id: 'a', state: 'loading' }],
    });
    expect(merged[0].state).toBe('loading');
  });
});

describe('groupByTier', () => {
  it('lists live before quality and drops empty groups', () => {
    const groups = groupByTier([
      normalizeModel(raw({ id: 'q', tier: 'quality' })),
      normalizeModel(raw({ id: 'l' })),
    ]);
    expect(groups.map((g) => g.models[0].id)).toEqual(['l', 'q']);
    expect(groupByTier([normalizeModel(raw({}))])).toHaveLength(1);
  });
});

describe('a model whose worker is not running', () => {
  const offline = normalizeModel(raw({ status: 'offline' }));

  it('is offline, also when only the status poll says so', () => {
    expect(offline.state).toBe('offline');
    expect(STATE_LABEL[offline.state]).toBe('Offline');
    const merged = mergeStatus([normalizeModel(raw({}))], {
      gpu: { index: 0, vram_used_gb: null, vram_total_gb: null },
      idle_unload_seconds: 300,
      models: [{ id: 'a', state: 'offline' }],
    });
    expect(merged[0].state).toBe('offline');
  });

  it('says why in the server’s words, and only then', () => {
    expect(offlineNote(offline)).toBe('The A worker is not running');
    expect(offlineNote(normalizeModel(raw({})))).toBe('');
    expect(offlineNote(undefined)).toBe('');
  });

  it('is not counted among the models in GPU memory', () => {
    modelStore.all = [offline, normalizeModel(raw({ id: 'b', status: 'loaded' }))];
    expect(modelStore.active.map((m) => m.id)).toEqual(['b']);
    modelStore.all = [];
  });

  it('is marked in a model list, as a loaded one is', () => {
    expect(optionLabel(offline)).toBe('A (offline)');
    expect(optionLabel(normalizeModel(raw({ status: 'loaded' })))).toBe('A (loaded)');
    expect(optionLabel(normalizeModel(raw({})))).toBe('A');
  });
});
