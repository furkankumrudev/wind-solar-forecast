# Site design: plan for the redesign of reports/site

Status: **approved by the student and built** (2026-12-16, D-58). Nothing here changes the data
rules of D-56: one HTML file that works offline from the CD, no outside requests, every number
read from the CSVs under `reports/` through `src/site/placeholders.py`, status labels kept. The
first round built only the hero as a preview (section 7); the second built the whole site
(`reports/site/index.html` by `python -m src.site.build_site`; section 9). The questions of
section 8 are decided there.

## 1. Subject, audience, job

- **Subject.** A day-ahead bid for Turkish wind (and solar) generation: 19 forecast quantiles per
  hour, conformal calibration, and the newsvendor rule that bids the quantile
  τ̂ = c̄_surplus / (c̄_surplus + c̄_short); one pre-registered test on 2026.
- **Audience.** The advisor and the jury (mathematical engineering), and anyone who opens the CD.
- **Job.** In two minutes, answer: what is the problem, how does the rule work, what was the
  result, what did not work. From any number, one step down to the file it was read from.

## 2. Tokens

### Colour: the palette is the charts' encoding

Every hue on the page means what it means in the charts (`src/app/dashboard_charts.py`). Text,
links, rules and controls use only paper, ink and graphite.

| Token | Hex | Meaning (same in every chart) |
|---|---|---|
| `paper` | `#FFFFFF` | Page and chart ground. Neutral white, not cream. |
| `ink` | `#000000` | What happened: realized generation. Also body text, links, the bid handle. |
| `graphite` | `#636363` | Secondary text, axes, ticks (6.0:1 on paper). |
| `forecast` | `#2171B5` | The calibrated forecast (the quantile curve, fan lines). Tint `band` `#DEEBF7` for fan bands only. |
| `rule` | `#238B45` | Our rule: the τ̂ bid. Marks only; text next to it stays ink (4.3:1). |
| `solar` | `#A6761D` | Solar case (ochre, ColorBrewer Dark2). Replaces the old amber `#E3A21A`. |
| `uncalibrated` | `#E6550D` | Data colour: the uncalibrated forecast (pinball bars, reliability lines), set against the calibrated `forecast` blue. Marks only (3.7:1 on paper). |

The other categorical colours of the charts stay as they are and appear only inside charts and
their legends: point-forecast bid `#737373`, median bid (calibrated) `#9E9AC8` (in the hero the
darker `#807DBA`, 3.8:1). There is no brand colour and no colour for decoration.

### Type: one family, typeset like a mathematics text

**Literata** (variable, OFL 1.1, roman and italic; Literata Project Authors), from 12 px axis
labels to the 60 px headline through its optical-size axis (7–72): low contrast and open
spacing at small sizes, sharper at display sizes. Chosen because it has Greek (τ), the combining
circumflex (τ̂), Turkish letters, tabular and lining figures and real fractions, and was made for
long reading on screens. Only one family: charts, tables, prose and the headline share it.

- Prose: proportional lining figures. Numbers that change, tables and axes: tabular lining
  figures (`font-variant-numeric: lining-nums tabular-nums`), so nothing jitters.
- Italic has two jobs only: mathematical symbols (τ, τ̂) and status labels
  (*pre-registered test*, *validation*, *post-hoc*, *exploratory*, *illustrative single hour,
  not evidence*). No capitals, no pills, no letter-spacing.
- Embedded as a WOFF2 subset (Latin, Latin-1, Turkish, lowercase Greek, combining marks, dashes,
  quotes, minus, ≤ ≥ ×; roman weights 400–600, italic 400; 154 KB); `src/site/subset_fonts.py` rebuilds it from the upstream files.

### Type scale (px; classical scale of *The Elements of Typographic Style*)

| Size | Line height | Role |
|---|---|---|
| 12 | 16 | Axis ticks, table footnotes |
| 14 | 20 | Captions, chart labels, navigation, status lines |
| 18 | 29 (1.6) | Body text; 17 on screens under 560 px |
| 21 | 30 | Subtitle, the live sentence of a figure |
| 24 | 30 | Figure titles |
| 36 | 40 | Chapter headings; the headline under 560 px |
| 60 | 63 | The headline (weight 560, −0.01 em) |

The optical size follows the font size (`font-optical-sizing: auto`).

Measure: prose at most 34 em (about 66 characters), never above 80. Everything is left aligned
and ragged right; numbers in tables are right aligned on tabular figures.

### Space

8 px base: 4, 8, 12, 16, 24, 32, 48, 72, 96. Hierarchy comes from size and space, not boxes:
no cards, no shadows, one border radius (4 px) only on interactive controls.

