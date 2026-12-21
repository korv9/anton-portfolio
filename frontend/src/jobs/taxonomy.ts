/**
 * Auto-generated from platform/seeds/technology_patterns.csv via scripts/sync_taxonomy.mjs.
 * Do not edit skill rows by hand; re-run `node scripts/sync_taxonomy.mjs` when the seed changes.
 */
export type SkillPattern = {
  skill: string
  kind: string
  pattern: string
}

export const SKILL_TAXONOMY: readonly SkillPattern[] = [
  {
    skill: 'Python',
    kind: 'language',
    pattern: '\\bpython\\b',
  },
  {
    skill: 'SQL',
    kind: 'database',
    pattern: '\\bsql\\b',
  },
  {
    skill: 'Java',
    kind: 'language',
    pattern: '\\bjava\\b',
  },
  {
    skill: 'JavaScript',
    kind: 'language',
    pattern: '\\bjavascript\\b',
  },
  {
    skill: 'TypeScript',
    kind: 'language',
    pattern: '\\btypescript\\b',
  },
  {
    skill: 'C#',
    kind: 'language',
    pattern: '(^|[^a-z0-9_])c#',
  },
  {
    skill: 'C++',
    kind: 'language',
    pattern: '(^|[^a-z0-9_])c\\+\\+',
  },
  {
    skill: 'Go',
    kind: 'language',
    pattern:
      '\\bgolang\\b|(?:^|[,/(;:] ?|(?:och|and|or|eller|samt) )go(?: ?[,/);.]| (?:och|and|or|eller|samt)\\b|$)',
  },
  {
    skill: 'R',
    kind: 'language',
    pattern:
      '\\brstudio\\b|(?:^|[,/(;:] ?|(?:och|and|or|eller|samt) )r(?: ?[,/);.]| (?:och|and|or|eller|samt)\\b|$)',
  },
  {
    skill: '.NET',
    kind: 'framework',
    pattern: '(^|[^a-z0-9_])\\.net\\b|\\bdotnet\\b',
  },
  {
    skill: 'React',
    kind: 'framework',
    pattern: '\\breact(?:\\.js)?\\b',
  },
  {
    skill: 'Angular',
    kind: 'framework',
    pattern: '\\bangular\\b',
  },
  {
    skill: 'Django',
    kind: 'framework',
    pattern: '\\bdjango\\b',
  },
  {
    skill: 'Spring',
    kind: 'framework',
    pattern:
      '\\bspring[ -]?(?:boot|framework|cloud|security|mvc|batch|data)\\b|\\bjava ?/ ?spring\\b',
  },
  {
    skill: 'Node.js',
    kind: 'framework',
    pattern: '\\bnode\\.?js\\b',
  },
  {
    skill: 'Azure',
    kind: 'cloud',
    pattern: '\\bazure\\b',
  },
  {
    skill: 'AWS',
    kind: 'cloud',
    pattern: '\\baws\\b|amazon web services',
  },
  {
    skill: 'Google Cloud',
    kind: 'cloud',
    pattern: '\\bgcp\\b|google cloud',
  },
  {
    skill: 'PostgreSQL',
    kind: 'database',
    pattern: '\\bpostgres(?:ql)?\\b',
  },
  {
    skill: 'MongoDB',
    kind: 'database',
    pattern: '\\bmongodb\\b',
  },
  {
    skill: 'Databricks',
    kind: 'platform',
    pattern: '\\bdatabricks\\b',
  },
  {
    skill: 'Docker',
    kind: 'platform',
    pattern: '\\bdocker\\b',
  },
  {
    skill: 'Kubernetes',
    kind: 'platform',
    pattern: '\\bkubernetes\\b',
  },
  {
    skill: 'Power BI',
    kind: 'platform',
    pattern: '\\bpower bi\\b',
  },
  {
    skill: 'CI/CD',
    kind: 'practice',
    pattern: '\\bci\\s*/\\s*cd\\b',
  },
  {
    skill: 'Git',
    kind: 'practice',
    pattern: '\\bgit\\b',
  },
  {
    skill: 'PySpark',
    kind: 'framework',
    pattern: '\\bpyspark\\b',
  },
  {
    skill: 'Delta Lake',
    kind: 'platform',
    pattern: '\\bdelta lake\\b',
  },
  {
    skill: 'dbt',
    kind: 'platform',
    pattern: '\\bdbt(?: core)?\\b',
  },
  {
    skill: 'DuckDB',
    kind: 'database',
    pattern: '\\bduckdb\\b',
  },
  {
    skill: 'Parquet',
    kind: 'platform',
    pattern: '\\bparquet\\b',
  },
  {
    skill: 'ETL/ELT',
    kind: 'practice',
    pattern: '\\betl\\b|\\belt\\b',
  },
  {
    skill: 'REST API',
    kind: 'practice',
    pattern: '\\brest(?:ful)?[ -]+apis?\\b',
  },
  {
    skill: 'Databricks Workflows',
    kind: 'platform',
    pattern: '\\bdatabricks workflows\\b',
  },
  {
    skill: 'data modeling',
    kind: 'practice',
    pattern:
      '\\bdata model(?:l?ing)\\b|datamodellering|stjärnschema|star schema',
  },
  {
    skill: 'NLP',
    kind: 'practice',
    pattern: '\\bnlp\\b|natural language processing',
  },
  {
    skill: 'UMAP',
    kind: 'practice',
    pattern: '\\bumap\\b',
  },
  {
    skill: 'HDBSCAN',
    kind: 'practice',
    pattern: '\\bhdbscan\\b',
  },
  {
    skill: 'sentence-transformers',
    kind: 'framework',
    pattern: '\\bsentence[ -]transformers\\b',
  },
  {
    skill: 'MLflow',
    kind: 'platform',
    pattern: '\\bmlflow\\b',
  },
  {
    skill: 'DAX',
    kind: 'language',
    pattern: '\\bdax\\b',
  },
  {
    skill: 'Microsoft Fabric',
    kind: 'platform',
    pattern: '\\b(?:microsoft|ms) fabric\\b',
  },
  {
    skill: 'Cloudflare',
    kind: 'cloud',
    pattern: '\\bcloudflare\\b',
  },
  {
    skill: 'GitHub Actions',
    kind: 'practice',
    pattern: '\\bgithub actions\\b',
  },
  {
    skill: 'Scala',
    kind: 'language',
    pattern: '\\bscala\\b',
  },
  {
    skill: 'Rust',
    kind: 'language',
    pattern: '\\brust\\b',
  },
  {
    skill: 'Terraform',
    kind: 'platform',
    pattern: '\\bterraform\\b',
  },
  {
    skill: 'Linux',
    kind: 'platform',
    pattern: '\\blinux\\b',
  },
  {
    skill: 'Spark SQL',
    kind: 'language',
    pattern: '\\bspark sql\\b',
  },
  {
    skill: 'pandas',
    kind: 'framework',
    pattern: '\\bpandas\\b',
  },
  {
    skill: 'pytest',
    kind: 'practice',
    pattern: '\\bpytest\\b',
  },
  {
    skill: 'Playwright',
    kind: 'practice',
    pattern: '\\bplaywright\\b',
  },
  {
    skill: 'Vite',
    kind: 'framework',
    pattern: '\\bvite\\b',
  },
  {
    skill: 'Azure DevOps',
    kind: 'practice',
    pattern: '\\bazure devops\\b',
  },
  {
    skill: 'incremental loads',
    kind: 'practice',
    pattern: '\\bincremental(?: loads?)\\b|inkrementell',
  },
  {
    skill: 'machine learning',
    kind: 'practice',
    pattern: '\\bmachine learning\\b|maskininlärning',
  },
  {
    skill: 'deep learning',
    kind: 'practice',
    pattern: '\\bdeep learning\\b|djupinlärning',
  },
  {
    skill: 'OAI-PMH',
    kind: 'practice',
    pattern: '\\boai-pmh\\b',
  },
  {
    skill: 'graph databases',
    kind: 'database',
    pattern: '\\bgraph ?databas\\w*|\\bgrafdatabas\\w*',
  },
  {
    skill: 'Neo4j',
    kind: 'database',
    pattern: '\\bneo4j\\b',
  },
  {
    skill: 'knowledge graphs',
    kind: 'practice',
    pattern: '\\bknowledge ?graphs?\\b|\\bkunskapsgraf\\w*',
  },
  {
    skill: 'ontologies',
    kind: 'practice',
    pattern: '\\bontolog\\w*',
  },
  {
    skill: 'RDF/SPARQL',
    kind: 'practice',
    pattern: '\\brdf\\b|\\bsparql\\b',
  },
  {
    skill: 'Snowflake',
    kind: 'platform',
    pattern: '\\bsnowflake\\b',
  },
  {
    skill: 'Kafka',
    kind: 'platform',
    pattern: '\\bkafka\\b',
  },
  {
    skill: 'Spark',
    kind: 'framework',
    pattern: '\\bspark\\b',
  },
  {
    skill: 'Airflow',
    kind: 'platform',
    pattern: '\\bairflow\\b',
  },
  {
    skill: 'BigQuery',
    kind: 'database',
    pattern: '\\bbigquery\\b',
  },
  {
    skill: 'Qlik',
    kind: 'platform',
    pattern: '\\bqlik',
  },
  {
    skill: 'SQL Server',
    kind: 'database',
    pattern: '\\bsql server\\b|\\bmssql\\b|\\bt-?sql\\b',
  },
  {
    skill: 'Oracle',
    kind: 'database',
    pattern: '\\boracle\\b',
  },
  {
    skill: 'MySQL',
    kind: 'database',
    pattern: '\\bmysql\\b',
  },
  {
    skill: 'Redis',
    kind: 'database',
    pattern: '\\bredis\\b',
  },
  {
    skill: 'Elasticsearch',
    kind: 'database',
    pattern: '\\belastic ?search\\b',
  },
  {
    skill: 'NoSQL',
    kind: 'database',
    pattern: '\\bnosql\\b',
  },
  {
    skill: 'PHP',
    kind: 'language',
    pattern: '\\bphp\\b',
  },
  {
    skill: 'Kotlin',
    kind: 'language',
    pattern: '\\bkotlin\\b',
  },
  {
    skill: 'Swift',
    kind: 'language',
    pattern: '\\bswift\\b',
  },
  {
    skill: 'Ruby',
    kind: 'language',
    pattern: '\\bruby\\b',
  },
  {
    skill: 'MATLAB',
    kind: 'language',
    pattern: '\\bmatlab\\b',
  },
  {
    skill: 'Bash',
    kind: 'language',
    pattern: '\\bbash\\b',
  },
  {
    skill: 'PowerShell',
    kind: 'language',
    pattern: '\\bpowershell\\b',
  },
  {
    skill: 'HTML',
    kind: 'language',
    pattern: '\\bhtml5?\\b',
  },
  {
    skill: 'CSS',
    kind: 'language',
    pattern: '\\bcss3?\\b',
  },
  {
    skill: 'GraphQL',
    kind: 'language',
    pattern: '\\bgraphql\\b',
  },
  {
    skill: 'Vue',
    kind: 'framework',
    pattern: '\\bvue(?:\\.?js)?\\b',
  },
  {
    skill: 'Next.js',
    kind: 'framework',
    pattern: '\\bnext\\.?js\\b',
  },
  {
    skill: 'ASP.NET',
    kind: 'framework',
    pattern: '\\basp\\.net\\b',
  },
  {
    skill: 'Entity Framework',
    kind: 'framework',
    pattern: '\\bentity framework\\b',
  },
  {
    skill: 'Blazor',
    kind: 'framework',
    pattern: '\\bblazor\\b',
  },
  {
    skill: 'FastAPI',
    kind: 'framework',
    pattern: '\\bfastapi\\b',
  },
  {
    skill: 'Quarkus',
    kind: 'framework',
    pattern: '\\bquarkus\\b',
  },
  {
    skill: 'React Native',
    kind: 'framework',
    pattern: '\\breact native\\b',
  },
  {
    skill: 'PyTorch',
    kind: 'framework',
    pattern: '\\bpytorch\\b',
  },
  {
    skill: 'TensorFlow',
    kind: 'framework',
    pattern: '\\btensorflow\\b',
  },
  {
    skill: 'Cypress',
    kind: 'practice',
    pattern: '\\bcypress\\b',
  },
  {
    skill: 'Selenium',
    kind: 'practice',
    pattern: '\\bselenium\\b',
  },
  {
    skill: 'JUnit',
    kind: 'practice',
    pattern: '\\bjunit\\b',
  },
  {
    skill: 'SonarQube',
    kind: 'practice',
    pattern: '\\bsonarqube\\b',
  },
  {
    skill: 'Android',
    kind: 'platform',
    pattern: '\\bandroid\\b',
  },
  {
    skill: 'iOS',
    kind: 'platform',
    pattern: '\\bios\\b',
  },
  {
    skill: 'Ansible',
    kind: 'platform',
    pattern: '\\bansible\\b',
  },
  {
    skill: 'Jenkins',
    kind: 'practice',
    pattern: '\\bjenkins\\b',
  },
  {
    skill: 'GitLab',
    kind: 'practice',
    pattern: '\\bgitlab\\b',
  },
  {
    skill: 'GitHub',
    kind: 'practice',
    pattern: '\\bgithub\\b',
  },
  {
    skill: 'Bitbucket',
    kind: 'practice',
    pattern: '\\bbitbucket\\b',
  },
  {
    skill: 'Maven',
    kind: 'practice',
    pattern: '\\bmaven\\b',
  },
  {
    skill: 'Jira',
    kind: 'platform',
    pattern: '\\bjira\\b',
  },
  {
    skill: 'Helm',
    kind: 'platform',
    pattern: '\\bhelm\\b',
  },
  {
    skill: 'Argo CD',
    kind: 'platform',
    pattern: '\\bargo ?cd\\b',
  },
  {
    skill: 'OpenShift',
    kind: 'platform',
    pattern: '\\bopenshift\\b',
  },
  {
    skill: 'VMware',
    kind: 'platform',
    pattern: '\\bvmware\\b',
  },
  {
    skill: 'Grafana',
    kind: 'platform',
    pattern: '\\bgrafana\\b',
  },
  {
    skill: 'Prometheus',
    kind: 'platform',
    pattern: '\\bprometheus\\b',
  },
  {
    skill: 'Citrix',
    kind: 'platform',
    pattern: '\\bcitrix\\b',
  },
  {
    skill: 'Puppet',
    kind: 'platform',
    pattern: '\\bpuppet\\b',
  },
  {
    skill: 'Active Directory',
    kind: 'platform',
    pattern: '\\bactive directory\\b',
  },
  {
    skill: 'Entra ID',
    kind: 'platform',
    pattern: '\\bentra id\\b|\\bazure ad\\b|\\bazure active directory\\b',
  },
  {
    skill: 'Windows Server',
    kind: 'platform',
    pattern: '\\bwindows server\\b',
  },
  {
    skill: 'SharePoint',
    kind: 'platform',
    pattern: '\\bsharepoint\\b',
  },
  {
    skill: 'Microsoft Intune',
    kind: 'platform',
    pattern: '\\bintune\\b',
  },
  {
    skill: 'SCCM',
    kind: 'platform',
    pattern: '\\bsccm\\b|\\bmecm\\b',
  },
  {
    skill: 'Microsoft Dynamics 365',
    kind: 'platform',
    pattern: '\\bdynamics 365\\b|\\bmicrosoft dynamics\\b|\\bd365\\b',
  },
  {
    skill: 'Power Platform',
    kind: 'platform',
    pattern: '\\bpower platform\\b|\\bpower ?apps\\b|\\bpower automate\\b',
  },
  {
    skill: 'ServiceNow',
    kind: 'platform',
    pattern: '\\bservicenow\\b',
  },
  {
    skill: 'SAP',
    kind: 'platform',
    pattern: '\\bsap\\b',
  },
  {
    skill: 'Salesforce',
    kind: 'platform',
    pattern: '\\bsalesforce\\b',
  },
  {
    skill: 'Excel',
    kind: 'platform',
    pattern:
      '(?:^|[,/(;:•-] ?|(?:ms|microsoft|i|med|av|och|samt|eller|in|with|using|and|or) )excel\\b|\\bexcel[- ](?:makro|macro|ark|sheet|fil|rapport|modell|vba)\\w*',
  },
  {
    skill: 'Azure Functions',
    kind: 'cloud',
    pattern: '\\bazure functions\\b',
  },
  {
    skill: 'Azure Data Factory',
    kind: 'platform',
    pattern: '\\bazure data factory\\b|\\bdata factory\\b',
  },
  {
    skill: 'SSIS',
    kind: 'platform',
    pattern: '\\bssis\\b',
  },
  {
    skill: 'RabbitMQ',
    kind: 'platform',
    pattern: '\\brabbitmq\\b',
  },
  {
    skill: 'RTOS',
    kind: 'platform',
    pattern: '\\brtos\\b',
  },
  {
    skill: 'Embedded Linux',
    kind: 'platform',
    pattern: '\\bembedded linux\\b',
  },
  {
    skill: 'Bicep',
    kind: 'practice',
    pattern: '\\bbicep\\b',
  },
  {
    skill: 'infrastructure as code',
    kind: 'practice',
    pattern: '\\binfrastructure as code\\b|\\biac\\b',
  },
  {
    skill: 'serverless',
    kind: 'practice',
    pattern: '\\bserverless\\b',
  },
  {
    skill: 'microservices',
    kind: 'practice',
    pattern: '\\bmicro ?services?\\b|\\bmikrotjänst',
  },
  {
    skill: 'Scrum',
    kind: 'practice',
    pattern: '\\bscrum\\b',
  },
  {
    skill: 'Kanban',
    kind: 'practice',
    pattern: '\\bkanban\\b',
  },
  {
    skill: 'agile',
    kind: 'practice',
    pattern: '\\bagile\\b|\\bagil(?:a|t)\\b',
  },
  {
    skill: 'TDD',
    kind: 'practice',
    pattern: '\\btdd\\b|\\btest[ -]driven\\b',
  },
  {
    skill: 'OAuth',
    kind: 'practice',
    pattern: '\\boauth\\b',
  },
  {
    skill: 'OpenID Connect',
    kind: 'practice',
    pattern: '\\bopenid connect\\b|\\boidc\\b',
  },
  {
    skill: 'SAML',
    kind: 'practice',
    pattern: '\\bsaml\\b',
  },
  {
    skill: 'TCP/IP',
    kind: 'practice',
    pattern: '\\btcp ?/ ?ip\\b',
  },
  {
    skill: 'DNS',
    kind: 'practice',
    pattern: '\\bdns\\b',
  },
  {
    skill: 'VPN',
    kind: 'practice',
    pattern: '\\bvpn\\b',
  },
  {
    skill: 'MQTT',
    kind: 'practice',
    pattern: '\\bmqtt\\b',
  },
  {
    skill: 'computer vision',
    kind: 'practice',
    pattern: '\\bcomputer vision\\b|\\bdatorseende\\b',
  },
  {
    skill: 'MLOps',
    kind: 'practice',
    pattern: '\\bmlops\\b',
  },
  {
    skill: 'LLM',
    kind: 'practice',
    pattern: '\\bllms?\\b|\\blarge language models?\\b|\\bspråkmodell',
  },
  {
    skill: 'generative AI',
    kind: 'practice',
    pattern: '\\bgenerativ\\w* ai\\b|\\bgen ?ai\\b',
  },
  {
    skill: 'RAG',
    kind: 'practice',
    pattern: '\\brag\\b|\\bretrieval[ -]augmented',
  },
  {
    skill: 'Copilot',
    kind: 'platform',
    pattern: '\\bcopilot\\b',
  },
  {
    skill: 'OpenAI',
    kind: 'platform',
    pattern: '\\bopenai\\b',
  },
  {
    skill: 'requirements management',
    kind: 'practice',
    pattern:
      '\\bkravhantering\\b|\\brequirements (?:management|engineering)\\b',
  },
  {
    skill: 'DevOps',
    kind: 'practice',
    pattern: '\\bdevops\\b',
  },
  {
    skill: 'GDPR',
    kind: 'practice',
    pattern: '\\bgdpr\\b',
  },
  {
    skill: 'Microsoft 365',
    kind: 'platform',
    pattern: '\\b(?:microsoft|ms) 365\\b|\\bm365\\b|\\boffice 365\\b',
  },
  {
    skill: 'ITIL',
    kind: 'practice',
    pattern: '\\bitil\\b',
  },
  {
    skill: 'AI Agents',
    kind: 'practice',
    pattern: '\\bai[- ]agents?\\b|\\bagentic ai\\b|\\bai[- ]agenter\\b',
  },
  {
    skill: 'IAM',
    kind: 'practice',
    pattern: '\\biam\\b|\\bidentity and access management\\b',
  },
  {
    skill: 'C',
    kind: 'language',
    pattern:
      '\\bc/c\\+\\+\\b|\\bc\\+\\+/c\\b|\\bansi c\\b|\\bembedded c\\b|\\bc-programmering\\b|\\bc programming\\b|\\bprogramming in c\\b|\\bprogrammering i c\\b',
  },
  {
    skill: 'Claude',
    kind: 'platform',
    pattern: '\\bclaude\\b|\\banthropic\\b',
  },
  {
    skill: 'GitOps',
    kind: 'practice',
    pattern: '\\bgitops\\b',
  },
  {
    skill: 'ISO 27001',
    kind: 'practice',
    pattern: '\\biso ?27001\\b',
  },
  {
    skill: 'Cisco',
    kind: 'platform',
    pattern: '\\bcisco\\b',
  },
  {
    skill: 'DevSecOps',
    kind: 'practice',
    pattern: '\\bdevsecops\\b',
  },
  {
    skill: 'NIS2',
    kind: 'practice',
    pattern: '\\bnis ?2\\b',
  },
  {
    skill: 'MCP',
    kind: 'practice',
    pattern:
      '\\bmodel context protocol\\b|\\bmcp[- ]?(?:server|client|tool)s?\\b',
  },
  {
    skill: 'OpenTelemetry',
    kind: 'platform',
    pattern: '\\bopentelemetry\\b|\\botel\\b',
  },
  {
    skill: 'Confluence',
    kind: 'platform',
    pattern: '\\bconfluence\\b',
  },
  {
    skill: 'PKI',
    kind: 'practice',
    pattern: '\\bpki\\b|\\bpublic key infrastructure\\b',
  },
  {
    skill: 'Zero Trust',
    kind: 'practice',
    pattern: '\\bzero trust\\b',
  },
  {
    skill: 'FPGA',
    kind: 'platform',
    pattern: '\\bfpga\\b',
  },
  {
    skill: 'TOGAF',
    kind: 'practice',
    pattern: '\\btogaf\\b',
  },
  {
    skill: 'Figma',
    kind: 'platform',
    pattern: '\\bfigma\\b',
  },
  {
    skill: 'Yocto',
    kind: 'platform',
    pattern: '\\byocto\\b',
  },
  {
    skill: 'AWS CloudFormation',
    kind: 'platform',
    pattern: '\\bcloudformation\\b',
  },
  {
    skill: 'ELK Stack',
    kind: 'platform',
    pattern: '\\belk[- ]stack\\b|\\blogstash\\b|\\bkibana\\b',
  },
  {
    skill: 'AUTOSAR',
    kind: 'platform',
    pattern: '\\bautosar\\b',
  },
  {
    skill: 'OWASP',
    kind: 'practice',
    pattern: '\\bowasp\\b',
  },
  {
    skill: 'DynamoDB',
    kind: 'database',
    pattern: '\\bdynamodb\\b',
  },
  {
    skill: 'Azure Synapse',
    kind: 'platform',
    pattern: '\\bazure synapse\\b|\\bsynapse analytics\\b',
  },
  {
    skill: 'SIEM/SOAR',
    kind: 'practice',
    pattern:
      '\\bsiem\\b|\\bsiem/soar\\b|\\bsoar[- ](?:platform|tool|solution|system)\\b',
  },
  {
    skill: 'OpenAPI/Swagger',
    kind: 'practice',
    pattern: '\\bopenapi\\b|\\bswagger\\b',
  },
  {
    skill: 'AWS Lambda',
    kind: 'cloud',
    pattern: '\\baws lambda\\b',
  },
  {
    skill: 'LangChain',
    kind: 'framework',
    pattern: '\\blangchain\\b',
  },
  {
    skill: 'Tableau',
    kind: 'platform',
    pattern: '\\btableau\\b',
  },
  {
    skill: 'HashiCorp Vault',
    kind: 'platform',
    pattern: '\\bhashicorp vault\\b|\\bvault by hashicorp\\b',
  },
  {
    skill: 'scikit-learn',
    kind: 'framework',
    pattern: '\\bscikit-learn\\b|\\bsklearn\\b',
  },
  {
    skill: 'Splunk',
    kind: 'platform',
    pattern: '\\bsplunk\\b',
  },
  {
    skill: 'gRPC',
    kind: 'practice',
    pattern: '\\bgrpc\\b',
  },
  {
    skill: 'LangGraph',
    kind: 'framework',
    pattern: '\\blanggraph\\b',
  },
  {
    skill: 'Datadog',
    kind: 'platform',
    pattern: '\\bdatadog\\b',
  },
  {
    skill: 'Tailwind CSS',
    kind: 'framework',
    pattern: '\\btailwind(?:\\s*css)?\\b',
  },
  {
    skill: 'Apache Iceberg',
    kind: 'platform',
    pattern:
      '\\bapache iceberg\\b|\\biceberg[- ](?:table|format|catalog|lakehouse)\\b',
  },
  {
    skill: 'ClickHouse',
    kind: 'database',
    pattern: '\\bclickhouse\\b',
  },
  {
    skill: 'Amazon Redshift',
    kind: 'database',
    pattern: '\\b(?:amazon |aws )?redshift\\b',
  },
  {
    skill: 'Apache Flink',
    kind: 'framework',
    pattern: '\\b(?:apache )?flink\\b',
  },
  {
    skill: 'Dagster',
    kind: 'platform',
    pattern: '\\bdagster\\b',
  },
  {
    skill: 'Polars',
    kind: 'framework',
    pattern: '\\bpolars\\b',
  },
] as const

