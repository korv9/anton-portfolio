# jobBricks Design System v4

The unified visual language across `antonernstsson.com` (`#start` About me, `#jobbricks` Overview, Map, Employers, Upcoming, Market, Profile, and future Architecture / ER views).

## Core Principles

1. **Warm Espresso ground (`#1a1512`)** with warm off-white ink (`#f5f2ed`), muted secondary text (`#cbc3ba`), and quiet metadata (`#9e948a`).
2. **Sharp, borderless bricks (`border-radius: 0`, `border: 0`):** Every unit of information — a job ad, employer, public contract, internship, education entry, or database table — is a wide, low, borderless tinted brick (`~270–316 × 124 px`).
3. **Running-bond masonry rhythm:** Bricks sit in tight rows (`gap: 6px`) grouped under crisp headings + monospace counts, with alternating rows staggered right (like the Map canvas wall).
4. **No decorative lines, boxes, or eyebrows:** Avoid divider rules, rounded pill clutter, and floating sidebar backgrounds. Controls float directly over `#1a1512` with typographic hierarchy (Space Grotesk + IBM Plex Mono).
5. **Click-to-inspect depth:** Bricks stay scannable (title, subtitle, 2–3 monospace tags, 1 accent metric). Clicking any brick opens a borderless Warm Espresso lightbox/detail view with full context.

## Phones and Tablets (below 960 px)

jobBricks below 960 px, except Overview, follows its own rules (`frontend/src/jobs/mobile-map.css`). The rest of this document applies to wide screens and to Overview.

Overview (`frontend/src/jobs/overview.css`) is flat text on the ground with the brick wall as its only picture. Actions are text with an arrow, columns are separated by hairlines, and the page states how many jobs one brick stands for. The title and the actions never wait for data.

- Flat lines divided by hairlines on one shared left and right edge. No cards, pills, shadows, coloured ad backgrounds or explanatory text. Radius 0–2 px.
- `Inter Tight` (variable, self-hosted) in every role, tabular figures, no monospace. Page title 24/600, section 19/600, group 17/580, ad 16/550, secondary 14–15.
- Dark: ground `#171614`, ink `#f6f4ef`, secondary `#b5b1aa`, muted `#a19d96`, hairline `#363431`, accent `#89d9bb`. Light: `#fcfcfb`, `#151515`, `#68686f`, hairline `#e4e4e2`, accent `#007568`.
- Bricks carry seniority: junior `#83cbb0`, mid `#d9a653`, senior `#cc817a`, not stated `#b8afa3`, with darker versions in the light theme for 3:1 contrast. A name or number always says the same thing.
- A group is a name, an exact count and a wall of 6 px bricks (`brickWall` in `grouping.ts`). Small groups have one brick per job, larger ones show shares in three full rows.
- Actions are accent text, with the brick arrow when they lead to jobs. The one filled button is the application link of an ad.
- One list or row unfolds in place instead of opening a sheet. The panel with every filter is the exception.
- Movement is 100–250 ms, opacity and transform only, and off with reduced motion.

## Tokens (`frontend/src/ui/bricks/bricks.css` & `JobMapCanvas.tsx`)

All DOM bricks (`<Brick />`) and Canvas bricks (`JobMapCanvas.tsx`) MUST share the exact same Warm Espresso palette:

| Role | CSS Token | Value | Usage |
| --- | --- | --- | --- |
| Ground | `--jb-bg` | `#1a1512` | Page & canvas background |
| Primary ink | `--jb-ink` | `#f4f2ed` | Brick titles, primary copy |
| Secondary ink | `--jb-ink-2` | `#cbc3ba` | Subtitles, employer/school names |
| Muted metadata | `--jb-muted` | `#7a7169` | Counts, timestamps, neutral badges |
| Neutral brick | `--jb-brick-none` | `#26211d` | Default / unspecified / neutral entities |
| Green brick (`junior` / Bronze / active) | `--jb-brick-junior` | `#23352c` | Junior/0–2y, featured work, Bronze layer |
| Amber brick (`mid` / Silver / experience) | `--jb-brick-mid` | `#382c1f` | Mid/2–4y, work experience, Silver layer |
| Rose brick (`senior` / Gold / thesis) | `--jb-brick-senior` | `#3a2425` | Senior/5+y, degree project, Gold/Delivery layer |
| Metric badge (num / unit) | `--jb-accent-junior / mid / senior` | `#8dd6b8 (#679e88)` · `#e0a96d (#a88052)` · `#f28b82 (#b86b65)` | Bottom-right large metric + unit |
| Tech / key tags | `--jb-tag-hi / --jb-tag-lo` | `#60a5fa / #ece6df` | Highlighted skills / PKs (sky blue) vs secondary tags (off-white) |
| Geometry | `--jb-radius` / `--jb-gap` | `0px` / `6px` | Sharp corners and masonry mortar spacing |

