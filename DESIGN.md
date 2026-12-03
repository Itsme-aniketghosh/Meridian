---
name: Meridian
description: A calm, exact instrument for retiring an internal API, one hard question per role.
colors:
  ground: "#0c0d0f"
  sidebar: "#0f1012"
  pane: "#121316"
  raised: "#17181b"
  hover: "rgba(255, 255, 255, .035)"
  select: "rgba(255, 255, 255, .065)"
  hairline: "rgba(255, 255, 255, .07)"
  hairline-strong: "rgba(255, 255, 255, .12)"
  text: "#ececee"
  text-2: "#a0a1a8"
  text-3: "#8a8c94"
  status-red: "#f0565c"
  status-amber: "#e5a93c"
  status-green: "#4bb174"
  focus: "rgba(236, 236, 238, .55)"
  heat-lo: "#16171b"
  heat-hi: "#a3adff"
  heat-ink: "#0b0c12"
  ground-light: "#fbfbfb"
  sidebar-light: "#f5f5f6"
  pane-light: "#ffffff"
  raised-light: "#ffffff"
  hover-light: "rgba(0, 0, 0, .03)"
  select-light: "rgba(0, 0, 0, .055)"
  hairline-light: "rgba(0, 0, 0, .075)"
  hairline-strong-light: "rgba(0, 0, 0, .13)"
  text-light: "#17181a"
  text-2-light: "#5c5e66"
  text-3-light: "#6b6d75"
  status-red-light: "#d6363c"
  status-amber-light: "#a86d08"
  status-green-light: "#1f8a4c"
  focus-light: "rgba(23, 24, 26, .5)"
  heat-lo-light: "#eef0f5"
  heat-hi-light: "#3846d6"
  heat-ink-light: "#ffffff"
typography:
  display:
    fontFamily: "Geist, Segoe UI, system-ui, sans-serif"
    fontSize: "clamp(28px, 4.2vw, 52px)"
    fontWeight: 600
    lineHeight: 1.04
    letterSpacing: "-0.035em"
  headline:
    fontFamily: "Geist, Segoe UI, system-ui, sans-serif"
    fontSize: "22px"
    fontWeight: 600
    lineHeight: 1.5
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Geist, Segoe UI, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Geist, Segoe UI, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "\"tnum\" 1, \"cv11\" 1"
  section:
    fontFamily: "Geist, Segoe UI, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 500
  label:
    fontFamily: "Geist, Segoe UI, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
  figure:
    fontFamily: "Geist, Segoe UI, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 500
    letterSpacing: "-0.01em"
  mono:
    fontFamily: "Geist Mono, ui-monospace, Cascadia Mono, Consolas, monospace"
    fontSize: "0.92em"
rounded:
  kbd: "4px"
  tag: "5px"
  nav: "6px"
  control: "7px"
  panel: "8px"
  dialog: "12px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "20px"
  gutter: "24px"
  section: "28px"
  bottom: "48px"
components:
  button-primary:
    backgroundColor: "{colors.text}"
    textColor: "{colors.ground}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "32px"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "32px"
  button-ghost-hover:
    backgroundColor: "{colors.hover}"
  nav-item:
    textColor: "{colors.text-2}"
    rounded: "{rounded.nav}"
    padding: "6px 8px"
  nav-item-current:
    backgroundColor: "{colors.select}"
    textColor: "{colors.text}"
  list-row:
    backgroundColor: "transparent"
    padding: "8px 10px"
    height: "48px"
  list-row-selected:
    backgroundColor: "{colors.select}"
  select:
    backgroundColor: "{colors.pane}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    height: "32px"
  tag-real:
    textColor: "{colors.text}"
    rounded: "{rounded.tag}"
    padding: "1px 6px"
  tag-example:
    textColor: "{colors.status-amber}"
    rounded: "{rounded.tag}"
    padding: "1px 6px"
  command-bar:
    backgroundColor: "{colors.raised}"
    rounded: "{rounded.dialog}"
    width: "560px"
---

# Design System: Meridian

## Overview

**Creative North Star: "The Calm Instrument"**

Meridian is a dense, quiet, keyboard-first tool on a near-black graphite ground (light theme supported, `?theme=light|dark` pins one for a projector). Each migration reads like a departure with a posted status and a reason, carried by column rhythm and a fixed status vocabulary, never by a literal board, coloured tiles or boxed panels. Greys carry everything; colour appears only where it means something: a status, or the one sequential heat hue in charts.

