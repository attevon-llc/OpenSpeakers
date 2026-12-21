<!-- What the app is, how it works, and the models the server offers. -->
<script lang="ts">
  import { version } from '../../../package.json';
  import { groupByTier, TIER_LABEL } from '#lib/models.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import Modal from './Modal.svelte';
  import ErrorState from './ui/ErrorState.svelte';
  import Skeleton from './ui/Skeleton.svelte';

  let { onclose }: { onclose: () => void } = $props();

  const groups = $derived(groupByTier(modelStore.list));
</script>

<Modal title="About OpenSpeakers" {onclose}>
  <div class="space-y-5 text-body text-fg-2">
    <p>
      OpenSpeakers turns text into speech and clones voices with open models, on your own GPU. Only
      clone voices you have permission to use.
    </p>

    <section class="space-y-2">
      <h3 class="font-semibold text-fg-1">How it works</h3>
      <ol class="list-decimal space-y-1 pl-5">
        <li>Your request joins a queue as a job.</li>
        <li>A worker loads the chosen model on a GPU, if it is not there already.</li>
        <li>The model makes the audio, which you can play or download.</li>
      </ol>
      <p>
        To clone a voice, save a short recording of it. The app writes down what is said in it (the
        transcript, which you can correct), and models that clone use the two to speak new text in
        that voice.
      </p>
      <p>
        Script mode, on the Speech page, is for long text and conversations: several speakers, each
        with a voice, take turns and you get one audio file.
      </p>
      <p>
        Other apps can use the same features through the
        <a class="text-accent-text underline" href="/docs" target="_blank" rel="noopener">API</a>,
        which includes OpenAI-compatible speech endpoints.
      </p>
    </section>

    <section class="space-y-3">
      <h3 class="font-semibold text-fg-1">Models</h3>
      {#if modelStore.loading}
        <Skeleton count={1} />
      {:else if groups.length === 0 && modelStore.error}
        <ErrorState message={modelStore.error} onretry={() => modelStore.refresh()} />
      {:else}
        {#each groups as group (group.label)}
          <div>
            <h4 class="mb-1 text-meta font-medium text-fg-3">{group.label}</h4>
            <ul class="divide-y divide-line">
              {#each group.models as m (m.id)}
                <li class="space-y-1 py-2">
                  <div class="flex flex-wrap items-center gap-1">
                    <span class="mr-1 font-medium text-fg-1">{m.name}</span>
                    <span class="chip">{TIER_LABEL[m.tier]}</span>
                    {#if m.cloning}<span class="chip">Clones voices</span>{/if}
                    {#if m.streaming}<span class="chip">Streams</span>{/if}
                  </div>
                  <p class="text-meta">{m.description.replace(`${m.name} — `, '')}</p>
                  <p class="text-meta break-all text-fg-3">Licence: {m.license}</p>
                </li>
              {/each}
            </ul>
          </div>
        {/each}
      {/if}
    </section>

    <footer class="space-y-1 border-t border-line pt-3 text-meta text-fg-3">
      <p>
        Version {version}.
        <a
          class="text-accent-text underline"
          href="https://github.com/davidamacey/OpenSpeakers"
          target="_blank"
          rel="noopener">Source code</a
        >
      </p>
      <p>Licensed AGPL-3.0; each model keeps its own licence.</p>
      <p>
        Interface styling adapted from Cropwright (AGPL-3.0). Icons by Lucide (ISC). Fonts Inter and
        JetBrains Mono (OFL-1.1).
      </p>
    </footer>
  </div>
</Modal>
