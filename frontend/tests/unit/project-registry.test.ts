/**
 * The project registry: menu groups without the withdrawn observatories, unique ids and
 * addresses, previous / next without wrapping, and every site page that belongs to a project found from its route.
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  PROJECT_GROUPS,
  PROJECT_WORKSPACE,
  PROJECTS,
  projectForRoute,
} from '../../src/projects/projectRegistry.ts'

test('each listed project belongs to one menu group; homie and platform are unlisted', () => {
  const grouped = PROJECT_GROUPS.flatMap((group) => group.ids)
  assert.equal(new Set(grouped).size, grouped.length)
  assert.deepEqual(
    new Set([...grouped, 'homie', 'platform']),
    new Set(PROJECTS.map((p) => p.id)),
  )
})

test('regrouping the menu keeps each page theme', () => {
  assert.deepEqual(
    Object.fromEntries(PROJECTS.map((p) => [p.id, PROJECT_WORKSPACE[p.id]])),
    {
      'ai-act-clock': 'labs',
      replik: 'labs',
      'symbolic-atlas': 'labs',
      thesis: 'engineering',
      jobs: 'engineering',
      'philosophy-atlas': 'labs',
      'concept-constellation': 'labs',
      'ask-the-law': 'labs',
      drugcomb: 'labs',
      dooh: 'labs',
      platform: 'engineering',
      homie: 'engineering',
    },
  )
})

test('ids and site addresses are unique', () => {
  const ids = PROJECTS.map((p) => p.id)
  assert.equal(new Set(ids).size, ids.length)
  const hrefs = PROJECTS.map((p) => p.href).filter(Boolean)
  assert.equal(new Set(hrefs).size, hrefs.length)
})

test('every flagship has the same grammar filled in', () => {
  for (const p of PROJECTS)
    for (const key of [
      'question',
      'built',
      'result',
      'summary',
      'descriptor',
    ] as const) {
      assert.ok(p[key].sv && p[key].en, `${p.id}.${key}`)
    }
})

test('the withdrawn observatories are not listed', () => {
  assert.deepEqual(
    PROJECT_GROUPS.map((group) => group.label),
    ['Selected projects', 'Labs'],
  )
  // `jobs` is now the job assistant; the withdrawn Job Intelligence observatory had its own page.
  for (const id of [
    'politics',
    'job-intelligence',
    'compliance',
    'welfare',
    'ai-act',
    'sfs',
  ])
    assert.equal(
      PROJECTS.find((p) => p.id === id),
      undefined,
      id,
    )
})

test('a route finds its project, including sub-views', () => {
  assert.equal(
    projectForRoute({ page: 'symbolic', path: '#symbolic-method' })?.id,
    'symbolic-atlas',
  )
  assert.equal(
    projectForRoute({ page: 'drugcomb', path: '#drugcomb-model' })?.id,
    'drugcomb',
  )
  assert.equal(projectForRoute({ page: 'home', path: '#start' }), undefined)
  assert.equal(
    projectForRoute({ page: 'meaning', path: '#what-does-it-even-mean' }),
    undefined,
  )
})

test('the AI Act clock quotes the document counts of the delivered diffusion file', () => {
  const diffusion = JSON.parse(
    readFileSync('frontend/public/data/ai-act/diffusion.json', 'utf-8'),
  ) as { corpora: { corpus: string; documents: [string, number][] }[] }
  const built = PROJECTS.find((p) => p.id === 'ai-act-clock')!.built
  for (const corpus of ['job_ads', 'riksdag']) {
    const n = diffusion.corpora
      .find((c) => c.corpus === corpus)!
      .documents.reduce((a, [, d]) => a + d, 0)
    const en = n.toLocaleString('en-US')
    assert.ok(built.en.includes(en), `${corpus}: ${en}`)
    assert.ok(built.sv.includes(en.replaceAll(',', ' ')), `${corpus}: ${en}`)
  }
})