## 3. Layout concept

**One page that reads like a short paper and works like an instrument: the figure of one hour
opens it, the story runs beside a figure that stays in view, and Data and About are reference
views.** Routes: `#/` (the story, with `#/story/<chapter>` anchors), `#/data`, `#/about`; the
D-57 routes (`#/problem`, `#/results` …) are kept as aliases that scroll to their chapter.

Hero, desktop (1280; 12 columns of the 1160 px measure, 24 px gutters). The headline is the
title of the figure: it spans the plot's eight columns and starts on its left edge; the subtitle
sits beside it on the readout column. The curve, the cut axis and the live sentence fit in the
first 800 px; the intro and the 2026 answer follow under the figure.

```
+---------------------------------------------------------------------------+
| Wind and solar forecast value                     The story   Data   About |
|                                                                           |
| Do honest forecast ranges                  | Probabilistic forecasting of |
| make cheaper bids?                         | wind and solar generation .. |
|                                            |                              |
| MWh                                        | One hour of wind             |
| Generation came in at 7,080.7 MWh          | 1 August 2025, 02:00 ...     |
| 7,000 -------------------------------------| Illustrative single hour,    |
|              |  1,456.0 MWh beyond   __/   | not evidence.                |
| 6,000        |            ______----       |                              |
|  ............o___----  median              | Bidding at τ = 0.386 means   |
| 5,000      / :                             | offering 5,624.7 MWh ... the |
|          /   :                             | hour cost 139,774.43 TL.     |
| 4,000   / τ̂ = 0.386                        |                              |
|   0    0.25 [=]  0.5      0.75        1    | So the rule bids at          |
|   |=========|=============================| |      150.34                 |
|   too much 150.34    too little 239.00     | τ̂ = --------------- = 0.386  |
|   The grey bar splits the axis ... drag    |     150.34 + 239.00          |
|                                            | Numbers and sources ...      |
| A wind or solar producer ...   | In the 2026 pre-registered test, ...     |
+---------------------------------------------------------------------------+
```

Hero, mobile (390): headline, subtitle, then the figure (on the first screen), its note, the
readout, the intro and the 2026 answer.

```
+------------------------------+
| Wind and solar forecast value|
| The story  Data  About       |
| Do honest forecast           |
| ranges make cheaper bids?    |
| Probabilistic forecasting... |
| [figure, full width, 360 px] |
| [axis cut by the two costs]  |
| note: the bar; how to drag   |
| One hour of wind ... live    |
| sentence, then the fraction  |
| Intro, then the 2026 answer  |
+------------------------------+
```

Story flow, desktop: chapters 1–7 in order (problem, rule, forecasts, calibration, test, where
the saving came from, solar); text in columns 1–5, the figure sticky in columns 6–12 and changed
by the step in view (IntersectionObserver, vanilla JS). Under the figure, one line opens its
table, sources and CSV (the D-56 block, kept).

```
+---------------------------------------------------------------------------+
| 2  The bidding rule                 |  +--------------------------------+  |
|    text of step a  (34 em max)      |  | figure, state of the step in   |  |
|                                     |  | view (sticky, top 72 px)       |  |
|    text of step b                   |  +--------------------------------+  |
|                                     |  Takeaway sentence (from the CSV)    |
|    text of step c                   |  Table, sources and CSV of this chart|
+---------------------------------------------------------------------------+
```

Story flow, mobile: no sticky figure; each step is its text followed by its figure.

Data (reference view): a plain index grouped by chapter, one row per chart: title (opens the
block), what it shows, the files with their row counts, CSV download; then the data-files table.

```
+---------------------------------------------------------------------------+
| Data                                                                      |
| Every chart on this site, with the numbers behind it.                     |
| 2 The bidding rule                                                        |
|   The rule in one hour        one hour, τ̂ and the two bids   worked_ex.. |
| 3 Forecasts                                                               |
|   Forecast error by method    pinball loss, wind and solar   forecast_q.. |
| ...                                                                       |
| Data files     file                         contents           rows      |
+---------------------------------------------------------------------------+
```

About (reference view): one 34 em column; about the project, people, how to explore further,
data and methods, how to cite. The limitations close the story as a short chapter 8. Footer on every view: three short paragraphs (project,
data with the Open-Meteo attribution, the disclaimer and code version), without headings in
capitals.

## 4. Principles

1. **Colour is data.** A hue appears only where it encodes the same thing as in the charts.
2. **Typeset like mathematics, used like an instrument.** τ̂ is a real symbol and the rule is a
   real fraction with the numbers of the hour; the reader moves the bid and watches the cost.
