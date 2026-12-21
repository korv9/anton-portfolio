/**
 * Pure technical-fit ranking engine: compares a visitor's skill profile against each role's
 * required skills, accepted alternatives ("Python or R"), preferred skills ("Azure is a plus"),
 * and contextual/incidental mentions ("Our wider team uses Python").
 *
 * Monotonicity invariant: adding a skill to the visitor's profile never removes an eligible job
 * and never lowers an individual job's match strength or score. Extra profile skills carry zero
 * penalty. Seniority and education stay separate from technical fit.
 */
import { l } from '../i18n.ts'
import type { FitClass, Row } from './model.ts'

export type TechTier = 'strong' | 'partial' | 'preferred' | 'outside'

export type EvidenceQuote = {
  skill: string
  kind: 'required' | 'alternative' | 'preferred' | 'contextual'
  snippet: string
}

export type TechEvaluation = {
  eligible: boolean
  tier: TechTier
  fitClass: FitClass
  score: number
  /** Count of covered requirement units (singles + alternative groups). */
  coveredRequired: number
  /** Total explicit requirement units; 0 means required-skill coverage is unknown. */
  totalRequired: number
  requiredCoverage: 'full' | 'partial' | 'none' | 'unknown'
  matchedRequired: string[]
  matchedAlternatives: { chosen: string; group: string[] }[]
  missingRequired: string[]
  matchedPreferred: string[]
  matchedMentioned: string[]
  contextualOnly: string[]
  explanation: string
  evidence: EvidenceQuote[]
}

const ALIASES: Record<string, string> = {
  js: 'JavaScript',
  javascript: 'JavaScript',
  ts: 'TypeScript',
  typescript: 'TypeScript',
  k8s: 'Kubernetes',
  kubernetes: 'Kubernetes',
  postgres: 'PostgreSQL',
  postgresql: 'PostgreSQL',
  'ms azure': 'Azure',
  'microsoft azure': 'Azure',
  azure: 'Azure',
  gcp: 'Google Cloud',
  'google cloud': 'Google Cloud',
  powerbi: 'Power BI',
  'power bi': 'Power BI',
  python: 'Python',
  sql: 'SQL',
  r: 'R',
  java: 'Java',
  react: 'React',
  scala: 'Scala',
  spark: 'Spark',
  pyspark: 'PySpark',
  dbt: 'dbt',
  docker: 'Docker',
  terraform: 'Terraform',
  aws: 'AWS',
  databricks: 'Databricks',
  snowflake: 'Snowflake',
  git: 'Git',
  linux: 'Linux',
  'c#': 'C#',
  '.net': '.NET',
  go: 'Go',
  golang: 'Go',
}

export function canonicalSkill(raw: string): string {
  const clean = raw.trim()
  if (!clean) return ''
  return ALIASES[clean.toLowerCase()] ?? clean
}

const KNOWN_SKILLS = [
  'Python',
  'SQL',
  'Azure',
  'Kubernetes',
  'K8s',
  'Java',
  'React',
  'TypeScript',
  'JavaScript',
  'PostgreSQL',
  'Postgres',
  'AWS',
  'Google Cloud',
  'GCP',
  'Docker',
  'Terraform',
  'Databricks',
  'Snowflake',
  'Power BI',
  'PySpark',
  'Spark',
  'dbt',
  'Scala',
  'Git',
  'Linux',
  'C#',
  '.NET',
  'Go',
  'R',
]

