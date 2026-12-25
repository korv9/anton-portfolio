/**
 * Verified experience and education content for the personal portfolio homepage.
 * Facts come from public/cv/Anton_Ernstsson_CV_final.pdf and the degree project
 * (AIDEV24S, spring 2026).
 */
export type Bilingual = { sv: string; en: string }
const t = (sv: string, en: string): Bilingual => ({ sv, en })

export type ExperienceEntry = {
  org: string
  role: Bilingual
  kind?: Bilingual
  period: Bilingual
  points: Bilingual[]
  tech?: string[]
}

export const EXPERIENCE: ExperienceEntry[] = [
  {
    org: 'Avtalat',
    role: t('Data Engineer', 'Data Engineer'),
    kind: t('LIA-praktik', 'LIA internship'),
    period: t('jan 2026 – jun 2026', 'Jan 2026 – Jun 2026'),
    points: [
      t(
        'Anpassade en Azure Databricks-pipeline till ytterligare en Freshservice-instans med andra tabeller och fält.',
        'Adapted an Azure Databricks pipeline to a second Freshservice instance with different tables and fields.',
      ),
      t(
        'Ersatte manuell rapportering med Power BI-rapporter och semantiska modeller med DAX och DirectQuery.',
        'Replaced manual reporting with Power BI reports and semantic models using DAX and DirectQuery.',
      ),
      t(
        'Använde oövervakad inlärning för att hitta återkommande problem i ITSM-incidentdata i examensarbetet.',
        'Used unsupervised learning to identify recurring issues in ITSM incident data for my degree project.',
      ),
      t(
        'Byggde mindre prototyper för att testa hur AI kunde stötta teamets dagliga arbete.',
        'Built small prototypes to explore how AI could support the team’s day-to-day work.',
      ),
    ],
    tech: [
      'Azure Databricks',
      'PySpark',
      'Power BI',
      'DAX',
      'DirectQuery',
      'NLP',
    ],
  },
  {
    org: 'Fora AB',
    role: t('Data Engineer', 'Data Engineer'),
    kind: t('LIA-praktik', 'LIA internship'),
    period: t('nov 2025 – jan 2026', 'Nov 2025 – Jan 2026'),
    points: [
      t(
        'Byggde en PySpark-pipeline i Databricks som läser in över 80 000 poster från Freshservices REST-API.',
        'Built a PySpark pipeline in Databricks to load 80,000+ records from the Freshservice REST API.',
      ),
      t(
        'Omvandlade rå ärendedata till fakta- och dimensionstabeller i Delta Lake för incidentrapportering.',
        'Transformed raw ticket data into fact and dimension tables in Delta Lake for incident reporting.',
      ),
      t(
        'Schemalade dagliga inkrementella laddningar och lade till datavalidering och felhantering.',
        'Scheduled daily incremental loads and added data validation and error handling.',
      ),
    ],
    tech: [
      'Python',
      'PySpark',
      'Azure Databricks',
      'Delta Lake',
      'REST API',
      'SQL',
    ],
  },
  {
    org: 'Delicato AB',
    role: t('Maskinoperatör', 'Machine Operator'),
    period: t('2022 – 2025, 2026 – nu', '2022 – 2025, 2026 – present'),
    points: [
      t(
        'Kör produktionsutrustning, kontrollerar produktkvalitet och felsöker driftstörningar på linjen.',
        'Operate production equipment, check product quality and troubleshoot faults on the line.',
      ),
    ],
  },
]

export type EducationEntry = {
  institution: string
  program: Bilingual
  period: string
  description: Bilingual
}

export const EDUCATION: EducationEntry[] = [
  {
    institution: 'JENSEN Yrkeshögskola',
    program: t(
      'AI-utvecklare · Yrkeshögskola (400 YH-poäng)',
      'AI Developer · Higher Vocational Education (400 YH credits)',
    ),
    period: '2024 – 2026',
    description: t(
      'Fullstackutveckling och tillämpad AI med fokus på Python, SQL, databaser, webbapplikationer, maskininlärning och deep learning.',
      'Fullstack development and applied AI covering Python, SQL, databases, web applications, machine learning and deep learning.',
    ),
  },
  {
    institution: 'Södertörn University',
    program: t('Socionomprogrammet', 'Social Work Programme'),
    period: '2021 – 2022',
    description: t(
      'Teorier i socialt arbete, välfärdspolitik, offentlig och civil rätt, psykologi och professionell utveckling.',
      'Social work theory, welfare policy, public and civil law, psychology and professional development.',
    ),
  },
]

/** Degree project (AIDEV24S, spring 2026) — verified against repository thesis summary. */
export const THESIS = {
  title: t(
    'Examensarbete: Hitta återkommande IT-problem med NLP',
    'Degree project: Finding recurring IT problems with NLP',
  ),
  subtitle: t('Fallstudie · vår 2026', 'Case study · Spring 2026'),
  paragraphs: [
    t(
      'Undersökte hur NLP och oövervakad klustring kan hjälpa IT-team att koppla samman återkommande incidenter i Freshservice och lyfta fram mönster som saknar koppling till registrerade problem.',
      'Explored how NLP and unsupervised clustering can help IT teams connect recurring incidents in Freshservice and surface patterns with no link to registered problems.',
    ),
    t(
      'Utvärderade datakvaliteten enligt ISO/IEC 25012 och visade hur saknad rotorsaksdokumentation och anonymiseringsplatshållare påverkar klustringen, medan en ordlista med interna systemnamn tydligt förbättrade kopplingen utan modellbyte.',
      'Evaluated data quality using ISO/IEC 25012 and showed how missing root-cause documentation and anonymisation placeholders affect clustering, while a glossary of internal system names clearly improved alignment without changing the model.',
    ),
  ],
}