Structure is hairlines and space. A list is a top hairline and rows divided by hairlines; a Home section is a hairline and 24px of air. Surfaces step up by tone (ground, sidebar, pane, raised) rather than by shadow. The only shadows belong to things that float: the command bar, the export dialog, tooltips.

**Key Characteristics:**
- Greys only; colour reserved for status (dot plus word) and the heat ramp.
- Hairline dividers instead of boxes; tonal steps instead of shadows.
- Geist for UI, Geist Mono for code, paths, SHAs and ids only; tabular figures everywhere.
- Every screen states its data: real block or example data, run, snapshot, coverage.
- Teams, never people.

## Colors

A fully neutral graphite system with three status colours and one cool sequential hue. Each token has a dark value (default) and a light value (the `-light` keys).

### Primary
- **Graphite Ink** (`text`): primary text, and the fill of the primary button with the ground as its label. There is no brand hue; the ink is the accent.

### Tertiary
- **Heat Periwinkle** (`heat-lo` to `heat-hi`, text on hot cells `heat-ink`): the one sequential hue, mixed in OKLCH by share for the treemap cells, the heat legend, and the retiring-API nodes in the call graph. Charts only.

### Status
- **Signal Red** (`status-red`): stalled, flagged, a removed diff line, the late figure.
- **Waiting Amber** (`status-amber`): blocked, review, a push-check note, the Sample data tag.
- **Moving Green** (`status-green`): moving, clear, an added diff line; Done is a hollow green ring.

### Neutral
- **Graphite Ground** (`ground`), **Sidebar** (`sidebar`), **Pane** (`pane`, the peek column, inputs, code blocks), **Raised** (`raised`, dialogs, tooltips, hover lift on story steps): four tonal steps.
- **Hover** / **Select** (`hover`, `select`): translucent row washes for pointer hover and the current row or nav item.
- **Hairline** / **Strong Hairline** (`hairline`, `hairline-strong`): every divider; the strong one for control borders, kbd and dashed banners.
- **Secondary Text** (`text-2`): body copy, section titles, values. **Tertiary Text** (`text-3`): labels, units, metadata; raised for projector contrast and still the floor, never dimmer.
- **Focus** (`focus`): the 2px outline, offset 2px.

### Named Rules
**The Dot-and-Word Rule.** Status is always a 7px dot followed by a word (Stalled, Blocked, Moving, Done, Flagged, Review, Clear, Note, Passed). Never a coloured fill, a coloured row, or colour alone. Push checks follow it too.

**The Greys-Carry-It Rule.** No brand colour. If a pixel is coloured, it is a status or a heat value; everything else is graphite.

## Typography

**Display / Body Font:** Geist (Segoe UI, system-ui fallback), weights 400/500/600 from Google Fonts.
**Mono Font:** Geist Mono (ui-monospace, Cascadia Mono, Consolas fallback), at 0.92em.

**Character:** One sans at three weights does all the work; the mono marks the things you could paste into a terminal.