/** Canonical role profile patterns aligned with platform/helpers/job_roles.py. */
export const ROLE_TAXONOMY: readonly { role: string; pattern: string }[] = [
  { role: 'analytics_engineer', pattern: 'analytics.?engineer' },
  {
    role: 'data_engineer',
    pattern:
      'data.?engineer|dataingenjör|data.?platform|dataplattform|\\betl\\b|data.?warehouse|\\bdwh\\b|data.?arkitekt|data.?architect',
  },
  { role: 'data_scientist', pattern: 'data.?scien\\w*|datavetare' },
  {
    role: 'ml_engineer',
    pattern:
      'machine.?learning|\\bml.?(?:engineer|ops)|mlops|maskininlärning|deep.?learning|djupinlärning|computer.?vision|\\bllm\\b|\\bgen[- ]?ai\\b',
  },
  {
    role: 'bi_developer',
    pattern: '\\bbi\\b|business intelligence|power bi|rapportutvecklare',
  },
  {
    role: 'data_analyst',
    pattern: 'data.?anal|\\w*analytiker\\b|\\banalyst\\b',
  },
  {
    role: 'frontend_developer',
    pattern: 'front.?end|react|ux.?utvecklare|webbutvecklare',
  },
  {
    role: 'systems_developer',
    pattern:
      'full.?stack|back.?end|systemutvecklare|mjukvaruutvecklare|software (?:engineer|developer)|\\bdeveloper\\b|\\bprogrammerare\\b',
  },
] as const
