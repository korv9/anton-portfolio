# Semantisk kontroll före dataleverans

`platform/helpers/validation/refresh_delivery.py` kontrollerar innehållet i gruppen `jobs`
(`jobs/market.json`) innan `release.py` publicerar den. Jobbsökets filer kontrolleras av
`platform/gold/job_assistant/export.py --check` och `features.py --check`. Publiceringens regler står
i [r2-delivery-contract.md](r2-delivery-contract.md).

## Anrop och resultat

`--root` är katalogen som innehåller `jobs/`, inte repositoryroten:

```sh
python platform/helpers/validation/refresh_delivery.py --group jobs --root frontend/public/data
python platform/helpers/validation/refresh_delivery.py --group jobs --root frontend/public/data --stream-state warehouse/raw/jobtech/stream/state.json
```

Kommandot körs i gruppens publiceringssteg i `platform/orchestration/pipeline.yml` och som `checks` i
`platform/configs/delivery/jobs.json`, så `release.py` kör det före uppladdningen. Det skriver inga
dataset, fyller inga luckor och gör inga API- eller R2-anrop.

Exitkod 0 och JSON-status `validated` betyder att kontrollerna passerade. Fel i data eller filer
ger exitkod 1 och JSON-status `failed` med ett kort `error`.

## Jobs

Kontrollerna följer `export_market.py`:

- Alla numeriska JSON-värden måste vara ändliga. NaN och Infinity avslås.
- `monthly` och `daily` har rader `[datum, annonser, vakanser]`. Datum måste vara
  kalendergiltiga, unika och strikt stigande inom varje fältserie. Månader måste
  vara avslutade; dagar måste ligga före dagens datum i Stockholm.
- Annons- och vakansräknare måste vara icke-negativa heltal. Boolean, decimaler
  och negativa värden avslås även i occupations, regions, conditions och archives.
- `last_month` är sista `monthly.all`-månaden. Dess år och månadsnummer ska stämma
  med `latest_year` och `ytd_months`. `years` ska vara den sorterade unika årlistan
  från `monthly.all`. Årsräknare får inte referera till andra år.
- Fältvärden får inte överstiga motsvarande `all`-värde när båda finns. Jämförelsen
  gäller månads- och dagsräknare, regionernas års-/YTD-räknare och conditions per
  år, kategori och etikett. YTD får inte överstiga motsvarande helårsräknare.
- Fält-, occupations- och regionidentifierare ska vara unika. Preliminary-månader
  ska finnas i den exporterade totala månadsserien.

Fält summeras inte till en tvingad totalsumma. Kontrollen kräver inga rader för
varje månad eller dag och skapar inga nollrader. `ytd_months` betyder senaste
kompletta månads kalendernummer enligt `int_market_periods`, inte antalet
observerade månadsrader. Utan `--stream-state` är detta en innehållskontroll av en
daterad leverans; den påstår inte att dagens stream har hämtats.

## Streamtäckning

Kontrollen bygger på ingestionens eget state: `complete_from` och `fetched_until` skrivs till state först efter
framgångsrika hämtfönster. Ingen ny `verified`-markör behövs.

`complete_from` ska vara ett giltigt kalenderdatum senast gårdagen i
`Europe/Stockholm`. `fetched_until` ska ha datum och klockslag, ligga från dagens
lokala midnatt till nu och aldrig i framtiden. Offsetlösa tidsstämplar tolkas som
Stockholmtid, precis som `ingest_stream.py`; offsetförsedda värden konverteras
till samma tidszon. Senaste kompletta dag är `fetched_until`-datum minus en dag.
Om filen dessutom har `last_complete_day` måste den stämma med den härledda dagen.
Exporterade dagsrader får inte ligga efter täckningens slut.

En senast observerad annons från förrgår godkänns när vattenmärket täcker gårdagen.
Noll annonser är alltså inget bevis på avbrott. Stale, saknat, ogiltigt eller
framtida vattenmärke avslås när `--stream-state` begärs. Detta verifierar det
angivna vattenmärkets struktur och färskhet, inte råfilernas hash, extern
fullständighet eller att state hör till just de exporterade bytesen.
