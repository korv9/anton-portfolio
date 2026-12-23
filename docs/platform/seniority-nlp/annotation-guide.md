# Annotation guide: what level does a job ad ask for?

Version 2 (Sprint 3.12). Used for blind review by people and by models. Read the title and the text, and judge what the employer asks of the candidate. Decide before you see any other label.

## Level

Years are boundaries only where the ad states them as a demand. Otherwise judge what the person must already be able to do.

| Label | The ad asks for | Stated years |
|---|---|---|
| `junior` | A first or early job: new graduates, no or little professional experience, or a job that teaches what it needs | under 2 |
| `mid` | Someone who already works in the profession and does the core of the job alone. Nothing makes them the most experienced person | 2 to 4 |
| `senior` | Extensive experience as a central demand together with broad responsibility, or technical leadership: owning architecture or direction, leading or teaching others, being the expert others turn to | 5 or more |
| `multiple` | The ad hires at several levels, or welcomes new graduates and experienced people alike | |
| `insufficient` | The text gives no real basis: only technologies, personal qualities or a degree, or signals that contradict each other with none dominating | |

- `insufficient` is a proper answer. If two levels can be defended equally well, use it.
- "Experience of Java" is a demand but a thin one. Use `mid` only when the ad as a whole presupposes someone who already works in the profession.
- Only demands on the candidate count. The employer's age, a senior team and junior colleagues say nothing.
- Direction matters. Getting a mentor points to `junior`; being one points to `senior`.
- Preferred qualifications ("meriterande", "nice to have") are not demands.
- What the person may grow into later is not a demand today.
- A title such as "lead" or "architect" counts together with matching responsibility, not alone.
- For an internship, LIA placement or thesis, use `junior` and set the type. They are kept apart from employment.

## Early-career access

| Label | Meaning |
|---|---|
| `welcomes` | The ad says new graduates or people without experience are welcome |
| `possible` | Experience is wished for or thinly stated, and nothing rules out a beginner |
| `experience` | Previous professional experience is a demand |
| `extensive` | Long experience or leadership is a demand |
| `insufficient` | The text says too little |

## Type

`employment`, `graduate_program`, `trainee`, `internship`, `lia`, `thesis` or `other`. Summer jobs and part-time jobs beside studies are `employment`.

## Signals

| Field | Value |
|---|---|
| `years` | Smallest number of years demanded (not preferred), else null |
| `autonomy` | 0 follows instructions or is being taught, 1 works independently, 2 owns a delivery or service, 3 leads technically, owns architecture or teaches others, 4 sets direction for the organisation; null if not stated |
| `guided` | true if the candidate gets a mentor, training or guidance |
| `mentors` | true if the candidate teaches or leads others |
| `ambiguous` | true if another careful reader could choose a different level |
