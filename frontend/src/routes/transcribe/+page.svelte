<script lang="ts">
  import { announce } from '#lib/announce.svelte.js';
  import { errorText } from '#lib/api/client.js';
  import { transcribeFile, type Transcription } from '#lib/api/transcriptions.js';
  import { languageName } from '#lib/format.js';
  import { clock } from '#lib/transcript.js';
  import CopyBlock from '#lib/components/CopyBlock.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import AudioInput from '#lib/components/voices/AudioInput.svelte';

  const LANGUAGES = [
    'en',
    'zh',
    'es',
    'fr',
    'de',
    'ja',
    'ko',
    'pt',
    'it',
    'ru',
    'hi',
    'ar',
    'nl',
    'pl',
  ];

  let file = $state<File | null>(null);
  let language = $state('');
  let busy = $state(false);
  let result = $state<Transcription | null>(null);
  let problem = $state('');

  async function transcribe() {
    if (!file || busy) return;
    busy = true;
    problem = '';
    result = null;
    try {
      result = await transcribeFile(file, language);
      announce('Transcription ready');
    } catch (err) {
      problem = errorText(err);
    } finally {
      busy = false;
    }
  }
</script>

<PageShell title="Transcribe">
  <PageHeader title="Transcribe" description="Turn a recording or an audio file into text." />

  <section class="surface space-y-3 p-4">
    <AudioInput bind:file />
    <div class="flex flex-wrap items-end justify-between gap-2">
      <div>
        <label class="label" for="language">Language</label>
        <select id="language" class="select" bind:value={language}>
          <option value="">Detect</option>
          {#each LANGUAGES as code (code)}<option value={code}>{languageName(code)}</option>{/each}
        </select>
      </div>
      <button
        type="button"
        class="btn btn-primary"
        aria-disabled={!file || busy}
        onclick={transcribe}
      >
        {busy ? 'Transcribing' : 'Transcribe'}
      </button>
    </div>
  </section>

  {#if problem}
    <div class="mt-4"><ErrorState message={problem} onretry={transcribe} /></div>
  {/if}

  {#if result}
    <section class="surface mt-4 space-y-3 p-4" aria-label="Transcript">
      <p class="text-meta text-fg-2">
        {languageName(result.language)}, {clock(result.duration)}
      </p>
      {#if result.text}
        <CopyBlock label="Text" text={result.text} />
        <ol class="space-y-1">
          {#each result.segments as segment (segment.start)}
            <li class="flex gap-3 text-body">
              <span class="shrink-0 text-meta tabular-nums text-fg-3">{clock(segment.start)}</span>
              <span>{segment.text.trim()}</span>
            </li>
          {/each}
        </ol>
      {:else}
        <p class="text-body">No speech was found in this audio.</p>
      {/if}
    </section>
  {/if}
</PageShell>
