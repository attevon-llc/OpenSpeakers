import { http } from './client';
import { normalizeModel, type ModelInfo, type ModelsStatus, type RawModel } from '#lib/models.js';

export async function listModels(): Promise<ModelInfo[]> {
  const res = await http.get<RawModel[]>('/models');
  return res.data.map(normalizeModel);
}

export async function getModelsStatus(): Promise<ModelsStatus> {
  return (await http.get<ModelsStatus>('/models/status')).data;
}

/** Both answer 202: a worker does the work, and the status endpoint shows progress. */
export async function loadModel(id: string): Promise<void> {
  await http.post(`/models/${id}/load`);
}

export async function unloadModel(id: string): Promise<void> {
  await http.delete(`/models/${id}/load`);
}
