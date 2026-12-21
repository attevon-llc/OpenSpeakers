import { describe, expect, it } from 'vitest';
import { apiBaseUrl, curlExample, openWebUiEnv } from './connect';

describe('connect', () => {
  it('ends the base URL in /v1 once', () => {
    expect(apiBaseUrl('http://host:8080/')).toBe('http://host:8080/v1');
  });

  it('lets the shell expand the token', () => {
    expect(curlExample('http://h')).toContain('"Authorization: Bearer $API_TOKEN"');
  });

  it('puts the base URL in the Open WebUI settings', () => {
    expect(openWebUiEnv('http://host:8080')).toContain(
      'AUDIO_TTS_OPENAI_API_BASE_URL=http://host:8080/v1'
    );
  });
});
