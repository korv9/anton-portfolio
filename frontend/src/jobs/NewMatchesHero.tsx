/**
 * Overview (#jobs): static full-viewport map backdrop (#1a1512, muted seniority colors)
 * with clean, borderless editorial chapters. Each chapter runs one gentle auto-showcase lap
 * when scrolled into view, stops on the first item, and hands immediate control to any click.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { l } from '../i18n'
import type { Row } from './data'
import type { Tab } from './Filters'
import { buildGroups, MISSING_GROUP, type GroupDim } from './grouping'
import JobMapCanvas from './JobMapCanvas'
import type { Employers, Organisations } from './model'
import { openUniqueVacancies } from './newMatches'
import type { UserPreferences } from './preferences'
import { evaluateTechnicalFit } from './techMatch'
import './new-matches.css'

type Props = {
  rows: Row[]
  orgs: Organisations | null
  employers: Employers | null
  prefs: UserPreferences
  onPrefs: (next: UserPreferences) => void
  onOpenAd: (id: string) => void
  onViewMatches: (extra?: { skill?: string }) => void
  onOpenEmployer: (orgNumber: string) => void
  onTab: (tab: Tab) => void
}

const DOMAIN_INDUSTRIES: { key: string; en: string; sv: string }[] = [
  { key: 'K', en: 'Finance & insurance', sv: 'Finans och försäkring' },
  { key: 'Q', en: 'Health & social care', sv: 'Vård och omsorg' },
  { key: 'D', en: 'Energy & utilities', sv: 'El, gas och värme' },
  {
    key: 'O',
    en: 'Public administration & defence',
    sv: 'Offentlig förvaltning och försvar',
  },
  { key: 'C', en: 'Manufacturing & industry', sv: 'Tillverkning och industri' },
  {
    key: 'J',
    en: 'Information & communication',
    sv: 'Information och kommunikation',
  },
  { key: 'G', en: 'Retail & trade', sv: 'Handel' },
  { key: 'P', en: 'Education', sv: 'Utbildning' },
  { key: 'L', en: 'Real estate', sv: 'Fastighetsverksamhet' },
  { key: 'H', en: 'Transport & logistics', sv: 'Transport och magasinering' },
  { key: 'F', en: 'Construction', sv: 'Byggverksamhet' },
  { key: 'R', en: 'Arts & entertainment', sv: 'Kultur, nöje och fritid' },
]

export default function NewMatchesHero({
  rows,
  orgs,
  employers,
  prefs,
  onPrefs,
  onViewMatches,
  onTab,
}: Props) {
  const [selectedSkills, setSelectedSkills] = useState<string[]>([])
  const [activePreset, setActivePreset] = useState<string>('')
  const [activeIndustry, setActiveIndustry] = useState<string>('')
  const [groupBy, setGroupBy] = useState<GroupDim>('role')
  const [step5Line, setStep5Line] = useState(0)
  const [step6Line, setStep6Line] = useState(0)

  const step2Ref = useRef<HTMLElement | null>(null)
  const step3Ref = useRef<HTMLElement | null>(null)
  const step4Ref = useRef<HTMLElement | null>(null)
  const step5Ref = useRef<HTMLElement | null>(null)
  const step6Ref = useRef<HTMLElement | null>(null)

  const activeTimersRef = useRef<number[]>([])
  const doneStepsRef = useRef<Set<number>>(new Set())

  const clearTimers = useCallback(() => {
    for (const id of activeTimersRef.current) window.clearTimeout(id)
    activeTimersRef.current = []
  }, [])

  const scheduleLap = useCallback(
    (steps: [() => void, number][]) => {
      clearTimers()
      activeTimersRef.current = steps.map(([fn, delay]) =>
        window.setTimeout(fn, delay),
      )
    },
    [clearTimers],
  )

  const openInventory = useMemo(() => openUniqueVacancies(rows), [rows])

  const roleGroups = useMemo(
    () => buildGroups(openInventory, 'role', 'none', 'size', employers, orgs),
    [openInventory, employers, orgs],
  )

  const industryGroups = useMemo(
    () =>
      buildGroups(openInventory, 'industry', 'none', 'size', employers, orgs),
    [openInventory, employers, orgs],
  )

  const rolePresets = useMemo(() => {
    return roleGroups
      .filter((g) => g.key !== MISSING_GROUP)
      .map((g) => {
        const counts = new Map<string, number>()
        for (const r of g.rows) {
          for (const f of r.features ?? []) {
            counts.set(f, (counts.get(f) ?? 0) + 1)
          }
        }
        const skills = [...counts.entries()]
          .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
          .slice(0, 6)
          .map(([s]) => s)
        return { key: g.key, label: g.label, skills }
      })
      .filter((p) => p.skills.length > 0)
  }, [roleGroups])

  const availableDomains = useMemo(() => {
    const keys = new Set(industryGroups.map((g) => g.key))
    return DOMAIN_INDUSTRIES.filter((d) => keys.has(d.key))
  }, [industryGroups])

  // Map each open ad to its role & industry group keys so Overview matches Map 1-to-1.
  const roleKeyByAdId = useMemo(() => {
    const map = new Map<string, string>()
    for (const g of roleGroups) {
      for (const r of g.rows) map.set(r.ad.id, g.key)
    }
    return map
  }, [roleGroups])

  const industryKeyByAdId = useMemo(() => {
    const map = new Map<string, string>()
    for (const g of industryGroups) {
      for (const r of g.rows) map.set(r.ad.id, g.key)
    }
    return map
  }, [industryGroups])

  // Run one gentle auto-showcase lap per chapter when it enters view, returning to the first item.
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return
    const prefersReduced =
      typeof matchMedia !== 'undefined' &&
      matchMedia('(prefers-reduced-motion: reduce)').matches
    if (prefersReduced) return

    const targets: [number, HTMLElement | null][] = [
      [2, step2Ref.current],
      [3, step3Ref.current],
      [4, step4Ref.current],
      [5, step5Ref.current],
      [6, step6Ref.current],
    ]

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting || entry.intersectionRatio < 0.5) continue
          const step = Number(entry.target.getAttribute('data-step') ?? 0)
          if (!step || doneStepsRef.current.has(step)) continue
          doneStepsRef.current.add(step)

          if (step === 2) {
            setActivePreset('')
            setActiveIndustry('')
            setSelectedSkills([])
            setGroupBy('role')
            scheduleLap([
              [() => setGroupBy('seniority'), 1200],
              [() => setGroupBy('industry'), 3000],
              [() => setGroupBy('employer'), 4800],
              [() => setGroupBy('role'), 6600],
            ])
          } else if (step === 3 && rolePresets.length >= 2) {
            const sample = rolePresets.slice(0, 4)
            setActiveIndustry('')
            setGroupBy('role')
            setSelectedSkills([])
            setActivePreset(sample[0].key)
            const seq: [() => void, number][] = []
            sample.slice(1).forEach((p, idx) => {
              seq.push([() => setActivePreset(p.key), 1400 + idx * 1700])
            })
            seq.push([
              () => setActivePreset(sample[0].key),
              1400 + (sample.length - 1) * 1700,
            ])
            scheduleLap(seq)
          } else if (step === 4 && availableDomains.length >= 2) {
            const sample = availableDomains.slice(0, 4)
            setActivePreset('')
            setSelectedSkills([])
            setGroupBy('role')
            setActiveIndustry(sample[0].key)
            const seq: [() => void, number][] = []
            sample.slice(1).forEach((d, idx) => {
              seq.push([() => setActiveIndustry(d.key), 1400 + idx * 1700])
            })
            seq.push([
              () => setActiveIndustry(sample[0].key),
              1400 + (sample.length - 1) * 1700,
            ])
            scheduleLap(seq)
          } else if (step === 5) {
            setStep5Line(0)
            scheduleLap([
              [() => setStep5Line(1), 1400],
              [() => setStep5Line(2), 2800],
              [() => setStep5Line(0), 4200],
            ])
          } else if (step === 6) {
            setStep6Line(0)
            scheduleLap([
              [() => setStep6Line(1), 1400],
              [() => setStep6Line(2), 2800],
              [() => setStep6Line(0), 4200],
            ])
          }
        }
      },
      { threshold: [0.5] },
    )

    for (const [, el] of targets) {
      if (el) observer.observe(el)
    }
    return () => {
      observer.disconnect()
      clearTimers()
    }
  }, [rolePresets, availableDomains, scheduleLap, clearTimers])

  const chosenSet = useMemo(() => new Set(selectedSkills), [selectedSkills])

  const visibleInventory = useMemo(() => {
    let list = openInventory
    if (activePreset) {
      list = list.filter((r) => roleKeyByAdId.get(r.ad.id) === activePreset)
    }
    if (activeIndustry) {
      list = list.filter(
        (r) => industryKeyByAdId.get(r.ad.id) === activeIndustry,
      )
    }
    if (selectedSkills.length > 0) {
      list = list.filter(
        (r) => evaluateTechnicalFit(r, selectedSkills).eligible,
      )
    }
    return list
  }, [
    openInventory,
    activePreset,
    activeIndustry,
    roleKeyByAdId,
    industryKeyByAdId,
    selectedSkills,
  ])

  const visibleGroups = useMemo(
    () =>
      !activePreset &&
      !activeIndustry &&
      selectedSkills.length === 0 &&
      groupBy === 'role'
        ? roleGroups
        : buildGroups(
            visibleInventory,
            groupBy,
            'none',
            'size',
            employers,
            orgs,
          ),
    [
      activePreset,
      activeIndustry,
      selectedSkills.length,
      groupBy,
      roleGroups,
      visibleInventory,
      employers,
      orgs,
    ],
  )

  const selectedPreset = useMemo(
    () => rolePresets.find((p) => p.key === activePreset) ?? null,
    [rolePresets, activePreset],
  )

  const pickGroupBy = (dim: GroupDim) => {
    clearTimers()
    doneStepsRef.current.add(2)
    setActivePreset('')
    setActiveIndustry('')
    setSelectedSkills([])
    setGroupBy(dim)
  }

  const pickPreset = (key: string) => {
    clearTimers()
    doneStepsRef.current.add(3)
    setActiveIndustry('')
    if (activePreset === key) {
      setActivePreset('')
      setSelectedSkills([])
      onPrefs({ ...prefs, stack: [] })
      return
    }
    setActivePreset(key)
    setSelectedSkills([])
    onPrefs({ ...prefs, stack: [] })
  }

  const toggleSkill = (skill: string) => {
    clearTimers()
    doneStepsRef.current.add(3)
    const next = chosenSet.has(skill)
      ? selectedSkills.filter((s) => s !== skill)
      : [...selectedSkills, skill]
    setSelectedSkills(next)
    onPrefs({ ...prefs, stack: next })
  }

  const pickIndustry = (key: string) => {
    clearTimers()
    doneStepsRef.current.add(4)
    setActivePreset('')
    setSelectedSkills([])
    setActiveIndustry((cur) => (cur === key ? '' : key))
  }

  return (
    <>
      <div
        className="ov-backdrop-stage"
        data-plotted={visibleInventory.length}
        aria-label="Job map backdrop"
      >
        <JobMapCanvas
          groups={visibleGroups}
          chosenSet={chosenSet}
          hasPopup={false}
          onOpenCard={() => {}}
          onCloseCard={() => {}}
          onFocusGroup={() => {}}
          overviewMode
        />
      </div>

      <div className="ov-flow">
        {/* 1. Hero */}
        <section
          data-step="1"
          className="ov-step ov-step-hero"
          aria-labelledby="ov-step-1-heading"
        >
          <div className="ov-copy">
            <h1 id="ov-step-1-heading" className="ov-title">
              {l('The tech job market,', 'Techmarknaden,')}
              <br />
              {l('visually sorted.', 'visuellt sorterad.')}
            </h1>
            <p className="ov-lead">
              {l(
                'Apply before the ad is published.',
                'Sök innan annonsen ens publiceras.',
              )}
            </p>
            <p className="ov-body">
              {l(
                'Explore every open tech role in Sweden, follow employers by industry, and spot new contracts before the hiring wave starts.',
                'Utforska alla lediga techjobb i Sverige, följ arbetsgivare efter bransch och se nya kontrakt innan rekryteringen drar igång.',
              )}
            </p>
            <div className="ov-hero-actions">
              <button
                type="button"
                className="ov-hero-cta"
                onClick={() => onTab('')}
              >
                {l('Open the map →', 'Öppna kartan →')}
              </button>
            </div>
          </div>
        </section>

        {/* 2. The map — one sentence per grouping, looping one full lap */}
        <section
          ref={step2Ref}
          data-step="2"
          className="ov-step"
          aria-labelledby="ov-step-2-heading"
        >
          <div className="ov-copy">
            <h2 id="ov-step-2-heading" className="ov-heading">
              {l('Each card is an open role.', 'Varje kort är en ledig roll.')}
            </h2>
            <div className="ov-lines">
              <button
                type="button"
                aria-pressed={groupBy === 'role'}
                className={
                  groupBy === 'role' ? 'ov-line-btn is-active' : 'ov-line-btn'
                }
                onClick={() => pickGroupBy('role')}
              >
                {l('Select your ', 'Välj din ')}
                <span className="ov-kw">{l('role', 'roll')}</span>.
              </button>
              <button
                type="button"
                aria-pressed={groupBy === 'seniority'}
                className={
                  groupBy === 'seniority'
                    ? 'ov-line-btn is-active'
                    : 'ov-line-btn'
                }
                onClick={() => pickGroupBy('seniority')}
              >
                {l('Match your ', 'Matcha din ')}
                <span className="ov-kw">{l('seniority', 'senioritet')}</span>.
              </button>
              <button
                type="button"
                aria-pressed={groupBy === 'industry'}
                className={
                  groupBy === 'industry'
                    ? 'ov-line-btn is-active'
                    : 'ov-line-btn'
                }
                onClick={() => pickGroupBy('industry')}
              >
                {l(
                  'Put your domain knowledge to use in a specific ',
                  'Använd din domänkunskap inom rätt ',
                )}
                <span className="ov-kw">{l('industry', 'bransch')}</span>.
              </button>
              <button
                type="button"
                aria-pressed={groupBy === 'employer'}
                className={
                  groupBy === 'employer'
                    ? 'ov-line-btn is-active'
                    : 'ov-line-btn'
                }
                onClick={() => pickGroupBy('employer')}
              >
                {l('Or track ', 'Eller följ ')}
                <span className="ov-kw">{l('employers', 'arbetsgivare')}</span>
                {l(' directly.', ' direkt.')}
              </button>
            </div>
          </div>
        </section>

        {/* 3. Pick your stack / role preset */}
        <section
          ref={step3Ref}
          data-step="3"
          className="ov-step"
          aria-labelledby="ov-step-3-heading"
        >
          <div className="ov-copy">
            <h2 id="ov-step-3-heading" className="ov-heading">
              {l('Pick what you work with.', 'Välj vad du vill jobba med.')}
            </h2>
            <p className="ov-lead">
              {l(
                'Choose a role preset or individual technologies.',
                'Välj ett rollförval eller enskilda tekniker.',
              )}
            </p>
            <p className="ov-body">
              {l(
                'The map regroups around matching roles so you see where your skills are in demand right now.',
                'Kartan omgrupperar sig kring matchande roller så att du direkt ser var dina kunskaper efterfrågas.',
              )}
            </p>

            {rolePresets.length > 0 && (
              <div className="ov-role-help">
                <div className="ov-inline-controls ov-preset-list">
                  {rolePresets.map((p) => {
                    const isOpen = activePreset === p.key
                    return (
                      <button
                        key={p.key}
                        type="button"
                        aria-pressed={isOpen}
                        className={
                          isOpen ? 'ov-text-toggle is-active' : 'ov-text-toggle'
                        }
                        onClick={() => pickPreset(p.key)}
                      >
                        {p.label}
                      </button>
                    )
                  })}
                </div>
                {selectedPreset && (
                  <div className="ov-chips ov-chips-sub">
                    {selectedPreset.skills.map((skill) => {
                      const active = chosenSet.has(skill)
                      return (
                        <button
                          key={skill}
                          type="button"
                          aria-pressed={active}
                          className={active ? 'ov-chip is-selected' : 'ov-chip'}
                          onClick={() => toggleSkill(skill)}
                        >
                          {skill}
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>
            )}
          </div>
        </section>

        {/* 4. Domain knowledge — interactive industry lines */}
        <section
          ref={step4Ref}
          data-step="4"
          className="ov-step"
          aria-labelledby="ov-step-4-heading"
        >
          <div className="ov-copy">
            <h2 id="ov-step-4-heading" className="ov-heading">
              {l('Use your domain knowledge.', 'Använd din branschkunskap.')}
            </h2>
            <p className="ov-body">
              {l(
                'Find roles in the industries you already understand.',
                'Hitta roller i de branscher och yrkesområden du redan kan.',
              )}
            </p>
            {availableDomains.length > 0 && (
              <div className="ov-lines ov-domain-grid">
                {availableDomains.map((d) => {
                  const active = activeIndustry === d.key
                  return (
                    <button
                      key={d.key}
                      type="button"
                      aria-pressed={active}
                      className={
                        active ? 'ov-line-btn is-active' : 'ov-line-btn'
                      }
                      onClick={() => pickIndustry(d.key)}
                    >
                      <span className="ov-kw">{l(d.en, d.sv)}</span>
                    </button>
                  )
                })}
              </div>
            )}
          </div>
        </section>

        {/* 5. Employers & junior history */}
        <section
          ref={step5Ref}
          data-step="5"
          className="ov-step"
          aria-labelledby="ov-step-5-heading"
        >
          <div className="ov-copy">
            <h2 id="ov-step-5-heading" className="ov-heading">
              {l(
                'Know who’s behind the role.',
                'Se vem som står bakom rollen.',
              )}
            </h2>
            <div className="ov-lines">
              {(
                [
                  [
                    'See what the company actually does.',
                    'Se vad företaget faktiskt gör.',
                  ],
                  [
                    'Check which roles it has advertised before.',
                    'Kolla vilka roller det annonserat tidigare.',
                  ],
                  [
                    'Spot employers with a track record of hiring juniors.',
                    'Hitta arbetsgivare som tidigare annonserat juniorroller.',
                  ],
                ] as [string, string][]
              ).map(([en, sv], idx) => (
                <button
                  key={en}
                  type="button"
                  className={
                    step5Line === idx ? 'ov-line-btn is-active' : 'ov-line-btn'
                  }
                  onClick={() => {
                    clearTimers()
                    doneStepsRef.current.add(5)
                    setStep5Line(idx)
                  }}
                >
                  {l(en, sv)}
                </button>
              ))}
            </div>
          </div>
        </section>

        {/* 6. Upcoming contracts */}
        <section
          ref={step6Ref}
          data-step="6"
          className="ov-step"
          aria-labelledby="ov-step-6-heading"
        >
          <div className="ov-copy">
            <h2 id="ov-step-6-heading" className="ov-heading">
              {l(
                'Apply before the ad is published.',
                'Sök innan annonsen publiceras.',
              )}
            </h2>
            <div className="ov-lines">
              {(
                [
                  [
                    'View newly awarded public contracts.',
                    'Se nya tilldelade upphandlingar och kontrakt.',
                  ],
                  [
                    'See what the supplier agreed to deliver.',
                    'Se vad leverantören har åtagit sig att leverera.',
                  ],
                  [
                    'Check whether similar roles were advertised after earlier awards.',
                    'Kolla om liknande roller annonserades efter tidigare kontrakt.',
                  ],
                ] as [string, string][]
              ).map(([en, sv], idx) => (
                <button
                  key={en}
                  type="button"
                  className={
                    step6Line === idx ? 'ov-line-btn is-active' : 'ov-line-btn'
                  }
                  onClick={() => {
                    clearTimers()
                    doneStepsRef.current.add(6)
                    setStep6Line(idx)
                  }}
                >
                  {l(en, sv)}
                </button>
              ))}
            </div>
          </div>
        </section>

        {/* 7. Start */}
        <section
          data-step="7"
          className="ov-step ov-step-end"
          aria-labelledby="ov-step-7-heading"
        >
          <div className="ov-copy">
            <h2 id="ov-step-7-heading" className="ov-heading">
              {l('Where would you like to start?', 'Var vill du börja?')}
            </h2>
            <div className="ov-inline-controls">
              <button
                type="button"
                className="ov-text-toggle is-active"
                onClick={() => onViewMatches()}
              >
                {l('Explore open roles →', 'Utforska lediga roller →')}
              </button>
              <button
                type="button"
                className="ov-text-toggle"
                onClick={() => onTab('upcoming')}
              >
                {l('View upcoming contracts →', 'Se kommande kontrakt →')}
              </button>
            </div>
          </div>
        </section>
      </div>
    </>
  )
}
