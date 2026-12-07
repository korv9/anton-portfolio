/**
 * The short About and the featured Job Search section beside it. The current CV lives at
 * public/cv/Anton_Ernstsson_CV_final.pdf. Experience and education live in home/orbitContent.ts.
 */
type Bilingual = { sv: string; en: string }
const t = (sv: string, en: string): Bilingual => ({ sv, en })

/** About, in the first person: who I am, one concrete example, and the roles I am looking for. */
export const ABOUT: Bilingual[] = [
  t(
    'Jag tycker om att ta en fråga, gräva i datan och bygga något som går att använda. I mitt examensarbete analyserade jag IT-supportärenden för att hitta problem som hela tiden kom tillbaka.',
    'I like taking a question, digging through the data and building something people can use. For my degree project, I looked through IT support tickets to find problems that kept coming back.',
  ),
  t(
    'Den här sidan är platsen där jag testar egna idéer. Jag söker nu en junior roll inom data engineering, mjukvaruutveckling eller tillämpad AI.',
    'This site is where I try out ideas of my own. I’m currently looking for a junior role in data engineering, software development or applied AI.',
  ),
]

/** Featured project directly after About under Selected work: near-black preview into Job Search. */
export const FEATURED_PROJECT = {
  eyebrow: t('Utvalt arbete', 'Selected work'),
  title: t('jobBricks', 'jobBricks'),
  paragraphs: [
    t(
      'När jag började leta efter min nästa roll undrade jag ständigt vilka jobb som faktiskt använde verktygen jag kan, och vilka som hade dykt upp sedan sist. Jag byggde jobBricks för att svara på båda frågorna på samma ställe.',
      'When I started looking for my next role, I kept asking which jobs actually used the tools I knew, and which ones had appeared since I last looked. I built jobBricks to answer both questions in one place.',
    ),
  ],
  cta: t('Utforska jobBricks', 'Explore jobBricks'),
}
