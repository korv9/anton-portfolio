# frontend

The React and TypeScript site, built with Vite and served by the Worker in `worker/`.

```bash
npm ci
npm run data:restore     # the active R2 releases into public/data
npm run dev              # http://127.0.0.1:5173
npm run build            # dist/
npm run verify:quick     # types, formatting, unit tests
```

## Where things are

| Path | What it holds |
| --- | --- |
| `src/router.ts` | Every address, the page it opens and the redirects from retired ones |
| `src/home/` | The home page: name intro over the debate backdrop, contact, about, experience, education |
| `src/projects/` | The projects page (`#projects`) and the project registry (names, menu entries) |
| `src/job-assistant/` | Job search (`#jobs`, [docs](../docs/products/jobs/job-assistant.md)) |
| `src/lawqa/` | Allegora (`#fraga-lagen`): the question, the streamed answer, sources, browser-side vector search |
| `src/charts/`, `src/report/`, `src/ui/` | Shared charts, the report frame and page parts |
| `src/site/` | Header, menu, CV viewer, error boundary |
| `src/tokens.css` | Design tokens ([design system](../docs/site/design-system.md)) |
| `public/data/` | Not in Git: a local copy of the active R2 releases, read by the dev server and the tests |
| `tests/` | Playwright specs and `tests/unit/` ([how to run them](tests/README.md)) |

Data paths resolve through `src/dataSource.ts`: production reads the active R2 releases, the
dev server and the tests read `public/data/` ([storage and serving](../docs/platform/storage-and-serving.md)).
