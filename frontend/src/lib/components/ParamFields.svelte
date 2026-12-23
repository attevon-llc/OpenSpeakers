<!-- Speed, pitch, language, format and the settings the model's schema lists. -->
<script lang="ts">
  import { rangeFill } from '#lib/actions/rangeFill.js';
  import type { BuiltinVoice } from '#lib/api/voices.js';
  import { languageName } from '#lib/format.js';
  import type { ModelInfo } from '#lib/models.js';
  import { visibleParams, type ParamValues, type VoiceKind } from '#lib/params.js';
  import type { Format } from '#lib/prefs.js';
  import VoiceSelect from './VoiceSelect.svelte';

  let {
    model,
    builtin,
    kinds,
    values = $bindable(),
    language = $bindable(),
    speed = $bindable(),
    pitch = $bindable(),
    format = $bindable(),
    seed = $bindable(),
  }: {
    model: ModelInfo;
    builtin: BuiltinVoice[];
    /** Which kinds of voice are chosen; some settings only apply to one. */
    kinds: VoiceKind[];
    values: ParamValues;
    language: string;
    speed: number;
    pitch: number;
    format: Format;
    seed: string;
  } = $props();

  const id = $props.id();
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
      <input
        class="range"
        type="range"
        min="0.5"
        max="2"
        step="0.1"
        bind:value={speed}
        {@attach rangeFill(speed)}
      />
    </label>
  {/if}
  {#if model.pitch}
    <label class="label">
      Pitch {pitch.toFixed(1)}
      <input
        class="range"
        type="range"
        min="-12"
        max="12"
        step="0.5"
        bind:value={pitch}
        {@attach rangeFill(pitch)}
      />
    </label>
  {/if}
  {#each visibleParams(model.params, kinds) as p (p.key)}
    <div>
      {#if p.type === 'range'}
        <label class="label mb-0">
          {p.label}: {values[p.key]}
          <input
            class="range"
            type="range"
            min={p.min}
            max={p.max}
            step={p.step}
            value={values[p.key]}
            aria-describedby={p.hint ? `${id}-${p.key}` : undefined}
            oninput={(e) => (values[p.key] = e.currentTarget.valueAsNumber)}
            {@attach rangeFill(Number(values[p.key]))}
          />
        </label>
      {:else if p.type === 'text'}
        <label class="label mb-0">
          {p.label}
          <textarea
            class="input mt-1"
            rows="2"
            maxlength={p.max_length}
            placeholder={p.placeholder}
            value={String(values[p.key] ?? '')}
            aria-describedby={p.hint ? `${id}-${p.key}` : undefined}
            oninput={(e) => (values[p.key] = e.currentTarget.value)}></textarea>
        </label>
        {#if p.examples?.length}
          <select
            class="select mt-1"
            aria-label="Examples for {p.label}"
            value=""
            onchange={(e) => {
              values[p.key] = e.currentTarget.value;
              e.currentTarget.value = '';
            }}
          >
            <option value="" disabled>Use an example</option>
            {#each p.examples as example (example)}
              <option value={example}>{example}</option>
            {/each}
          </select>
        {/if}
      {:else if p.type === 'toggle'}
        <label class="flex items-center gap-2 text-body">
          <input
            type="checkbox"
            checked={!!values[p.key]}
            aria-describedby={p.hint ? `${id}-${p.key}` : undefined}
            onchange={(e) => (values[p.key] = e.currentTarget.checked)}
          />
          {p.label}
        </label>
      {:else}
        <label class="label mb-0" for="{id}-{p.key}-voice">{p.label}</label>
        <VoiceSelect
          id="{id}-{p.key}-voice"
          {builtin}
          none="No blend"
          bind:value={() => String(values[p.key] ?? ''), (v) => (values[p.key] = v)}
        />
      {/if}
      {#if p.hint}<p class="text-caption text-fg-3" id="{id}-{p.key}">{p.hint}</p>{/if}
    </div>
  {/each}
  {#if model.seed}
    <label class="label">
      Seed
      <input class="input mt-1" inputmode="numeric" placeholder="Random" bind:value={seed} />
    </label>
  {/if}
</div>
