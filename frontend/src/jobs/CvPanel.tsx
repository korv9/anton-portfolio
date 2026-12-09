/**
 * "My CV & Matching" panel in ProfileView:
 * - Client-side .pdf / .txt / .md upload or pasted CV text (raw PDFs never leave the browser)
 * - Deterministic skill/role/seniority/location extraction via taxonomy.ts
 * - Manual skill tag editor, explicit GDPR toggle for raw text, one-click CV deletion & account deletion
 */
import { useEffect, useState } from 'react'
import { l } from '../i18n'
import {
  EMPTY_CV_PROFILE,
  extractCvFileText,
  parseCvText,
  type CvExperienceLevel,
  type CvProfile,
  type CvWorkMode,
  type StoredCv,
} from './cvParser'
import type { AuthState } from './useAuth'

type Props = {
  auth: AuthState
  cv: StoredCv | null
  onSaveCv: (payload: {
    filename: string | null
    profile: CvProfile
    store_text: boolean
    extracted_text?: string
  }) => Promise<void>
  onDeleteCv: () => Promise<void>
  onAccountDeleted: () => void
}

export default function CvPanel({
  auth,
  cv,
  onSaveCv,
  onDeleteCv,
  onAccountDeleted,
}: Props) {
  const [rawText, setRawText] = useState('')
  const [filename, setFilename] = useState<string | null>(cv?.filename ?? null)
  const [profile, setProfile] = useState<CvProfile>(
    cv?.profile ?? EMPTY_CV_PROFILE,
  )
  const [storeText, setStoreText] = useState(Boolean(cv?.has_text))
  const [newSkill, setNewSkill] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [confirmDeleteAccount, setConfirmDeleteAccount] = useState(false)

  useEffect(() => {
    if (cv) {
      setProfile(cv.profile)
      setFilename(cv.filename)
      setStoreText(cv.has_text)
    }
  }, [cv])

  const handleFile = async (file: File | undefined) => {
    if (!file) return
    setBusy(true)
    setStatus('')
    try {
      const text = await extractCvFileText(file)
      if (!text.trim()) {
        setStatus(
          l(
            'Could not extract selectable text from this file (scanned image PDF?). Paste the text below instead.',
            'Kunde inte läsa text ur filen (skannad bild-PDF?). Klistra in texten nedan istället.',
          ),
        )
        return
      }
      setRawText(text.slice(0, 25_000))
      setFilename(file.name)
      const parsed = parseCvText(text)
      setProfile(parsed)
      setStatus(
        l(
          `Extracted ${parsed.skills.length} skills locally from ${file.name}. Review and save below.`,
          `Extraherade ${parsed.skills.length} tekniker lokalt ur ${file.name}. Granska och spara nedan.`,
        ),
      )
    } catch {
      setStatus(
        l(
          'Could not read the file. Try pasting your CV text below.',
          'Kunde inte läsa filen. Prova att klistra in din CV-text nedan.',
        ),
      )
    } finally {
      setBusy(false)
    }
  }

  const handleAnalyzeText = () => {
    if (!rawText.trim()) return
    const parsed = parseCvText(rawText)
    setProfile(parsed)
    setStatus(
      l(
        `Extracted ${parsed.skills.length} skills and ${parsed.roles.length} role profiles.`,
        `Extraherade ${parsed.skills.length} tekniker och ${parsed.roles.length} rollprofiler.`,
      ),
    )
  }

  const removeSkill = (skill: string) => {
    setProfile((p) => ({
      ...p,
      skills: p.skills.filter((s) => s !== skill),
    }))
  }

  const addSkill = () => {
    const clean = newSkill.trim()
    if (!clean || profile.skills.length >= 100) return
    if (!profile.skills.some((s) => s.toLowerCase() === clean.toLowerCase())) {
      setProfile((p) => ({ ...p, skills: [...p.skills, clean] }))
    }
    setNewSkill('')
  }

  const handleSave = async () => {
    setBusy(true)
    setStatus('')
    try {
      await onSaveCv({
        filename,
        profile,
        store_text: storeText,
        extracted_text: storeText ? rawText.slice(0, 25_000) : undefined,
      })
      setStatus(
        auth.user
          ? l(
              'CV profile saved to your account.',
              'CV-profilen sparades på ditt konto.',
            )
          : l(
              'CV profile saved locally in this browser.',
              'CV-profilen sparades lokalt i webbläsaren.',
            ),
      )
    } catch {
      setStatus(
        l('Could not save CV profile.', 'Kunde inte spara CV-profilen.'),
      )
    } finally {
      setBusy(false)
    }
  }

  const handleDeleteCv = async () => {
    setBusy(true)
    try {
      await onDeleteCv()
      setProfile(EMPTY_CV_PROFILE)
      setRawText('')
      setFilename(null)
      setStoreText(false)
      setStatus(l('CV deleted.', 'CV raderat.'))
    } finally {
      setBusy(false)
    }
  }

  const handleDeleteAccount = async () => {
    setBusy(true)
    try {
      const ok = await auth.deleteAccount()
      if (ok) {
        onAccountDeleted()
        setConfirmDeleteAccount(false)
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <section
      className="ja-card ja-cv-panel"
      aria-labelledby="ja-cv-panel-title"
    >
      <div className="ja-card-head">
        <h2 id="ja-cv-panel-title">
          {l('My CV & Matching', 'Mitt CV & Matchning')}
        </h2>
        {cv && (
          <span className="ja-muted">
            {cv.filename ? `${cv.filename} · ` : ''}
            {cv.has_text
              ? l('Profile + text stored', 'Profil + text sparad')
              : l(
                  'Only structured profile stored',
                  'Endast strukturerad profil sparad',
                )}
          </span>
        )}
      </div>

      <p className="ja-muted">
        {l(
          'Upload a .pdf, .txt or .md CV or paste the text below. Extraction runs locally in your browser using the same skill taxonomy as the job ads.',
          'Ladda upp en .pdf, .txt eller .md eller klistra in texten nedan. Extraktionen körs lokalt i webbläsaren med samma kompetenstaxonomi som annonserna.',
        )}
      </p>

      <div className="ja-cv-upload-row">
        <label className="btn-quiet ja-cv-file-btn">
          <input
            type="file"
            accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown"
            disabled={busy}
            onChange={(e) => void handleFile(e.target.files?.[0])}
          />
          {l(
            'Upload CV (.pdf / .txt / .md)',
            'Ladda upp CV (.pdf / .txt / .md)',
          )}
        </label>
        <button
          type="button"
          className="btn-quiet"
          disabled={busy || !rawText.trim()}
          onClick={handleAnalyzeText}
        >
          {l('Extract from pasted text', 'Extrahera från inklistrad text')}
        </button>
      </div>

      <textarea
        className="ja-cv-textarea"
        rows={4}
        placeholder={l(
          'Or paste CV text here…',
          'Eller klistra in din CV-text här…',
        )}
        value={rawText}
        onChange={(e) => setRawText(e.target.value)}
      />

      <div className="ja-cv-fields">
        <label className="ja-cv-field">
          <span className="ja-label">{l('Seniority', 'Erfarenhetsnivå')}</span>
          <select
            value={profile.experience_level}
            onChange={(e) =>
              setProfile((p) => ({
                ...p,
                experience_level: e.target.value as CvExperienceLevel,
              }))
            }
          >
            <option value="">{l('Not specified', 'Ej angiven')}</option>
            <option value="junior">Junior (0–2)</option>
            <option value="mid">{l('Mid (3–4)', 'Mellannivå (3–4)')}</option>
            <option value="senior">Senior (5+)</option>
          </select>
        </label>

        <label className="ja-cv-field">
          <span className="ja-label">{l('Work mode', 'Arbetsform')}</span>
          <select
            value={profile.work_mode}
            onChange={(e) =>
              setProfile((p) => ({
                ...p,
                work_mode: e.target.value as CvWorkMode,
              }))
            }
          >
            <option value="">{l('Any', 'Valfri')}</option>
            <option value="remote">{l('Remote', 'Distans')}</option>
            <option value="hybrid">Hybrid</option>
            <option value="onsite">{l('On-site', 'På plats')}</option>
          </select>
        </label>
      </div>

      <div className="ja-cv-skills-block">
        <span className="ja-label">
          {l('Extracted skills', 'Extraherade kompetenser')} (
          {profile.skills.length})
        </span>
        {profile.skills.length > 0 && (
          <ul className="ja-cv-skill-tags">
            {profile.skills.map((s) => (
              <li key={s} className="ja-cv-skill-tag">
                <span>{s}</span>
                <button
                  type="button"
                  aria-label={l(`Remove ${s}`, `Ta bort ${s}`)}
                  onClick={() => removeSkill(s)}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="ja-cv-add-skill">
          <input
            type="text"
            value={newSkill}
            placeholder={l('Add skill manually…', 'Lägg till teknik manuellt…')}
            onChange={(e) => setNewSkill(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault()
                addSkill()
              }
            }}
          />
          <button type="button" className="btn-quiet" onClick={addSkill}>
            {l('Add', 'Lägg till')}
          </button>
        </div>
      </div>

      <label className="ja-check ja-cv-gdpr">
        <input
          type="checkbox"
          checked={storeText}
          onChange={(e) => setStoreText(e.target.checked)}
        />{' '}
        {l(
          'Also store extracted raw CV text (optional; off by default — only the structured profile is saved)',
          'Spara även extraherad råtext från CV (valfritt; av som standard — endast strukturerad profil sparas)',
        )}
      </label>

      {status && (
        <p className="ja-muted" role="status">
          {status}
        </p>
      )}

      <div className="ja-cv-actions">
        <button
          type="button"
          className="btn"
          disabled={busy || profile.skills.length === 0}
          onClick={() => void handleSave()}
        >
          {l('Save CV profile', 'Spara CV-profil')}
        </button>
        {cv && (
          <button
            type="button"
            className="btn-quiet"
            disabled={busy}
            onClick={() => void handleDeleteCv()}
          >
            {l('Delete CV', 'Radera CV')}
          </button>
        )}
        {auth.user &&
          (!confirmDeleteAccount ? (
            <button
              type="button"
              className="btn-text ja-danger-link"
              disabled={busy}
              onClick={() => setConfirmDeleteAccount(true)}
            >
              {l('Delete account & all data', 'Radera konto & all data')}
            </button>
          ) : (
            <span className="ja-danger-confirm">
              <button
                type="button"
                className="btn-quiet ja-danger-link"
                disabled={busy}
                onClick={() => void handleDeleteAccount()}
              >
                {l('Confirm permanent deletion', 'Bekräfta permanent radering')}
              </button>
              <button
                type="button"
                className="btn-text"
                onClick={() => setConfirmDeleteAccount(false)}
              >
                {l('Cancel', 'Avbryt')}
              </button>
            </span>
          ))}
      </div>
    </section>
  )
}
