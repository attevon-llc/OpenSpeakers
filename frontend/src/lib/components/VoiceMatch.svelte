<!-- How close a cloned result is to its reference. -->
<script lang="ts">
  import { getVoice, getVoiceAudioUrl } from '#lib/api/voices.js';
  import { matchTier } from '#lib/format.js';

  let {
    voiceId,
    score,
    generated,
    modelId,
  }: {
    voiceId: string;
    score: number | null | undefined;
    /** Audio to compare with the reference. */
    generated?: string;
    modelId?: string;
  } = $props();

  let reference = $state<HTMLAudioElement>();
  let result = $state<HTMLAudioElement>();
  let transcript = $state('');

  $effect(() => {
    const id = voiceId;
    transcript = '';
    void getVoice(id)
      .then((voice) => {
        if (id === voiceId) transcript = voice.reference_text ?? '';
      })
      .catch(() => {});
  });

  function playBoth() {
    result?.pause();
    if (!reference) return;
    reference.currentTime = 0;
    reference.addEventListener('ended', () => void result?.play(), { once: true });
    void reference.play();
  }
</script>

<div class="space-y-2 rounded-control border border-line bg-surface-2 p-3">
  <div class="flex flex-wrap items-center justify-between gap-2">
    <span class="text-meta text-fg-2">Original reference</span>
    {#if score != null}
      <span class="chip {matchTier(score).chip}">
        Voice match {score.toFixed(2)}: {matchTier(score).label}
      </span>
    {/if}
  </div>
  <audio
    aria-label="Original reference"
    controls
    preload="none"
    src={getVoiceAudioUrl(voiceId)}
    class="w-full"
    bind:this={reference}
  ></audio>
  {#if transcript}<p class="line-clamp-2 text-meta text-fg-3">{transcript}</p>{/if}
  {#if generated}
    <audio src={generated} preload="none" bind:this={result}></audio>
    <button type="button" class="btn-sm" onclick={playBoth}>Play reference, then result</button>
  {/if}
  {#if score != null && score < 0.5 && modelId === 'dia-1b'}
    <p class="text-meta text-fg-2">
      Dia is made for dialogue and matches single voices loosely; F5-TTS or Chatterbox come closer.
    </p>
  {:else if score != null && score < 0.5}
    <p class="text-meta text-fg-2">
      For a closer match, use 15 to 30 seconds of clean speech from one person, and check that the
      transcript is exact.
    </p>
  {/if}
</div>
