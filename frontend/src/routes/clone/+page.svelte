<!-- The voice library: clone, keep and use voices. -->
<script lang="ts">
  import { resolve } from '$app/paths';
  import { onMount } from 'svelte';
  import { goto } from '$app/navigation';
  import { focusMain } from '#lib/announce.svelte.js';
  import { errorText } from '#lib/api/client.js';
  import { deleteVoiceProfile, listVoices, type VoiceProfile } from '#lib/api/voices.js';
  import { Selection } from '#lib/selection.svelte.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { modelToUse } from '#lib/voices.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import BulkBar from '#lib/components/BulkBar.svelte';
  import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
  import ModelSelect from '#lib/components/ModelSelect.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import Icon from '#lib/components/ui/Icon.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';
  import CloneDialog from '#lib/components/voices/CloneDialog.svelte';
  import VoiceCard from '#lib/components/voices/VoiceCard.svelte';
  import VoiceDrawer from '#lib/components/voices/VoiceDrawer.svelte';

  let voices = $state<VoiceProfile[]>([]);
  let loading = $state(true);
  let problem = $state('');
  let search = $state('');
  let modelFilter = $state('');
  let cloning = $state(false);
  let openId = $state('');
  let deleting = $state<string[]>([]);
  const selection = new Selection();

  const cloneModels = $derived(modelStore.list.filter((m) => m.cloning));
  const shown = $derived(
    voices.filter(
      (v) =>
        (!modelFilter || v.works_with.includes(modelFilter)) &&
        v.name.toLowerCase().includes(search.trim().toLowerCase())
    )
  );
  const open = $derived(voices.find((v) => v.id === openId));

  $effect(() => selection.keep(shown.map((v) => v.id)));

  onMount(() => {
    void load();
  });

  async function load() {
    loading = true;
    problem = '';
    try {
      voices = (await listVoices()).voices;
    } catch (err) {
      problem = errorText(err);
    } finally {
      loading = false;
    }
  }

  const modelName = (id: string) => modelStore.get(id)?.name ?? id;

  function use(v: VoiceProfile) {
    const model = modelToUse(v, (id) => !!modelStore.get(id)?.enabled);
    if (model) void goto(resolve(`/tts?model=${model}&voice=${v.id}`));
    else toast.error(`No enabled model can use ${v.name}`);
  }

  function replace(voice: VoiceProfile) {
    voices = voices.map((v) =>
      v.id === voice.id
        ? { ...voice, avg_similarity: v.avg_similarity, similarity_count: v.similarity_count }
        : v
    );
  }

  async function remove() {
    const ids = deleting;
    deleting = [];
    const results = await Promise.allSettled(ids.map((id) => deleteVoiceProfile(id)));
    const failed = results.filter((r) => r.status === 'rejected').length;
    if (failed) toast.error(`${failed} of ${ids.length} voices could not be deleted`);
    else toast.success(ids.length === 1 ? 'Voice deleted' : `${ids.length} voices deleted`);
    if (ids.includes(openId)) openId = '';
    await load();
    // The card or button that opened the confirmation is gone.
    focusMain();
  }
</script>

<PageShell title="Voices">
  <PageHeader
    title="Voices"
    description="Clone a voice from a short recording, keep it here, and use it to speak any text."
  >
    {#snippet actions()}
      <button type="button" class="btn btn-primary" onclick={() => (cloning = true)}>
        <Icon name="plus" /> Clone a voice
      </button>
    {/snippet}
  </PageHeader>

  {#if voices.length}
    <div class="mb-4 flex flex-wrap gap-2">
      <input
        class="input max-w-xs"
        type="search"
        aria-label="Search voices"
        placeholder="Search voices"
        bind:value={search}
      />
      <div class="w-full max-w-xs">
        <ModelSelect
          id="voice-model"
          models={cloneModels}
          bind:value={modelFilter}
          anyLabel="All models"
        />
      </div>
    </div>
  {/if}

  {#if problem}
    <ErrorState message={problem} onretry={load} />
  {:else if loading && !voices.length}
    <Skeleton count={6} height="h-40" />
  {:else if !shown.length}
    <EmptyState
      icon="mic"
      title={voices.length ? 'No voice matches the filters' : 'No saved voices yet'}
      description={voices.length
        ? undefined
        : 'Upload or record 10 to 30 seconds of speech to make your first one.'}
    >
      {#snippet action()}
        {#if !voices.length}
          <button type="button" class="btn btn-primary" onclick={() => (cloning = true)}>
            Clone a voice
          </button>
        {/if}
      {/snippet}
    </EmptyState>
  {:else}
    <div class="card-grid">
      {#each shown as voice (voice.id)}
        <VoiceCard
          {voice}
          worksWith={voice.works_with.filter((id) => modelStore.get(id)).map(modelName)}
          selected={selection.has(voice.id)}
          onselect={() => selection.toggle(voice.id)}
          onopen={() => (openId = voice.id)}
          onuse={() => use(voice)}
        />
      {/each}
    </div>
  {/if}

  <BulkBar {selection} all={shown.map((v) => v.id)}>
    {#snippet actions()}
      <button
        type="button"
        class="btn-sm btn-danger"
        onclick={() => (deleting = [...selection.ids])}
      >
        <Icon name="trash-2" size={14} /> Delete
      </button>
    {/snippet}
  </BulkBar>
</PageShell>

{#if cloning}
  <CloneDialog
    models={cloneModels}
    onclose={() => (cloning = false)}
    oncreated={(voice) => {
      cloning = false;
      voices = [voice, ...voices];
      openId = voice.id;
    }}
  />
{/if}

{#if open}
  {#key open.id}
    <VoiceDrawer
      voice={open}
      onchange={replace}
      onuse={() => use(open)}
      ondelete={() => {
        deleting = [open.id];
        openId = '';
      }}
      onclose={() => (openId = '')}
    />
  {/key}
{/if}

{#if deleting.length}
  <ConfirmDialog
    title={deleting.length === 1 ? 'Delete this voice?' : `Delete ${deleting.length} voices?`}
    message="The reference audio is removed. This cannot be undone."
    onconfirm={remove}
    oncancel={() => (deleting = [])}
  />
{/if}