function escapeRe(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function findSkillsInClause(clause: string, extraVocab: string[]): string[] {
  const vocab = [...new Set([...KNOWN_SKILLS, ...extraVocab])]
  const found: string[] = []
  const seen = new Set<string>()
  for (const raw of vocab) {
    const pat = new RegExp(
      `(^|[^a-zA-Z0-9_+#])${escapeRe(raw)}($|[^a-zA-Z0-9_+#])`,
      'i',
    )
    if (pat.test(clause)) {
      const canon = canonicalSkill(raw)
      if (canon && !seen.has(canon.toLowerCase())) {
        seen.add(canon.toLowerCase())
        found.push(canon)
      }
    }
  }
  return found
}

const CONTEXTUAL_RE =
  /\b(?:wider team|other teams?|another team|broader org|company also uses|bredare team|andra team|övriga team|resten av bolaget)\b/i
const PREFERRED_RE =
  /\b(?:is a plus|a plus|nice to have|preferred|bonus|meriterande|ett plus|ser gärna|meritorious|advantage)\b/i
const REQUIRED_RE =
  /\b(?:required|must have|requirements?|krävs|krav|need(?:s)?|essential|mandatory)\b/i
const OR_PAIR_RE =
  /\b([A-Za-z0-9_+#.]+(?:\s+BI|\s+Cloud)?)\s+(?:or|eller|\/)\s+([A-Za-z0-9_+#.]+(?:\s+BI|\s+Cloud)?)\b/gi

type ParsedNeeds = {
  required: string[]
  alternatives: string[][]
  preferred: string[]
  contextual: string[]
  evidence: EvidenceQuote[]
}

/** Parses original ad wording (when available) + structured row facts into technical needs. */
export function parseTechnicalNeeds(
  row: Row,
  text?: string | null,
): ParsedNeeds {
  const extraVocab = [
    ...(row.features ?? []),
    ...(row.required ?? row.facts?.required ?? []),
    ...(row.preferred ?? row.facts?.preferred ?? []),
  ]
  const required = new Set<string>(
    (row.required ?? row.facts?.required ?? [])
      .map(canonicalSkill)
      .filter(Boolean),
  )
  const preferred = new Set<string>(
    (row.preferred ?? row.facts?.preferred ?? [])
      .map(canonicalSkill)
      .filter(Boolean),
  )
  const contextual = new Set<string>()
  const alternatives: string[][] = []
  const altKeys = new Set<string>()
  const evidence: EvidenceQuote[] = []

  const rawText = (text ?? row.brief ?? '').trim()
  if (rawText) {
    const sentences = rawText
      .split(/(?<=[.!?])\s+|\n+/)
      .map((s) => s.trim())
      .filter(Boolean)

    for (const sentence of sentences) {
      const skills = findSkillsInClause(sentence, extraVocab)
      if (!skills.length) continue
      const snippet =
        sentence.length > 140 ? sentence.slice(0, 137) + '…' : sentence

      if (CONTEXTUAL_RE.test(sentence)) {
        for (const s of skills) {
          contextual.add(s)
          evidence.push({ skill: s, kind: 'contextual', snippet })
        }
        continue
      }

      if (PREFERRED_RE.test(sentence) && !REQUIRED_RE.test(sentence)) {
        for (const s of skills) {
          preferred.add(s)
          evidence.push({ skill: s, kind: 'preferred', snippet })
        }
        continue
      }

      if (REQUIRED_RE.test(sentence)) {
        // Check for explicit "X or Y" / "X eller Y" alternative pairs first
        const inAlt = new Set<string>()
        OR_PAIR_RE.lastIndex = 0
        let m: RegExpExecArray | null
        while ((m = OR_PAIR_RE.exec(sentence)) !== null) {
          const a = findSkillsInClause(m[1], extraVocab)[0]
          const b = findSkillsInClause(m[2], extraVocab)[0]
          if (a && b && a !== b) {
            const group = [a, b]
            const key = [...group].sort().join('|')
            if (!altKeys.has(key)) {
              altKeys.add(key)
              alternatives.push(group)
              evidence.push({
                skill: `${a} / ${b}`,
                kind: 'alternative',
                snippet,
              })
            }
            inAlt.add(a)
            inAlt.add(b)
          }
        }
        for (const s of skills) {
          if (!inAlt.has(s)) {
            required.add(s)
            evidence.push({ skill: s, kind: 'required', snippet })
          }
        }
      }
    }
  }

  // Skills covered by an explicit alternative group ("Python or R") are evaluated as one
  // alternative unit and must not also be double-counted as standalone required skills.
  for (const g of alternatives) for (const s of g) required.delete(s)
  // Skills that are explicitly required or preferred are not merely contextual
  for (const s of required) contextual.delete(s)
  for (const g of alternatives) for (const s of g) contextual.delete(s)
  for (const s of preferred) contextual.delete(s)
  // Preferred skills already required stay in required
  for (const s of required) preferred.delete(s)

  return {
    required: [...required],
    alternatives,
    preferred: [...preferred],
    contextual: [...contextual],
    evidence,
  }
}

export function evaluateTechnicalFit(
  row: Row,
  stack: string[],
  text?: string | null,
): TechEvaluation {
  const mine = new Set(
    stack.map((s) => canonicalSkill(s).toLowerCase()).filter(Boolean),
  )
  const needs = parseTechnicalNeeds(row, text)
  const hasSkill = (s: string) => mine.has(canonicalSkill(s).toLowerCase())

  const matchedRequired = needs.required.filter(hasSkill)
  const missingSingles = needs.required.filter((s) => !hasSkill(s))
  const matchedAlternatives: { chosen: string; group: string[] }[] = []
  const missingAlts: string[] = []
  for (const group of needs.alternatives) {
    const hit = group.find(hasSkill)
    if (hit) matchedAlternatives.push({ chosen: hit, group })
    else missingAlts.push(group.join(l(' or ', ' eller ')))
  }

  const totalRequired = needs.required.length + needs.alternatives.length
  const coveredRequired = matchedRequired.length + matchedAlternatives.length
  const missingRequired = [...missingSingles, ...missingAlts]
  const matchedPreferred = needs.preferred.filter(hasSkill)

  const contextualSet = new Set(needs.contextual.map((s) => s.toLowerCase()))
  const knownStructured = new Set([
    ...needs.required.map((s) => s.toLowerCase()),
    ...needs.alternatives.flat().map((s) => s.toLowerCase()),
    ...needs.preferred.map((s) => s.toLowerCase()),
  ])
  const asked = (row.features ?? []).map(canonicalSkill).filter(Boolean)
  const matchedMentioned = asked.filter(
    (s) =>
      hasSkill(s) &&
      !knownStructured.has(s.toLowerCase()) &&
      !contextualSet.has(s.toLowerCase()),
  )
  const contextualOnly = needs.contextual.filter(hasSkill)

  const requiredCoverage: TechEvaluation['requiredCoverage'] =
    totalRequired === 0
      ? 'unknown'
      : coveredRequired === totalRequired
        ? 'full'
        : coveredRequired > 0
          ? 'partial'
          : 'none'

  const eligible =
    mine.size > 0 &&
    (coveredRequired > 0 ||
      matchedPreferred.length > 0 ||
      matchedMentioned.length > 0)

  let tier: TechTier = 'outside'
  if (eligible) {
    if (requiredCoverage === 'full') tier = 'strong'
    else if (totalRequired > 0 && coveredRequired > 0) tier = 'partial'
    else if (totalRequired === 0 && matchedPreferred.length > 0)
      tier = 'preferred'
    else if (totalRequired === 0 && matchedMentioned.length >= 2)
      tier = 'strong'
    else tier = 'partial'
  }

  const fitClass: FitClass =
    tier === 'strong'
      ? 'strong'
      : tier === 'partial'
        ? 'possible'
        : tier === 'preferred'
          ? 'stretch'
          : 'outside'

  // Monotonic score: extra profile skills never reduce score; covering requirements dominates.
  const reqRatio = totalRequired > 0 ? coveredRequired / totalRequired : 0
  const score = !eligible
    ? 0
    : Math.round(
        (requiredCoverage === 'full' ? 100 : 0) +
          reqRatio * 60 +
          coveredRequired * 12 +
          matchedPreferred.length * 6 +
          matchedMentioned.length * 4,
      )

  // Concise, honest human-readable explanation
  let explanation = ''
  if (!eligible) {
    if (contextualOnly.length > 0 && missingRequired.length > 0) {
      explanation = l(
        `Contextual ${contextualOnly[0]} mention only; ${missingRequired.slice(0, 2).join(', ')} required`,
        `Nämner bara ${contextualOnly[0]} i förbifarten; ${missingRequired.slice(0, 2).join(', ')} krävs`,
      )
    } else if (missingRequired.length > 0) {
      explanation = l(
        `Requires ${missingRequired.slice(0, 2).join(', ')}`,
        `Kräver ${missingRequired.slice(0, 2).join(', ')}`,
      )
    }
  } else if (requiredCoverage === 'full') {
    if (matchedAlternatives.length === 1 && matchedRequired.length === 0) {
      const alt = matchedAlternatives[0]
      explanation = l(
        `${alt.chosen} covers the ${alt.group.join(' or ')} requirement`,
        `${alt.chosen} täcker kravet på ${alt.group.join(' eller ')}`,
      )
    } else if (totalRequired === 2) {
      explanation = l(
        'You match both required technologies',
        'Du matchar båda teknikkraven',
      )
    } else if (totalRequired === 1) {
      const only = matchedRequired[0] ?? matchedAlternatives[0]?.chosen ?? ''
      explanation = l(
        `You match the required technology (${only})`,
        `Du matchar teknikkravet (${only})`,
      )
    } else {
      explanation = l(
        `You match all ${totalRequired} required technologies`,
        `Du matchar alla ${totalRequired} teknikkrav`,
      )
    }
  } else if (totalRequired > 0 && coveredRequired > 0) {
    const matchedList = [
      ...matchedRequired,
      ...matchedAlternatives.map((a) => a.chosen),
    ]
    explanation = l(
      `${matchedList.slice(0, 2).join(', ')} matches. ${missingRequired.slice(0, 2).join(', ')} is also required.`,
      `${matchedList.slice(0, 2).join(', ')} matchar. ${missingRequired.slice(0, 2).join(', ')} krävs också.`,
    )
  } else if (totalRequired === 0 && matchedPreferred.length > 0) {
    explanation = l(
      `${matchedPreferred.slice(0, 2).join(', ')} is preferred · Required skills not stated`,
      `${matchedPreferred.slice(0, 2).join(', ')} är meriterande · Teknikkrav ej angivna`,
    )
  } else {
    const names = [...matchedPreferred, ...matchedMentioned]
    explanation = l(
      `Matches ${names.slice(0, 3).join(', ')}`,
      `Matchar ${names.slice(0, 3).join(', ')}`,
    )
  }

  return {
    eligible,
    tier,
    fitClass,
    score,
    coveredRequired,
    totalRequired,
    requiredCoverage,
    matchedRequired,
    matchedAlternatives,
    missingRequired,
    matchedPreferred,
    matchedMentioned,
    contextualOnly,
    explanation,
    evidence: needs.evidence,
  }
}
