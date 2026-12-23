<script lang="ts">
  import CardPlayer from './CardPlayer.svelte';
  import WaveSurfer from 'wavesurfer.js';
  import { formatTime } from '#lib/format.js';
  import Icon from './ui/Icon.svelte';

  let { src, autoplay = false }: { src: string; autoplay?: boolean } = $props();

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

  // wavesurfer seeks by pointer only; give the keyboard the same.
  function seek(e: KeyboardEvent) {
    const to = {
      ArrowLeft: time - 5,
      ArrowDown: time - 5,
      ArrowRight: time + 5,
      ArrowUp: time + 5,
      Home: 0,
      End: duration,
    }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    player?.setTime(Math.max(0, Math.min(duration, to)));
  }
</script>

{#if failed}
  <CardPlayer {src} label="audio" download />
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
    <div
      class="min-w-0 flex-1"
      role="slider"
      tabindex="0"
      aria-label="Playback position"
      aria-valuemin={0}
      aria-valuemax={Math.round(duration)}
      aria-valuenow={Math.round(time)}
      aria-valuetext="{formatTime(time)} of {formatTime(duration)}"
      onkeydown={seek}
      {@attach waveform}
    ></div>
    <span class="text-meta text-fg-3 tabular-nums">
      {formatTime(time)} / {formatTime(duration)}
    </span>
    <!-- The server's Content-Disposition names the file. -->
    <a class="btn btn-ghost btn-icon" href={src} rel="external" download aria-label="Download">
      <Icon name="download" />
    </a>
  </div>
{/if}
