/**
 * Approved About copy for the personal portfolio homepage.
 * Experience and education live in home/orbitContent.ts, verified against
 * public/cv/Anton_Ernstsson_CV_final.pdf.
 */
export type Bilingual = { sv: string; en: string }
const t = (sv: string, en: string): Bilingual => ({ sv, en })

export const ABOUT_PARAGRAPHS: Bilingual[] = [
  t(
    'Junior Data Engineer med fokus på AI.',
    'Junior Data Engineer with a focus on AI.',
  ),
  t(
    'Baserad i Stockholm. Öppen för nya möjligheter.',
    'Based in Stockholm. Open to work.',
  ),
  t(
    'Här samlar jag mina projekt och interaktiva demonstrationer.',
    'This site is a collection of my projects and interactive demos.',
  ),
]
