<script lang="ts">
  import { resolve } from '$app/paths';
  import { goto } from '$app/navigation';
  import { getAudioUrl, type TTSJob } from '#lib/api/tts.js';
  import { formatDate } from '#lib/format.js';
  import AudioPlayer from '../AudioPlayer.svelte';
  import Modal from '../Modal.svelte';
  import VoiceMatch from '../VoiceMatch.svelte';
  import JobStatusChip from './JobStatusChip.svelte';

  let {
    job,
    modelName,
    oncancel,
    onclose,
  }: {
    job: TTSJob;
    modelName: string;
    oncancel: () => void;
    onclose: () => void;
  } = $props();

  const rows = $derived<[string, string][]>([
    ['Model', modelName],
    ['Created', formatDate(job.created_at)],
    [
      'Generated in',
      job.processing_time_ms ? `${(job.processing_time_ms / 1000).toFixed(1)} s` : '',
    ],
    // The script is already shown as the job's text.
    [
      'Parameters',
      job.parameters ? JSON.stringify({ ...job.parameters, script: undefined }, null, 2) : '',
    ],
  ]);
</script>

<Modal title="Generation" side {onclose}>
  <div class="space-y-4">
    <JobStatusChip status={job.status} />
    {#if job.status === 'complete'}
      <AudioPlayer src={getAudioUrl(job.id)} />
    {:else if job.status === 'pending' || job.status === 'running'}
      <button type="button" class="btn" onclick={oncancel}>Cancel this job</button>
    {/if}
    {#if job.error_message}
      <p class="text-body text-danger-text">{job.error_message}</p>
    {/if}
    <p class="text-body break-words whitespace-pre-wrap">{job.text}</p>
    {#if !job.parameters?.task}
      <button
        type="button"
        class="btn btn-primary"
        onclick={() => goto(resolve(`/tts?job=${job.id}`))}
      >
        Reuse in Speech
      </button>
    {/if}
    <dl class="space-y-2">
      {#each rows.filter((r) => r[1]) as [label, value] (label)}
        <div>
          <dt class="text-caption text-fg-3">{label}</dt>
          <dd class="text-meta break-words whitespace-pre-wrap">{value}</dd>
        </div>
      {/each}
    </dl>
    {#if job.voice_profile_id}
      <VoiceMatch
        voiceId={job.voice_profile_id}
        score={job.speaker_similarity}
        generated={job.status === 'complete' ? getAudioUrl(job.id) : undefined}
        modelId={job.model_id}
      />
    {/if}
  </div>
</Modal>
