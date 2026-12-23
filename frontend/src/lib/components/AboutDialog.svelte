<!-- What the app is, how it works, and the models the server offers. -->
<script lang="ts">
  import { version } from '../../../package.json';
  import { groupByJob, jobOf } from '#lib/modelJobs.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import JobIcon from './JobIcon.svelte';
  import Modal from './Modal.svelte';
  import ErrorState from './ui/ErrorState.svelte';
  import Icon from './ui/Icon.svelte';
  import type { IconName } from './ui/iconRegistry.js';
  import Skeleton from './ui/Skeleton.svelte';

  let { onclose }: { onclose: () => void } = $props();

  const STEPS: { name: string; icon: IconName; text: string }[] = [
    {
      name: 'Add a voice',
      icon: 'upload',
      text: 'Optional. A short recording, or use a built-in one.',
    },
    { name: 'Write', icon: 'pen-line', text: 'A line, or a script for several speakers.' },
    { name: 'Pick a model', icon: 'cpu', text: 'It loads onto a GPU when first needed.' },
    { name: 'Generate', icon: 'audio-lines', text: 'Your request joins a queue as a job.' },
    { name: 'Use it', icon: 'download', text: 'Play, download, or call it from other apps.' },
  ];

  const jobs = $derived(groupByJob(modelStore.list));
</script>

<Modal title="About OpenSpeakers" wide {onclose}>
  <div class="space-y-5 text-body text-fg-2">
    <div class="flex items-center gap-4 rounded-card border border-accent-line bg-accent-soft p-4">
      <img src="/logo.svg" alt="" class="size-14 shrink-0" />
      <div>
        <p class="text-title font-semibold text-fg-1">Turn text into speech and clone voices</p>
        <p>Open models on your own hardware. Only clone voices you have permission to use.</p>
      </div>
    </div>

    <section class="space-y-2">
      <h3 class="font-semibold text-fg-1">How it works</h3>
      <ol class="grid gap-2 sm:grid-cols-5">
        {#each STEPS as step, i (step.name)}
          <li class="rounded-card border border-line bg-surface-2 p-3">
            <div class="mb-2 flex items-center justify-between text-accent-text">
              <Icon name={step.icon} size={20} />
              <span class="text-meta text-fg-3 tabular-nums" aria-hidden="true">{i + 1}</span>
            </div>
            <p class="font-medium text-fg-1">{step.name}</p>
            <p class="text-meta text-fg-3">{step.text}</p>
          </li>
        {/each}
      </ol>
      <p class="text-meta text-fg-3">
        For a saved voice, the app writes down what is said in the recording. Correct that
        transcript if it is wrong: cloning models use both.
      </p>
    </section>

    <section class="space-y-2">
      <h3 class="font-semibold text-fg-1">Models in use</h3>
      {#if modelStore.loading}
        <Skeleton count={3} />
      {:else if !jobs.length && modelStore.error}
        <ErrorState message={modelStore.error} onretry={() => modelStore.refresh()} />
      {:else}
        <ul class="grid items-start gap-2 sm:grid-cols-2">
          {#each jobs as job (job.name)}
            <li class="flex gap-3 rounded-card border border-line bg-surface-2 p-3">
              <JobIcon job={jobOf(job.models[0])} />
              <div class="min-w-0">
                <p class="font-medium text-fg-1">{job.name}</p>
                {#each job.models as m (m.id)}
                  <p class="text-meta break-words text-fg-3" title={m.hfRepo || m.id}>
                    <span class="text-fg-2">{m.name}</span> · {m.license}
                  </p>
                {/each}
              </div>
            </li>
          {/each}
        </ul>
      {/if}
    </section>

    <footer class="border-t border-line pt-3 text-meta text-fg-3">
      Version {version}. Licensed AGPL-3.0; each model keeps its own licence. Interface styling
      adapted from Cropwright (AGPL-3.0). Icons by Lucide (ISC). Fonts Inter and JetBrains Mono
      (OFL-1.1).
      <a class="text-accent-text underline" href="/docs" target="_blank" rel="external noopener">
        API documentation
      </a>
      ·
      <a
        class="text-accent-text underline"
        href="https://github.com/attevon-llc/OpenSpeakers"
        target="_blank"
        rel="noopener"
      >
        Source code
      </a>
    </footer>
  </div>
</Modal>
