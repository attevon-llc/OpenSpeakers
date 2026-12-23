import type {SidebarsConfig} from '@docusaurus/plugin-content-docs';

const sidebars: SidebarsConfig = {
  docsSidebar: [
    {
      type: 'category',
      label: 'Getting Started',
      items: [
        'getting-started/introduction',
        'getting-started/requirements',
        'getting-started/install',
        'getting-started/build-from-source',
        'getting-started/download-models',
        'getting-started/first-speech',
        'getting-started/first-cloned-voice',
      ],
    },
    {
      type: 'category',
      label: 'Guides',
      items: [
        'guides/speech',
        'guides/batch',
        'guides/compare',
        'guides/change-voice',
        'guides/transcribe',
        'guides/voice-cloning',
        'guides/models-page',
        'guides/open-webui',
      ],
    },
    {
      type: 'category',
      label: 'Models',
      items: ['models/overview', 'models/adding-a-model'],
    },
    {
      type: 'category',
      label: 'Configuration',
      items: [
        'configuration/basic',
        'configuration/advanced',
        'configuration/compose-files',
        'configuration/gpus',
        'configuration/model-store',
      ],
    },
    {
      type: 'category',
      label: 'API Reference',
      items: ['api-reference/overview', 'api-reference/openai-compatible'],
    },
    {
      type: 'category',
      label: 'Architecture',
      items: ['architecture/overview', 'architecture/model-manager'],
    },
    {
      type: 'category',
      label: 'Operations',
      items: [
        'operations/commands',
        'operations/security',
        'operations/backup-restore',
        'operations/offline-install',
        'operations/upgrading',
        'operations/troubleshooting',
      ],
    },
    {
      type: 'category',
      label: 'Developer guide',
      items: ['developer-guide/setup', 'developer-guide/testing', 'developer-guide/releasing', 'developer-guide/contributing'],
    },
    {
      type: 'category',
      label: 'About',
      items: ['about/license-and-credits'],
    },
  ],
};

export default sidebars;
