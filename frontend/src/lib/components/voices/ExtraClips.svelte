<!-- Further clips of one voice, for models that clone from several. -->
<script lang="ts">
  import { errorText } from '#lib/api/client.js';
  import { addVoiceClip, deleteVoiceClip, getVoice, type VoiceProfile } from '#lib/api/voices.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import AudioInput from './AudioInput.svelte';

  let { voice, onchange }: { voice: VoiceProfile; onchange: (voice: VoiceProfile) => void } =
    $props();

  let file = $state<File | null>(null);
  let busy = $state(false);
  const clips = $derived(voice.extra_references ?? []);

  async function change(action: () => Promise<VoiceProfile>) {
    if (busy) return;
    busy = true;
    try {
      onchange(await action());
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }

  function add() {
    const picked = file;
    if (!picked) return;
    void change(async () => {
      const updated = await addVoiceClip(voice.id, picked);
      file = null;
      return updated;
    });
  }

  const remove = (id: string) =>
    change(async () => {
      await deleteVoiceClip(voice.id, id);
      return getVoice(voice.id);
    });
</script>

<div class="space-y-2 border-t border-line pt-4">
  <p class="text-body font-medium">More clips of this voice</p>
  <p class="text-meta text-fg-2">
    Up to 5 clips of at most 15 seconds each can bring the clone closer.
  </p>
  <ul class="space-y-1">
    {#each clips as clip, i (clip.id)}
      <li class="flex items-center gap-2 text-meta">
        <span class="min-w-0 flex-1 break-words">
          {clip.reference_text ?? 'Waiting for its transcript'}
        </span>
        <button
          type="button"
          class="btn-sm btn-ghost"
          aria-label="Remove clip {i + 1}"
          aria-disabled={busy}
          onclick={() => remove(clip.id)}
        >
          Remove
        </button>
      </li>
    {/each}
  </ul>
  <AudioInput bind:file />
  <div class="flex gap-2">
    <button type="button" class="btn-sm" aria-disabled={!file || busy} onclick={add}>
      Add clip
    </button>
    {#if clips.some((c) => !c.reference_text)}
      <button
        type="button"
        class="btn-sm btn-ghost"
        onclick={() => change(() => getVoice(voice.id))}
      >
        Refresh
      </button>
    {/if}
  </div>
</div>
