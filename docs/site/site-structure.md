# Site structure

The visual direction is in [design-system.md](design-system.md).

The site has four pages (`frontend/src/router.ts`):

| Route | Page | Code |
|---|---|---|
| `#start` (and its sections `#om-mig`, `#kontakt`, `#erfarenhet`, `#utbildning`) | Start page: identity, About, experience and education, the way on to the projects | `frontend/src/home/` |
| `#projects` | Projects: Job search and Allegora | `frontend/src/projects/ProjectsHub.tsx` |
| `#jobs` | Job search | `frontend/src/job-assistant/` |
| `#fraga-lagen` | Allegora | `frontend/src/lawqa/` |

Any other address, old ones included, leads to `#start` (`#lagboken` leads to `#fraga-lagen`).
The project names and one-line descriptions are in `frontend/src/projects/projectRegistry.ts`
(`PROJECT_GROUPS` sets the projects page); the rail beside a project page
(`frontend/src/site/ProjectRail.tsx`) lists Overview and the two projects. On `#start`,
`DebateBackdrop` (`frontend/src/home/DebateBackdrop.tsx`) reads `politics/parliament/backdrop.json`,
published in the static `home` delivery group.
