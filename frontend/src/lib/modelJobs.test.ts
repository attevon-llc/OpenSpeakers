import { describe, expect, it } from 'vitest';
import { groupByJob, jobOf } from './modelJobs';

const model = (capabilities: string[] = [], cloning = false, dialogue = false) => ({
  capabilities,
  cloning,
  dialogue,
});

describe('model jobs', () => {
  it('picks one main job per model', () => {
    expect(jobOf(model(['speech']))).toBe('speech');
    expect(jobOf(model([], true))).toBe('cloning');
    expect(jobOf(model([], true, true))).toBe('dialogue');
    expect(jobOf(model(['voice_design']))).toBe('design');
  });

  it('lists only the jobs some model does', () => {
    const jobs = groupByJob([model([], true), model([], true), model()]);
    expect(jobs.map((j) => [j.name, j.models.length])).toEqual([
      ['Built-in voices', 1],
      ['Voice cloning', 2],
    ]);
  });
});
