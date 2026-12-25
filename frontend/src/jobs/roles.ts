/**
 * One role per ad: the platform's role fact when it names one, otherwise the title rules below.
 * The role filter, its counts and the role groups all read this, so they cannot disagree.
 */
import { l } from '../i18n.ts'
import { ROLE_NAMES, type Row } from './model.ts'
import { PROFILE_KEYS, PROFILES, profileOf, type Profile } from './scope.ts'

export const NO_ROLE = '__none__'

const EXTRA_ROLE_LABELS: Record<string, [string, string]> = {
  devops_cloud: ['Cloud & DevOps', 'Cloud & DevOps'],
  security: ['Cybersecurity', 'IT-säkerhet'],
  qa_test: ['QA & Testing', 'QA & Test'],
  embedded: ['Embedded & Hardware', 'Inbyggda system'],
  architecture: ['IT Architecture', 'IT-arkitektur'],
  ux_design: ['UX & Design', 'UX & Design'],
  it_management: ['IT Project & Product', 'IT-projekt & produkt'],
  it_support: ['IT Support & Ops', 'IT-support & drift'],
}

const ROLE_FALLBACK_RULES: [string, RegExp][] = [
  ['analytics_engineer', /analytics.?engineer/i],
  [
    'data_engineer',
    /data.?engineer|dataingenjör|data.?platform|dataplattform|\betl\b|data.?warehouse|\bdwh\b/i,
  ],
  ['data_scientist', /data.?scien|datavetare/i],
  [
    'ml_engineer',
    /machine.?learning|\bml.?(?:engineer|ops)|mlops|maskininlärning|deep.?learning|\bai\b|artificial intelligence|\bllm\b/i,
  ],
  ['bi_developer', /\bbi\b|business intelligence|power bi|rapportutvecklare/i],
  [
    'data_analyst',
    /data.?anal|webbanalytiker|produktanalytiker|bi[- ]?analytiker/i,
  ],
  ['frontend_developer', /front.?end|react|ux.?utvecklare|webbutvecklare/i],
  [
    'ux_design',
    /\bux\b|\bui\b|ux[- ]?designer|interaction.?designer|interaktionsdesigner|product.?designer|tjänstedesigner|service.?designer/i,
  ],
  [
    'security',
    /cyber.?security|it[- ]?säkerhet|informationssäkerhet|security.?engineer|soc[- ]?analyst|pentest|säkerhetsansvarig/i,
  ],
  [
    'devops_cloud',
    /\bdevops\b|\bsre\b|site reliability|cloud.?engineer|platform.?engineer|infrastruktur|systemadministratör|sysadmin|nätverkstekniker|network.?engineer|drifttekniker/i,
  ],
  [
    'qa_test',
    /\bqa\b|quality assurance|test.?engineer|testingenjör|testautomatiser|testledare|testare\b|verifiering|verification.?engineer/i,
  ],
  ['embedded', /\bembedded\b|inbyggda system|firmware|\bfpga\b|\bplc\b/i],
  [
    'architecture',
    /lösningsarkitekt|solution.?architect|enterprise.?architect|it[- ]?arkitekt|systemarkitekt|cloud.?architect/i,
  ],
  [
    'it_management',
    /projektledare|project.?manager|product.?owner|produktägare|scrum.?master|agile.?coach|systemförvaltare|applikationsförvaltare|engineering.?manager|it[- ]?chef|kravanalytiker|kravledare|systemanalytiker|systemutredare|affärskonsult|applikationskonsult|systemansvarig|it[- ]?strateg|it[- ]?samordnare|digitaliseringsledare|configuration.?manager|leveranskoordinator|business.?analyst/i,
  ],
  [
    'it_support',
    /supporttekniker|helpdesk|servicedesk|service.?desk|it[- ]?tekniker|datatekniker|it[- ]?support|teknisk support/i,
  ],
  [
    'systems_developer',
    /full.?stack|back.?end|\w*utvecklare\b|software (?:engineer|developer)|\bdeveloper\b|\bprogrammerare\b|systemutveckling|systemingenjör|systemdesigner|systems.?engineer|systemspecialist|mjukvaruingenjör|integratör/i,
  ],
]

export const ROLE_KEYS: string[] = [
  ...PROFILE_KEYS,
  ...Object.keys(EXTRA_ROLE_LABELS),
]

export function roleName(key: string): string {
  if (key === NO_ROLE) return l('Role not stated', 'Ej angiven roll')
  const names =
    PROFILES[key as Profile]?.names ?? EXTRA_ROLE_LABELS[key] ?? ROLE_NAMES[key]
  return names ? l(names[0], names[1]) : l('Not specified', 'Ej angivet')
}

/** The chosen roles of a `role=` value: known keys only, old role categories as their profile. */
export const rolesOf = (value: string): string[] => [
  ...new Set(
    value
      .split(',')
      .map((v) => v.trim())
      .map((v) =>
        v === NO_ROLE
          ? NO_ROLE
          : profileOf(v) || (v in EXTRA_ROLE_LABELS ? v : ''),
      )
      .filter(Boolean),
  ),
]

function findRole(row: Row): string {
  const raw = row.facts?.role
  if (raw && raw !== 'other') {
    const profile = profileOf(raw)
    if (profile) return profile
    if (EXTRA_ROLE_LABELS[raw] || ROLE_NAMES[raw]) return raw
  }
  for (const text of [row.ad.headline, row.ad.occupation ?? ''])
    for (const [key, pattern] of ROLE_FALLBACK_RULES)
      if (text && pattern.test(text)) return key
  return NO_ROLE
}

const known = new WeakMap<Row, string>()
export function roleKeyOf(row: Row): string {
  let key = known.get(row)
  if (!key) known.set(row, (key = findRole(row)))
  return key
}
