/**
 * Single site-identity module.
 *
 * Every project-specific value (name, repo, URLs, nav/footer links, sibling
 * cross-links, landing-page quick start) lives here so this whole docs-site/
 * directory stays a clone of the shared docs framework: a sibling project
 * edits ONLY this file, the data JSONs under `src/data/`, `docs/**`, and
 * `static/img/**`.
 *
 * Nothing here is client-only code (no browser APIs, no JSX) so it can be
 * imported by both `docusaurus.config.ts` (Node.js, build time) and React
 * components (browser, via `@site/site.config`).
 */

export type SiteLink = {label: string; to?: string; href?: string};
export type SiteLinkGroup = {title: string; items: SiteLink[]};

const githubRepo = 'https://github.com/attevon-llc/OpenSpeakers';

export const siteConfig = {
  title: 'OpenSpeakers',
  tagline:
    'Self-hosted text to speech and voice cloning with open models, on your own NVIDIA GPU',
  favicon: 'img/favicon.svg',
  logo: 'img/logo.svg',

  // GitHub Pages deployment target.
  organizationName: new URL(githubRepo).pathname.split('/')[1],
  projectName: 'OpenSpeakers',
  url: 'https://attevon-llc.github.io',
  baseUrl: '/OpenSpeakers/',

  githubRepo,
  editUrlBase: `${githubRepo}/tree/main/docs-site/`,

  license: 'AGPL-3.0-only',
  copyrightHolder: 'Attevon LLC',

  // Short labels above the landing-page title.
  heroBadges: ['AGPL-3.0', 'Self-hosted', 'OpenAI-compatible API'],

  // Optional walkthrough image under the tagline. Null hides it.
  heroDemo: null as {src: string; alt: string} | null,

  announcementBar: {
    id: 'no-auth-warning',
    content:
      'The web UI and <code>/api</code> have <b>no authentication</b>: never expose OpenSpeakers ' +
      'to the public internet. ' +
      '<a href="/OpenSpeakers/docs/operations/security">Read the security notes</a>.',
    backgroundColor: '#2a1a1a',
    textColor: '#f5b5b5',
  },

  // Landing-page quick start (rendered by src/components/QuickStart).
  quickStart: {
    intro:
      'On Linux with Docker and an NVIDIA GPU: clone, fetch the smallest set of models ' +
      '(about 1 GB) and start. The web UI is then on port 5200.',
    command:
      `git clone ${githubRepo}.git\n` +
      'cd OpenSpeakers\n' +
      'cp .env.example .env\n' +
      './scripts/download-models.sh --models kokoro,asr,scoring\n' +
      'docker compose build worker backend frontend worker-asr\n' +
      'docker compose up -d postgres redis backend \\\n' +
      '  frontend worker-kokoro worker-asr\n' +
      '# after downloading more models later: docker compose restart',
    guideLabel: 'Full installation guide',
    guidePath: '/docs/getting-started/build-from-source',
  },

  // The "How it works" section's closing link.
  howItWorksMore: {
    prefix: 'See how the services fit together in the',
    label: 'architecture overview',
    to: '/docs/architecture/overview',
  },

  navbar: {
    title: 'OpenSpeakers',
    items: [
      {to: '/docs/getting-started/introduction', position: 'left' as const, label: 'Docs'},
      {to: '/docs/models/overview', position: 'left' as const, label: 'Models'},
      {to: '/docs/api-reference/overview', position: 'left' as const, label: 'API'},
      {to: '/docs/architecture/overview', position: 'left' as const, label: 'Architecture'},
      {href: githubRepo, position: 'right' as const, label: 'GitHub'},
    ],
  },

  footerLinkGroups: [
    {
      title: 'Documentation',
      items: [
        {label: 'Getting Started', to: '/docs/getting-started/introduction'},
        {label: 'API Reference', to: '/docs/api-reference/overview'},
        {label: 'Configuration', to: '/docs/configuration/basic'},
        {label: 'Troubleshooting', to: '/docs/operations/troubleshooting'},
      ],
    },
    {
      title: 'Project',
      items: [
        {label: 'GitHub Issues', href: `${githubRepo}/issues`},
        {label: 'GitHub Repository', href: githubRepo},
        {label: 'Licence and credits', to: '/docs/about/license-and-credits'},
      ],
    },
    {
      title: 'Related projects',
      items: [
        {label: 'OpenTranscribe', href: 'https://github.com/attevon-llc/OpenTranscribe'},
        {label: 'OpenProcessor', href: 'https://github.com/davidamacey/OpenProcessor'},
      ],
    },
  ] satisfies SiteLinkGroup[],
};

export type SiteConfig = typeof siteConfig;
