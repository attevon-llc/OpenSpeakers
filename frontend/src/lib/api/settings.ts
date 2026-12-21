import { http } from './client';
import type { DefaultSettings, ModelSettings, SettingsPatch } from '#lib/modelSettings.js';

export async function getModelSettings(id: string): Promise<ModelSettings> {
  return (await http.get<ModelSettings>(`/models/${id}/settings`)).data;
}

export async function saveModelSettings(id: string, patch: SettingsPatch): Promise<ModelSettings> {
  return (await http.patch<ModelSettings>(`/models/${id}/settings`, patch)).data;
}

export async function getDefaultSettings(): Promise<DefaultSettings> {
  return (await http.get<DefaultSettings>('/settings/defaults')).data;
}

export async function saveDefaultSettings(
  patch: Pick<SettingsPatch, 'idle_unload_seconds' | 'memory_cap_gb'>
): Promise<DefaultSettings> {
  return (await http.patch<DefaultSettings>('/settings/defaults', patch)).data;
}
