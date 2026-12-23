import { describe, expect, it } from 'vitest';
import { uploadProblem } from './limits';

const MB = 1024 * 1024;

describe('uploadProblem', () => {
  it('accepts a file under the served limit', () => {
    expect(uploadProblem(7 * MB - 1, 7)).toBe('');
  });

  it('accepts a file of exactly the limit, as the server does', () => {
    expect(uploadProblem(7 * MB, 7)).toBe('');
  });

  it('names the served limit for a larger file', () => {
    expect(uploadProblem(7 * MB + 1, 7)).toBe('The file is over 7 MB.');
  });
});
