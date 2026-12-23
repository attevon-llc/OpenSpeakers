# OpenSpeakers docs site

Docusaurus 3 site (npm only; Node version in `.nvmrc`), published to
<https://attevon-llc.github.io/OpenSpeakers/>.

```bash
cd docs-site
npm ci
npm start           # live-reloading dev server
npm run typecheck
npm run build       # fails on a broken link or anchor
```

It uses the same framework as the OpenProcessor docs site: project values are in `site.config.ts`,
`src/data/*.json`, `docs/**` and `static/img/**`.

CI (`.github/workflows/docs.yml`) runs the type check and build on every change under `docs-site/`
and deploys to GitHub Pages from `main`. `node_modules/`, `build/` and `.docusaurus/` are
gitignored.

Screenshots in `static/img/screenshots/` are copies from the repository's screenshot folder and
show version 0.2. Inspect every PNG for private names or paths before committing.
