/**
 * Transparent, explainable client-side CV matching engine (0–100%) against canonical job ads.
 * Weights:
 *   - Required skills overlap: 50 pts (or 60 pts over all skills when ad has no required/preferred split)
 *   - Preferred / other skills overlap: 20 pts (or 10 pts when no split)
 *   - Role profile match: 15 pts
 *   - Experience level fit: 10 pts
 *   - Location / work mode fit: 5 pts
 */
import { l } from '../i18n.ts'
import type { CvProfile } from './cvParser.ts'
import { expTone, workModeOf, type Row } from './model.ts'
import { inProfile } from './scope.ts'

export type CvMatchResult = {
  score: number
  matchedRequired: string[]
  matchedPreferred: string[]
  missingRequired: string[]
  reasons: string[]
}

const EXP_RANK: Record<string, number> = { junior: 0, mid: 1, senior: 2 }

export function scoreCvMatch(row: Row, cv: CvProfile): CvMatchResult {
  const cvSkillSet = new Set(cv.skills.map((s) => s.toLowerCase()))
  const hasSkill = (s: string) => cvSkillSet.has(s.toLowerCase())

  const allSkills = row.features ?? []
  const reqSkills = row.required ?? row.facts?.required ?? []
  const prefSkills = row.preferred ?? row.facts?.preferred ?? []
  const hasSplit = reqSkills.length > 0

  let matchedRequired: string[] = []
  let missingRequired: string[] = []
  let matchedPreferred: string[] = []
  let skillScore = 0
  const reasons: string[] = []

  if (hasSplit) {
    matchedRequired = reqSkills.filter(hasSkill)
    missingRequired = reqSkills.filter((s) => !hasSkill(s))
    const reqRatio = matchedRequired.length / reqSkills.length
    skillScore += reqRatio * 50

    const reqLower = new Set(reqSkills.map((s) => s.toLowerCase()))
    const prefPool =
      prefSkills.length > 0
        ? prefSkills
        : allSkills.filter((s) => !reqLower.has(s.toLowerCase()))
    matchedPreferred = prefPool.filter(hasSkill)
    if (prefPool.length > 0) {
      skillScore += (matchedPreferred.length / prefPool.length) * 20
    } else {
      // No preferred skills listed: redistribute 20 pts proportionally to required ratio
      skillScore += reqRatio * 20
    }
    reasons.push(
      l(
        `${matchedRequired.length}/${reqSkills.length} required skills matched`,
        `${matchedRequired.length}/${reqSkills.length} krav matchar`,
      ),
    )
  } else if (allSkills.length > 0) {
    matchedRequired = allSkills.filter(hasSkill)
    missingRequired = allSkills.filter((s) => !hasSkill(s))
    skillScore += (matchedRequired.length / allSkills.length) * 70
    reasons.push(
      l(
        `${matchedRequired.length}/${allSkills.length} listed technologies matched`,
        `${matchedRequired.length}/${allSkills.length} listade tekniker matchar`,
      ),
    )
  } else {
    skillScore += 35
  }

  // Role profile match (15 pts)
  let roleScore = 0
  if (cv.roles.length > 0 && row.facts?.role) {
    const roleHit = cv.roles.some((r) => inProfile(row.facts?.role, r))
    if (roleHit) {
      roleScore = 15
      reasons.push(
        l('Role profile matches your CV', 'Rollprofilen matchar ditt CV'),
      )
    }
  } else {
    roleScore = 8
  }

  // Experience level fit (10 pts)
  let expScore = 6
  const adTone = expTone(row.facts)
  if (cv.experience_level && adTone !== 'none') {
    const diff = Math.abs(
      (EXP_RANK[cv.experience_level] ?? 1) - (EXP_RANK[adTone] ?? 1),
    )
    if (diff === 0) {
      expScore = 10
      reasons.push(l('Seniority level matches', 'Erfarenhetsnivån matchar'))
    } else if (diff === 1) {
      expScore = 6
    } else {
      expScore = 1
    }
  }

  // Location & work mode fit (5 pts)
  let placeScore = 2
  const adMode = row.work_mode ?? workModeOf(row.facts, row.ad.workplace_model)
  const adPlace =
    `${row.ad.municipality ?? ''} ${row.ad.region ?? ''}`.toLowerCase()
  const locMatch = cv.preferred_locations.some((loc) =>
    adPlace.includes(loc.toLowerCase()),
  )
  if (
    adMode === 'remote' ||
    (cv.work_mode && adMode === cv.work_mode) ||
    locMatch
  ) {
    placeScore = 5
    if (adMode === 'remote') {
      reasons.push(l('Remote-friendly role', 'Distansvänlig roll'))
    } else if (locMatch) {
      reasons.push(l('Location matches your CV', 'Platsen matchar ditt CV'))
    }
  }

  const score = Math.max(
    0,
    Math.min(100, Math.round(skillScore + roleScore + expScore + placeScore)),
  )

  return {
    score,
    matchedRequired,
    matchedPreferred,
    missingRequired,
    reasons,
  }
}
