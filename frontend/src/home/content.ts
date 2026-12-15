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
      'En daglig datapipeline som samlar svenska techannonser, Bolagsverket-ekonomi och vunna EU-upphandlingar i en interaktiv karta med CV-matchning.',
      'A daily data pipeline bringing together Swedish tech job ads, Bolagsverket financials and won EU public tenders in an interactive brick map with CV matching.',
    ),
  ],
  cta: t('Utforska jobBricks', 'Explore jobBricks'),
}
