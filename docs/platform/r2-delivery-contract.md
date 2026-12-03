# Versionsbunden dataleverans från R2

Hur `platform/helpers/publish/release.py` publicerar en leveransgrupp som en version i R2.
Workflowen publicerar releaser enligt detta kontrakt, och webbplatsen läser all sin data ur dem:
ett produktionsbygge läser aktivmanifestet (`PRODUCTION_MANIFEST` i `frontend/src/dataSource.ts`).
Ingen data ligger i Git.
Vilka ämnen som hör till vilken grupp och när de
körs står i [pipeline.md](pipeline.md). Hur sajten hittar sina filer står i
[storage-and-serving.md](storage-and-serving.md). Innehållskontrollen för `jobs` står i
[delivery-validation.md](delivery-validation.md).

## CLI och gruppägarskap

`platform/helpers/publish/release.py` publicerar godkända exporter från en uttrycklig
stagingrot. Roten kan vara `frontend/public/data` eller `warehouse/delivery/public`.
Alla paths i spec och manifest är relativa till dataroten, exempelvis
`jobs/market.json` och `workers-ai/sfs/meta.json`.

```sh
python -m helpers.publish.release materialize --root warehouse/delivery/public --spec platform/configs/delivery/jobs.json --catalog frontend/public/data/catalog.json
python -m helpers.publish.release publish --group jobs --root warehouse/delivery/public --spec platform/configs/delivery/jobs.json
```

Exportören skriver sina nya resultat i stagingroten före `publish`. Materialisering
behövs när en grupp också omfattar filer som tidigare flyttats till R2. Befintliga
lokala exporter ersätts aldrig av materialiseringen. Kommandot läser tillbaka
saknade filer, kontrollerar hash och storlek och skriver bara verifierade bytes.
Ett avbrott kan lämna en delvis fylld stagingrot, men påverkar inget aktivmanifest.

För återställning före ny ingestion finns `materialize --prefer-active`. Flaggan
ersätter även befintliga lokala filer med gruppens aktiva hashverifierade bytes.
Materialisering efter en ny export ska använda standardläget,
som bevarar färska lokala filer. Om filen ännu inte har en aktiv R2-version
behåller även `--prefer-active` en befintlig lokal export.

`publish --code-sha` accepterar en Git-SHA. Utan flaggan återanvänds
`warehouse_store.git_commit()`. Resultatet är JSON på stdout och fel ger exitkod 1.
Uppladdningsklienten läser samma R2-miljövariabler som `upload.py`.

Grupperna ersätts som helheter. `job-assistant` äger jobbsökets filer, `jobs` marknadsfilerna
(`jobs/market.json`, `jobs/market-weekly.json`), `jobs-analysis` arkivanalysen, `allegora`
lagkorpusarna (`workers-ai/{sfs,ai-act-sv,ai-act-en}/*`) och `home` startsidans bakgrund. Varje
grupps urval ligger i `platform/configs/delivery/`.

Två grupper får aldrig äga samma logiska path. `files`, `include` och `exclude`
ska uttrycka filägarskapet, inklusive index, shardfiler, alla Parquetdelar och
filer för nedladdning. Att katalogen omfattar en fil betyder inte att den är
tillåten att publicera utan gruppens explicita urval.

## Spec version 2

```json
{
  "schema_version": 2,
  "files": ["jobs/market.json", "jobs/market-weekly.json"],
  "schemas": {"jobs/market.json": "platform/schemas/delivery/market.json"}
}
```

`files` kräver att varje fil finns. `include` och `exclude` är fnmatch-mönster:
`workers-ai/sfs/*` matchar även underkataloger; `*` täcker hela stagingroten.
Varje include måste matcha minst en känd fil. Urvalet omfattar både lokala filer
och katalogiserade, offloadade paths. En saknad vald fil stoppar publiceringen.
`exclude` tillämpas sist. Kontrollfilerna `catalog.json`, `delivery.json` och
`offloaded.json` får inte publiceras som dataset.

`optional_files` tillåter en fil som aldrig har funnits att vara frånvarande.
En fil som finns lokalt, i katalogen eller i gruppens tidigare aktiva leverans
får däremot inte tappas av misstag. Saknade tidigare filer ska materialiseras.

`schemas` mappar JSON-path till ett lokalt JSON Schema. `checks` är en lista av
argv-listor; `{root}` ersätts med stagingrotens absoluta path. De körs utan shell,
före uppladdningen. Källorna till kontrollskripten och schemana stannar lokalt;
manifestet innehåller inga lokala sökvägar eller kommandon.

Alla JSON-filer parsas med förbud mot NaN/Infinity. Parquet läses med befintlig
PyArrow. Efter kontrollerna kontrolleras att de frysta exportbytesen inte
ändrades på disk. Befintliga specialkontroller kan kopplas in genom `checks`.

