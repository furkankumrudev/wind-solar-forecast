# Site design: reports/site

Status: built, texts approved by the student (section 7). Decisions: D-56 (data
rules), D-58 (one story page, Literata, colours), D-61 (opening as a preview of the thesis), D-62
(Data, About and the footer). Earlier drafts of this document are in the git history.

The site is one HTML file that works offline from the CD. It asks for nothing outside the file.
Every result number in the text is read from a CSV under `reports/` through
`src/site/placeholders.py`; the status labels stand next to the results.

## 1. Subject, audience, job

- **Subject.** A day-ahead bid for Turkish wind (and solar) generation: 19 forecast quantiles per
  hour, conformal calibration, and the newsvendor rule that bids the quantile
  τ̂ = c̄_surplus / (c̄_surplus + c̄_short); one pre-registered test on 2026.
- **Audience.** The advisor and the jury (mathematical engineering), and anyone who opens the CD.
- **Job.** In two minutes, answer: what is the problem, how does the rule work, what was the
  result, what did not work. From any number, one step down to the file it was read from.

## 2. Tokens

### Colour: the palette is the charts' encoding

Every hue on the page means what it means in the charts (palette `LIGHT` of
`src/app/dashboard_charts.py`; the dashboard has its own dark palette, D-60). Text, links, rules
and controls use only paper, ink and graphite.

| Token | Hex | Meaning (same in every chart) |
|---|---|---|
| `paper` | `#FFFFFF` | Page and chart ground. Neutral white, not cream. |
| `ink` | `#000000` | What happened: realized generation. Also body text, links, the bid handle. |
| `graphite` | `#636363` | Secondary text, axes, ticks (6.0:1 on paper). |
| `forecast` | `#2171B5` | The calibrated forecast (the quantile curve). Tints for the ranges only: 80% `#DEEBF7`, 50% `#9ECAE1`. |
| `rule` | `#238B45` | Our rule: the τ̂ bid. Marks only; text next to it stays ink (4.3:1). As a line over the forecast bands: `#31A354`. |
| `solar` | `#A6761D` | Solar case (ochre, ColorBrewer Dark2). |
| `uncalibrated` | `#E6550D` | Data colour: the uncalibrated forecast (pinball bars, reliability lines), set against the calibrated `forecast` blue. Marks only (3.7:1 on paper). |

The other categorical colours of the charts stay as they are and appear only inside charts and
their legends: point-forecast bid `#737373`, median bid (calibrated) `#9E9AC8` (in the figure of
one hour the darker `#807DBA`, 3.8:1). The picture of the year in the Data view has two ramps for
the amount generated: a sea blue for wind, apart from the blue of the forecasts, and the ochre of
the solar charts; white means no forecast. There is no brand colour and no colour for decoration.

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
  quotes, minus, ≤ ≥ ×; roman weights 400–600, italic 400; 154 KB); `src/site/subset_fonts.py`
  rebuilds it from the upstream files.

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

## 3. Layout

One page that reads like a short paper, with two reference views. Routes: `#/` (the story, with
`#/story/<chapter>` anchors), `#/data`, `#/about`. The routes of D-57 (`#/problem`, `#/results`
and others) lead to their chapter.

**Story.** The cover holds the question, the title, the names, five days of wind and the findings
of the 2026 test in four sentences. "How it works" gives the method in four steps, each with a
drawing that holds no data and a link to its chapter. Chapters 1 to 8 follow, from the problem to
the limitations. On screens of 900 px and more the text of a chapter runs in columns 1 to 5 and
its figure stays in view in columns 6 to 12; under 900 px each text is followed by its figure.
The figure of chapter 2 is one hour in which the reader moves the bid and reads its cost. Under
each chart: Chart, Table, Sources, Download CSV.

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

**Data.** "Any day of 2025" comes first: the year in one picture, a column per day and a row per
hour, darker where more was generated, with bars for the cost difference between the two bids.
The day the reader chooses (click, drag, arrow keys, buttons, date field or one of four examples)
is shown below with its ranges, both bids, generation and cost. Then six chart pictures that open
the charts, More results (the saved tables that the story leaves out) and the list of files, both
closed until opened.

**About.** A map of the five places whose weather forecasts the models read; one day of bids on a
line of time; seven years of generation with the years for learning, choosing and testing; ten
words explained; then who made it, what it is not, how to check a number, sources and licences.

**Footer.** One sentence and a link to "Sources and licences" in About.

## 4. Principles

1. **Colour is data.** A hue appears only where it encodes the same thing as in the charts.
2. **Typeset like mathematics, used like an instrument.** τ̂ is a real symbol and the rule is a
   real fraction with the numbers of the hour; the reader moves the bid and watches the cost.
