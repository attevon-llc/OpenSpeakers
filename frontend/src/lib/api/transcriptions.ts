import { http } from './client';
import type { Word } from '#lib/transcript.js';

export interface Transcription {
  text: string;
  language: string;
  duration: number;
  segments: { start: number; end: number; text: string }[];
  words: Word[];
}

export async function transcribeFile(file: File, language = ''): Promise<Transcription> {
  const form = new FormData();
  form.append('file', file);
  if (language) form.append('language', language);
  // The first request also loads the speech-to-text model.
  return (await http.post<Transcription>('/transcriptions', form, { timeout: 600_000 })).data;
}
