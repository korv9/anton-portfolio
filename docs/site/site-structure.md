# Site structure

The visual direction is in [design-system.md](design-system.md).

The site has three pages (`frontend/src/router.ts`):

| Route | Page | Code |
|---|---|---|
| `#start` (and its sections `#om-mig`, `#kontakt`, `#erfarenhet`, `#utbildning`) | Start page: identity, About, experience and education, the way on to the projects | `frontend/src/home/` |
| `#projects` | Projects: jobBricks | `frontend/src/projects/ProjectsHub.tsx` |
| `#jobbricks` | jobBricks: Overview, Map, Employers, Upcoming, ER & Pipeline, Profile (`#jobs` redirects here) | `frontend/src/jobs/` |

Any other address, old ones included, leads to `#start`.
The project names and one-line descriptions are in `frontend/src/projects/projectRegistry.ts`
(`PROJECT_GROUPS` sets the projects page).
