/**
 * The start page's words, in one place. Facts come from the CV
 * (public/cv/Anton_Ernstsson_CV_final.pdf) and the project catalogue; nothing here is a
 * number that is not in those sources.
 */
export type Bilingual = { sv: string; en: string }
const t = (sv: string, en: string): Bilingual => ({ sv, en })

export const EXPERIENCE: {
  role: string
  org: string
  kind: Bilingual
  period: Bilingual
  /** The work in a few pieces, each under a short heading. */
  parts: { heading: Bilingual; text: Bilingual }[]
  tech: string[]
}[] = [
  {
    role: 'Data Engineer',
    org: 'Avtalat',
    kind: t('LIA-praktik', 'LIA internship'),
    period: t('jan 2026 – jun 2026', 'Jan 2026 – Jun 2026'),
    parts: [
      {
        heading: t('Pipeline', 'Pipeline'),
        text: t(
          'Anpassade en Azure Databricks-pipeline till ytterligare en Freshservice-instans med andra tabeller och fält.',
          'Adapted an Azure Databricks pipeline to a second Freshservice instance with different tables and fields.',
        ),
      },
      {
        heading: t('Rapportering', 'Reporting'),
        text: t(
          'Ersatte manuell rapportering med Power BI-rapporter och semantiska modeller med DAX och DirectQuery.',
          'Replaced manual reporting with Power BI reports and semantic models using DAX and DirectQuery.',
        ),
      },
      {
        heading: t('Examensarbete', 'Thesis'),
        text: t(
          'Använde oövervakad inlärning för att hitta återkommande problem i ITSM-incidentdata.',
          'Used unsupervised learning to identify recurring issues in ITSM incident data for my thesis.',
        ),
      },
      {
        heading: t('AI-prototyper', 'AI prototypes'),
        text: t(
          'Byggde mindre prototyper för att testa hur AI kunde stötta teamets dagliga arbete.',
          'Built small prototypes to explore how AI could support the team’s day-to-day work.',
        ),
      },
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
    role: 'Data Engineer',
    org: 'Fora AB',
    kind: t('LIA-praktik', 'LIA internship'),
    period: t('nov 2025 – jan 2026', 'Nov 2025 – Jan 2026'),
    parts: [
      {
        heading: t('Inläsning', 'Ingestion'),
        text: t(
          'Byggde en PySpark-pipeline i Databricks som läser in över 80 000 poster från Freshservices REST-API.',
          'Built a PySpark pipeline in Databricks to load 80,000+ records from the Freshservice REST API.',
        ),
      },
      {
        heading: t('Modellering', 'Modelling'),
        text: t(
          'Omvandlade rå ärendedata till fakta- och dimensionstabeller i Delta Lake för incidentrapportering.',
          'Transformed raw ticket data into fact and dimension tables in Delta Lake for incident reporting.',
        ),
      },
      {
        heading: t('Drift & kvalitet', 'Scheduling'),
        text: t(
          'Schemalade dagliga inkrementella laddningar och lade till datavalidering och felhantering.',
          'Scheduled daily incremental loads and added data validation and error handling.',
        ),
      },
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
]

/** The degree project's key points, from the thesis (AIDEV24S, spring 2026). */
export const THESIS = {
  title: t(
    'Examensarbete: Hitta återkommande IT-problem med NLP',
    'Degree project: Finding recurring IT problems with NLP',
  ),
  kind: t('Fallstudie, vår 2026', 'Case study, spring 2026'),
  /** The thesis in four pieces, each under a short heading as in Experience. */
  parts: [
    {
      heading: t('Frågeställning', 'Question'),
      text: t(
        'Undersökte hur NLP, klustring och oövervakad inlärning kunde hjälpa IT-team att koppla samman återkommande incidenter och identifiera mönster värda att undersöka.',
        'Explored how NLP, clustering and unsupervised learning could help IT teams connect recurring incidents and identify patterns worth investigating.',
      ),
    },
    {
      heading: t('Resultat', 'Findings'),
      text: t(
        'Granskade 21 633 incidentposter från Freshservice. Klustringen av 16 811 av dem gav 121 grupper, varav 72 saknade koppling till ett registrerat problem. Lyfte fram 12 grupper med 650 ärenden för fortsatt granskning i verksamheten.',
        'Assessed 21,633 Freshservice incident records; clustering 16,811 of them gave 121 groups, 72 with no link to a registered problem. Highlighted 12 groups containing 650 tickets for further operational review.',
      ),
    },
    {
      heading: t('Datakvalitet', 'Data quality'),
      text: t(
        'Bedömde datakvaliteten med fem dimensioner ur ISO/IEC 25012. Fann att saknad rotorsaksdokumentation och få kopplingar mellan incidenter och problem begränsade analysen, vilket visade varför bättre dokumentation behövs för användbar AI.',
        'Assessed data quality using five ISO/IEC 25012 dimensions. Missing root-cause documentation and few links between incidents and problems limited the analysis. Useful AI here needs better documentation.',
      ),
    },
    {
      heading: t('Metod', 'Method'),
      text: t(
        'Fann att platshållare från anonymiseringen kan skapa falska kluster, och att en ordlista med 70 interna systemnamn höjde andelen problemkopplade ärenden i det bästa klustret med 16 procentenheter utan att modellen ändrades.',
        'Found that anonymisation placeholders can create false clusters, and that a 70-term glossary of internal system names raised the share of problem-linked tickets in the best cluster by 16 percentage points without changing the model.',
      ),
    },
  ],
  tech: [
    'Python',
    'Azure Databricks',
    'sentence-transformers',
    'UMAP',
    'HDBSCAN',
    'MLflow',
  ],
}

/** Earlier work outside the field, as the CV lists it. */
export const ADDITIONAL = {
  role: t('Maskinoperatör', 'Machine Operator'),
  org: 'Delicato AB',
  period: t('2022 – 2025, 2026 – nu', '2022 – 2025, 2026 – present'),
  text: t(
    'Kör produktionsutrustning, kontrollerar produktkvalitet och felsöker driftstörningar på linjen.',
    'Operate production equipment, check product quality and troubleshoot faults on the line.',
  ),
}

/** Earlier studies outside the field, listed after the main education. */
export const ADDITIONAL_EDUCATION = {
  title: t('Socionomprogrammet', 'Social Work Programme'),
  school: 'Södertörn University',
  period: '2021 – 2022',
  text: t(
    'Teorier i socialt arbete, välfärdspolitik och omsorg, offentlig och civil rätt, psykologi och professionell utveckling.',
    'Social work theory, welfare policy and social care, public and civil law, psychology and professional development.',
  ),
}

/** Education, as the CV states it. */
export const EDUCATION: {
  title: Bilingual
  school: string
  period: string
  note: Bilingual
}[] = [
  {
    title: t('AI-utvecklare', 'AI Developer'),
    school: 'JENSEN Yrkeshögskola',
    period: '2024 – 2026',
    note: t(
      'Yrkeshögskoleutbildning (400 YH-poäng) inom fullstackutveckling och tillämpad AI: Python, SQL, databaser, webbapplikationer, maskininlärning och deep learning.',
      'Higher Vocational Education (400 YH credits) combining fullstack development and applied AI: Python, SQL, databases, web applications, machine learning and deep learning.',
    ),
  },
]
