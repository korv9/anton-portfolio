/** The projects page (#projects): the projects, each a card that opens it. */
import { l } from '../i18n'
import PageHead from '../ui/PageHead'
import { PROJECTS, PROJECT_GROUPS } from './projectRegistry'
import './hub.css'

export default function ProjectsHub() {
  const projects = PROJECT_GROUPS[0].ids.map((id) =>
    PROJECTS.find((p) => p.id === id)!,
  )
  return (
    <article className="hub-projects" id="projects">
      <PageHead title={l('Other projects', 'Övriga projekt')} />
      <nav
        className="hub-cards"
        aria-label={l('Other projects', 'Övriga projekt')}
      >
        {projects.map((p) => (
          <a key={p.id} className="hub-card" href={p.href}>
            <span className="hub-card-title">{l(p.title.en, p.title.sv)}</span>
            <span className="hub-card-line">
              {l(p.descriptor.en, p.descriptor.sv)}
            </span>
            <span className="hub-card-tech">{p.tech.join(' · ')}</span>
          </a>
        ))}
      </nav>
    </article>
  )
}
