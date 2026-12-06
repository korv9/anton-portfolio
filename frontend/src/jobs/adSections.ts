/**
 * Pure lossless parser that structures raw Swedish and English job-ad text into clear thematic
 * sections (Description, Responsibilities, Requirements, Nice to have, Offer & practical).
 *
 * Lossless invariant: only exact, anchored canonical section headings are consumed as headers;
 * prose sentences, key-value lines (e.g. "Startdatum: Omgående"), and unknown headings are
 * always preserved verbatim so no information from the ad is ever dropped.
 */
import { l } from '../i18n.ts'

export type AdSectionKey =
  'overview' | 'tasks' | 'requirements' | 'meritorious' | 'practical'

export type AdBlock =
  { kind: 'p'; text: string } | { kind: 'ul'; items: string[] }

export type AdSection = {
  key: AdSectionKey
  title: string
  blocks: AdBlock[]
}

/** Exact, anchored canonical section headings (never matches prose sentences). */
const HEADING_RULES: [AdSectionKey, RegExp][] = [
  [
    'meritorious',
    /^(?:meriterande(?:\s+(?:erfarenhet(?:er)?|kompetens(?:er)?|kunskaper|kvalifikationer))?|det är meriterande(?:\s+om)?|även meriterande|extra meriterande|meriter|meritorious|nice to have|bonus|preferred(?:\s+qualifications)?|good to have|plus if|it'?s a plus)$/i,
  ],
  [
    'requirements',
    /^(?:krav|kvalifikationer|krav och kvalifikationer|kravprofil|kompetenser(?:\s+och\s+erfarenhet(?:er)?)?|erfarenhet(?:er)?\s+och\s+kompetens(?:er)?|utbildning och erfarenhet|din profil|vem är du|vem vi söker|vi söker dig(?:\s+som)?|det här är du|vad du tar med(?:\s+dig)?|vad vi söker|requirements|qualifications|required qualifications|who you are|your profile|what you bring|must have|skills(?:\s+and\s+experience)?|about you|your background)$/i,
  ],
  [
    'tasks',
    /^(?:arbetsuppgifter|dina arbetsuppgifter|huvudsakliga arbetsuppgifter|vad du kommer(?:\s+att)?\s+göra|i rollen(?:\s+kommer du)?|ditt uppdrag|uppdraget|rollen innebär|om uppdraget|responsibilities|key responsibilities|what you(?:'ll| will) do|your role|the role entails|tasks|day to day|your mission)$/i,
  ],
  [
    'practical',
    /^(?:vi erbjuder|vad vi erbjuder|erbjudande|förmåner|ansökan|så ansöker du|övrigt|praktiskt|praktisk information|om företaget|om oss|what we offer|we offer|benefits|application|how to apply|practical(?:\s+information)?|about us|about the company)$/i,
  ],
  [
    'overview',
    /^(?:om rollen|om tjänsten|beskrivning|bakgrund|introduktion|sammanfattning|about the role|description|overview|introduction|summary|the position|the role)$/i,
  ],
]

/** Key-value practical lines routed to 'practical' while keeping the entire line verbatim. */
const PRACTICAL_KV_RE =
  /^(?:startdatum|omfattning|anställningsform|placeringsort|placering|lön|kontakt(?:person)?|sista ansökningsdag|villkor|start date|location|employment type|salary|contact)\s*:/i

const BULLET_RE = /^\s*(?:[•·●▪◦‣–—*-]|\d+[.)])\s+(.*)$/

function matchHeading(
  line: string,
): { key: AdSectionKey; keepLine: string | null } | null {
  const trimmed = line.trim().replace(/^#+\s*/, '')
  if (!trimmed) return null

  // 1. Key-value practical facts: switch to 'practical' AND keep the full line verbatim
  if (PRACTICAL_KV_RE.test(trimmed)) {
    return { key: 'practical', keepLine: trimmed }
  }

  // 2. Inline colon heading where the prefix is an exact canonical heading (e.g. "Kompetenser och erfarenheter: Python...")
  const colonIdx = trimmed.indexOf(':')
  if (colonIdx > 0 && colonIdx <= 48) {
    const head = trimmed.slice(0, colonIdx).trim()
    const rest = trimmed.slice(colonIdx + 1).trim()
    for (const [key, re] of HEADING_RULES) {
      if (re.test(head)) return { key, keepLine: rest || null }
    }
  }

  // 3. Standalone heading line — never match sentences ending with a period
  if (trimmed.endsWith('.')) return null
  const clean = trimmed.replace(/[:：!?]+$/, '').trim()
  if (!clean || clean.length > 56) return null
  for (const [key, re] of HEADING_RULES) {
    if (re.test(clean)) return { key, keepLine: null }
  }
  return null
}

function toBlocks(lines: string[]): AdBlock[] {
  const blocks: AdBlock[] = []
  let para: string[] = []
  let bullets: string[] = []

  const flushPara = () => {
    if (para.length) {
      blocks.push({ kind: 'p', text: para.join(' ').trim() })
      para = []
    }
  }
  const flushBullets = () => {
    if (bullets.length) {
      blocks.push({ kind: 'ul', items: bullets })
      bullets = []
    }
  }

  for (const raw of lines) {
    const line = raw.trim()
    if (!line) {
      flushPara()
      flushBullets()
      continue
    }
    const bm = line.match(BULLET_RE)
    if (bm && bm[1].trim()) {
      flushPara()
      bullets.push(bm[1].trim())
    } else {
      flushBullets()
      para.push(line)
    }
  }
  flushPara()
  flushBullets()
  return blocks
}

const SECTION_ORDER: AdSectionKey[] = [
  'overview',
  'tasks',
  'requirements',
  'meritorious',
  'practical',
]

function sectionTitle(key: AdSectionKey): string {
  switch (key) {
    case 'overview':
      return l('Description', 'Beskrivning')
    case 'tasks':
      return l('Responsibilities', 'Arbetsuppgifter')
    case 'requirements':
      return l('Requirements', 'Krav')
    case 'meritorious':
      return l('Nice to have', 'Meriterande')
    case 'practical':
      return l('Offer & practical', 'Erbjudande & praktiskt')
  }
}

/** Splits raw job-ad text into ordered, structured sections with zero dropped content. */
export function parseAdSections(text: string): AdSection[] {
  const normalized = text.replace(/\r\n?/g, '\n').trim()
  if (!normalized) return []

  const buckets = new Map<AdSectionKey, string[]>()
  let current: AdSectionKey = 'overview'

  for (const rawLine of normalized.split('\n')) {
    const trimmed = rawLine.trim()
    const heading = matchHeading(trimmed)
    if (heading) {
      current = heading.key
      const list = buckets.get(current) ?? []
      if (list.length) list.push('')
      if (heading.keepLine) list.push(heading.keepLine)
      buckets.set(current, list)
      continue
    }
    const list = buckets.get(current) ?? []
    list.push(rawLine)
    buckets.set(current, list)
  }

  const out: AdSection[] = []
  for (const key of SECTION_ORDER) {
    const lines = buckets.get(key)
    if (!lines) continue
    const blocks = toBlocks(lines)
    if (blocks.length) {
      out.push({ key, title: sectionTitle(key), blocks })
    }
  }
  return out
}
