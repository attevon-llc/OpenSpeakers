/** Settings an external OpenAI-compatible client needs. */
export function apiBaseUrl(origin: string): string {
  return `${origin.replace(/\/$/, '')}/v1`;
}

export function openWebUiEnv(origin: string, model = 'tts-1', voice = 'alloy'): string {
  return [
    'AUDIO_TTS_ENGINE=openai',
    `AUDIO_TTS_OPENAI_API_BASE_URL=${apiBaseUrl(origin)}`,
    'AUDIO_TTS_OPENAI_API_KEY=<API_TOKEN, or any text if none is set>',
    `AUDIO_TTS_MODEL=${model}`,
    `AUDIO_TTS_VOICE=${voice}`,
  ].join('\n');
}

export function curlExample(origin: string): string {
  return [
    `curl ${apiBaseUrl(origin)}/audio/speech \\`,
    `  -H 'Content-Type: application/json' \\`,
    `  -H 'Authorization: Bearer $API_TOKEN' \\`,
    `  -d '{"model":"tts-1","voice":"alloy","input":"Hello"}' \\`,
    '  -o speech.mp3',
  ].join('\n');
}
