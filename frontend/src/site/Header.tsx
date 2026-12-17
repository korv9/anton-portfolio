/** Document titles from the project registry. */
import { l } from '../i18n'
import { type Route } from '../router'
import { projectForRoute } from '../projects/projectRegistry'

/** The page's own name for the document title, or null on the start page. */
export function pageTitle(route: Route): string | null {
  if (route.page === 'projects') return l('Projects', 'Projekt')
  if (route.page === 'platform') return 'Data Platform'
  const project = projectForRoute(route)
  return project ? l(project.title.en, project.title.sv) : null
}
