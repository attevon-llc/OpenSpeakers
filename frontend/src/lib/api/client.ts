import axios from 'axios';

export const http = axios.create({ baseURL: '/api', timeout: 30_000 });

/** The backend answers errors as `{error}`; request validation as `{detail: [...]}`. */
export function errorMessage(data: unknown, fallback: string): string {
  const { error, detail } = (data ?? {}) as { error?: unknown; detail?: unknown };
  const value = error ?? detail;
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) return value.map((v: { msg?: string }) => v.msg).join('; ');
  return fallback;
}

http.interceptors.response.use(
  (response) => response,
  (error) =>
    Promise.reject(new Error(errorMessage(error.response?.data, error.message ?? 'Request failed')))
);

export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : 'Request failed';
}
