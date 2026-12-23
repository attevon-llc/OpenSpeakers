<!-- Where a running job is: queued, loading the model, or generating. -->
<script lang="ts">
  import { announce } from '#lib/announce.svelte.js';
  import type { Generation } from '#lib/generation.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import { errorText } from '#lib/api/client.js';
  import ErrorState from './ui/ErrorState.svelte';
  import Icon from './ui/Icon.svelte';

  let {
    run,
    name = '',
    onretry,
    oncancel,
  }: {
    run: Generation;
    name?: string;
    onretry?: () => void;
    oncancel?: () => void;
  } = $props();

  const LABEL = {
    queued: 'Waiting for a worker',
    loading: 'Loading model into GPU memory',
    generating: 'Generating audio',
  };
  const steps = ['queued', 'loading', 'generating'] as const;

  // Failures are announced by the alert below; the running timer is deliberately silent.
  $effect(() => {
    if (run.phase === 'idle' || run.phase === 'failed') return;
    const message = run.phase === 'complete' ? 'Audio ready' : LABEL[run.phase];
    announce(name ? `${name}: ${message}` : message);
  });

  async function cancel() {
    oncancel?.();
    try {
      await run.cancel();
      toast.info('Cancelled');
    } catch (err) {
      toast.error(errorText(err));
    }
  }
</script>

{#if run.phase === 'queued' || run.phase === 'loading' || run.phase === 'generating'}
  <div class="space-y-2">
    <div class="flex items-center gap-2 text-body">
      <Icon name="loader-circle" class="animate-spin text-accent" />
      <span class="flex-1">
        {LABEL[run.phase]}{run.streaming ? ' (playing as it arrives)' : ''}
        {#if run.phase === 'generating' && run.part}
          <span class="text-fg-2">· {run.part}</span>
        {/if}
      </span>
      <span class="text-meta text-fg-3 tabular-nums">{run.elapsed.toFixed(0)} s</span>
      {#if run.streaming}
        <button
          type="button"
          class="btn-sm"
          aria-pressed={run.paused}
          onclick={() => run.togglePause()}
        >
          {run.paused ? 'Resume' : 'Pause'}
        </button>
      {/if}
      <button type="button" class="btn-sm" onclick={cancel}>Cancel</button>
    </div>
    <div class="grid grid-cols-3 gap-1" aria-hidden="true">
      {#each steps as step, i (step)}
        <div
          class="h-1 rounded-full {i <= steps.indexOf(run.phase)
            ? 'bg-accent-fill'
            : 'bg-surface-3'}"
        ></div>
      {/each}
    </div>
  </div>
{:else if run.phase === 'failed'}
  <ErrorState message={run.error || 'Generation failed'} {onretry} />
{/if}
