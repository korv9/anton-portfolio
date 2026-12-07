# Portfolio design system v3

One theme on every page ("One look"): crisp deep ink (`#111315`) on a cool light canvas
(`#F7F8F9`, `rgb(247, 248, 249)`), pure white matte panels (`#FFFFFF`), neutral chrome with a
vibrant data-only color spectrum (`#16A34A` green, `#84CC16` lime, `#EAB308` amber, `#E11D48`
rose), self-hosted `Space Grotesk` + `IBM Plex Mono`, and no rules or eyebrows between sections.
Nothing follows `prefers-color-scheme`.

## Precedence

When instructions disagree, this order decides: Anton's instruction in the conversation, then this
document, then the tokens in `frontend/src/tokens.css`, then any general design skill. A general
skill never reopens a decided direction: no new palette, typeface, theme or layout exploration
unless Anton asks for one by name. If this document and the code disagree, report the difference;
do not pick one silently.

### Eyebrows

No decorative eyebrow above a heading: no small uppercase, tracked label that only names the
section, numbers it, or repeats the heading ("SELECTED WORK", "01 · METHOD"). A heading stands
on its own. This is not a ban on labels that carry information: a form field's label, a chart's
axis title, the unit and period in a chart caption, a status pill with a real value, a
breadcrumb that shows where the reader is, and type or status metadata on a project card stay.
The test is whether removing the line loses a fact; if not, remove it.

## Tokens and type

`frontend/src/tokens.css` is the only token definition file. `main.tsx` imports it after the
base and shared styles. Project styles reference these tokens, including when loaded lazily.
Semantic names are available to new code. `tokens.css` first declares an older light palette, then
a second `:root` block replaces it on every page, so the table gives the values that apply.

| Role                             | Token                    | Value     | Existing aliases                  |
| -------------------------------- | ------------------------ | --------- | --------------------------------- |
| Canvas                           | `--color-canvas`         | `#F7F8F9` | `--page`, `--paper`, `--side`     |
| Recessed surface                 | `--color-surface`        | `#EEF0F3` | `--wash`, `--wash-cool`           |
| Panel / Reading sheet            | `--color-sheet`          | `#FFFFFF` | `--sheet`, `--paper-strong`, `--note-bg` |
| Selected field                   | `--color-panel`          | `#E4E7EC` | `--surface`, `--select`           |
| Main text                        | `--color-ink`            | `#111315` | `--ink`, `--ink-identity`         |
| Secondary text                   | `--color-ink-secondary`  | `#374151` | `--ink-2`, `--home-body`          |
| Muted metadata                   | `--muted`                | `#64748B` | `--subtle`, `--color-chart-muted` |
| Inverse text                     | `--color-ink-inverse`    | `#FFFFFF` | `--on-accent`                     |
| Data spectrum                    | `--data-green / lime / amber / rose` | `#16A34A / #84CC16 / #EAB308 / #E11D48` | `--series-1..5` |
| Error                            | `--color-error`          | `#E11D48` | `--negative`                      |

`Space Grotesk` (400, 500, 600, 700) and `IBM Plex Mono` (400, 500) are self-hosted via
`@fontsource` and bundled by Vite so `font-src 'self'` remains strict with zero external requests.
Charts, tables and metrics use tabular figures.

| Type role                   | Token                            |
| --------------------------- | -------------------------------- |
| Display, homepage           | `--type-display`                 |
| Page title                  | `--type-page-title`              |
| Section title               | `--type-section-title`           |
| Chart title                 | `--type-chart-title`             |
| Body                        | `--type-body`                    |
| Label                       | `--type-label`                   |
| Caption                     | `--type-caption`                 |
| Metric                      | `--type-metric`                  |
| Technical metadata          | `--type-metadata`, `--font-meta` |
| Code                        | `--type-code`, `--font-mono`     |

The `--h*`, `--fs-*` and dashboard names remain compatibility roles. A project's page title does
not use `--type-page-title`: `.page-head-title` in `ui/page-head.css` sets
`clamp(2.2rem, 6vw, 5rem)`, which is 75 pixels on a 1250-pixel window and at most 80, in weight 750,
uppercase, tracked at -0.045em, filled with the signature's gradient from the focal accent down to
`--muted`. Sections have no rules between them.

## Composition and ownership

The existing React components form the system. Add a component only when the existing
primitive cannot express the interaction. Use native links, buttons, selects and disclosures.

