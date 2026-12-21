<script lang="ts">
  import { goto } from '$app/navigation';
  import { page } from '$app/state';
  import { NAV } from '$lib/navEntries';
  import Icon from '../ui/Icon.svelte';

  const current = $derived(
    NAV.flatMap((g) => g.items).find((i) => page.url.pathname.startsWith(i.href))?.href ?? ''
  );
</script>

<!-- Below 768px the sidebar is a select. -->
<div class="border-b border-line bg-surface-1 p-2 md:hidden">
  <select
    class="select"
    aria-label="Page"
    value={current}
    onchange={(e) => void goto(e.currentTarget.value)}
  >
    {#each NAV as group (group.label)}
      <optgroup label={group.label}>
        {#each group.items as item (item.href)}
          <option value={item.href}>{item.label}</option>
        {/each}
      </optgroup>
    {/each}
  </select>
</div>

<nav
  class="sticky top-0 hidden h-dvh w-52 shrink-0 flex-col gap-4 overflow-y-auto border-r border-line bg-surface-1 p-3 md:flex"
  aria-label="Main"
>
  <a href="/tts" class="flex items-center gap-2 px-2 text-title font-semibold">
    <img src="/logo.svg" alt="" class="size-6" />
    OpenSpeakers
  </a>
  {#each NAV as group (group.label)}
    <div>
      <p class="mb-1 px-2 text-caption font-medium text-fg-3">{group.label}</p>
      {#each group.items as item (item.href)}
        <a
          href={item.href}
          aria-current={current === item.href ? 'page' : undefined}
          class="flex items-center gap-2.5 rounded-control px-2 py-1.5 text-body {current ===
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
  <a href="/docs" target="_blank" rel="noopener" class="mt-auto px-2 text-meta text-fg-3">
    API docs
  </a>
</nav>
