# Reading seniority from job ads: the benchmark

A third of the open jobs on jobBricks had no experience level. This benchmark tested whether a pretrained language model could read the level from the ad text. Six pretrained models, 31 training runs on a GPU and the existing Gemma step were judged against the same reviewed ads.

**Result:** no trained or zero-shot model is good enough to publish. Gemma, which already runs for Platsbanken, is the best model but is right in 77% of the ads it answers, below the 90% target. Three narrow rules and one repaired data path scored above 90% in an audit, with intervals that still reach below it, and would give 194 of the 1,766 jobs a level. The review also found that today's own junior rule is often wrong. Nothing here changes the live site: the code is research code and no pipeline step runs it.

The measurements are in [results.json](seniority-nlp/results.json). The code is `platform/helpers/seniority_nlp.py`, `platform/silver/job_assistant/seniority_benchmark.py`, `seniority_training.py` in the same folder, and `infra/modal/seniority.py`.

Sprint 3.12 followed up with new rules, evidence prompts and a small weighing model: see [the second round](#second-round-evidence-weighed).

## Which jobs lack a level

Release `64fcad2c` (activated 2026-12-23 00:34 UTC) has 5,456 open jobs. 1,766 of them (32.4%) have no level.

![Levels by source](seniority-nlp/levels-by-source.png)

![Reasons](seniority-nlp/reasons.png)

- 1,302 of the 1,766 have their full ad text. The largest cause is a design choice: the Gemma step reads only Platsbanken ads, so 814 ads from employers' own sites were never asked about.
- 337 have no description (Varbi 180 and SmartRecruiters 150 make up most). 127 have only a summary of about 250 characters. Matching them to the same job at another source recovers text for 29.
- 39 career-page jobs have a text that today's rules can read, but the level is never passed to the site.
- Gemma's answer `graduate` was mapped to junior in `features.py` and dropped in `int_job_ad_classifications.py`. Since 3.12.1 "open to new graduates" is a fact of its own that only the ad's own words can set (`graduate_welcome` in `job_roles.py`).

## Data

| Cohort | Ads | What it is |
|---|---:|---|
| C, target | 300 | Simple random sample of the 1,263 full-text ads no rule can read, 190 employers |
| A, explicit | 45 | Ads where a rule reads a level |
| G | 60 | Ads where only Gemma gave a level, 20 per level |
| E, thin text | 25 | Summaries only |
| D, hard negatives | 40 | Synthetic ads written to mislead, `platform/tests/job_assistant/seniority_hard_negatives.json` |
| B, masked | 536 | Ads with a rule level, with every level word and year masked |

**Reference labels are model reviews, not human labels.** Two Claude models read each of the 430 real ads blind, with the same guide and without seeing each other or any classifier output. They agreed on 89.5% (kappa 0.85; 0.83 on cohort C). A third blind review settled the 45 disagreements by majority. Gemma is judged by a different model family than its own.

The guide in short:

| Label | The ad asks for |
|---|---|
| Junior | 0–2 years, new graduates, or no professional experience. Placements and degree projects count here |
| Mid | Someone who already works in the profession and handles the job independently, with nothing that marks them as the most experienced |
| Senior | Extensive experience as a central demand together with broad responsibility, or technical leadership |
| Unspecified | No real basis, contradicting signals, or open to several levels |

Only demands on the candidate count. The employer's age, senior colleagues, a mentor the candidate will get and preferred qualifications say nothing about the level.

**Leakage.** Cohort C is split by employer into dev (116 ads) and test (184 ads, 117 employers). Thresholds and rules were set on dev. Training uses weak labels: ads where a rule reads a level, with those words masked. Every reviewed employer and every near-duplicate is removed from training, which cost 4,275 of 7,308 ads.

## Today's rules have errors of their own

In cohort A the reviewers agreed with the published rule level in few of the junior ads:

| Rule level | Agreed | 95% interval | What the reviewers said instead |
|---|---:|---:|---|
| Junior | 4 of 15 | 11–52% | mid 6, unspecified 4, senior 1 |
| Mid | 9 of 15 | 36–80% | senior 6 |
| Senior | 14 of 15 | 70–99% | mid 1 |

Of the 15 junior ads, 7 were judged likely open to someone early in their career. The rule finds "open to juniors" rather than "asks for a junior". The sample is small, but the finding affects live labels and matters more than the choice of model.

These rules also label the training data, so the weak labels are noisy and the trained models learned some of that noise. Two checks limit how much this explains. Training on 240 reviewed ads, without weak labels, reached only 0.44. Keeping only junior ads whose title says so left 50 of them and made the models worse.

## Results on ads that truly lack a level

Test half of cohort C. "Same coverage" is the share correct when each model answers only its 109 most confident ads, the number Gemma answered.

| Model | Macro F1 | Correct at the same coverage | Coverage at the 90% target | CPU, one ad | Memory | Licence | Decision |
|---|---:|---:|---:|---:|---:|---|---|
| Gemma 4 26B, existing step | 0.64 (0.54–0.72) | 80% | cannot be tuned | 1.5 s, hosted | none | Workers AI | Keep for Platsbanken, do not extend yet |
| Fine-tuned e5-small, 3 seeds | 0.53 | 50–55% | 0% | 153 ms | 1.4 GB | MIT | No |
| TF-IDF + logistic regression | 0.49–0.51 | 58–61% | 0% | not timed | not measured | own | No |
| Fine-tuned e5-base, 2 seeds | 0.44 | 48–50% | 0% | 437 ms | 1.8 GB | MIT | No |
| Frozen e5-base + logistic regression | 0.44 | 46% | 0% | 437 ms | 1.8 GB | MIT | No |
| SetFit e5-small, 128 per level, 3 seeds | 0.42 | not computed | 0% | 153 ms | 1.4 GB | MIT | No |
| Swedish sentence-BERT + logistic regression | 0.42 | 44% | 0% | 372 ms | 1.4 GB | Apache 2.0 | No |
| Frozen e5-small + logistic regression | 0.41 | 44% | 0% | 153 ms | 1.4 GB | MIT | No |
| ScandiNLI large, zero-shot | 0.36 | 45% | 0% | 8.6 s | 2.1 GB | Apache 2.0, see below | No |
| ScandiNLI small, zero-shot | 0.33 | 43% | 0% | 124 ms | 0.7 GB | Apache 2.0, see below | No |
| mDeBERTa 2mil7, zero-shot | 0.21 | 21% | 0% | over 90 s for the test | not measured | MIT, see below | No |

Trained models had to answer every ad for the macro F1 column, while Gemma may abstain. The same-coverage column is the fair comparison. When silence on an ad without a basis counts as right, Gemma was right where a forced TF-IDF was wrong in 49 ads and the reverse in 33. That lead is not statistically significant, and neither is the lead over the fine-tuned models. Counting only correct levels, the forced TF-IDF has more (91 against 87). Its advantage is knowing when to stay silent. TF-IDF on the full text instead of the requirement sections was the one trained model with a dev threshold: 17% coverage with 59% correct on test, so the threshold did not hold.

![Precision and coverage](seniority-nlp/precision-coverage.png)

**Gemma on all of cohort C.** Nothing was tuned for Gemma, so both halves count: 132 of 171 right, 77% (71–83%). The dev half alone gave 73%. By level it is right in 16 of 24 junior, 62 of 72 mid and 54 of 75 senior answers. On ads from employers' own sites it is 77% as well. Nearly all senior errors are mid ads, and it stays silent on 60 of 147 mid ads. On the test half, Swedish ads were 85% correct and English 68%.

**Gemma on live labels (cohort G):** of 20 published ads per level, junior was right in 13, mid in 12 and senior in 18. Today's published AI labels for junior and mid do not reach the target either.

**Easier populations.** On masked explicit ads the best model (TF-IDF) has macro F1 0.59, embeddings 0.46–0.50. On 20 answered hard negatives Gemma was right in 15.

### Why embeddings fail here

Among an ad's ten nearest neighbours, 53% share its occupation, against 8% by chance. 54% share its level, against 46% by chance. The encoders place ads by what the job is about. Taking only the requirement sections instead of the full text did not help.

The zero-shot models rank junior ads fairly well (AUC up to 0.80 for "The job suits someone at the start of their career") but barely separate mid from senior (0.40–0.63). Swapping the language of the hypotheses changed macro F1 by 0.02–0.03.

Nearest centroid (0.48), written prototypes (0.41) and 25 nearest neighbours (0.38) did no better, and neither did chaining or agreement between Gemma and a trained model.

### Fine-tuning, SetFit and more labels

![Learning curves](seniority-nlp/learning-curves.png)

- Fine-tuning beats frozen embeddings by 0.12 in macro F1 and ends where TF-IDF already was.
- Partial fine-tuning gave 0.48, a trained head alone 0.44, and LoRA on e5-base 0.41.
- SetFit gained 0.01–0.03 over frozen embeddings from 32 ads per level, within the spread between seeds.
- 240 reviewed ads from the target group as training data gave 0.44, and the curve was flat from 120. Few labels are not the only problem.

## Rules

![Rule audit](seniority-nlp/rule-audit.png)

122 further ads were reviewed blind: every remaining junior and senior from the rules, a sample of mid, and distractors.

| Rule | Right | 95% interval | Jobs it adds |
|---|---:|---:|---:|
| Title says placement, LIA, internship or thesis: junior | 20 of 20 | 84–100% | 55 |
| A few years asked for: mid | 34 of 35 | 85–99% | 87 |
| Long experience with leadership, or 5+ years: senior | 8 of 8 | 68–100% | 13 |
| Career pages, today's rules passed through | mid 7 of 8, senior 12 of 12 | 53–98%, 76–100% | 39 |
| Text is open to new graduates: junior | 3 of 9 | 12–65% | removed |

No interval lies wholly above 90%, so these are good candidates and not proof. On the test half the rules were right in 9 of 10.

The last rule was removed because of this audit. It had been part of the junior rule, which was right in 23 of 29 as a whole, so the 20 of 20 is a split made afterwards. It also follows from the guide, which defines placements and theses as junior: the audit shows that the title finds them, not that the site should call them junior. That is a product decision. Without that rule the audit is 61 of 63. 29 of the 55 have no full text and were not audited.

## What it would mean for the site

| Jobs | Junior before | Junior after | Mid before | Mid after | Senior before | Senior after |
|---|---:|---:|---:|---:|---:|---:|
| All 5,456 | 386 | 442 | 1,126 | 1,227 | 2,178 | 2,215 |
| Data and IT roles | 291 | 309 | 930 | 1,009 | 1,905 | 1,941 |
| Data engineering | 10 | 11 | 45 | 48 | 83 | 83 |
| AI and ML | 36 | 47 | 72 | 76 | 215 | 217 |
| Data analysis and BI | 13 | 13 | 37 | 40 | 47 | 47 |
| Stockholm | 141 | 158 | 501 | 536 | 1,104 | 1,127 |
| Outside Platsbanken | 152 | 207 | 449 | 526 | 1,070 | 1,102 |

1,572 jobs would still lack a level. The random sample says what is in the 1,263 unread texts: about 135 junior (97–185), 619 mid, 299 senior, and 210 where the text gives no basis. A Gemma run over them would add about 101 junior labels, of which about 67 correct.

Whether someone early in their career could apply is a separate question. The reviewers found it likely for about 135 of the 1,263 (97–185) and possible for another 341. No model was built for it.

## Cost and speed

- **Experiments.** 31 training runs took 42 minutes on an NVIDIA L4, at most 0.67 USD by list price. Everything on Modal cost under 1 USD, covered by credits. The budget was 5 USD.
- **GPU gain.** An L4 embeds 233 ads a second with e5-base, a T4 136, the local GTX 1660 Super about 28 (on longer texts), and a CPU with four threads 2. The L4 is also cheaper per ad than the T4.
- **CPU deployment is possible.** e5-small as int8 ONNX is 118 MB instead of 471 MB and reads 10 ads a second on four threads instead of 7. It changes 19% of the answers and lowers macro F1 from 0.41 to 0.39.
- **Production cost** of the recommendation is zero. Extending Gemma to other sources would take about 6.5 neurons an ad: 7,200 for the backlog, three days within today's cap of 3,500 a day and free of charge.
- **Modal** is useful for training. Batch inference does not need it, since every small model runs on the CPU runner.

## Recommended design

1. Rules first, with the sentence or title that decided stored as provenance. An explicit level is never overwritten.
2. Gemma for the rest of Platsbanken as today, cached by a hash of prompt and snippet. That key already covers a changed ad or prompt.
3. No level when both are silent.

Before Gemma is extended, its prompt needs a sharper line between mid and senior, and the result must reach 90% on a new sample. This test half has been used.

## Data and licences

- Only Platsbanken ads left the machine for Modal. JobStream's API states that they are licensed under CC0. The texts were masked, and sentences with contact details were removed. Ads from employers' own sites carry no such licence, so the trained weights were downloaded and scored against them locally.
- The two reviewing models are run by Anthropic and read up to 5,000 characters of each of the 552 reviewed ads. 336 of those ads come from outside Platsbanken.
- One person's name in a public Platsbanken ad passed the filter and reached Modal. The training file was written only to a temporary container, not to a stored volume. A filter that catches names is needed before a next transfer; the pipeline's own name recognition can do it.
- 300 target ads and the other cohorts were sent to Workers AI, the processor the pipeline already uses, as redacted snippets of 1,200 characters. For ads from employers' own sites this was new.
- ScandiNLI and mDeBERTa were trained partly on data with non-commercial terms. They were only measured locally.
- No ad text, label row, weight or embedding is in the repository.

## Limits

- The reference labels come from models. A human sample of 50–100 ads would show whether the line between mid and senior is drawn where a recruiter would draw it.
- Junior is rare: 21 ads in the test half. 9 of 12 has a 95% interval of 47–91%.
- The training labels are noisy, see today's rules above, and come from ads worded differently from the target.
- No temporal holdout was kept for cohort C. A check on masked ads, trained before December and tested on December, showed no loss (0.62 against 0.51 for a random sample of the same size), on 145 ads.
- Gemma's cohort C answers are from one run at one time.

## Run it again

The frozen data directory is local because it holds ad texts, so an outside reader can check the method and the code but not repeat the numbers. Its files are listed at the top of `seniority_benchmark.py`, and their hashes, package versions and model revisions are in `results.json`. The audit counts, timings and learning curves in that file were collected by one-off scripts that are not in the repository.

```sh
python platform/silver/job_assistant/seniority_benchmark.py evaluate --data <dir> --out results.json
python platform/silver/job_assistant/seniority_benchmark.py shadow --data <dir> --out shadow.json
modal run infra/modal/seniority.py --data <train.parquet> --only smoke
modal run infra/modal/seniority.py --data <train.parquet> --budget 5
python -m pytest platform/tests/job_assistant/test_seniority_benchmark.py
```

## Second round: evidence, weighed

Sprint 3.12 asked whether the level can be read from what the job demands (responsibility, autonomy, mentoring, years) and not only from level words. It first corrected the rules this page found wanting ([Sprint 3.11.1](../sprints/jobbricks/3.11.1-seniority-quality-recovery.md)), then compared new methods. Nothing from it is live.

**Result:** a small model that weighs quoted evidence is right in 92% of the levels it gives, against 75% for the live method on the same ads. It gives fewer of them, 65% of the ads against 93%, and its mid level reaches only 82%. It therefore runs in shadow and replaces nothing.

### How it was measured

200 Platsbanken ads that no earlier work had read: 150 drawn at random and 50 more that the corrected rules call junior, because a random sample holds few of those. 37 of the 50 were already closed. The random part was drawn after the ads of earlier reviews had been set aside, and those were mostly ads without level words, so every method finds slightly more here than on the open jobs (rules are silent on 31% of the sample and 39% of the open ads). They come from 155 employers. Two Claude models read each ad blind with the [annotation guide](seniority-nlp/annotation-guide.md) and agreed on 92.5% of the levels (kappa 0.90); a third blind vote settled the other 15. **These are model reviews, not human labels.** Prompts and inputs were chosen on 557 other reviewed ads with whole employers held out. The scored model and its thresholds then used only the 270 of those ads whose employer is not in the test.

The first choice, written down before the test, was to accept a level when two of three answers agree. It reached 82%. The model below was the second choice, so its result carries some selection. An independent review found that the first scoring had let test employers into the thresholds and ten ads into the training. The table is the corrected second scoring; the first gave 91% right on 70% of the ads. Choosing the thresholds with twelve other random splits gives 89–93%, so read the result as about 90%. The test ads have now been used.

"Live method" is the published rules with Gemma's answer rebuilt for all 200 ads. 118 of them were in the release, and there the labels on the site were right in 80 of 101, the corrected rules in 86 of 106 and the regression in 72 of 79.

### Results

| Method | Ads given a level | Right | 95% interval | Junior | Mid | Senior | Macro F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Live method, rebuilt | 93% | 75% | 70–81% | 48 of 60 | 36 of 56 | 56 of 70 | 0.75 |
| Corrected rules, then today's Gemma prompt | 92% | 79% | 73–84% | 49 of 58 | 38 of 54 | 58 of 72 | 0.79 |
| Today's Gemma prompt alone | 88% | 79% | 73–85% | 45 of 54 | 32 of 43 | 61 of 78 | 0.76 |
| Evidence prompt alone | 97% | 74% | 67–79% | 25 of 25 | 53 of 91 | 65 of 78 | 0.74 |
| Two of three agree (first choice) | 82% | 82% | 76–88% | 39 of 45 | 35 of 47 | 62 of 73 | 0.77 |
| **Regression on evidence, both prompts and rules** | **65%** | **92%** | **87–96%** | **37 of 38** | **27 of 33** | **56 of 59** | **0.75** |
| The same without today's prompt | 64% | 91% | 87–96% | 37 of 38 | 20 of 24 | 60 of 66 | 0.72 |
| The same as an ordinal model | 76% | 87% | 82–92% | 41 of 47 | 29 of 37 | 61 of 67 | 0.77 |
| CatBoost on the same inputs | 52% | 93% | 88–97% | 32 of 32 | 29 of 35 | 36 of 37 | 0.68 |
| Regression without any language model | 58% | 84% | 77–90% | 34 of 37 | 14 of 21 | 49 of 58 | 0.62 |

![Models](seniority-nlp/v312-models.png)

![Confusion](seniority-nlp/v312-confusion.png)

On the 150 random ads alone the regression is right in 90% (84–96%) at 62% coverage and the live method in 73% (66–79%) at 91%. Only two of the regression's junior answers are in that part, so its junior figure rests on ads the corrected rules had already pointed at. For the same reason the test flatters the junior labels of the live method. No method mixed up junior and senior.

Much of the gain is silence. When the regression answers as many ads as the live method it is right in 80%, not 75%. On the 48 ads where the corrected rules find nothing it gave only 5 levels, 4 of them right, and none on the 14 ads that lack a level today. How well it does on such jobs is therefore not shown.

![Coverage](seniority-nlp/v312-coverage.png)

### What carries the level

![Ablation](seniority-nlp/v312-ablation.png)

- No single input decides. At 90% right on the 557 ads the full model answers 64%; without today's prompt 55%, without stated years 57%, without the rules 58%, without the evidence prompt's own level 61%. In macro F1 the differences are 0.04 or less. Removing autonomy, ownership and leadership as separate inputs changed nothing, probably because the model's own level already contains them.
- Responsibility and mentoring alone, as read by a reviewer, predict the other reviewer's level with macro F1 0.51, years alone 0.48, both together 0.59. They help, but do not settle the level by themselves.
- Mid is the hard one. The evidence prompt calls a thin ad mid where a reader says that the text gives no basis.
- An ordinal model did not separate mid from senior better.
- A section-aware encoder (mmBERT-small, trained on 1,669 machine-labelled ads, scored on the 557) reached macro F1 0.54 and 0.53 with two seeds. The same encoder on the plain text reached 0.66 and 0.51, and added features, an ordinal head or a contrastive loss gave 0.42 to 0.58. The regression reaches 0.84. Training does teach it something: neighbours share the level in about half the cases, against 27% by chance. Only 71 of its training ads were junior.
- Sentence-level entailment reached 0.52 on an easier part of those ads, without any that lack a level.
- More reviewed ads still help a little: 0.80 with 60, 0.84 with 440.

![Learning](seniority-nlp/v312-learning.png)

Changing the text of 40 ads tests what the model listens to. Swapping technologies changed its likeliest level in 1, a boast about the employer's 25 years in 1, and a line about senior colleagues in none. Removing level words changed 4 and removing years 5. On the 40 synthetic misleading ads it gave 14 levels, 13 of them right.

### What it would mean for the site

Simulated on the 5,456 jobs of the release above.

| Jobs | | Junior | Mid | Senior | No level | Student |
|---|---|---:|---:|---:|---:|---:|
| All | Live today | 386 | 1,126 | 2,178 | 1,766 | |
| | Corrected rules and recovered texts | 195 | 1,342 | 2,291 | 1,569 | 59 |
| | With the regression for Platsbanken | 191 | 1,042 | 2,372 | 1,792 | 59 |
| Stockholm | Live today | 141 | 501 | 1,104 | 633 | |
| | Corrected | 77 | 573 | 1,168 | 545 | 16 |
| | With the regression | 78 | 452 | 1,220 | 613 | 16 |
| Data engineering | Live today | 8 | 45 | 82 | 37 | |
| | Corrected | 5 | 54 | 84 | 28 | 1 |
| | With the regression | 4 | 41 | 86 | 40 | 1 |
| Analytics engineering | Live today | 2 | 0 | 1 | 14 | |
| | Corrected | 1 | 5 | 1 | 10 | 0 |
| | With the regression | 1 | 5 | 1 | 10 | 0 |
| AI and ML | Live today | 31 | 66 | 199 | 154 | |
| | Corrected | 24 | 76 | 211 | 127 | 12 |
| | With the regression | 25 | 63 | 209 | 141 | 12 |
| Software | Live today | 117 | 269 | 596 | 363 | |
| | Corrected | 64 | 319 | 623 | 334 | 5 |
| | With the regression | 54 | 256 | 624 | 406 | 5 |

![Transitions](seniority-nlp/v312-transitions.png)

- **Better source data** gives more than any model. Reading the ad pages of Varbi and SmartRecruiters recovered 422 of 424 missing texts, and 156 of those jobs get a level from rules alone.
- **No level is often the right answer.** In the random sample 13 of 150 ads (5–14%) give no basis for one level. The target of under 20% without a level is within reach only by accepting more wrong ones.
- **Outside Platsbanken** the regression cannot run, since those texts are not sent to a language model. The version without one is too weak: 84% right.

### Jobs open to someone new

"Could a beginner apply?" is a different question from "is this a junior job?". The evidence prompt answers it too: 30 of the 38 test ads it called open were open according to the reviewers. Among ads that are not junior jobs, which is what a filter "include potentially junior-friendly jobs" would add, only 6 of 12 were. The filter is not built. It would have added 195 jobs.

![Occupation](seniority-nlp/v312-occupation.png)

### Shadow run

`seniority_shadow.py` judges up to 20 open Platsbanken ads per run and writes levels, reason codes and scores to `raw/job_assistant/seniority_shadow.json`. The file holds no ad text and no quote, and no model, export or page reads it. An answer is kept until the text, a prompt or the model changes, and is weighed again on every run. Its spend has its own daily cap of 2,500 neurons, apart from the caps of the published steps.

- One ad costs about 24 neurons with both prompts (measured on 6 ads). Four runs a day use about 1,900 of the 10,000 free neurons, so the monthly cost is 0. Platsbanken gets about 3,400 new IT ads in four weeks, which would need about 2,900 neurons a day.
- The stored weights were trained on all 757 reviewed ads after the test, and the simulation uses them. The table describes the model trained without the test employers.
- Workers AI runs the same model as the experiments but on its own hardware. Equal answers have been assumed and not measured.

### Run it again

```sh
python platform/silver/job_assistant/seniority_semantic.py evaluate --dev <dev.jsonl> --test <test.jsonl> --out <results.json>
python platform/silver/job_assistant/seniority_review.py build --ads <ads.parquet> --out <review.html>
```

The second command makes a local page where a person can review ads without seeing any prediction. Numbers are in [results-3.12.json](seniority-nlp/results-3.12.json). Everything sent to Modal was redacted Platsbanken text (CC0). Names were removed from the texts by the pipeline's name model, but titles did not pass that step. The runs cost at most about 1.9 USD of the 5 allowed, by list price.
