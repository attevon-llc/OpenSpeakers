<script lang="ts">
  import WaveSurfer from 'wavesurfer.js';
  import { formatTime } from '$lib/format';
  import Icon from './ui/Icon.svelte';

  let {
    src,
    autoplay = false,
    filename = 'speech',
  }: { src: string; autoplay?: boolean; filename?: string } = $props();

  let player: WaveSurfer | null = null;
  let playing = $state(false);
  let ready = $state(false);
  let failed = $state(false);
  let time = $state(0);
  let duration = $state(0);

  function waveform(node: HTMLElement) {
    ready = false;
    failed = false;
    playing = false;
    time = 0;
    const color = (name: string) => getComputedStyle(node).getPropertyValue(name);
    const ws = WaveSurfer.create({
      container: node,
      url: src,
      height: 56,
      normalize: true,
      waveColor: color('--color-field-line'),
      progressColor: color('--color-accent'),
    });
    ws.on('ready', () => {
      ready = true;
      duration = ws.getDuration();
      if (autoplay) void ws.play().catch(() => {});
    });
    ws.on('play', () => (playing = true));
    ws.on('pause', () => (playing = false));
    ws.on('timeupdate', (t) => (time = t));
    ws.on('error', () => (failed = true));
    player = ws;
    return () => {
      player = null;
      ws.destroy();
    };
  }
</script>

{#if failed}
  <audio controls {src} class="w-full"></audio>
{:else}
  <div class="flex items-center gap-3">
    <button
      type="button"
      class="btn btn-icon"
      aria-label={playing ? 'Pause' : 'Play'}
      disabled={!ready}
      onclick={() => void player?.playPause()}
    >
      <Icon name={playing ? 'pause' : 'play'} />
    </button>
    <div class="min-w-0 flex-1" {@attach waveform}></div>
    <span class="text-meta text-fg-3 tabular-nums">{formatTime(time)} / {formatTime(duration)}</span>
    <a class="btn btn-ghost btn-icon" href={src} download={filename} aria-label="Download">
      <Icon name="download" />
    </a>
  </div>
{/if}
