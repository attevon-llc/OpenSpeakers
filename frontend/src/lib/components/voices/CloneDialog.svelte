<script lang="ts">
  import { errorText } from '#lib/api/client.js';
  import { createVoiceProfile, type VoiceProfile } from '#lib/api/voices.js';
  import type { ModelInfo } from '#lib/models.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import Modal from '../Modal.svelte';
  import ModelSelect from '../ModelSelect.svelte';
  import AudioInput from './AudioInput.svelte';

  let {
    models,
    onclose,
    oncreated,
  }: {
    models: ModelInfo[];
    onclose: () => void;
    oncreated: (voice: VoiceProfile) => void;
  } = $props();

  let modelId = $state('');
  let name = $state('');
  let transcript = $state('');
  let file = $state<File | null>(null);
  let saving = $state(false);
  let problem = $state('');

  $effect(() => {
    if (!modelId && models.length) modelId = models[0].id;
  });

  const model = $derived(models.find((m) => m.id === modelId));
  const minSeconds = $derived(model?.referenceMinSeconds);
  const maxSeconds = $derived(model?.referenceMaxSeconds);

  async function submit(e: SubmitEvent) {
    e.preventDefault();
    if (!file) return void (problem = 'Add the reference audio first.');
    saving = true;
    problem = '';
    try {
      const voice = await createVoiceProfile(name.trim(), modelId, file, transcript.trim());
      toast.success(`Saved "${voice.name}" to your voices`);
      oncreated(voice);
    } catch (err) {
      problem = errorText(err);
    } finally {
      saving = false;
    }
  }
</script>

<Modal title="Clone a voice" {onclose}>
  <form class="space-y-3" onsubmit={submit}>
    <AudioInput bind:file />
    <p class="text-meta text-fg-3">
      Clean speech from one person works best, without music or noise.
      {#if minSeconds}This model needs at least {minSeconds} seconds of speech.{/if}
      {#if maxSeconds}This model uses up to {maxSeconds} seconds of it.{/if}
    </p>
    <label class="label">
      Name
      <input class="input mt-1" bind:value={name} required maxlength="128" />
    </label>
    <label class="label">
      Model
      <ModelSelect {models} bind:value={modelId} />
    </label>
    <label class="label">
      Transcript (optional)
      <textarea
        class="input mt-1"
        rows="2"
        maxlength="4000"
        bind:value={transcript}
        placeholder="Leave empty to transcribe automatically"
      ></textarea>
    </label>
    {#if problem}<p class="text-body text-danger-text" role="alert">{problem}</p>{/if}
    <button
      type="submit"
      class="btn btn-primary w-full"
      disabled={saving || !file || !name.trim() || !modelId}
    >
      {saving ? 'Saving' : 'Save voice'}
    </button>
  </form>
</Modal>
