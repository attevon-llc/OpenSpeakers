/** How a model is shown: its main job in the reader's words, with that job's icon and colour. */
import type { IconName } from '#lib/components/ui/iconRegistry.js';
import type { ModelInfo } from '#lib/models.js';

export const JOBS = {
  speech: { name: 'Built-in voices', icon: 'audio-lines', tint: 'bg-job-1/15 text-job-1' },
  cloning: { name: 'Voice cloning', icon: 'mic', tint: 'bg-job-2/15 text-job-2' },
  dialogue: { name: 'Conversations', icon: 'messages-square', tint: 'bg-job-3/15 text-job-3' },
  design: { name: 'Designing a voice', icon: 'wand-sparkles', tint: 'bg-job-4/15 text-job-4' },
} satisfies Record<string, { name: string; icon: IconName; tint: string }>;

export type JobKey = keyof typeof JOBS;

/** A model has one main job; its other abilities show as chips. */
export function jobOf(m: Pick<ModelInfo, 'capabilities' | 'cloning' | 'dialogue'>): JobKey {
  if (m.capabilities.includes('voice_design')) return 'design';
  if (m.dialogue) return 'dialogue';
  return m.cloning ? 'cloning' : 'speech';
}

/** The jobs some model does, each with its models. */
export function groupByJob<M extends Parameters<typeof jobOf>[0]>(models: M[]) {
  return (Object.keys(JOBS) as JobKey[])
    .map((key) => ({ ...JOBS[key], models: models.filter((m) => jobOf(m) === key) }))
    .filter((job) => job.models.length);
}
