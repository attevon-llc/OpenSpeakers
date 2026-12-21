import { describe, expect, it } from 'vitest';
import { errorMessage } from './client';

describe('errorMessage', () => {
  it('reads the backend error field', () => {
    expect(errorMessage({ error: 'Model not found', status_code: 404 }, 'x')).toBe(
      'Model not found'
    );
  });

  it('joins request validation messages', () => {
    expect(errorMessage({ detail: [{ msg: 'too long' }, { msg: 'required' }] }, 'x')).toBe(
      'too long; required'
    );
  });

  it('falls back when there is no body', () => {
    expect(errorMessage(undefined, 'Network Error')).toBe('Network Error');
  });
});