3. **Numbers live in sentences.** Each number sits in the sentence that says what it means, with
   its status in italic and its source one step away; no big-number tiles.
4. **Structure only where the content has it.** Chapter numbers 1–7 because the story is a
   sequence; no eyebrows, no labels above headings, no dividers between sections.
5. **One moment of motion.** On load the realized-generation line is drawn once (the outcome
   arrives after the forecast); everything else moves only when the reader moves it. Under
   `prefers-reduced-motion` nothing animates.
6. **The honest case is on the first screen.** The hour of the hero is one where the rule cost
   more than the median; the label says it is an illustration, not evidence.
7. **Quality floor without fuss.** Works without JavaScript (the figure's numbers and table are in
   the HTML), keyboard and screen reader can move the bid (`role="slider"`), visible focus,
   no horizontal overflow at 375 px.

## 5. Technical notes (as built)

- Charts in the page font: `src/site/chart_theme.py` (site only; the dashboard's
  `src/app/dashboard_charts.py` is unchanged) takes the dashboard's Altair charts, sets the site
  tokens (Literata, ink, graphite, grid `#EBEBEB`, solar rows of the five results in ochre) and
  renders them with static Literata instances registered in vl-convert
  (`vl_convert.register_font_directory`), so labels are measured in the font they are shown in.
  Each chart is drawn twice and inlined as SVG: 640 px for the figure column (13 px text) and
  360 px for phones (12 px text, long row labels on two lines, fewer x ticks). Axis labels
  closer than 6 px are thinned by Vega. τ̂ in a chart is an italic τ with a circumflex moved
  back over it by the glyph metrics of the font (`hat_shifts`).