`references` mappar en fil till andra paths som måste ingå i samma grupp.
Dokumentindex med `path`, `index_path` eller `shard_path` kontrolleras automatiskt. Relativa indexpaths löses mot
den närmaste produktroten. Alla filer som hör ihop ska följa med gruppen.

`dependencies` mappar andra gruppnamn till fullständiga release-id:n, 64 hextecken.
Både den nya gruppens beroenden och befintliga gruppers beroenden kontrolleras
mot hela kandidaten. En uppdatering som gör en befintlig konsument inkompatibel
stoppas. Ämnen med täta korsproduktberoenden ska ligga i samma grupp, eller
publiceras och aktiveras tillsammans som ett bundle med låsta versioner.
`coverage` accepterar endast datumsträngar för `generated_at`,
`latest_complete_day`, `last_month`, `period_start` och `period_end`.

## Objekten och aktiveringsordningen

```text
releases/<group>/<release>/files/<logical-path>
releases/<group>/<release>/indexes/<exact-payload-sha256>.json
releases/<group>/<release>/manifest.json
manifests/current.json
```

Release-id är SHA-256 över de exakta filhasharna, beroendeversionerna och
kontrollkontraktet. Gruppmanifestet har `schema_version`, `group`, `release`,
`published_at`, `code_sha`, `coverage`, `dependencies`, `files`, `indexes`, `dq`
och `reconcile`. Varje filpost har `key`, `sha256` och `bytes`. Gruppmanifestet läses
av publishern, inte av browsern.

`dq` och `reconcile` skrivs av `platform/helpers/validation/dq_gate.py` efter `prepare` och
före första uppladdningen. `dq` sammanfattar `platform/target/<target>/run_results.json`
för varje subject i `pipeline.yml` med samma `group` och ett dbt-steg: status
`pass`, `warn`, `error` eller `not_run`, testantal, `failing` och `warnings`.
`error` (en nod med `fail`, `error` eller `skipped`) stoppar publiceringen. Saknas
resultatfil för hela gruppen blir det `not_run` med
`reason`, och publiceringen fortsätter. Har bara några subjects resultat stoppar ett saknat
subject publiceringen som `error` med listan `not_run`, om det inte är markerat `manual` i
`pipeline.yml`.
Bara det sista dbt-steget i ett subject lämnar en resultatfil. `reconcile.rows`
har radantal per JSON-array, `rows`/`data`/`items`-array och Parquetfil. `checks` jämför
bara där exportören redan skrivit källtabellens antal bredvid en publicerad path; avvikelse stoppar. Annars är status `counts_only`.

`reconcile.rows` jämförs också med den aktiva releasens. En fil med minst 100 rader får tappa
högst 30 % per release, och en borttagen fil räknas som noll rader. Större tapp stoppar
publiceringen före uppladdning, om inte `PORTFOLIO_ALLOW_ROW_DROP` namnger filens logiska path
(kommaseparerat). Ett tillåtet tapp skrivs i `reconcile.drops`. Workers AI:s passagelistor
räknas genom `items`. `jobs/market.json` och filerna i `job-assistant` är objekt utan de
nycklarna, och punktfilerna i `jobs-analysis` byter path varje körning, så där kan spärren inte
slå till. De vilar på sina egna valideringar. Små filer som specen namnger under
`count_rows` kontrolleras oavsett storlek, och listorna som anges där räknas i stället för raderna:
`jobs/employer-top.json` räknar sina arbetsgivare, `jobs/rising-terms.json` sina stigande och
fallande termer, och `job-assistant/time-to-close.json` sina rader.

`pipeline.py run --only publish` kräver samma fullständighet som en vanlig körning: saknas ett
subject som inte är `manual` hoppas gruppen över och körningen misslyckas. `data-heartbeat.yml`
jämför gruppens `published_at` i `manifests/current.json` med subjectets `fresh_within`. Samma
bytes behåller publiceringstiden, så en grupp vars data inte ändrats inom gränsen räknas som
inaktuell.

Fälten ingår inte i release-id: samma bytes ger samma release, och ett redan
uppladdat manifest behåller sina ursprungliga `dq` och `reconcile`.

```json
"dq": {"status": "warn", "scope": "dbt build of each subject in the group",
       "subjects": {"market": {"status": "warn", "generated_at": "2026-10-22T06:00:00Z",
         "invocation_id": "…", "tests": {"pass": 41, "warn": 1, "error": 0, "skip": 0},
         "failing": [], "warnings": ["test.portfolio.…"]}}},
"reconcile": {"status": "counts_only", "rows": {"jobs/market.json": 1}, "checks": {}}
```

