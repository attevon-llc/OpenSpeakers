import { describe, expect, it } from 'vitest';
import {
  formFrom,
  gpuLabel,
  optionalNumber,
  patchFrom,
  placementProblem,
  type ModelSettings,
} from './modelSettings';

const stored: ModelSettings = {
  model_id: 'dia-1b',
  vram_gb: 10,
  gpu: null,
  enabled: true,
  keep_loaded: false,
  idle_unload_seconds: null,
  memory_cap_gb: null,
  effective: { gpu: 0, idle_unload_seconds: 300, memory_cap_gb: null },
  gpus: [],
};

describe('patchFrom', () => {
  it('sends nothing when nothing changed', () => {
    expect(patchFrom(stored, formFrom(stored))).toEqual({});
  });

  it('sends only what changed, with numbers', () => {
    const form = { ...formFrom(stored), gpu: '2', idle: '30', enabled: false };
    expect(patchFrom(stored, form)).toEqual({ gpu: 2, idle_unload_seconds: 30, enabled: false });
  });

  it('returns an emptied field to the default', () => {
    const set = { ...stored, gpu: 2, memory_cap_gb: 12 };
    expect(patchFrom(set, { ...formFrom(set), gpu: '', cap: ' ' })).toEqual({
      gpu: null,
      memory_cap_gb: null,
    });
  });
});

describe('optionalNumber', () => {
  it('reads empty as the default and keeps zero', () => {
    expect([optionalNumber(''), optionalNumber('0'), optionalNumber('1.5')]).toEqual([
      null,
      0,
      1.5,
    ]);
  });
});

describe('gpuLabel', () => {
  it('shows free memory and why a model cannot go there', () => {
    const card = { index: 2, name: 'RTX', vram_total_gb: 48, vram_free_gb: 3.24, problem: null };
    expect(gpuLabel(card)).toBe('GPU 2 · RTX · 3.2 of 48 GB free');
    expect(gpuLabel({ ...card, problem: 'Needs 10 GB' })).toContain('Needs 10 GB');
    expect(gpuLabel({ ...card, name: '', vram_total_gb: null, vram_free_gb: null })).toBe('GPU 2');
  });
});

describe('placementProblem', () => {
  const card = (index: number, problem: string | null) => ({
    index,
    name: '',
    vram_total_gb: 12,
    vram_free_gb: 12,
    problem,
  });
  const on = (gpu: number, problems: (string | null)[]): ModelSettings => ({
    ...stored,
    effective: { ...stored.effective, gpu },
    gpus: problems.map((problem, index) => card(index, problem)),
  });

  it('is the problem of the card the model is set to use, not of the first', () => {
    expect(placementProblem(on(1, [null, 'Needs 10 GB; this card has 8 GB']))).toBe(
      'Needs 10 GB; this card has 8 GB'
    );
  });

  it('is null when that card has none, whatever the others say', () => {
    expect(placementProblem(on(0, [null, 'Needs 10 GB; this card has 8 GB']))).toBeNull();
  });

  it('is null when the card is not listed', () => {
    expect(placementProblem(on(3, ['too small']))).toBeNull();
  });
});
