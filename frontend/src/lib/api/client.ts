import axios from 'axios';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** An older or different backend simply does not have the route. */
export function isMissingEndpoint(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 404 || err.status === 405);
}

export const http = axios.create({ baseURL: '/api', timeout: 30_000 });

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const detail = error.response?.data?.detail;
    const message = typeof detail === 'string' ? detail : (error.message ?? 'Request failed');
    return Promise.reject(new ApiError(message, error.response?.status ?? 0));
  }
);

export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : 'Request failed';
}