Publishern fryser och validerar gruppen, laddar upp filer med villkorad create,
läser tillbaka varje payload och kontrollerar hash och storlek. Därefter görs
samma kontroll för filindex och gruppmanifest. Oförändrade objekt återanvänds
efter faktisk återläsning. Metadatahash ensam räcker inte.

Aktivmanifestet har `schema_version: 2`, `snapshot`, `activated_at`, `groups` och
`routes`. En grupppekare har `key`, `sha256`, `bytes`, `release`, `published_at`
och `dependencies`. En route har `first`, `last`, `group` och `index`, där index
pekar på en hashverifierad JSON-fil med högst 100 filposter. `first` och `last`
är inkluderande lexikografiska gränser över logiska paths. Browsern hämtar bara
index för efterfrågade paths. En startsida behöver inte hämta hela katalogen.

Aktiveringen återläser aktuellt snapshot, sammanfogar ersatta grupper och
kontrollerar ägarskap och beroenden. Sista skrivningen är en villkorad PUT av
`manifests/current.json`: `If-None-Match: *` första gången, annars `If-Match` med
föregående ETag. R2:s [S3-kontrakt](https://developers.cloudflare.com/r2/api/s3/api/)
stöder dessa villkor. Befintlig boto3-version accepterar båda parametrarna.

En konflikt ger fel utan en ovillkorad retry. Kör om från det aktuella snapshotet
och kontrollera beroenden på nytt. Publishern avvisar också en konkurrerande
ändring av samma grupp som inträffade under uppladdningen. Oberoende grupper som
uppdaterades före aktiveringsläsningen bevaras. Använd en workflowwriter per grupp
och köa körningar med `cancel-in-progress: false`; samtidiga bundleaktiveringar
ska samordnas med dessa writers. En automatisk retry får inte återanvända ett
utgånget beroendeval.

Upload- eller verifieringsfel före sista PUT lämnar tidigare aktiv leverans
oförändrad. Vid tappat svar efter den sista PUT-operationen kan utfallet vara
okänt för klienten: återläs aktuellt snapshot innan retry. Försök inte återställa
hela toppmanifestet ovillkorat, eftersom det kan radera en annan grupps uppdatering.
Misslyckade försök kan lämna oaktiverade versionsobjekt; ingen automatisk radering
eller offload ingår.

## Bootstrap och rollback

Använd `publish --stage-only` för varje grupp: kommandot returnerar en verifierad
grupppekare och skriver inget aktivmanifest. Samla release-id:n och kör därefter
`activate --release GROUP=RELEASE` en gång, med flaggan upprepad för alla grupper.
Kommandot verifierar åter filer och index och aktiverar hela kandidaten med en PUT.
Samma kommando kan uppdatera flera korsproduktgrupper tillsammans.

`rollback --group GROUP --release RELEASE` väljer en tidigare verifierad release.
Alla payloads och index läses tillbaka igen. Ägarskap, beroenden och villkorad
aktivering gäller även rollback. Ett saknat eller skadat gammalt objekt stoppar
återställningen. Oberoende grupper lämnas kvar. Per grupp behålls den aktiva
releasen och de två föregående godkända, som är rollbackmålen; se Öppet.

## Schemaövergång och frontend

Kataloggeneratorn har version 2 och använder exakt SHA-256 och exakt storlek för
nya filer, även CRLF och Parquet. Redan offloadade katalogposter i version 1
behåller sin version och markeras `sha256-crlf-normalized`. Materialisering
verifierar deras historiska CRLF-normaliserade hash, återställer originalbytesen
och låter nästa publish skapa en ny exakt hash. Detta är endast läskompatibilitet;
ny publicering normaliserar inga payloads.

`python -m helpers.publish.catalog --root STAGING` stöder annan exportrot.

Resolvern i `frontend/src/dataSource.ts` läser `manifests/current.json` i produktion
(`PRODUCTION_MANIFEST` i `dataSource.ts`; `VITE_R2_MANIFEST_URL` ersätter den). Lokalt och i CI läser den kopian som
`npm run data:restore` skriver. `VITE_DELIVERY_MODE=local` väljer uttryckligen lokala
`data/`-filer för utveckling och reproducerbara offlinefixtures. På localhost tillåts
saknat bootstrapmanifest och Parquetfallback för äldre lokala leveranser.

De två följande styckena beskriver liveläget som det är skrivet i koden. I liveläge
stoppar fel även på localhost och faller aldrig tillbaka till gamla lokala siffror.
Browsern låser toppsnapshotet och dess versionsadresser under sidans livstid.
JSON, index, Parquet och nedladdningar via `resolveDataUrl` använder samma lås.
`fetchData` ger ett fel med HTTP-status och leveransdatum. Saknad path eller
hashfel i ett index ger också fel. `objectStorageUrl` är kvar för separat driftstatus.

`refreshDelivery()` återvaliderar toppmanifestet och laddar om hela sidan när
snapshotet ändrats. Samma kontroll sker när en äldre flik blir synlig. Full
omladdning tömmer även komponenternas egna Promise-cacher och hindrar blandade
versioner. Ett refreshfel behåller tidigare snapshot och skickar `delivery-error`;
`deliveryState()` ger aktivt datum, gruppers publiceringsdatum och
`lastRefreshError`. Vyerna kan använda detta för daterad tidigare leverans och
felmeddelanden utan att byta datasource.

## Cache, browseråtkomst och driftberoenden

Versionsobjekt, index och gruppmanifest har
`Cache-Control: public, max-age=31536000, immutable`. Aktivmanifestet har
`no-cache, max-age=0, must-revalidate`; browsern använder `cache: no-cache`.
Cloudflares cache-regler måste respektera dessa headers. Frontendens `_headers`
styr inte R2-domänen. Separat driftstatus ska ha kort cache och aldrig ersätta
en datasetleverans.

Produktionsdomänen för data är `https://data.antonernstsson.com/`, satt som
repovariabeln `R2_PUBLIC_BASE`. En custom domain är vad
[R2 rekommenderar för produktion](https://developers.cloudflare.com/r2/buckets/public-buckets/).
GET och Range-preflight är kontrollerade med sajtens Origin.

Kontrollera CORS mot de verkliga produktions-, preview- och localhostorigins.
`infra/cloudflare/r2-cors.json` har GET/HEAD, Range och exponering av ETag,
Content-Length och Content-Range. Verifiera att den befintliga bucketens faktiska
konfiguration motsvarar filen och att nya previeworigins är täckta.
Nuvarande HyParquet-läsare hämtar hela den valda Parquetdelen; framtida Range-läsning
ska använda samma versionsadress. Autentiserad S3-återläsning bevisar inte CORS,
CDN-cache eller publik browseråtkomst.

Endast godkända publika exporter får väljas. Publishern avvisar traversal,
symlänkar som lämnar stagingroten, privata/raw/model-prefix och andra filformat
än JSON, CSV, Parquet, SVG, PNG och WebP. Manifestet innehåller endast publika logiska paths,
objektidentiteter, datum och kod-SHA; inga credentials, lokala källpaths eller
modell-/råartefakter. Befintliga privata lagringsflöden påverkas inte.

Ett avgränsat driftprov kan använda `--manifest-key manifests/smoke-NAME.json`
på samtliga CLI-kommandon. Använd en separat grupp, exempelvis
`smoke-r2-delivery`, och en liten godkänd fixture under en isolerad stagingrot.
Prova första publish, oförändrad publish, andra versionen och rollback med samma
separata manifestnyckel. Det skapar bara avgränsade smokeobjekt i bucketen;
`manifests/current.json` ska inte anges i ett sådant prov, och inget raderas
automatiskt efteråt.

## Retention

`platform/helpers/publish/retention.py` körs sist i `build-warehouse.yml` och
under samma skrivlås. Per grupp i `manifests/current.json` behålls den aktiva
releasen, varje release som ett annat `manifests/*.json` pekar på (smoke och
bootstrap) och de två senaste övriga godkända releaserna, ordnade efter när
`manifest.json` skrevs. De är rollbackmålen. Äldre godkända releaser raderas. Ett
releaseprefix utan `manifest.json` är en avbruten upload och raderas när alla dess
objekt är äldre än sju dagar. Utan `--apply` skrivs bara planen ut.

I `build-warehouse.yml` är steget en torrkörning: planen hamnar i stegets summary och
inget raderas. Den första riktiga körningen skulle radera många releaser ur den publika
bucketen på en gång, så ägaren granskar först en verklig plan. Därefter slås radering
på med repositoryvariabeln `RETENTION_APPLY` satt till `true` (Settings → Secrets and
variables → Actions → Variables), som lägger till `--apply`. Ta bort variabeln för att
gå tillbaka till torrkörning.

Kommandot avbryter innan något raderas om `current.json` saknas eller inte går att
läsa, eller om den aktiva releasen inte finns i listningen. Grupper som inte finns i
det aktiva manifestet och nycklar med okänd layout lämnas orörda. Manifesten raderas
före filerna, så ett avbrutet raderingsförsök lämnar ett ogodkänt prefix och aldrig
ett trasigt rollbackmål.

## Tester

- `frontend/tests/live-delivery.spec.ts`: valfri kontroll mot verkliga R2-hashar
  ([frontend/tests/README.md](../../frontend/tests/README.md)).
