<script lang="ts">
  import { resolve } from '$app/paths';
  import { page } from '$app/state';
  import { NAV } from '#lib/navEntries.js';
  import AboutDialog from '../AboutDialog.svelte';
  import Icon from '../ui/Icon.svelte';

  const current = $derived(
    NAV.flatMap((g) => g.items).find((i) => page.url.pathname.startsWith(i.href))?.href ?? ''
  );

  let about = $state(false);
</script>

<!-- A wrapping row below 768px, a sidebar above it. -->
<nav
  class="flex flex-wrap gap-1 border-b border-line bg-surface-1 p-2 md:sticky md:top-0 md:h-dvh md:w-52 md:shrink-0 md:flex-col md:flex-nowrap md:gap-4 md:overflow-y-auto md:border-r md:border-b-0 md:p-3"
  aria-label="Main"
>
  <button
    type="button"
    class="flex min-h-11 w-full items-center gap-2 rounded-control px-2 text-left text-title font-semibold hover:bg-surface-2 md:min-h-8"
    aria-haspopup="dialog"
    title="About OpenSpeakers"
    onclick={() => (about = true)}
  >
    <img src="/logo.svg" alt="" class="size-6" />
    OpenSpeakers
  </button>
  {#each NAV as group (group.label)}
    <div class="contents md:block">
      <p class="mb-1 hidden px-2 text-caption font-medium text-fg-3 md:block">{group.label}</p>
      {#each group.items as item (item.href)}
        <a
          href={resolve(item.href)}
          aria-current={current === item.href ? 'page' : undefined}
          class="flex min-h-11 items-center gap-2.5 rounded-control px-2 py-1.5 text-body md:min-h-8 {current ===
          item.href
            ? 'bg-accent-soft text-accent-text'
            : 'text-fg-2 hover:bg-surface-2 hover:text-fg-1'}"
        >
          <Icon name={item.icon} />
          {item.label}
        </a>
      {/each}
    </div>
  {/each}
  <a
    href="/docs"
    target="_blank"
    rel="external noopener"
    class="flex min-h-11 items-center px-2 text-meta text-fg-3 md:mt-auto md:min-h-6"
  >
    API docs
  </a>
</nav>

{#if about}
  <AboutDialog onclose={() => (about = false)} />
{/if}
