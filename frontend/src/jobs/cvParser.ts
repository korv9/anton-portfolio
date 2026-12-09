/**
 * Client-side CV text extraction (.txt, .md, and pure-TS FlateDecode/text-stream .pdf)
 * and deterministic structured profile extraction aligned with platform/seeds/technology_patterns.csv
 * (via taxonomy.ts) and platform/helpers/job_roles.py.
 */
import { ROLE_TAXONOMY, SKILL_TAXONOMY } from './taxonomy.ts'

export type CvExperienceLevel = '' | 'junior' | 'mid' | 'senior'
export type CvWorkMode = '' | 'remote' | 'hybrid' | 'onsite'

export type CvProfile = {
  skills: string[]
  roles: string[]
  experience_level: CvExperienceLevel
  preferred_locations: string[]
  work_mode: CvWorkMode
}

export type StoredCv = {
  filename: string | null
  profile: CvProfile
  has_text: boolean
  updated_at: string
}

export const EMPTY_CV_PROFILE: CvProfile = {
  skills: [],
  roles: [],
  experience_level: '',
  preferred_locations: [],
  work_mode: '',
}

const COMPILED_SKILLS = SKILL_TAXONOMY.map((s) => ({
  skill: s.skill,
  kind: s.kind,
  re: new RegExp(s.pattern, 'i'),
}))

const COMPILED_ROLES = ROLE_TAXONOMY.map((r) => ({
  role: r.role,
  re: new RegExp(r.pattern, 'i'),
}))

const SWEDISH_CITIES = [
  'Stockholm',
  'Göteborg',
  'Malmö',
  'Uppsala',
  'Linköping',
  'Lund',
  'Umeå',
  'Västerås',
  'Örebro',
  'Helsingborg',
  'Norrköping',
  'Jönköping',
  'Sundsvall',
  'Luleå',
  'Karlstad',
  'Solna',
  'Kista',
]

function detectExperienceLevel(text: string): CvExperienceLevel {
  const yearsMatches = [
    ...text.matchAll(
      /\b(\d{1,2})\s*\+?\s*(?:års?|years?'?|yrs)\b(?:\s+(?:av\s+|of\s+)?(?:erfarenhet|experience|arbete))?/gi,
    ),
  ]
  let maxYears = -1
  for (const m of yearsMatches) {
    const n = Number(m[1])
    if (n >= 0 && n <= 40 && n > maxYears) maxYears = n
  }
  if (maxYears >= 5) return 'senior'
  if (maxYears >= 3) return 'mid'
  if (maxYears >= 0) return 'junior'

  if (
    /\b(?:senior|lead|principal|staff|architect|arkitekt|tech lead)\b/i.test(
      text,
    )
  ) {
    return 'senior'
  }
  if (
    /\b(?:junior|graduate|trainee|nyexad|nyexaminerad|student|intern)\b/i.test(
      text,
    )
  ) {
    return 'junior'
  }
  return ''
}

function detectWorkMode(text: string): CvWorkMode {
  if (
    /\b(?:helt på distans|full(?:y)?[- ]?remote|remote[- ]only|100\s*%\s*remote)\b/i.test(
      text,
    )
  ) {
    return 'remote'
  }
  if (/\bhybrid\b/i.test(text)) return 'hybrid'
  if (/\b(?:on[- ]?site|på plats)\b/i.test(text)) return 'onsite'
  return ''
}

/** Deterministically extracts skills, role profiles, seniority, cities and work mode from CV text. */
export function parseCvText(rawText: string): CvProfile {
  const text = rawText.replace(/\r\n?/g, '\n').trim()
  if (!text) return { ...EMPTY_CV_PROFILE }

  const skills: string[] = []
  for (const entry of COMPILED_SKILLS) {
    if (entry.re.test(text)) skills.push(entry.skill)
  }

  const roles: string[] = []
  for (const entry of COMPILED_ROLES) {
    if (entry.re.test(text)) roles.push(entry.role)
  }

  const preferred_locations: string[] = []
  for (const city of SWEDISH_CITIES) {
    if (new RegExp(`\\b${city}\\b`, 'i').test(text)) {
      preferred_locations.push(city)
    }
  }

  return {
    skills: skills.slice(0, 100),
    roles: roles.slice(0, 10),
    experience_level: detectExperienceLevel(text),
    preferred_locations: preferred_locations.slice(0, 20),
    work_mode: detectWorkMode(text),
  }
}

function unescapePdfLiteral(str: string): string {
  return str
    .replace(/\\n/g, '\n')
    .replace(/\\r/g, '\r')
    .replace(/\\t/g, '\t')
    .replace(/\\\(/g, '(')
    .replace(/\\\)/g, ')')
    .replace(/\\\\/g, '\\')
    .replace(/\\([0-7]{1,3})/g, (_, oct) =>
      String.fromCharCode(parseInt(oct, 8)),
    )
}

function decodePdfHex(hexStr: string): string {
  const clean = hexStr.replace(/\s+/g, '')
  if (clean.length < 2) return ''
  // UTF-16BE BOM (FEFF)
  if (clean.toUpperCase().startsWith('FEFF') && clean.length >= 8) {
    let out = ''
    for (let i = 4; i + 3 < clean.length; i += 4) {
      out += String.fromCharCode(parseInt(clean.slice(i, i + 4), 16))
    }
    return out
  }
  let out = ''
  for (let i = 0; i + 1 < clean.length; i += 2) {
    const code = parseInt(clean.slice(i, i + 2), 16)
    if (code >= 32 || code === 10 || code === 9)
      out += String.fromCharCode(code)
  }
  return out
}

function extractTextFromPdfStream(streamText: string): string {
  const chunks: string[] = []
  const btBlocks = streamText.match(/BT[\s\S]*?ET/g) ?? [streamText]
  for (const block of btBlocks) {
    // Match (...) Tj or [(...) -10 (...)] TJ and <hex> Tj
    const matches = block.matchAll(/\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]+>/g)
    for (const m of matches) {
      const tok = m[0]
      if (tok.startsWith('(')) {
        chunks.push(unescapePdfLiteral(tok.slice(1, -1)))
      } else if (tok.startsWith('<')) {
        chunks.push(decodePdfHex(tok.slice(1, -1)))
      }
    }
    chunks.push('\n')
  }
  return chunks.join(' ')
}

