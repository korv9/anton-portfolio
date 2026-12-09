/**
 * Generates frontend/src/jobs/taxonomy.ts from platform/seeds/technology_patterns.csv
 * so client-side CV parsing & matching uses the exact same canonical skill taxonomy
 * as the Python backend pipeline.
 */
import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

function parseCsvLine(line) {
  const fields = []
  let cur = ''
  let inQuotes = false
  for (let i = 0; i < line.length; i++) {
    const ch = line[i]
    if (inQuotes) {
      if (ch === '"' && line[i + 1] === '"') {
        cur += '"'
        i++
      } else if (ch === '"') {
        inQuotes = false
      } else {
        cur += ch
      }
    } else if (ch === '"') {
      inQuotes = true
    } else if (ch === ',') {
      fields.push(cur)
      cur = ''
    } else {
      cur += ch
    }
  }
  fields.push(cur)
  return fields
}

const csvPath = resolve('platform/seeds/technology_patterns.csv')
const outPath = resolve('frontend/src/jobs/taxonomy.ts')
const lines = readFileSync(csvPath, 'utf8')
  .split(/\r?\n/)
  .map((l) => l.trim())
  .filter(Boolean)

const entries = []
for (let i = 1; i < lines.length; i++) {
  const [skill, kind, pattern] = parseCsvLine(lines[i])
  if (!skill || !pattern) continue
  // Validate regex compiles in JS before emitting
  new RegExp(pattern, 'i')
  entries.push({ skill, kind, pattern })
}

const out = `/**
 * Auto-generated from platform/seeds/technology_patterns.csv via scripts/sync_taxonomy.mjs.
 * Do not edit skill rows by hand; re-run \`node scripts/sync_taxonomy.mjs\` when the seed changes.
 */
export type SkillPattern = {
  skill: string
  kind: string
  pattern: string
}

export const SKILL_TAXONOMY: readonly SkillPattern[] = ${JSON.stringify(entries, null, 2)} as const

/** Canonical role profile patterns aligned with platform/helpers/job_roles.py. */
export const ROLE_TAXONOMY: readonly { role: string; pattern: string }[] = [
  { role: 'analytics_engineer', pattern: 'analytics.?engineer' },
  {
    role: 'data_engineer',
    pattern:
      'data.?engineer|dataingenjör|data.?platform|dataplattform|\\\\betl\\\\b|data.?warehouse|\\\\bdwh\\\\b|data.?arkitekt|data.?architect',
  },
  { role: 'data_scientist', pattern: 'data.?scien\\\\w*|datavetare' },
  {
    role: 'ml_engineer',
    pattern:
      'machine.?learning|\\\\bml.?(?:engineer|ops)|mlops|maskininlärning|deep.?learning|djupinlärning|computer.?vision|\\\\bllm\\\\b|\\\\bgen[- ]?ai\\\\b',
  },
  {
    role: 'bi_developer',
    pattern: '\\\\bbi\\\\b|business intelligence|power bi|rapportutvecklare',
  },
  {
    role: 'data_analyst',
    pattern: 'data.?anal|\\\\w*analytiker\\\\b|\\\\banalyst\\\\b',
  },
  {
    role: 'frontend_developer',
    pattern: 'front.?end|react|ux.?utvecklare|webbutvecklare',
  },
  {
    role: 'systems_developer',
    pattern:
      'full.?stack|back.?end|systemutvecklare|mjukvaruutvecklare|software (?:engineer|developer)|\\\\bdeveloper\\\\b|\\\\bprogrammerare\\\\b',
  },
] as const
`

writeFileSync(outPath, out, 'utf8')
console.log(`Generated ${outPath} with ${entries.length} skills.`)
