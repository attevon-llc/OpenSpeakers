<script lang="ts">
  import CardPlayer from '../CardPlayer.svelte';
  import { getAudioUrl, type TTSJob } from '#lib/api/tts.js';
  import { formatDate, formatTime, matchTier } from '#lib/format.js';
  import JobStatusChip from './JobStatusChip.svelte';

  let {
    job,
    modelName,
    selected,
    onselect,
    onopen,
  }: {
    job: TTSJob;
    modelName: string;
    selected?: boolean;
    onselect?: () => void;
    onopen?: () => void;
  } = $props();
</script>

<article class="surface flex flex-col gap-2 p-3 {selected ? 'ring-2 ring-accent' : ''}">
  <div class="flex items-start gap-2">
    {#if onselect}
      <input
        type="checkbox"
        class="mt-1"
        checked={selected}
        onchange={onselect}
        aria-label="Select: {job.text.slice(0, 40)}"
      />
    {/if}
    <p class="line-clamp-3 min-w-0 flex-1 text-body break-words">{job.text}</p>
  </div>
  <div class="flex flex-wrap items-center gap-1.5 text-meta text-fg-3">
    <JobStatusChip status={job.status} />
    <span>{modelName}</span>
    {#if job.speaker_similarity != null}
      <span class="chip {matchTier(job.speaker_similarity).chip}">
        Match {job.speaker_similarity.toFixed(2)}
      </span>
    {/if}
    {#if job.duration_seconds}<span>{formatTime(job.duration_seconds)}</span>{/if}
    <span>{formatDate(job.created_at)}</span>
  </div>
  {#if job.status === 'complete'}
    <CardPlayer
      src={getAudioUrl(job.id)}
      label={job.text.slice(0, 40)}
      length={job.duration_seconds ?? 0}
      download
    />
  {:else if job.error_message}
    <p class="line-clamp-2 text-meta text-danger-text">{job.error_message}</p>
  {/if}
  {#if onopen}
    <button type="button" class="btn-sm mt-auto self-start" onclick={onopen}>
      Details<span class="sr-only">: {job.text.slice(0, 40)}</span>
    </button>
  {/if}
</article>
