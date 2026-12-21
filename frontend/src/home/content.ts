/**
 * The short About and the featured Job Search section beside it. The current CV lives at
 * public/cv/Anton_Ernstsson_CV_final.pdf. Experience and education live in home/orbitContent.ts.
 */
type Bilingual = { sv: string; en: string }
const t = (sv: string, en: string): Bilingual => ({ sv, en })

/** About, in the first person: short, airy and direct. */
export const ABOUT: Bilingual[] = [
  t(
    'Jag gillar att ta en fråga, gräva i datan och bygga något som faktiskt går att använda. Nu söker jag en junior roll inom data engineering, mjukvaruutveckling eller tillämpad AI.',
    'I like taking a question, digging through the data and building something people can use. I’m currently looking for a junior role in data engineering, software development or applied AI.',
  ),
]

/** Featured project directly after About under Selected work. */
export const FEATURED_PROJECT = {
  eyebrow: t('Utvalt arbete', 'Selected work'),
  title: t('jobBricks', 'jobBricks'),
  paragraphs: [
    t(
      'Jobbsök och dataplattform för över 5 000 svenska IT-roller med årsredovisningar i iXBRL, DuckDB, dbt, roll- och teknikklassificering samt Cloudflare Workers och R2.',
      'Job search and data platform for over 5,000 Swedish IT roles built with Python, iXBRL annual reports, DuckDB, dbt, NLP role and skill classification, Cloudflare Workers and R2.',
    ),
  ],
  cta: t('Utforska jobBricks', 'Explore jobBricks'),
}
