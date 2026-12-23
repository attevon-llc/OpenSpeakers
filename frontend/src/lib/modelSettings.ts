/** The runtime settings of a model, and the form that edits them. */

interface GpuCard {
  index: number;
  name: string;
  vram_total_gb: number | null;
  vram_free_gb: number | null;
}

/** `problem`: why this model cannot go on the card. */
export interface GpuFit extends GpuCard {
  problem: string | null;
}

export interface DefaultSettings {
  idle_unload_seconds: number | null;
  memory_cap_gb: number | null;
  effective: { idle_unload_seconds: number; memory_cap_gb: number | null };
}

/** `gpu`, `idle_unload_seconds` and `memory_cap_gb` are null when the default applies. */
export interface ModelSettings {
  model_id: string;
  vram_gb: number;
  gpu: number | null;
  enabled: boolean;
  keep_loaded: boolean;
  idle_unload_seconds: number | null;
  memory_cap_gb: number | null;
  effective: { gpu: number; idle_unload_seconds: number; memory_cap_gb: number | null };
  gpus: GpuFit[];
}

export type SettingsPatch = Partial<
  Pick<ModelSettings, 'gpu' | 'enabled' | 'keep_loaded' | 'idle_unload_seconds' | 'memory_cap_gb'>
>;

/** Text fields hold strings; empty means "use the default". */
export interface SettingsForm {
  gpu: string;
  enabled: boolean;
  keepLoaded: boolean;
  idle: string;
  cap: string;
}

const text = (value: number | null): string => (value === null ? '' : String(value));

export function optionalNumber(value: string): number | null {
  return value.trim() === '' ? null : Number(value);
}

export function formFrom(s: ModelSettings): SettingsForm {
  return {
    gpu: text(s.gpu),
    enabled: s.enabled,
    keepLoaded: s.keep_loaded,
    idle: text(s.idle_unload_seconds),
    cap: text(s.memory_cap_gb),
  };
}

/** Only what changed, so an untouched setting keeps following its default. */
export function patchFrom(s: ModelSettings, form: SettingsForm): SettingsPatch {
  const next = {
    gpu: optionalNumber(form.gpu),
    enabled: form.enabled,
    keep_loaded: form.keepLoaded,
    idle_unload_seconds: optionalNumber(form.idle),
    memory_cap_gb: optionalNumber(form.cap),
  };
  return Object.fromEntries(
    Object.entries(next).filter(([key, value]) => s[key as keyof SettingsPatch] !== value)
  );
}

/** Why the model cannot go on the card it is set to use, or null when it can. */
export function placementProblem(settings: ModelSettings): string | null {
  return settings.gpus.find((card) => card.index === settings.effective.gpu)?.problem ?? null;
}

export function gpuLabel(card: GpuFit): string {
  const parts = [`GPU ${card.index}`];
  if (card.name) parts.push(card.name);
  if (card.vram_total_gb !== null && card.vram_free_gb !== null) {
    parts.push(`${card.vram_free_gb.toFixed(1)} of ${card.vram_total_gb.toFixed(0)} GB free`);
  }
  if (card.problem) parts.push(card.problem);
  return parts.join(' · ');
}
