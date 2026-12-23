<!-- Reference audio: pick or drop a file, or record from the microphone. -->
<script lang="ts">
  import CardPlayer from '../CardPlayer.svelte';
  import { announce } from '#lib/announce.svelte.js';
  import { errorText } from '#lib/api/client.js';
  import { uploadProblem } from '#lib/api/limits.js';
  import { limitsStore } from '#lib/stores/limits.svelte.js';
  import { recordingToWav } from '#lib/wav.js';
  import Icon from '../ui/Icon.svelte';

  let { file = $bindable(null) }: { file?: File | null } = $props();

  // Browsers only offer the microphone on HTTPS or localhost.
  const canRecord = !!navigator.mediaDevices?.getUserMedia && 'MediaRecorder' in window;

  let recorder = $state<MediaRecorder | null>(null);
  let seconds = $state(0);
  let problem = $state('');
  let preview = $state('');
  const maxMb = $derived(limitsStore.value?.max_upload_mb);

  $effect(() => {
    if (!file) return void (preview = '');
    const url = URL.createObjectURL(file);
    preview = url;
    return () => URL.revokeObjectURL(url);
  });

  let starting = false;
  let gone = false;
  $effect(() => () => {
    gone = true;
    stop();
  });

  $effect(() => {
    if (!recorder) return;
    seconds = 0;
    const timer = setInterval(() => (seconds += 1), 1000);
    return () => clearInterval(timer);
  });

  function pick(picked: File | undefined) {
    if (!picked) return;
    problem = maxMb === undefined ? '' : uploadProblem(picked.size, maxMb);
    file = problem ? null : picked;
  }

  async function record() {
    if (starting) return;
    starting = true;
    problem = '';
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      // The dialog can close while the browser is still asking for permission.
      if (gone) return stream.getTracks().forEach((track) => track.stop());
      const chunks: Blob[] = [];
      const next = new MediaRecorder(stream);
      next.ondataavailable = (e) => chunks.push(e.data);
      next.onstop = async () => {
        for (const track of stream.getTracks()) track.stop();
        try {
          file = await recordingToWav(new Blob(chunks), 'recording.wav');
        } catch (err) {
          problem = errorText(err);
        }
      };
      next.start();
      recorder = next;
      announce('Recording started');
    } catch (err) {
      problem = errorText(err);
    } finally {
      starting = false;
    }
  }

  function stop() {
    if (recorder?.state === 'recording') {
      recorder.stop();
      announce('Recording stopped');
    }
    recorder = null;
  }
</script>

<div class="space-y-2">
  <label
    class="file-target flex cursor-pointer flex-col items-center gap-1 rounded-card border border-dashed border-line-strong p-5 text-center hover:bg-surface-2"
    ondragover={(e) => e.preventDefault()}
    ondrop={(e) => {
      e.preventDefault();
      pick(e.dataTransfer?.files[0]);
    }}
  >
    <Icon name="upload" size={22} class="text-fg-3" />
    <span class="text-body break-all">{file ? file.name : 'Drop an audio file or choose one'}</span>
    <span class="text-meta text-fg-3">
      WAV, MP3, FLAC, M4A or OGG{maxMb === undefined ? '' : `, up to ${maxMb} MB`}
    </span>
    <input
      type="file"
      accept="audio/*"
      class="sr-only"
      onchange={(e) => pick(e.currentTarget.files?.[0])}
    />
  </label>
  {#if canRecord}
    <!-- One button, so focus stays put when recording starts and stops. -->
    <button
      type="button"
      class="btn w-full {recorder ? 'btn-danger' : ''}"
      onclick={recorder ? stop : record}
    >
      <Icon name={recorder ? 'square' : 'mic'} />
      {recorder ? `Stop recording (${seconds} s)` : 'Record with the microphone'}
    </button>
  {:else}
    <p class="text-meta text-fg-3">Recording needs HTTPS or localhost.</p>
  {/if}
  {#if problem}<p class="text-meta text-danger-text" role="alert">{problem}</p>{/if}
  {#if preview}<CardPlayer src={preview} label="preview of the reference audio" />{/if}
</div>
