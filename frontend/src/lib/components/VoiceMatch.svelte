<!-- How close a cloned result is to its reference. -->
<script lang="ts">
  import { getVoiceAudioUrl } from '#lib/api/voices.js';
  import { matchTier } from '#lib/format.js';

  let { voiceId, score }: { voiceId: string; score: number | null | undefined } = $props();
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
  <audio aria-label="Original reference" controls preload="none" src={getVoiceAudioUrl(voiceId)} class="w-full"></audio>
  {#if score != null && score < 0.5}
    <p class="text-meta text-fg-2">
      For a closer match, use 15 to 30 seconds of clean speech from one person, and check that the
      transcript is exact.
    </p>
  {/if}
</div>
