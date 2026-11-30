/** Project names, descriptions and menu order shared by every site entry point. */
import type { Page, Route } from '../router'

export type Bilingual = { sv: string; en: string }
const t = (sv: string, en: string): Bilingual => ({ sv, en })

type ProjectStatus = 'live' | 'experimental' | 'in-progress' | 'study'

type ProjectEntry = {
  id: string
  title: Bilingual
  /** A few words under the title in menus: the kind of work. */
  descriptor: Bilingual
  /** One sentence: what the project is. */
  summary: Bilingual
  /** The question or problem it starts from. */
  question: Bilingual
  /** What was built. */
  built: Bilingual
  /** What it shows or achieved. */
  result: Bilingual
  tech: string[]
  /** Where it opens: a page on this site, an outside repository, or '' for no public page. */
  href: string
  category: 'ai' | 'data'
  status: ProjectStatus
  /**
   * Optional plain-language question and finding, kept alongside the technical description.
   */
  home?: { question: Bilingual }
  /** Exploratory research: listed under Research & experiments, apart from other work. */
  research?: boolean
  code?: string | string[]
  /** A group project: say so. */
  team?: Bilingual
  /** The pages of the site that belong to this project (for the breadcrumb and active state). */
  pages?: Page[]
  /** Addresses of this project that the router gives a page shared with others. */
  paths?: (path: string) => boolean
}

