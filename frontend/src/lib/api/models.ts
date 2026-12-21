import { http, isMissingEndpoint } from './client';
import { normalizeModel, type ModelInfo, type ModelsStatus, type RawModel } from '$lib/models';

export async function listModels(): Promise<ModelInfo[]> {
  const res = await http.get<RawModel[]>('/models');
  return res.data.map(normalizeModel);
}

/** `null` when the backend has no status endpoint. */
export async function getModelsStatus(): Promise<ModelsStatus | null> {
  try {
    return (await http.get<ModelsStatus>('/models/status')).data;
  } catch (err) {
    if (isMissingEndpoint(err)) return null;
    throw err;
  }
}

export async function loadModel(id: string): Promise<void> {
  await http.post(`/models/${id}/load`, {}, { timeout: 600_000 });
}

export async function unloadModel(id: string): Promise<void> {
  await http.delete(`/models/${id}/load`);
}