3. **Numbers live in sentences.** Each number sits in the sentence that says what it means, with
   its status in italic and its source one step away; no big-number tiles.
4. **Structure only where the content has it.** Chapter numbers because the story is a sequence;
   no labels above headings, no cards, no pills.
5. **One moment of motion.** The line of the realized generation on the cover is drawn once;
   everything else moves only when the reader moves it. Under `prefers-reduced-motion` nothing
   moves by itself.
6. **The honest case is on the first screen.** The five days of the cover are the default days of
   the dashboard, not a selection: on them our bid cost more than the point-forecast bid
   (`tests/test_site_cover.py`). The label says that they are an illustration, not evidence. The
   first day of the explorer is one of them; its four examples are the extremes of the year and
   are named as such.
7. **Quality floor without fuss.** The texts, charts and tables are in the HTML and can be read
   without JavaScript (only the day explorer needs it, and says so); keyboard and screen reader
   can move the bid and the day
   (`role="slider"`); visible focus; no horizontal overflow at 390 px; print rules (the story
   takes about ten A4 pages, the first with the cover and the findings).

## 5. Technical notes

- **Charts.** `src/site/chart_theme.py` takes the dashboard's Altair charts, sets the site tokens
  (Literata, ink, graphite, grid `#EBEBEB`, solar in ochre) and renders them with static Literata
  instances registered in vl-convert, so labels are measured in the font they are shown in. Each
  chart is drawn twice and inlined as SVG: 640 px for the figure column (13 px text) and 360 px
  for phones (12 px text). τ̂ in a chart is an italic τ with a circumflex moved back over it by
  the glyph metrics of the font (`hat_shifts`).
- **Numbers of the page script.** The bid and cost of the hour in chapter 2 are derived only from
  CSV values embedded in the page; tests compare them with `src.decision.costs.quantile_at` and
  `imbalance_cost` at every handle position. The explorer (`src/site/explore.py`) embeds the cells
  of the hourly files rounded to whole MWh and sums by day made from the unrounded cells; its
  script subtracts one cost from the other and computes nothing else; tests compare every day of
  2025 with the files.
- **What the explorer cannot show.** The hours of 2026 were not saved (D-53) and the site computes
  nothing of 2026. The calibrated solar hours of 2025 were not saved either, so the solar ranges
  and bids are those before calibration; the notes say so.
- **About** (`src/site/about.py`). Outline of the map: Natural Earth, public domain, thinned and
  saved in `src/site/turkiye.json`. The line of time holds 57 hours to scale, from the weather run
  to the end of the delivery day; generation is black where it was known at the bid and on the
  delivery day, grey between.
- **Sticky figures.** An IntersectionObserver reports steps crossing a band in the middle of the
  window; the active step is the last one whose top has passed 55 % of the window. When the
  takeaway is read, the marks it speaks about stay and the others are dimmed (`data-focus`).
- **Size.** Fonts about 0.2 MB, embedded year data about 0.26 MB; the whole file about 1.8 MB, with
  a limit of 2 MB in the tests.

## 6. Known limits

- At 1024 px the wide charts are scaled to about 0.82, so their text is about 10.7 px.
- Between the steps of a chapter there is empty space (about a quarter of the window), so that
  each step can be read beside the figure.
- The comparison names in the interval chart are long, which leaves about half of the 640 px for
  the intervals.
- The IntersectionObserver itself cannot run in the headless test (no frames are drawn with
  virtual time); the tests run the same update of the active step through a resize event.
- The page was tested in Edge; Chrome uses the same engine. Firefox and Safari were not tested.

## 7. Texts written by Claude Code

Drafted by Claude Code (`src/site/content.md`) and approved by the student on 2026-12-24; the
other texts were approved with D-58.

1. Cover: title and note of the chart; "What the 2026 test showed" with its four sentences and the
   line on the words in italics. The sentences are filled from the saved cells, with the reading
   of the test plan in italics, and draw no conclusion; an answer to the question of the title in
   one sentence is left to the student.
2. The step "Test it once".
3. Chapter 2: the sentence that leads to the formula. Chapter 3: the last two sentences (settings,
   training on all data before 2026, single test). Chapter 5: "before the models were run on
   2026". Chapter 8: the window behind τ̂; the two weather choices; "issued at 12:00 UTC two days
   before delivery".
4. Chart notes: what the pinball loss is; "LightGBM with weather forecasts (B)".
5. Data: the introduction; the explanation of the picture and the two sentences about the year;
   the names of the four example days; titles and lines of the six chart pictures; the line under
   "More results" and "Source files".
6. About: the introduction; the note under the map; the four moments of the day of bids; the three
   texts about the years; the ten words; "Who made it", "What it is not" (its second sentence),
   "Check a number", "Try the dashboard".
7. Footer: "A student project that looks back at past data. It is not investment advice."