export const PROJECTS: ProjectEntry[] = [
  {
    id: 'ai-act-clock',
    title: t('När kommer en lag fram?', 'When does a law arrive?'),
    descriptor: t(
      'EU:s AI-förordning i platsannonser och riksdagen',
      'The EU AI Act in job ads and the Riksdag',
    ),
    summary: t(
      'Hur snabbt når en EU-lag svenskt arbetsliv och riksdagen? AI-förordningens ord räknade i 4,9 miljoner platsannonser och 129 000 anföranden, med förregistrerat placebotest av fördröjningarna.',
      'How fast does an EU law reach Swedish working life and the Riksdag? The AI Act’s words counted in 4.9 million job ads and 129,000 speeches, with a pre-registered placebo test of the lags.',
    ),
    question: t(
      'Hur snabbt når en lag arbetslivet och riksdagen?',
      'How fast does a law reach working life and the Riksdag?',
    ),
    built: t(
      'Förordningens begrepp valda med viktade log-odds mot SFS och granskade för hand; ordförrådsmatchning av 4 925 716 platsannonser (2020–2026) och 129 110 riksdagsanföranden; 266 fördröjningar, var och en mot 200 slumpade datum; artikelvis jämförelse av EUT-texten med den konsoliderade texten.',
      'The Act’s terms chosen by weighted log-odds against the Swedish statute book and reviewed by hand; dictionary matching of 4,925,716 job ads (2020–2026) and 129,110 Riksdag speeches; 266 lags, each tested against 200 random dates; an article-by-article comparison of the Official Journal text with the consolidated text.',
    ),
    result: t(
      'AI i platsannonser gick från 0,77 % till 2,8 %, men förordningen nämns vid namn i 95 annonser 2025 och 26 anföranden totalt. Lagen själv har redan ändrats: 42 av 119 artiklar.',
      'AI in job ads rose from 0.77% to 2.8%, but the Act is named in 95 ads in 2025 and 26 speeches in all. The law itself has already changed: 42 of 119 articles.',
    ),
    tech: ['Python', 'dbt', 'DuckDB', 'placebo test', 'React'],
    href: '#lag-ankomst',
    category: 'data',
    status: 'live',
    pages: ['aiclock'],
  },
  {
    id: 'replik',
    title: t('Replik', 'Replik'),
    descriptor: t(
      'Riksdagsdata, NLP och voteringar',
      'Riksdag data, NLP and roll calls',
    ),
    summary: t(
      '33 år av partiledardebatter och voteringar i riksdagen, lästa av en maskin: vad partierna talar om, vem som sätter dagordningen och vilka som röstar ihop.',
      '33 years of Riksdag party-leader debates and roll calls, read by machine: what the parties talk about, who sets the agenda, and who votes together.',
    ),
    question: t(
      'Vad talar Sveriges partier om när de möts, och betyder att tala lika att rösta lika?',
      'What do Sweden’s parties talk about when they face each other, and does talking alike mean voting alike?',
    ),
    built: t(
      '108 partiledardebatter 1993–2026 delade i 33 023 inlägg, inbäddade och klustrade i 33 ämnen (UMAP och HDBSCAN, konsensus över 12 frön); 23 024 voteringar över 33 riksmöten; en klassificerare med maskerade partinamn och personvis uppdelning.',
      '108 party-leader debates 1993–2026 split into 33,023 passages, embedded and clustered into 33 topics (UMAP and HDBSCAN, consensus over 12 seeds); 23,024 roll calls over 33 sessions; a classifier with party names masked and a person-grouped split.',
    ),
    result: t(
      'SD ägde migrationsfrågan på 2010-talet; energin tog över debatterna 2022; partiernas språk blev lättare att skilja åt 2006. Att tala lika säger inget om att rösta lika.',
      'SD owned migration in the 2010s; energy took over the debates in 2022; party language became easier to tell apart in 2006. Talking alike says nothing about voting alike.',
    ),
    tech: [
      'Python',
      'dbt',
      'sentence-transformers',
      'UMAP',
      'HDBSCAN',
      'scikit-learn',
      'React',
    ],
    href: '#replik',
    category: 'data',
    status: 'live',
    pages: ['replik'],
  },
  {
    id: 'symbolic-atlas',
    title: t('Symbol Lab', 'Symbol Lab'),
    descriptor: t('NLP, oövervakad inlärning', 'NLP, unsupervised learning'),
    summary: t(
      'En oövervakad utforskning av återkommande symboliska sammanhang i mytologi, folksagor och litteratur.',
      'An unsupervised exploration of recurring symbolic contexts in mythology, folklore and literature.',
    ),
    question: t(
      'Kan symbolisk mening träda fram ur datan utan att kategorierna bestäms först?',
      'Can symbolic meaning emerge from the data without defining the categories first?',
    ),
    built: t(
      'Fria böcker indexeras efter symbolförekomster. Sentence Transformers skapar inbäddningar; UMAP och HDBSCAN projicerar och klustrar dem. dbt och DuckDB organiserar datan, med bokcentrerade experiment som jämför delat språk och bokspecifika mönster.',
      'Public-domain books indexed by symbol occurrence. Sentence Transformers embeds the texts, UMAP projects them and HDBSCAN forms clusters. dbt and DuckDB organize the data; book-centred experiments compare shared language with book-specific patterns.',
    ),
    result: t(
      'En interaktiv karta med numrerade kluster; experimenten visar att klustren följer böckerna mer än symbolerna och hur mycket det går att minska.',
      'An interactive map with numbered clusters; the experiments show the clusters follow books more than symbols, and how far that can be reduced.',
    ),
    tech: [
      'Python',
      'NLP',
      'Sentence Transformers',
      'UMAP',
      'HDBSCAN',
      'dbt',
      'DuckDB',
    ],
    href: '#symbolic-atlas',
    category: 'ai',
    status: 'experimental',
    home: {
      question: t(
        'Återkommer symboliska sammanhang i olika berättelser och traditioner?',
        'Do symbolic contexts recur across stories and traditions?',
      ),
    },
    code: 'https://github.com/korv9/anton-portfolio/blob/main/docs/products/labs/symbolic-atlas.md',
    pages: ['symbolic'],
  },
  {
    id: 'thesis',
    title: t('ITSM Clustering', 'ITSM Clustering'),
    descriptor: t('NLP, fallstudie hos Avtalat', 'NLP, case study at Avtalat'),
    summary: t(
      'Anton grupperade liknande IT-supportärenden för att ge IT-teamet ett underlag för utredning av återkommande fel.',
      'I grouped similar IT support tickets to help the IT team investigate recurring faults.',
    ),
    question: t(
      'Hur hittar IT-teamet återkommande fel bland tusentals enskilda supportärenden?',
      'How can the IT team find recurring faults among thousands of individual support tickets?',
    ),
    built: t(
      'Datakvalitetsmätning av 21 633 incidentärenden och ett NLP-flöde i Azure Databricks. Efter filtrering anonymiserades 19 847 unika incidenter; den slutliga klustringen använde 16 811.',
      'Data quality measurement of 21,633 incident tickets and an NLP pipeline in Azure Databricks. After filtering, 19,847 unique incidents were anonymised; the final clustering run used 16,811.',
    ),
    result: t(
      '121 grupper av liknande ärenden, varav 72 saknade problemkoppling: kandidater att granska, inte bevisade rotorsaker. Två metodfynd: platshållare från anonymiseringen kan skapa falska kluster, och en ordlista med 70 interna systemnamn höjde andelen problemkopplade ärenden i det bästa klustret med 16 procentenheter utan att modellen ändrades.',
      '121 groups of similar tickets, 72 with no existing problem link: candidates for review, not proven root causes. Two findings on method: anonymisation placeholders can create false clusters, and a 70-term glossary of internal system names raised the share of problem-linked tickets in the best cluster by 16 percentage points without changing the model.',
    ),
    tech: [
      'Python',
      'Databricks',
      'sentence-transformers',
      'UMAP',
      'HDBSCAN',
      'MLflow',
    ],
    href: '#thesis',
    category: 'ai',
    status: 'live',
    pages: ['thesis'],
  },
  {
    id: 'philosophy-atlas',
    title: t('Philosophy Lab', 'Philosophy Lab'),
    descriptor: t('NLP, semantisk utforskning', 'NLP, semantic exploration'),
    summary: t(
      'En semantisk atlas över fri filosofi med inbäddningar och klustring, korrigerad för varje verks egen röst.',
      'A semantic atlas of public-domain philosophy using embeddings and clustering, corrected for each work’s own voice.',
    ),
    question: t(
      'Hur organiserar återkommande moraliska och filosofiska spänningar texter över tänkare och traditioner?',
      'How do recurring moral and philosophical tensions organise texts across thinkers and traditions?',
    ),
    built: t(
      'Tretton verk från Platon till Nietzsche, rensade från översättares inledningar och noter, indelade i passager, inbäddade med en flerspråkig modell, kartlagda med UMAP och HDBSCAN och lästa genom spänningar som frihet ↔ kontroll.',
      'Thirteen works from Plato to Nietzsche, stripped of translators’ introductions and notes, cut into passages, embedded with a multilingual model, mapped with UMAP and HDBSCAN and read through tensions such as freedom ↔ control.',
    ),
    result: t(
      'Den råa kartan följer verken mer än idéerna; centrering per verk ökar antalet tvärgående grupper från 6 till 21. Varje grupp visas med sina mest utmärkande ord.',
      'The raw map follows the works more than the ideas; centring per work raises the groups across works from 6 to 21. Each group is shown by its most distinctive words.',
    ),
    tech: [
      'Python',
      'Sentence Transformers',
      'UMAP',
      'HDBSCAN',
      'dbt',
      'DuckDB',
    ],
    href: '#philosophy-atlas',
    category: 'ai',
    status: 'experimental',
    research: true,
    code: 'https://github.com/korv9/anton-portfolio/blob/main/docs/products/labs/philosophy-atlas.md',
    pages: ['philosophy'],
  },
  {
    id: 'concept-constellation',
    title: t('Concept Lab', 'Concept Lab'),
    descriptor: t('NLP, betydelseatlas', 'NLP, meaning atlas'),
    summary: t(
      'Samma idéer genom myter, filosofi, riksdagstal och AI-förordningen, med en modell och redaktionellt valda begrepp.',
      'The same ideas across myth, philosophy, Riksdag speeches and the AI Act, with one model and editorially chosen concepts.',
    ),
    question: t(
      'Var dyker samma idéer upp när de rör sig från berättelser till filosofi, politik och lag?',
      'Where do the same ideas appear as they move from stories to philosophy, politics and law?',
    ),
    built: t(
      'Ett balanserat urval ur fyra korpusar med full härkomst, inbäddat med en flerspråkig modell och läst mot 28 begrepp med ankarmeningar på svenska och engelska; varje relation har en uttalad typ.',
      'A balanced sample of four corpora with full provenance, embedded with one multilingual model and read against 28 concepts with anchor sentences in Swedish and English; every relation has a stated type.',
    ),
    result: t(
      'Korpusarna skiljer sig mer än deras ämnen (93 % av grannarna i samma korpus, delvis en språkeffekt eftersom riksdagen är den enda svenska), så de jämförs bara genom begreppen: död och natur i myterna, omsorg och ansvar i riksdagen, säkerhet och transparens i lagen.',
      'The corpora differ more than their subjects do (93 % of neighbours in the same corpus, partly a language effect since the Riksdag is the only Swedish one), so they are compared only through the concepts: death and nature in myth, care and responsibility in the Riksdag, safety and transparency in the law.',
    ),
    home: {
      question: t(
        'Var dyker samma idéer upp i berättelser, filosofi, politik och lag?',
        'Where do the same ideas appear across stories, philosophy, politics and law?',
      ),
    },
    tech: ['Python', 'Sentence Transformers', 'dbt', 'DuckDB', 'React'],
    href: '#concepts-profiles',
    category: 'ai',
    status: 'experimental',
    research: true,
    code: 'https://github.com/korv9/anton-portfolio/blob/main/docs/products/labs/concept-constellation.md',
    pages: ['concepts'],
  },
  {
    id: 'jobs',
    title: t('Arbetsförmedla', 'Arbetsförmedla'),
    descriptor: t(
      'Alla öppna Data/IT-annonser, matchade mot mitt CV.',
      'Every open Data/IT job ad, matched against my CV.',
    ),
    summary: t(
      'Platsannonser från JobTech, hämtade löpande och matchade mot mitt CV, med en marknadsvy över samma annonser.',
      'Job ads from JobTech, fetched continuously and matched against my CV, with a market view over the same ads.',
    ),
    question: t(
      'Kan ett offentligt annonsflöde bli en personlig, ärlig kortlista som inte döljer missarna?',
      'Can a public job feed be turned into a personal, honest shortlist without hiding the misses?',
    ),
    built: t(
      'En Python-pipeline som hämtar, analyserar, bygger och publicerar: Airflow läser JobStream var tionde minut, varje ny annons jämförs med den godkända CV-profilen och dbt-testerna måste gå igenom innan något släpps. Ett register för klustermodellen med befordran och återställning.',
      'A Python pipeline that collects, analyses, builds and publishes: Airflow reads JobStream every ten minutes, each new ad is compared with the approved CV profile, and the dbt tests must pass before anything is released. A register for the cluster model with promote and rollback.',
    ),
    result: t(
      'En granskningslista där varje bedömning pekar på meningen i annonsen och raden i CV:t, utan procentsats, och en sida som visar när annonserna senast hämtades och publicerades.',
      'A review list where every judgement points at the sentence in the ad and the line in the CV, with no percentage, and a page that shows when the ads were last fetched and published.',
    ),
    tech: [
      'Python',
      'Airflow',
      'dbt',
      'DuckDB',
      'Workers AI',
      'Cloudflare R2',
      'React',
    ],
    href: '#jobs',
    category: 'ai',
    status: 'live',
    code: 'https://github.com/korv9/anton-portfolio/blob/main/docs/products/jobs/job-assistant.md',
    pages: ['jobs'],
  },
  {
    id: 'ask-the-law',
    title: t('Allegora', 'Allegora'),
    descriptor: t(
      'Claude och Vertex AI, sökning med kontrollerade citat',
      'Claude and Vertex AI, search with checked quotes',
    ),
    summary: t(
      'Frågor om svensk lag, besvarade ur alla lagar och förordningar som gäller, och om EU:s AI-förordning. Svaret kontrolleras ord för ord mot lagtexten och berättas sedan som en fabel med sensmoral.',
      'Questions about Swedish law, answered from every law and ordinance in force, and about the EU AI Act. The answer is checked word for word against the legal text, then retold as a fable with a moral.',
    ),
    question: t(
      'Kan en språkmodell svara på frågor om lagtext utan att hitta på citat, och snabbt nog att samtala med?',
      'Can a language model answer questions on legal text without inventing quotes, and fast enough to hold a conversation?',
    ),
    built: t(
      'De 1 767 lagar och 3 045 förordningar som gäller, delade per paragraf och inbäddade med Vertex AI. En tjänst på Cloud Run hittar de åtta närmaste paragraferna, från högst fyra lagar. En Cloudflare Worker låter Claude svara ur dem och skickar svaret som utkast medan det skrivs.',
      'The 1,767 laws and 3,045 ordinances in force, split by paragraph and embedded with Vertex AI. A Cloud Run service finds the eight nearest paragraphs, from at most four laws. A Cloudflare Worker has Claude answer from them and sends the answer as a draft while it is written.',
    ),
    result: t(
      'Varje citat kontrolleras mot sin paragraf innan svaret får sitt ✓, och fabeln skrivs först efter kontrollen. Ett svar som inte klarar kontrollen tas bort, och bara de hittade paragraferna visas.',
      'Every quote is checked against its paragraph before the answer gets its ✓, and the fable is written only after the check. An answer that fails the check is removed, and only the paragraphs found are shown.',
    ),
    tech: [
      'Claude Sonnet 5.5',
      'Vertex AI',
      'Cloud Run',
      'Cloudflare Workers',
      'TypeScript',
      'React',
      'Python',
    ],
    href: '#fraga-lagen',
    category: 'ai',
    status: 'experimental',
    code: 'https://github.com/korv9/anton-portfolio/blob/main/docs/products/allegora/allegora-gcp.md',
    pages: ['lawqa'],
  },
  {
    id: 'dooh',
    title: t('När kommer publiken fram?', 'When does the audience arrive?'),
    descriptor: t(
      'DOOH-publiken i Stockholms tunnelbana',
      'The DOOH audience in Stockholm’s metro',
    ),
    summary: t(
      'Tunnelbanestationer lästa som skärmplatser: var publiken finns, vilka timmar, hur den rört sig sedan 2013 och hur stor och när den kommer vid stationer som inte är byggda än.',
      'Metro stations read as screen locations: where the audience is, at what hours, how it has moved since 2013, and how large it will be, and when, at stations not yet built.',
    ),
    question: t(
      'Var och när finns kollektivtrafikpubliken, och när kommer den till de nya stationerna?',
      'Where and when is the public-transport audience, and when does it reach the new stations?',
    ),
    built: t(
      'Påstigande per station ur tio utgåvor av Fakta om SL och länet (2013–2022), SL:s GTFS-tidtabell, SCB:s DeSO-statistik och en källbelagd lista över planerade stationer och varje officiell prognos; två förregistrerade förutsägelser.',
      'Boardings per station from ten editions of Fakta om SL och länet (2013–2022), SL’s GTFS timetable, SCB DeSO statistics and a sourced list of planned stations and every official forecast; two pre-registered predictions.',
    ),
    result: t(
      'Publik per station och år, ett timindex per station, förutsagda påstigande med intervall vid de planerade stationerna och ett intervall för öppningsår per sträcka.',
      'Audience per station and year, an hourly index per station, predicted boardings with intervals at the planned stations and a range of opening years per branch.',
    ),
    tech: ['Python', 'dbt', 'DuckDB', 'GTFS', 'PyMuPDF'],
    href: '#publiken',
    category: 'data',
    status: 'experimental',
    pages: ['dooh'],
  },
  {
    id: 'drugcomb',
    title: t('Drug Synergy Lab', 'Drug Synergy Lab'),
    descriptor: t(
      'LightGBM på läkemedels-, RNA- och cellinjedata',
      'LightGBM on drug, RNA and cell-line features',
    ),
    summary: t(
      'Molekylfingeravtryck, RNA-uttryck och cellinjedata kombinerade för att förutsäga synergi, med skydd mot dataläckage.',
      'Drug fingerprints, RNA expression and cell-line data combined to predict synergy, with leakage prevention.',
    ),
    question: t(
      'Fungerar en modell som förutsäger synergi mellan läkemedel även på par, läkemedel och cellinjer den inte sett?',
      'Does a model predicting drug synergy still work on pairs, drugs and cell lines it has not seen?',
    ),
    built: t(
      'Matchning av läkemedel och cellinjer, ett DuckDB-lager och utvärdering med fyra olika sätt att dela upp datan.',
      'Drug and cell-line entity resolution, a DuckDB warehouse and evaluation under four cross-validation strategies.',
    ),
    result: t(
      'LightGBM mot enkla baslinjer, utvärderad på par, läkemedel och cellinjer som modellen inte sett.',
      'LightGBM against simple baselines, evaluated on pairs, drugs and cell lines the model has not seen.',
    ),
    tech: ['Python', 'scikit-learn', 'LightGBM', 'DuckDB'],
    href: '#drugcomb',
    category: 'ai',
    status: 'live',
    code: 'https://github.com/korv9/DrugComb-Synergy-Prediction',
    pages: ['drugcomb'],
  },

  {
    id: 'platform',
    title: t('Dataplattformen', 'The data platform'),
    descriptor: t(
      'dbt, DuckDB, GitHub Actions, R2',
      'dbt, DuckDB, GitHub Actions, R2',
    ),
    summary: t(
      'Offentlig data hämtas på schema, byggs och testas med dbt i bronze, silver och gold och släpps till Cloudflare R2 när alla kontroller har gått igenom. Samma mönster finns i Microsoft Fabric för DiVA.',
      'Public data fetched on a schedule, built and tested with dbt in bronze, silver and gold, and released to Cloudflare R2 once every check has passed. The same pattern runs on Microsoft Fabric for DiVA.',
    ),
    question: t(
      'Hur håller man många offentliga källor färska utan att publicera en felaktig siffra?',
      'How do you keep many public sources fresh without publishing a wrong number?',
    ),
    built: t(
      'Python-hämtning med proveniens, dbt-modeller med kontrakt och tester, schemalagda körningar i GitHub Actions och releaser till R2.',
      'Python ingestion with provenance, dbt models with contracts and tests, scheduled runs in GitHub Actions and releases to R2.',
    ),
    result: t(
      'Levande körstatus, 30 dagars körhistorik med orsaken till varje röd körning och incidentrapporter.',
      'Live run status, 30 days of run history with the cause of each red run, and incident reports.',
    ),
    tech: [
      'dbt',
      'DuckDB',
      'Python',
      'GitHub Actions',
      'Cloudflare R2',
      'Microsoft Fabric',
    ],
    href: '#projects',
    code: [
      'https://github.com/korv9/anton-portfolio',
      'https://github.com/korv9/diva-fabric-lakehouse',
    ],
    category: 'data',
    status: 'live',
  },
  {
    id: 'homie',
    title: t('Homie API', 'Homie API'),
    descriptor: t(
      'Python-backend, kontrakt först',
      'Python backend, contract first',
    ),
    summary: t(
      'FastAPI- och PostgreSQL-tjänst med autentisering, migreringar och ett OpenAPI-kontrakt för en separat frontend.',
      'FastAPI and PostgreSQL service with authentication, migrations and an OpenAPI contract for a separate frontend.',
    ),
    question: t(
      'Ett backend-API som en separat frontend kan lita på.',
      'A backend API a separate frontend can rely on.',
    ),
    built: t(
      'FastAPI- och PostgreSQL-tjänst med autentisering, migreringar och ett OpenAPI-kontrakt.',
      'FastAPI and PostgreSQL service with authentication, migrations and an OpenAPI contract.',
    ),
    result: t(
      '16 operationer i OpenAPI-kontraktet, 4 byggda; testerna går igenom i CI mot PostgreSQL 16.',
      '16 operations in the OpenAPI contract, 4 built; the tests pass in CI against PostgreSQL 16.',
    ),
    tech: ['FastAPI', 'PostgreSQL', 'SQLAlchemy', 'Alembic', 'Docker Compose'],
    href: '#homie',
    category: 'data',
    status: 'in-progress',
    code: 'https://github.com/korv9/homie-api',
    pages: ['homie'],
  },
]

