export type ModelState = 'idle' | 'loading' | 'loaded' | 'unloading';
/** `live`: fast and streaming. `quality`: larger and slower. Older backends send neither. */
export type Tier = 'live' | 'quality';

/** `/api/models` as served by either backend generation; newer fields are optional. */
export interface RawModel {
  id: string;
  name: string;
  description?: string;
  help_text?: string;
  license?: string;
  tier?: string;
  status?: string;
  supports_voice_cloning?: boolean;
  supports_cloning?: boolean;
  supports_streaming?: boolean;
  supports_speed?: boolean;
  supports_pitch?: boolean;
  supports_dialogue?: boolean;
  dialogue_format?: string;
  languages?: string[];
  supported_languages?: string[];
  vram_gb?: number;
  vram_gb_estimate?: number;
  load_seconds?: number;
}

export interface ModelInfo {
  id: string;
  name: string;
  description: string;
  help: string;
  license: string | null;
  tier: Tier | null;
  state: ModelState;
  cloning: boolean;
  streaming: boolean;
  speed: boolean;
  pitch: boolean;
  dialogue: boolean;
  dialogueFormat: string;
  languages: string[];
  vramGb: number | null;
  loadSeconds: number | null;
}

export interface ModelsStatus {
  gpu: { index: number; vram_used_gb: number; vram_total_gb: number } | null;
  idle_unload_seconds: number | null;
  models: { id: string; state: ModelState; vram_used_gb?: number | null }[];
}

function toState(status: string | undefined): ModelState {
  return status === 'loaded' || status === 'loading' || status === 'unloading' ? status : 'idle';
}

export function normalizeModel(raw: RawModel): ModelInfo {
  return {
    id: raw.id,
    name: raw.name,
    description: raw.description ?? '',
    help: raw.help_text ?? '',
    license: raw.license ?? null,
    tier: raw.tier === 'live' || raw.tier === 'quality' ? raw.tier : null,
    state: toState(raw.status),
    cloning: !!(raw.supports_cloning ?? raw.supports_voice_cloning),
    streaming: !!raw.supports_streaming,
    speed: !!raw.supports_speed,
    pitch: !!raw.supports_pitch,
    dialogue: !!raw.supports_dialogue,
    dialogueFormat: raw.dialogue_format ?? '',
    languages: raw.languages ?? raw.supported_languages ?? [],
    vramGb: raw.vram_gb ?? raw.vram_gb_estimate ?? null,
    loadSeconds: raw.load_seconds ?? null,
  };
}

/** The status endpoint is the authority on what is in GPU memory. */
export function mergeStatus(models: ModelInfo[], status: ModelsStatus | null): ModelInfo[] {
  if (!status) return models;
  const states = new Map(status.models.map((m) => [m.id, m.state]));
  return models.map((m) => ({ ...m, state: states.get(m.id) ?? m.state }));
}

/** Live, then Quality; models without a tier stay in one unnamed group. */
export function groupByTier(models: ModelInfo[]): { label: string; models: ModelInfo[] }[] {
  const groups = [
    { label: 'Live: fast, streaming', models: models.filter((m) => m.tier === 'live') },
    { label: 'Quality: larger, slower', models: models.filter((m) => m.tier === 'quality') },
    { label: 'Models', models: models.filter((m) => m.tier === null) },
  ];
  return groups.filter((g) => g.models.length > 0);
}

export const TIER_LABEL: Record<Tier, string> = { live: 'Live', quality: 'Quality' };

export const STATE_LABEL: Record<ModelState, string> = {
  idle: 'Not loaded',
  loading: 'Loading',
  loaded: 'Loaded',
  unloading: 'Unloading',
};

export const STATE_CHIP: Record<ModelState, string> = {
  idle: '',
  loading: 'chip-warn',
  loaded: 'chip-success',
  unloading: 'chip-warn',
};