### Hierarchy
- **Display** (600, clamp(28px, 4.2vw, 52px), 1.04, -0.035em): Home's headline only, max 17ch; the key figure gets a 3px ink underline.
- **Headline** (600, 22px, -0.015em, balanced wrap): one per view, the page title.
- **Title** (600, 15px; 17px in the peek column): Home section titles and the peek title.
- **Section** (500, 13px, secondary text): list section labels in the views, sentence case.
- **Body** (400, 14px, 1.5; 15px for Home's lede, max 70ch; notes 13px/1.55).
- **Figure** (500, 20px, -0.01em; 19px in the block strip, 36px for the push risk score): numbers with a 12px tertiary label beneath.
- **Label** (400, 12px, tertiary text): column heads, units, sources, legends, metadata.

### Named Rules
**The 12px Floor Rule.** No label or readable UI text is smaller than 12px.

**The Mono-Means-Code Rule.** Mono is for code, paths, symbols, SHAs, run ids and table names, nothing else.

**The No-Eyebrow Rule.** No uppercase eyebrows or kickers above titles; labels are sentence case.

**The Whole-Number Rule.** Numbers and ids never wrap mid-value: numeric and mono table cells are `nowrap`, figures are tabular (`tnum`), and counts use `en` thousands separators.

## Layout

A fixed 232px sidebar (wordmark, Jump to with ⌘K, Home, the "Your views as" role select and its views, the block and snapshot at the foot) beside a main column with a 48px sticky breadcrumb bar (88% ground with a 12px blur). View pages are a list column plus a 360px peek pane for the selected row; Ticket tools is single-column at max 1040px; Home is one column at max 1320px.

Rhythm: 24px gutters (16px under 760px, always with safe-area insets), 28px between sections in a view, 20px between Home sections, 10px inside a section, rows at least 48px tall with 16px column gaps. A view drawn from sample data opens with the Sample data banner; no other view has a data line.

Breakpoints: at 1100px the peek drops below the list and Home's grids go to one column (story steps to two, the block strip to four); at 760px the sidebar becomes a top strip with a horizontally scrolling nav, the breadcrumb bar hides, column heads hide and rows reflow to two columns; at 560px story steps stack.

**The Hairline-and-Space Rule.** Group with a 1px hairline and space, not a box. Home sections are a top hairline with 24px above the title; lists are a top hairline and hairline row dividers.

## Elevation & Depth

Flat by default. Depth is tonal: ground, sidebar, pane and raised are successive steps. Shadows exist only on floating layers.

### Shadow Vocabulary
- **Float** (`0 16px 48px rgba(0,0,0,.5), 0 0 0 1px rgba(255,255,255,.08)` dark; `0 16px 48px rgba(0,0,0,.14), 0 0 0 1px rgba(0,0,0,.08)` light): the command bar, the export dialog, chart tooltips.
- **Pressed segment** (`0 1px 2px rgba(0,0,0,.25), 0 0 0 1px` hairline): the active option in a segmented control.

Scrims: 35% black behind the command bar, 55% behind the export dialog. No glows: Home is a page header, key numbers and lists like every other view.

### Named Rules
**The Only-Floats-Cast Rule.** Nothing at rest casts a shadow; a shadow means the layer is above the page.

## Shapes

Small, consistent corners: 4px kbd, 5px tags, 6px nav items and the focus ring, 7px buttons, selects and treemap cells, 8px inline panels (coverage list, error state, dashed example banner, tooltips), 12px dialogs. Pills (999px) only for the repository chips. Status dots are circles; Done is a ring (1.5px inset). List rows have no corners; they span edge to edge under hairlines.

## Components

### Buttons
- **Shape:** 32px tall, 7px corners, 12px side padding, 13px/500 label, optional icon and dimmed kbd hint (e.g. `↵`).
- **Primary:** ink fill, ground label. One per decision (Open the migration, Score it, Migration).
- **Ghost:** transparent with a strong hairline border; hover adds the hover wash. Used for Copy, Show all, Ticket tools, Export.
- **States:** hover dims primary to 90%; press scales to 0.97 (150ms); disabled is 40% opacity. Copy swaps its icon to a check and its label to "Copied" for 1.4s.

### Lists and rows
- **Style:** grid rows, min 48px, 8px vertical padding, hairline bottom, name in 500 ink with a 12px tertiary sub-line, numbers right-aligned.
- **States:** pointer hover gets the hover wash; the current row (`aria-current`) and pressed rows get the select wash. J/K and arrows move, Enter opens, double-click opens.

### Key numbers
- A row of up to four figures (26px/600, tabular) with a 13px secondary label and an optional 12px tertiary line that wraps rather than truncates. No tile and no box: the figures sit on the page, split by inset vertical hairlines (two per row under 900px). A clickable one gets the hover wash on 8px corners and presses to 0.98.

### Attention rows
- A list row with the status dot, a 500 ink title, a tertiary sub-line and a right-hand action ("See why it's stuck →", 12px tertiary, ink on hover with the arrow nudged 2px). A row with no status keeps the dot's column empty: no grey bullet.

### Who's looking (demo only)
- The welcome screen asks for a role and a team (shown by repository name), then opens that level's first page; the sidebar shows the choice with a ghost Change. A tech lead or engineer whose team is named after a repository opens Overview on that repository. In a company, sign-in decides this instead.

### Tables
- 13px, tabular figures, 12px tertiary 500 column heads with a hairline under them, hairline rows, first column in ink, numeric columns right-aligned. Ten to twelve rows show; a ghost "Show all N" expands.

### Notes
- Body text in ink with pre-wrap, a 12px source line (Template, or LLM · passed the gate, plus model and team), then Copy. Over 600 characters, a note shows its start and a ghost "Show all"; Copy always takes the whole text.

### Data line
- A view drawn from the made-up example repo opens with a dashed 8px banner: a "Sample data" tag (amber text, amber 45% border) and one plain sentence. Run ids, snapshot dates, block coverage and where rows came from stay in the API's `meta` for us; they never reach the screen.

### Navigation
- Sidebar items: 6px/8px padding, 6px corners, secondary text with tertiary icons (16px line icons, 1.5 stroke); current item gets the select wash and ink icon. Breadcrumb in 13px tertiary with the last crumb in ink.

### Command bar (signature)
- ⌘K opens a 560px raised dialog at 14vh with the Float shadow: a 15px input, up to 12 options with a right-aligned hint, a footer of kbd hints and "Filters this list only; nothing is sent". It filters locally; nothing typed leaves the page.

### Treemap and charts
- Treemap cells mix the heat ramp by share in OKLCH, 7px corners separated by a 1.5px pane inset; the selected cell gets a 3.5px inset ring; labels in mono 12.5px, percentage 26px/600. Bar rows: 6px tracks in hairline, fills in secondary text, ink on hover. Legends and axes in tertiary text.

### Status
- 7px dot plus word, 8px gap, optional tertiary "since" (e.g. `12d`). Stalled and Flagged add a soft 3px red halo at 18%.

## Motion

- **Keyboard actions are not animated.** J/K, Enter and ⌘K move or open instantly; no scroll animation, no slide.
- **Page change:** the view fades in over 140ms (opacity only).
- **Welcome:** the demo's first screen rises 6px and fades in over 360ms on the strong ease-out, once per tab; beside it the picture of how Meridian works (codebase and tickets into Meridian, four answers out) settles slab by slab and draws its lines once. Nothing loops; none under reduced motion.
- **Bars** grow from the left over 260ms on `cubic-bezier(0.23, 1, 0.32, 1)`.
- **Feedback:** hover washes 120–160ms ease; press scales 0.97–0.99 over 150–160ms; the export dialog pops from 0.98 over 160ms.
- **Spinner:** 600ms linear rotation, 2s under reduced motion.
- **Reduced motion:** every animation and transition collapses to 1ms; the dialog pop is removed.

## Do's and Don'ts

### Do:
- **Do** show only what a developer acts on: no run ids, snapshot dates, coverage, model numbers or how a text was written.
- **Do** mark sample data with the amber "Sample data" tag and dashed banner.
- **Do** show status as a 7px dot plus a word, everywhere, including push checks.
- **Do** group with hairlines and space; keep surfaces flat and tonal.
- **Do** keep small text at 12px or larger and tertiary text at `text-3` or brighter.
- **Do** keep numbers and ids on one line, tabular, right-aligned in columns.
- **Do** collapse long notes and long tables behind a ghost "Show all", and let Copy take everything.
- **Do** name teams and services; never say how a text was produced.
- **Do** carry the wordmark (`public/logo.png`, white on transparent, inverted on light) as the brand mark wherever there is room for it.
- **Do** use the M mark where the wordmark can't be read: the favicon and home-screen icon (`public/favicon.svg`, `favicon-32.png`, `apple-touch-icon.png`: the wordmark's M on a graphite tile, its three circuit nodes in periwinkle) and `public/mark.svg` (the white M alone, for small spaces). In the top left (the sidebar and the welcome's header) the M leads the wordmark at the same height, 8px apart: `Logo` in `lib.js`. One wordmark per screen: the header carries it, so the welcome picture's Meridian slab carries the M alone. The picture is greys like everything else (no glow, no gradient, no per-part colour) and is left out on phones, where its labels would fall under 12px. Under the fold, past a hairline, the launch video (`public/meridian-intro.mp4`, poster `meridian-intro.jpg`): it plays only when asked, never autoplays, and loads nothing before its poster.

### Don't:
- **Don't** render a person's name anywhere; teams, never people.
- **Don't** box sections in bordered cards or tint whole rows or tiles by status.
- **Don't** add a brand colour or use status colours decoratively.
- **Don't** use uppercase eyebrows or kickers.
- **Don't** animate keyboard navigation.
- **Don't** set UI text in mono unless it is code, a path, an id or a SHA.
- **Don't** offer actions Meridian doesn't support (it navigates, copies, checks, scores, exports and opens GitHub; it never files or sends).

## Open items

Known gaps, not rules: none open.

Closed: Retirements shows each API's status (its worst team's, from `/api/scopes`); repo-style team ids render as written; long call-site lists read one line per file. Dec 1: every text is at the 12px floor (axis ticks, call-graph labels, treemap subtitles, keyboard hints, coverage notes), and the mockup's unused CSS is gone (`.grid-2`, `.grid-3`, `.c-port`, `.impact`, `.expand`, `.card.link`, the `roll` animation; `.tag` is used by `lib.js`, so it stays).
