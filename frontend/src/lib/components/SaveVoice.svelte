<!-- Keeps a designed voice: the result becomes a saved voice for a cloning model. -->
<script lang="ts">
  import { resolve } from '$app/paths';
  import { errorText } from '#lib/api/client.js';
  import { createVoiceFromJob } from '#lib/api/voices.js';
  import { modelStore } from '#lib/stores/models.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import ModelSelect from './ModelSelect.svelte';

  let { jobId }: { jobId: string } = $props();

  let name = $state('');
  let chosen = $state('');
  let busy = $state(false);
  let savedAs = $state('');

  const models = $derived(modelStore.list.filter((m) => m.cloning));
  const modelId = $derived(chosen || (models[0]?.id ?? ''));

  async function save(event: SubmitEvent) {
    event.preventDefault();
    if (busy || !name.trim() || !modelId) return;
    busy = true;
    try {
      const voice = await createVoiceFromJob(jobId, name.trim(), modelId);
      savedAs = voice.name;
      name = '';
      toast.success('Voice saved');
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

<form class="space-y-2 border-t border-line pt-3" onsubmit={save}>
  <p class="text-body font-medium">Save this voice</p>
  <div class="grid gap-2 sm:grid-cols-2">
    <label class="label mb-0">
      Name
      <input class="input mt-1" bind:value={name} required maxlength="128" />
    </label>
    <div>
      <label class="label" for="save-model">Model that will use it</label>
      <ModelSelect id="save-model" {models} bind:value={() => modelId, (id) => (chosen = id)} />
    </div>
  </div>
  <button type="submit" class="btn" aria-disabled={busy || !name.trim()}>Save to voices</button>
  {#if savedAs}
    <p class="text-meta text-fg-2">
      Saved as {savedAs}. <a class="underline" href={resolve('/clone')}>Open voices</a>.
    </p>
  {/if}
</form>
