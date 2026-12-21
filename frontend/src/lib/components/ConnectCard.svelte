<!-- How an OpenAI-compatible app (Open WebUI, scripts) reaches this server. -->
<script lang="ts">
  import { apiBaseUrl, curlExample, openWebUiEnv } from '#lib/connect.js';
  import CopyBlock from './CopyBlock.svelte';

  // The UI proxies /v1; another host can also call the API port directly.
  const origin = window.location.origin;
</script>

<section class="surface space-y-3 p-4">
  <h2 class="text-title font-semibold">Connect an app</h2>
  <p class="text-body text-fg-2">
    Any client that speaks the OpenAI speech API can use this server, from this machine or another
    one on your network.
  </p>
  <CopyBlock label="Base URL" text={apiBaseUrl(origin)} />
  <CopyBlock label="Open WebUI environment" text={openWebUiEnv(origin)} />
  <CopyBlock label="Test with curl" text={curlExample(origin)} />
  <p class="text-meta text-fg-3">
    The API port listens on your network by default (API_BIND_ADDRESS). Set API_TOKEN to require a
    key; it protects /v1 only, so keep the server on a trusted network.
  </p>
</section>
