import { http } from './client';

export interface Limits {
  max_upload_mb: number;
}

export async function getLimits(): Promise<Limits> {
  return (await http.get<Limits>('/limits')).data;
}

/** Why a file of this size would be refused; empty when the server would take it. */
export function uploadProblem(bytes: number, limitMb: number): string {
  return bytes > limitMb * 1024 * 1024 ? `The file is over ${limitMb} MB.` : '';
}