| Responsibility                             | Existing implementation                                                                                                   |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------- |
| App shell and workspace identity           | `App.tsx`, `.site-shell`, `data-workspace`                                                                                |
| Project index on wide screens              | `site/ProjectRail.tsx`, `site/project-rail.css`                                                                           |
| Header and navigation on phones            | `site/SiteHeader.tsx`, `site/header.css`                                                                                  |
| Document title from route                  | `site/Header.tsx`                                                                                                         |
| Project section navigation                 | `projects/ProjectStructure.tsx`                                                                                           |
| Project title, sentence, lede and KPIs     | `ui/PageHead.tsx`, `ui/page-head.css`                                                                                     |
| Report shell and dashboard styles          | `report/ReportShell.tsx` (`ReportFrame`), `report/dash.css`, `report/report.css`                                          |
| Content and workspace alignment            | `site/editorial.css`, `.ds-container`                                                                                     |
| Analytical chart, header, source and table | `charts/feature/Feature.tsx`, `Feature`                                                                                   |
| Metrics and tables                         | `PageHead` KPIs (`ui/PageHead.tsx`), `job-assistant/MarketKpis.tsx`, `Feature` table alternatives, `.dk-kpis`, `.ja-table` |
| Ranked comparison and time series          | `charts/RankBars.tsx`, `charts/MultiLineChart.tsx`                                                                        |
| Filter bar and select                      | `Pick` (`charts/feature/Feature.tsx`), `SlicerSelect` (`ui/dash/Dash.tsx`), `job-assistant/Filters.tsx`                   |
| Disclosure                                 | Native `details` for local methodology                                                                                    |
| Loading, empty and error states            | Existing data-page states, `site/PageBoundary.tsx`                                                                        |

Shared layout rules live in `site/editorial.css`. Chart and page internals live in their
own stylesheets. `tokens.css` supplies tokens, shared control states and the scoped plate.
Do not add a second theme or an override sheet for individual projects.

Dashboard grids have twelve columns; a full-width chart spans all twelve. Gutters are fluid
between 16 and 28 pixels. Project sections use `--sp-section`; local gaps use `--sp-1`
through `--sp-7`. Charts have no global maximum width. Prose keeps a 68-character measure.
Panels use thin borders, a 2-pixel radius and no elevation shadow. Navigation is compact.

## Data color and dark plates

The `--cv-*` names belong to the homepage's debate backdrop, not the project interface.
Categorical series use `--series-1` through `--series-5` with labels and existing marks or legends.

Single-measure charts use neutral ink. Changes, vote kinds and applicability states do not
imply green or red success. Source labels, selected controls and chart defaults use neutral
tokens. Actual error messages can use `--color-error` and must include readable text.

Heatmaps retain their values, order and scales. Pale ramps stop before dark text loses
contrast; dark cells use inverse text. The technical stage inventory uses the same principle.

`.plate` locally rebinds semantic colors, compatibility aliases and chart aliases on the same
`#242422` canvas, for a visualisation that reads its colors from the tokens. It does not change the
page or navigation. Canvas renderers read the local computed typography and colors. No decorative
radial gradient remains. Meaningful architecture-layer colors are not interface accents.

## Controls, accessibility and responsiveness

Use `.btn` for the primary action, `.btn-quiet` for an outlined action and `.btn-text` for a
text action. Existing filter groups share hover, pressed, disabled and focus states. A
selected text filter uses weight and an underline; a segmented control can use ink fill.
The dark foreground and light inverse text must travel together on filled controls.

Inputs have explicit foreground and background colors. Focus has a visible 2-pixel outline.
Existing skip links, chart keyboard navigation, table alternatives, accessible labels and
native disclosures are retained. Reduced motion disables transitions and reveal animations.

At 760 pixels shared workspace panels stack; component-specific chart breakpoints retain
local scrolling where detail cannot shrink. The header condenses at 760 pixels and stacks
its links at 360 pixels. Project topic links wrap. Wide tables scroll inside their wrappers.
No page-level horizontal overflow is allowed at 320, 768 or 1440 pixels.

## Homepage

The homepage uses the same charcoal palette. `:root:has(.home-shell)` in `tokens.css` gives it its
own heading scales, section spacing and weights. It has no site header and opens on the name over
the debate backdrop. Project header changes are scoped to `.project-shell`.

## Validation

`frontend/tests/one-look.spec.ts` checks every product route for the charcoal `body`, the title's
stack and gradient, and no rules between sections. `frontend/tests/design-system.spec.ts` checks
navigation, Helvetica, page and header colors, the rail on wide
screens and the boundary around a dark plate. Existing accessibility tests run axe on the main
pages, check overflow at three widths, keyboard focus and reduced motion. The broader
Playwright suite checks the retained interactions and analytical contracts.

`npm run goals [-- URL]` (`scripts/goals.mjs`) opens every route on a desktop and a phone
against a running site and exits 1 while any route fails. Per route it checks:

- One look: the charcoal `body`.
- No "not done" wording: no visible `not reviewed`, `0 reviewed`, `no reviewed`,
  `not published yet`, `not yet explained`, `could not be read`, `counted so far`, `Loading…`
  after load, or `Cluster N` / `Group N` as a name. Honest limits stay, stated as method or
  scope.
- Clean loads: no console errors and no failed requests (any 4xx or 5xx).
- No sideways scroll.

On the live site Cloudflare's JavaScript Detections inject an inline script that the CSP blocks,
which logs one console error per page ([security.md](../platform/security.md)).

## Chart form by question

