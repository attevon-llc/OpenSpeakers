<!-- Speed, pitch, language and the model's own parameters. -->
<script lang="ts">
  import { languageName } from '#lib/format.js';
  import type { ModelInfo } from '#lib/models.js';
  import { MODEL_PARAMS, type ParamValues } from '#lib/params.js';

  let {
    model,
    values = $bindable(),
    language = $bindable(),
    speed = $bindable(),
    pitch = $bindable(),
    format = $bindable(),
    seed = $bindable(),
  }: {
    model: ModelInfo;
    values: ParamValues;
    language: string;
    speed: number;
    pitch: number;
    format: 'wav' | 'mp3' | 'ogg';
    seed: string;
  } = $props();

  const languages = $derived(model.languages.length ? model.languages : ['en']);
</script>

<div class="space-y-3">
  <div class="grid grid-cols-2 gap-3">
    <label class="label">
      Language
      <select class="select mt-1" bind:value={language}>
        {#each languages as code (code)}
          <option value={code}>{languageName(code)}</option>
        {/each}
      </select>
    </label>
    <label class="label">
      Format
      <select class="select mt-1" bind:value={format}>
        <option value="wav">WAV</option>
        <option value="mp3">MP3</option>
        <option value="ogg">OGG</option>
      </select>
    </label>
  </div>
  {#if model.speed}
    <label class="label">
      Speed {speed.toFixed(1)}x
      <input class="w-full" type="range" min="0.5" max="2" step="0.1" bind:value={speed} />
    </label>
  {/if}
  {#if model.pitch}
    <label class="label">
      Pitch {pitch.toFixed(1)}
      <input class="w-full" type="range" min="-12" max="12" step="0.5" bind:value={pitch} />
    </label>
  {/if}
  {#each MODEL_PARAMS[model.id] ?? [] as p (p.key)}
    {#if p.kind === 'range'}
      <label class="label">
        {p.label}: {values[p.key]}
        <input
          class="w-full"
          type="range"
          min={p.min}
          max={p.max}
          step={p.step}
          value={values[p.key]}
          oninput={(e) => (values[p.key] = e.currentTarget.valueAsNumber)}
        />
        {#if p.hint}<span class="block text-caption text-fg-3">{p.hint}</span>{/if}
      </label>
    {:else if p.kind === 'text'}
      <label class="label">
        {p.label}
        <input
          class="input mt-1"
          maxlength={p.max}
          placeholder={p.placeholder}
          value={values[p.key]}
          oninput={(e) => (values[p.key] = e.currentTarget.value)}
        />
      </label>
    {:else if p.kind === 'toggle'}
      <label class="flex items-center gap-2 text-body">
        <input
          type="checkbox"
          checked={!!values[p.key]}
          onchange={(e) => (values[p.key] = e.currentTarget.checked)}
        />
        {p.label}
      </label>
    {:else}
      <label class="label">
        {p.label}
        <select
          class="select mt-1"
          value={values[p.key]}
          onchange={(e) => (values[p.key] = Number(e.currentTarget.value))}
        >
          {#each p.options as [v, name] (v)}
            <option value={v}>{name}</option>
          {/each}
        </select>
      </label>
    {/if}
  {/each}
  <label class="label">
    Seed
    <input class="input mt-1" inputmode="numeric" placeholder="Random" bind:value={seed} />
  </label>
</div>
