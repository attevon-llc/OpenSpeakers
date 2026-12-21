export type Format = 'wav' | 'mp3' | 'ogg';

/** The key earlier releases used, so a saved choice carries over. */
const FORMAT_KEY = 'openspeakers:output_format';

export function savedFormat(): Format {
  const value = localStorage.getItem(FORMAT_KEY);
  return value === 'mp3' || value === 'ogg' ? value : 'wav';
}

export function saveFormat(format: Format): void {
  localStorage.setItem(FORMAT_KEY, format);
}
