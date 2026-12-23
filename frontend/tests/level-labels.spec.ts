/** The level of an ad: its colour, its label and the sentence that explains it. */
import assert from 'node:assert/strict'
import { test } from './test'
import { expLabel, levelWhy } from '../src/jobs/labels'
import { expTone, type Facts } from '../src/jobs/model'

const facts = (f: Partial<Facts>) => f as Facts

test('a placement or thesis is for students and never junior employment', () => {
  const f = facts({ opportunity: 'thesis', experience_level: 'junior' })
  assert.equal(expTone(f), 'student')
  assert.match(expLabel(f), /Thesis|Examensarbete/)
  assert.match(levelWhy(f)!, /student/i)
  assert.equal(
    expTone(facts({ opportunity: 'trainee', experience_level: 'junior' })),
    'junior',
  )
})

test('a level says what it rests on, and a missing level says so', () => {
  const ai = facts({ experience_level: 'mid', level_reason: 'ai' })
  assert.match(levelWhy(ai)!, /language model|språkmodell/)
  assert.match(
    levelWhy(facts({ ...ai, graduate: true }))!,
    /graduates|Nyexaminerade/,
  )
  assert.match(
    levelWhy(facts({ ...ai, graduate: true, graduate_quote: 'new grads' }))!,
    /new grads/,
  )
  assert.match(levelWhy(facts({}))!, /not say enough|inte tillräckligt/)
  // A release built before the reason existed explains nothing rather than guessing.
  assert.equal(levelWhy(facts({ experience_level: 'senior' })), null)
})
