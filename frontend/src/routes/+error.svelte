<script lang="ts">
  import { resolve } from '$app/paths';
  import { page } from '$app/state';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
</script>

<PageShell title="{page.status} error">
  <PageHeader title="{page.status} error" />
  <EmptyState
    icon="triangle-alert"
    title={page.status === 404 ? 'Page not found' : 'Something went wrong'}
    description={page.error?.message}
  >
    {#snippet action()}
      <a href={resolve('/tts')} class="btn btn-primary">Go to Speech</a>
    {/snippet}
  </EmptyState>
</PageShell>
