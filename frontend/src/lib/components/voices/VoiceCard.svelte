<script lang="ts">
  import CardPlayer from '../CardPlayer.svelte';
  import { getVoiceAudioUrl, type VoiceProfile } from '#lib/api/voices.js';
  import { matchTier } from '#lib/format.js';
  import Icon from '../ui/Icon.svelte';
  import TranscriptChip from './TranscriptChip.svelte';

  let {
    voice,
    worksWith,
    selected,
    onselect,
    onopen,
    onuse,
  }: {
    voice: VoiceProfile;
    worksWith: string[];
    selected: boolean;
    onselect: () => void;
    onopen: () => void;
    onuse: () => void;
  } = $props();

  // Most voices fit every cloning model; a list that long buries the card.
  const usableBy = $derived(
    worksWith.length > 3
      ? `Works with ${worksWith.length} models`
      : worksWith.length
        ? `Works with ${worksWith.join(', ')}`
        : 'No model here can use it'
  );
</script>

<article class="surface flex flex-col gap-2 p-3 {selected ? 'ring-2 ring-accent' : ''}">
  <div class="flex items-start gap-2">
    <input
      type="checkbox"
      class="mt-1"
      checked={selected}
      onchange={onselect}
      aria-label="Select {voice.name}"
    />
    <div class="min-w-0 flex-1">
      <h2 class="truncate text-title font-semibold">{voice.name}</h2>
      <p class="text-meta text-fg-3" title={worksWith.join(', ')}>
        {usableBy}
      </p>
    </div>
  </div>
  <div class="flex flex-wrap gap-1.5">
    <TranscriptChip status={voice.reference_text_status} />
    {#if voice.avg_similarity != null}
      <span class="chip {matchTier(voice.avg_similarity).chip}">
        Match {voice.avg_similarity.toFixed(2)}
      </span>
    {/if}
  </div>
  <CardPlayer src={getVoiceAudioUrl(voice.id)} label="reference audio of {voice.name}" />
  <div class="mt-auto flex gap-2">
    <button type="button" class="btn-sm btn-primary flex-1" onclick={onuse}>
      <Icon name="audio-lines" size={14} /> Use this voice<span class="sr-only">
        : {voice.name}
      </span>
    </button>
    <button type="button" class="btn-sm" aria-label="Details of {voice.name}" onclick={onopen}>
      Details
    </button>
  </div>
</article>