async function inflateBytes(
  compressed: Uint8Array,
): Promise<Uint8Array | null> {
  if (typeof DecompressionStream === 'undefined') return null
  for (const fmt of ['deflate', 'deflate-raw'] as const) {
    try {
      const ds = new DecompressionStream(fmt)
      const writer = ds.writable.getWriter()
      await writer.write(compressed as BufferSource)
      await writer.close()
      const buf = await new Response(ds.readable).arrayBuffer()
      return new Uint8Array(buf)
    } catch {
      // Try alternate deflate framing
    }
  }
  return null
}

/**
 * Lightweight, zero-dependency, CSP-safe client-side PDF text extractor.
 * Supports plain text streams and FlateDecode compressed streams via DecompressionStream.
 */
export async function extractPdfText(bytes: Uint8Array): Promise<string> {
  const latin1 = new TextDecoder('latin1').decode(bytes)
  const parts: string[] = []
  const streamRe = /stream\r?\n([\s\S]*?)\r?\nendstream/g
  let m: RegExpExecArray | null
  while ((m = streamRe.exec(latin1)) !== null) {
    const startIdx = m.index + m[0].indexOf('\n') + 1
    const endIdx = m.index + m[0].lastIndexOf('endstream')
    let slice = bytes.subarray(startIdx, endIdx)
    // Trim trailing CR/LF before endstream
    while (
      slice.length > 0 &&
      (slice[slice.length - 1] === 10 || slice[slice.length - 1] === 13)
    ) {
      slice = slice.subarray(0, slice.length - 1)
    }
    const headerBefore = latin1.slice(Math.max(0, m.index - 220), m.index)
    let textStream = ''
    if (/\/FlateDecode\b/.test(headerBefore)) {
      const inflated = await inflateBytes(slice)
      if (inflated) {
        textStream = new TextDecoder('latin1').decode(inflated)
      }
    } else if (!/\/DCTDecode|\/JPXDecode|\/CCITTFaxDecode/.test(headerBefore)) {
      textStream = new TextDecoder('latin1').decode(slice)
    }
    if (
      textStream &&
      (textStream.includes('Tj') || textStream.includes('TJ'))
    ) {
      parts.push(extractTextFromPdfStream(textStream))
    }
  }
  return parts
    .join('\n')
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

/** Reads a .txt, .md, or .pdf file locally in the browser without uploading raw PDFs to the server. */
export async function extractCvFileText(file: File): Promise<string> {
  const name = file.name.toLowerCase()
  if (name.endsWith('.pdf') || file.type === 'application/pdf') {
    const bytes = new Uint8Array(await file.arrayBuffer())
    return extractPdfText(bytes)
  }
  return file.text()
}

const LOCAL_CV_KEY = 'jobbricks-cv-profile'

export function readLocalCv(): StoredCv | null {
  try {
    const raw = localStorage.getItem(LOCAL_CV_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<StoredCv>
    if (!parsed?.profile || !Array.isArray(parsed.profile.skills)) return null
    return {
      filename: typeof parsed.filename === 'string' ? parsed.filename : null,
      profile: {
        skills: parsed.profile.skills,
        roles: Array.isArray(parsed.profile.roles) ? parsed.profile.roles : [],
        experience_level: parsed.profile.experience_level ?? '',
        preferred_locations: Array.isArray(parsed.profile.preferred_locations)
          ? parsed.profile.preferred_locations
          : [],
        work_mode: parsed.profile.work_mode ?? '',
      },
      has_text: Boolean(parsed.has_text),
      updated_at:
        typeof parsed.updated_at === 'string'
          ? parsed.updated_at
          : new Date().toISOString(),
    }
  } catch {
    return null
  }
}

export function writeLocalCv(cv: StoredCv | null) {
  try {
    if (cv) localStorage.setItem(LOCAL_CV_KEY, JSON.stringify(cv))
    else localStorage.removeItem(LOCAL_CV_KEY)
  } catch {
    /* storage blocked */
  }
}
