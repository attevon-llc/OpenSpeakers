<!-- Where a running job is: queued, loading the model, or generating. -->
<script lang="ts">
  import type { Generation } from '$lib/generation.svelte';
  import { toast } from '$lib/stores/toast.svelte';
  import { errorText } from '$lib/api/client';
  import ErrorState from './ui/ErrorState.svelte';
  import Icon from './ui/Icon.svelte';

  let { run, onretry }: { run: Generation; onretry?: () => void } = $props();

  const LABEL = {
    queued: 'Waiting for a worker',
    loading: 'Loading model into GPU memory',
    generating: 'Generating audio',
  };
  const steps = ['queued', 'loading', 'generating'] as const;

  async function cancel() {
    try {
      await run.cancel();
      toast.info('Cancelled');
    } catch (err) {
      toast.error(errorText(err));
    }
  }
</script>

{#if run.phase === 'queued' || run.phase === 'loading' || run.phase === 'generating'}
  <div class="space-y-2" role="status">
    <div class="flex items-center gap-2 text-body">
      <Icon name="loader-circle" class="animate-spin text-accent" />
      <span class="flex-1">
        {LABEL[run.phase]}{run.streaming ? ' (playing as it arrives)' : ''}
      </span>
      <span class="text-meta text-fg-3 tabular-nums">{run.elapsed.toFixed(0)} s</span>
      <button type="button" class="btn-sm" onclick={cancel}>Cancel</button>
    </div>
    <div class="grid grid-cols-3 gap-1" aria-hidden="true">
      {#each steps as step, i (step)}
        <div
          class="h-1 rounded-full {i <= steps.indexOf(run.phase) ? 'bg-accent' : 'bg-surface-3'}"
        ></div>
      {/each}
    </div>
  </div>
{:else if run.phase === 'failed'}
  <ErrorState message={run.error || 'Generation failed'} {onretry} />
{/if}
