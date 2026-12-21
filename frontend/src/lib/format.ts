export function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return '0:00';
  const s = Math.floor(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

const LANGUAGE_NAMES = new Intl.DisplayNames(['en'], { type: 'language' });

export function languageName(code: string): string {
  try {
    return LANGUAGE_NAMES.of(code) ?? code;
  } catch {
    return code;
  }
}

/** ECAPA cosine similarity bands. */
export function matchTier(score: number): { chip: string; label: string } {
  if (score >= 0.5) return { chip: 'chip-success', label: 'Same speaker' };
  if (score >= 0.3) return { chip: 'chip-warn', label: 'Ambiguous' };
  return { chip: 'chip-danger', label: 'Different speaker' };
}