- Values computed in JavaScript (the hero's bid and cost) are derived only from CSV values
  embedded in the page, and tests compare them with the Python functions
  (`src.decision.costs.quantile_at`, `imbalance_cost`) at every handle position.
- Budget: fonts about 0.2 MB of the 1.5 MB limit for the whole file; the whole site is about
  0.79 MB.
- Scrollytelling: on screens of 900 px and more each chapter is a 12-column grid, text in
  columns 1–5, the figure sticky in 6–12. An IntersectionObserver (with the document as root,
  so that it also works inside a frame) reports steps crossing a band in the middle of the
  window; the active step is the last one whose top has passed 55 % of the window. When the
  takeaway is read, the marks it speaks about stay and the others are dimmed (`data-focus`:
  fragments of the marks' aria labels, read from the same CSV cells as the takeaway). A figure
  taller than the window sticks by its bottom edge; the last step gets the room that keeps the
  figure in place while it is read. Under 900 px: one column, no sticky figure, nothing dimmed.

## 6. Review against the brief

The first draft of this plan was written, then checked against the brief and against what a
generic "data project site" would get. These parts read as defaults and were changed:

| First draft | Why it read as a default | Revision |
|---|---|---|
| Split hero: headline and two buttons on the left, the chart in a white card with a shadow on the right | The template hero of any product page; the card and buttons repeat the SaaS kit the brief rules out | The headline and intro share the top band; the figure takes the measure below with its live sentence beside it; no buttons (the story starts right under the hero) |
| Source Serif 4 for headings, Source Sans 3 for text | The usual academic web pairing, picked before looking at the content | One family, Literata, chosen for τ, τ̂, fractions, tabular figures and optical sizes from axis labels to headline |
| A link and button accent in a bright blue | Blue already means "forecast" in every chart; a UI accent would blur that | Links and controls in ink; colour only for data |
| "Key results" row of three number tiles | Big number with small label is explicitly ruled out, and it hides the status of each number | The 2026 answer as two sentences under the intro, status in italic, numbers from placeholders |
| Status labels as small capital "pills" | Capitals and pills are the template chrome the brief removes | Italic status text inside the sentence it qualifies |
| Fade-and-slide-up for every story step | Scattered entrance motion reads as generated | One drawn line on load; step changes swap the figure state without entrance effects |
| Headline set inside the chart's empty upper-left area | Clever but fragile: it fights the realized-generation line near the top and breaks on phones | Headline above the figure as its title, on the plot's columns |
| Menu folded behind a "Menu" button on phones | Three links do not need a menu | Links on a second line under the site name |

## 7. Hero draft (first round): build notes and critique

The preview and its builder (`src/site/hero_preview.py`, `tests/test_hero_preview.py`) were
folded into the site in the second round: the hero is now `src/site/hero.py`, its tests
`tests/test_site_hero.py`; the preview files are no longer built and are ignored by git.

Built: `reports/site/preview_hero.html` (243 KB, one file) by `python -m src.site.hero_preview`
from `reports/presentation/worked_example.csv` (the hour, embedded as JSON with the values as
written) and `src/site/placeholders.py` (the 2026 answer); fonts from `src/site/fonts/`
(Literata 3.103, OFL, `OFL.txt` beside them; `python -m src.site.subset_fonts` rebuilds them).
Screenshots: `reports/site/preview_hero_1280.png`, `reports/site/preview_hero_390.png`.
Tests: `tests/test_hero_preview.py` (in headless Edge at 1280 and 390 px, every one of the 92
handle positions, 0.05 to 0.95 in steps of 0.01 and τ̂, shows the bid and cost of
`src.decision.costs.quantile_at` and `imbalance_cost`; at τ̂ and 0.5 they are the values of
`worked_example.csv` and of the hourly decision file; nothing is loaded from outside).

**First screenshots, what was wrong and what changed**

| Seen | Change |
|---|---|
| At 1280 x 800 the figure started below the fold: the intro and the answer filled an 11-line top band, so the curve was not the first thing | The headline became the figure's title on the plot's columns, the subtitle moved beside it; the intro and the answer moved under the figure. The curve, the cut axis and the live sentence now fit in 800 px |
| Nothing said the figure moves; the handle looked like one more dot | A slider thumb on the τ axis; the drag and keyboard hint moved under the plot |
| Five bold numbers in the live sentence | Only τ, the bid and the cost (what the reader changes and what it costs) |
| The grey bar was not explained where it is | A note under the plot; the bar labels use the intro's words, "too much" and "too little" |
| 390 px: the gap label ran off the left edge | The label tries the right, then the left, then a shorter text, and never leaves the plot (tested at all 92 positions, also at 768, 1024, 1100) |
| 390 px: the marker of "Numbers and sources" sat outside the margin | Marker inside the text |
| At high τ (bid above generation) the dotted bid line struck through "Generation came in at" | Layers reordered: lines under the labels, labels with a white halo, handle on top |

**Still open after the first round, and what the second round did**

- The median dot was the charts' pale purple (about 2.5:1): now `#807DBA` (3.8:1), labelled
  "median of this forecast".
- The readout column is long; at 1280 x 800 the fraction ends just above the fold (kept).
- The focus ring around the whole plot was heavy: now a thin ring around the handle only.
- The grey bar's labels gave the unit on one side: now "TL/MWh" on both; the right label moves
  to a second line if the two would meet.
- The header links did nothing in the preview: they work in the site.

## 8. Questions of the first round (decided 2026-12-16, D-58)

Decisions: (1) one story page `#/` with Data and About as reference views; (2) one curve, the
0.5 point named "median of this forecast", with a note under the figure giving the bid of the
pre-registered comparison and the cost difference of this hour, from the CSV; (3) the 2026
answer stays under the hero; (4) Literata only, ochre `#A6761D` for solar; (5) the drafted
texts approved; (6) the preview and its screenshots stay local (ignored by git); fonts, subset
script, site code and tests are committed; brotli pinned so that the font test runs.

The questions as asked:

1. **Structure.** Merge Home, The problem, Forecasts and Results into one story page (`#/`) and
   keep Data and About as reference views, with the D-57 routes as aliases? This changes D-57
   and would be recorded as a new decision.
2. **The median in the hero.** The figure shows the calibrated forecast, so τ = 0.5 is the
   calibrated median (5,827.3 MWh, the worked example's comparison), not the point-forecast bid
   of the test (the uncalibrated median, 5,643.6 MWh, against which the rule cost 1,806.05 TL
   more in this hour). Keep it so, or add the uncalibrated curve and its median?
3. **The answer in the hero.** The wind sentence (`primary.sentence_2026`) and the solar sentence
   of card 3, slightly reworded ("For solar, calibrating the forecasts raised the 2026 cost by
   … (reading: …)"). Keep them under the figure?
4. **Typeface and colours.** Literata as the only family (about 205 KB of the file); ochre
   `#A6761D` for solar instead of amber.
5. **Texts drafted by Claude** that need the student's approval (rule 7): "Wind and solar
   forecast value", "The story", "One hour of wind", the live sentence, the note under the
   plot, "So the rule bids at", the labels "too much", "too little", "Generation came in at",
   and the hint.
6. **Files.** Commit the preview, its screenshots and the font files with the next round, or
   keep the preview local until the full site is rebuilt?

## 9. Full site (second round): build notes and critique

Built: `reports/site/index.html` (about 790 KB) by `python -m src.site.build_site`; the same
bytes when built twice. Views `#/` (hero, chapters 1–8), `#/data` (chart index by chapter and
the data-files table; a chart title opens its block with table, sources and CSV in a dialog),
`#/about`. Tests: `tests/test_site.py` (placeholders, views, links, switches, takeaways and their
focus, τ̂, chart widths and axis labels; in headless Edge at 1280, 1024, 768 and 390 px:
overflow with every tab and switch, takeaways of each case, the dialog, sticky figure and
dimming, visible focus) and `tests/test_site_hero.py`.

**Screenshots (headless Edge, 1280 and 390 px, every view), what was wrong and what changed**

| Seen | Change |
|---|---|
| Both chart sizes shown at once on desktop (the class of the inlined SVG was not set) | Class and accessible name set on the `<svg class="marks">` element, checked by the build |
| Data view: the chart index used half the width (it is a list, caught by the 34 em measure of prose lists) | The measure applies to prose lists only |
| Phones: the Data and About titles touched the header (the side padding rule reset the top padding) | Side padding set on its own |
| Phones: pinball chart with about 80 px for its bars; row labels took the rest | Long row labels break after ', ' too (from 20 characters) |
| Phones: x labels "800" and "1,000" touched | Labels closer than 6 px are thinned by Vega (all charts) |
| Phones: Sources tab wider than the screen (long file paths and selectors) | Sources text may break anywhere |
| Desktop: while the takeaway was read the figure had already scrolled half away (the chapter ended under the takeaway) | Room below the last step, computed from the figure's height |
| Scrolling back to the text left the takeaway's highlight on (steps overlapping the band report no change) | The active step is computed from the position of the steps whenever the observer reports |
| A figure taller than a short window would need a scroll bar of its own | It sticks by its bottom edge instead |

**Not fixed / known limits**

- At 1024 px the wide charts are scaled to about 0.82, so their text is about 10.7 px.
- Between the steps of a chapter there is deliberate empty space (about a quarter of the window)
  so that each step can be read beside the figure; on a long page this reads as gaps.
- The solar reliability chart appears twice (chapter 4 under the switch, chapter 7); in the Data
  index its second row says "Also in section 4" with a link to the first.
- The IntersectionObserver itself cannot run in the headless test (no frames are drawn with
  virtual time); the tests run the same update of the active step through a resize event.
- The aria labels of some chart marks keep the dashboard's ' · ' between group and period (read
  by screen readers, not shown).

**Third round (2026-12-16, after the student's check of 2fe7618)**

- Chapter 2 draws the hour the way the hero does: quantile level τ across, generation up; the
  guides rise from the τ axis to the curve and run left to the bid (`build_site.hour_chart`, same
  data and colours as the dashboard chart, which keeps its orientation).
- The gap label of the hero is placed where it meets neither the curve, the realized and bid
  lines, another label nor a dot (first the side of the gap away from the curve; long text,
  then short; no label if no place is free). Checked at every handle position at 1280, 1024,
  768 and 390 px; the old placement met the curve at 44 of 85 positions at 390 px.
- Data view: the second row of the solar reliability chart says "Also in section 4".

**Fourth round (2026-12-17): More results in the Data view**

- The Data view ends with the saved tables of `reports/test/` that the dashboard keeps in its
  detail sections (`src/site/more_results.py`): one entry each, title, one line, the block
  with Chart (if any), Table, Sources and Download CSV; Wind | Solar switches for monthly
  coverage and reliability; the post-hoc tables last under their label, each table with the
  label as caption. Tables keep a row on one line and scroll sideways in their frame.
- Small multiples (τ by hour, monthly coverage, reliability of the four models) are drawn once
  at 308 px, two side by side in the 640 px column and one under the other on phones; they
  share one key drawn from the charts' own scales, and the reliability panels share one
  vertical scale so the models can be compared.
- Budget: the new charts are drawn without a label per mark (inside an SVG with role="img"
  these are not read out; the table carries the data) and all chart SVGs drop inert
  attributes and extra decimals; the whole site is about 1.40 MB.
- Not changed: the comparison names in the chart are long, which leaves about half of the
  640 px for the intervals (on phones less).

**Fifth round (2026-12-17): closed entries**

- Each More results entry is a `<details>`: the summary is the title and its one line, with a
  small chevron (right when closed, down when open) and a hairline between entries; opened,
  the block sits under the title, indented as far as the title (no indent on phones). A
  route to an entry or a block opens it. The post-hoc checks of the recomputed numbers have
  their own heading after the diagnostics.
- The coverage charts start at the tenth below the lowest month (the note says so), not at 0%.
- A table wider than its frame shows a 40 px fade to white at the right edge until it is
  scrolled to its end; it is the only hint, no arrow or label.