| Question                                 | Form                                       | Condition                                                                                              |
| ---------------------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------ |
| One number for the latest state          | Large value with unit, period and comparison | A standalone count needs no chart.                                                                   |
| One measure against a real reference     | Bullet: value with a reference marker      | The reference is a baseline, an earlier period or a target. Do not invent targets or status zones.     |
| Two measurements for several categories  | Dumbbell: two joined points per row        | Keep bars around zero when only the change is ranked. Do not compare part-years with whole years.      |
| Ranking categories                       | Horizontal bars (`RankBars`)               | One scale where the rows are compared.                                                                 |
| Small differences between categories     | Ranked dot plot                            | Dots tolerate a bounded scale. Bars from a cut zero exaggerate the difference.                         |
| Composition of a total                   | 100 % stacked bars                         | Only when the parts sum. Categories that can overlap, such as technology mentions, get separate bars. |
| Change over time                         | Lines                                      | Direct labels and one selected series.                                                                 |
| Many overlapping time series             | Small separate line charts                 | When the reader follows each trend. One shared chart suits comparing levels at the same time.          |
| Patterns over many categories and years  | Heatmap                                    | Ordered light-to-dark scale, colour key, a mark for missing values.                                    |
| Deviation from a reference               | Bars around zero                           | A waterfall only when the path from the starting total to the final total is the question.             |
| Predicted against observed               | Scatter with a diagonal                    | The calibration's interquartile range is not a confidence interval.                                    |

Let the chart speak (Anton, 2026-11-17). A dashboard tab is one `Feature` chart with slicers,
not a grid of cards: a "Show" slicer picks the view, and each view adds its own slicers. The
title names the measure, unit, period and comparison; there is no lead paragraph. Method and
caveats fold into `notes` ("About the numbers"), the source stays one line. A chart with one
series has no legend. `job-assistant/Market.tsx` is the reference.

Near every main chart: the question, the measure and unit, the period and the comparison, in
the title or the folded notes. Show the denominator for shares and keep per cent apart from percentage
points. Missing values read "missing", never zero. A rise is not coloured as good.

## jobBricks: Warm Espresso Editorial System

jobBricks (`#jobbricks`, with `#jobs` redirecting) uses a scoped dark-by-default editorial system (`[data-js-theme='dark']` in `job-assistant.css`, `header.css`, `new-matches.css`, `job-map.css`) with an accessible light-mode toggle (`[data-js-theme='light']`).

### Core principles
- **Zero-box / airy typography first:** Never wrap Overview text or Map controls in heavy cards, bordered toolbars, or radial fade blobs. Let clean typography float directly over the `#1a1512` ground with generous breathing room.
- **One continuous map canvas:** Overview and Map share the exact same underlying `openUniqueVacancies` + `buildGroups` + `JobMapCanvas` skyline layout, both defaulting to `All of Sweden`.
- **Muted seniority mosaic:** Overview and dark Map cards always preserve their muted seniority tones (never repainted bright green on filter); filtering smoothly removes non-matching cards and regroups matching cards in place (`720ms` quartic ease-out + exiting fade/shrink).
- **Single-lap quiet motion:** Overview chapters run one gentle auto-showcase lap when scrolled into view, return to the first item, and immediately yield to any user click. Respects `prefers-reduced-motion`.

### Colour tokens (Dark default)
| Role | Token / Value | Usage |
|---|---|---|
| Ground | `--js-bg: #1a1512` | Page, header, and `<canvas>` backdrop (zero seams) |
| Surface | `--js-surface: #231d19` | Secondary panels, select menus, ad detail sheet |
| Surface hover | `--js-surface-hover: #2d2520` | Active tabs, hover states |
| Divider / control border | `--js-divider: #382f29`, `--js-control-border: #5c5048` | Hairline rules and subtle underlines |
| Primary ink | `--js-text: #f5f2ed` | Display headlines, active lines |
| Secondary ink | `--js-text-secondary: #cbc3ba` | Body copy, inactive links |
| Muted ink | `--js-text-muted: #9e948a` | Inactive controls, mono labels, counts |
| Active accent | `--js-accent: #8dd6b8` | Active grouping word, active filter, selected tab underline |

### Muted seniority card fills (Dark)
- **Junior:** fill `#23352c`, border `#355042`
- **Mid:** fill `#382c1f`, border `#544330`
- **Senior:** fill `#3a2425`, border `#573739`
- **Not specified:** fill `#26211d`, border `#3a322c`
- Overview renders cards at `0.56` alpha so editorial copy stays effortless to read without any scrim behind text.

### Typography & Map left rail
- **Display & UI:** `Space Grotesk` (`500`–`600` weight, tight tracking `-0.028em` to `-0.03em`).
- **Meta & labels:** `IBM Plex Mono` (`0.7rem`–`0.8rem`, uppercase `0.06em` tracking).
- **Map left rail (`.jm-editorial-rail`):** Borderless `248px` left column with `GROUP BY` and `FILTER BY` (Role, Place, Seniority, Work form, Security clearance, Technology with expandable full list), leaving the remaining viewport width dedicated to the interactive canvas.