/** The rail's groups by project id (site/ProjectRail.tsx); homie and platform are not listed. */
export const PROJECT_GROUPS = [
  {
    label: 'Selected projects',
    ids: ['jobs', 'ask-the-law', 'thesis', 'replik'],
  },
  {
    label: 'Labs',
    ids: [
      'drugcomb',
      'philosophy-atlas',
      'symbolic-atlas',
      'concept-constellation',
      'ai-act-clock',
      'dooh',
    ],
  },
]

/**
 * The page theme (`data-workspace`, site/editorial.css) of each project, kept apart from the
 * menu groups so regrouping the rail does not restyle a page. Pages not listed are 'tool'.
 */
export const PROJECT_WORKSPACE: Record<string, 'labs' | 'engineering'> = {
  'symbolic-atlas': 'labs',
  'philosophy-atlas': 'labs',
  'concept-constellation': 'labs',
  'ask-the-law': 'labs',
  drugcomb: 'labs',
  replik: 'labs',
  'ai-act-clock': 'labs',
  dooh: 'labs',
  thesis: 'engineering',
  jobs: 'engineering',
  homie: 'engineering',
  platform: 'engineering',
}

/** The project a route belongs to, if any. */
export function projectForRoute(
  route: Pick<Route, 'page' | 'path'>,
): ProjectEntry | undefined {
  return (
    PROJECTS.find((p) => p.paths?.(route.path)) ??
    PROJECTS.find((p) => p.pages?.includes(route.page))
  )
}