## Brick Anatomy (Mandatory Map Parity)

Every brick across the entire product (Map, About me, Employers, Upcoming, Contracts, and Architecture / ER diagrams) **must** follow the exact Map-tab brick anatomy — never tall square boxes, rounded cards, or bordered panels:

```text
┌──────────────────────────────────────────────────────────┐  0px radius, 0px border
│  Role / Entity Title (Space Grotesk 700, 1.5px shadow)   │  never truncated with "..."
│  Employer / Layer / Subtitle (#cbc3ba, 0.84rem)          │
│                                                          │  ~2.5 : 1 wide ratio
│  Python   SQL   dbt                             0–2y     │  (270–316 × 124 px)
│  (#60a5fa / #ece6df, 600)          (large accent metric) │
└──────────────────────────────────────────────────────────┘
```

- **Proportions:** Wide and low (`~2.5 : 1`, `270–316 px × 124 px`). Never place multi-sentence paragraphs inside a brick; keep the brick scannable and open full details in `<BrickModal />` or `AdDetail` on click.
- **No borders or corner radius:** `border: 0`, `border-radius: 0`. Hover/selection uses an inset `1.5px` crisp `#f4f2ed` outline only.
- **Masonry grouping:** Group bricks with `<BrickCluster />` under a bold heading + monospace count, with alternating rows staggered right (`running bond`).

## Typography

- **Display & UI:** `Space Grotesk` (400, 500, 600, 700), self-hosted via `@fontsource`. Brick titles use bold `-0.02em` tracking with a subtle drop-shadow for crisp contrast.
- **Data, tags, counts & keys:** `IBM Plex Mono` (400, 500), self-hosted via `@fontsource`, tabular figures.

## Shared Brick Primitives (`frontend/src/ui/bricks/`)

Always compose new brick views (including Architecture / ER diagrams) from these primitives instead of writing one-off cards:

| Component | File | Purpose |
| --- | --- | --- |
| `<Brick />` | `frontend/src/ui/bricks/Brick.tsx` | Canonical brick card (`tone`, `title`, `subtitle`, `tags`, `meta`, `metric`, `metricUnit`, `href`, `onClick`). Re-exported as `BrickCard` in `frontend/src/jobs/BrickCard.tsx`. |
| `<BrickCluster />` | `frontend/src/ui/bricks/BrickCluster.tsx` | Map-style group heading + monospace count above running-bond staggered brick rows. |
| `<BrickModal />` | `frontend/src/ui/bricks/BrickModal.tsx` | Sharp Warm Espresso detail lightbox with Escape/backdrop dismissal, structured `parts`, and monospace `tech`/key tags. |
| `<EditorialRail />` | `frontend/src/jobs/EditorialRail.tsx` | Airy floating left-hand filter rail (desktop) and full-screen filter drawer (mobile). |
| `<BrickSurface />` | `frontend/src/jobs/BrickSurface.tsx` | Zoomable `JobMapCanvas` from 960 px; below it, touch lists for the views other than Map. |
| `<MobileMap />` | `frontend/src/jobs/MobileMap.tsx` | The jobs below 960 px under one row of tabs: Map, List and New jobs, with My choices and the panel for every filter. |
| `<Dropdown />` | `frontend/src/ui/Dropdown.tsx` | Button with a native popover anchored below it: the header menu and the short choices on a phone. |

## Protected Homepage Composition

`frontend/tests/design-system.spec.ts` and `frontend/tests/one-look.spec.ts` enforce:
- `#start` and `#jobbricks` use Warm Espresso ink `rgb(245, 242, 237)` and `Space Grotesk`.
- Desktop hero (`1440×900`): `.home-signature` centered at `440px` width lifted `24px`, `.home-name` at `64px` overlapping the signature by `8px`, `.home-role` in `rgb(168, 159, 149)`.
- Zero horizontal overflow at `320px`, `768px`, and `1440px`; no decorative divider rules between sections.
