---
name: What to ID
description: Design system of the What to ID site (id.openbiodiversity.ca), recorded from the shipped code.
colors:
  bg: "#fdfdfb"
  panel: "#fff"
  ink: "#1a2e1a"
  muted: "#4f5f4b"
  line: "#dce5d8"
  bar: "#2d5a27"
  "on": "#2d5a27"
  onink: "#fff"
  chip: "#f1f7f1"
  total: "#d1e7d1"
  share: "#c2410c"
  warn: "#8a4b00"
  warnbg: "#fdf0dc"
  good: "#1a7f37"
  rlab: "#3b78c4"
  rlook: "#d97a12"
  rboth: "#8a5fb0"
  bg-dark: "#121a11"
  panel-dark: "#1a2419"
  ink-dark: "#f1f7f1"
  muted-dark: "#b9c7b5"
  line-dark: "#33402f"
  bar-dark: "#8fc48a"
  on-dark: "#b8d8b8"
  onink-dark: "#0a1409"
  chip-dark: "#222e20"
  total-dark: "#2a3d27"
  share-dark: "#fb923c"
  warn-dark: "#ffc27a"
  warnbg-dark: "#3a2a14"
  good-dark: "#57d17a"
  rlab-dark: "#5b9bea"
  rlook-dark: "#f0a04b"
  rboth-dark: "#b48ad6"
typography:
  meta:
    fontFamily: 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif'
    fontSize: "12px"
    fontWeight: 400
  label:
    fontFamily: 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif'
    fontSize: "13px"
    fontWeight: 400
  body:
    fontFamily: 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif'
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.4
  title:
    fontFamily: 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif'
    fontSize: "16px"
    fontWeight: 600
  head:
    fontFamily: 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif'
    fontSize: "18px"
    fontWeight: 700
  display:
    fontFamily: 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif'
    fontSize: "22px"
    fontWeight: 700
rounded:
  xs: "3px"
  sm: "6px"
  md: "12px"
  lg: "20px"
  full: "999px"
spacing:
  "2": "2px"
  "4": "4px"
  "6": "6px"
  "8": "8px"
  "12": "12px"
  "16": "16px"
  "20": "20px"
components:
  nav-link:
    textColor: "{colors.muted}"
    height: "44px"
    padding: "0 12px"
  nav-link-current:
    textColor: "{colors.ink}"
  button-primary:
    backgroundColor: "{colors.on}"
    textColor: "{colors.onink}"
    rounded: "{rounded.full}"
    height: "30px"
    padding: "0 12px"
  chip:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.full}"
    height: "34px"
    padding: "0 14px"
  chip-selected:
    backgroundColor: "{colors.on}"
    textColor: "{colors.onink}"
  segment:
    backgroundColor: "{colors.chip}"
    textColor: "{colors.ink}"
    height: "30px"
    padding: "0 12px"
  segment-selected:
    backgroundColor: "{colors.on}"
    textColor: "{colors.onink}"
  card-photo:
    backgroundColor: "{colors.chip}"
    rounded: "{rounded.md}"
  popover:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "12px"
  sheet:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
  input:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    height: "28px"
    padding: "0 8px"
---

# Design System: What to ID

This file records the design system as it ships. Every value below was read from the code under `src/what_to_id/`. Nothing here is a plan. Where the code disagrees with itself, the disagreement is listed under "Known inconsistencies" and not smoothed over.

## Overview

The site is a set of self-contained HTML pages built by Python (`page_*.py`). Each page inlines its own CSS and JS. The shared layer is small: `page_nav.py` holds the colour tokens, the type scale, the touch token, the focus ring, the header and the menu. Identify adds its own stylesheets from `identify_assets/`. The map adds `map_assets/*.css`.

The look is a dense tool. Body text is 14 px. Most labels are 12 or 13 px. Surfaces are near-white or near-black with a green tint. One green carries selection, links and focus. Photos are the main content and get the most room. Floating surfaces (panels, popovers, sheets) share one shadow and one border colour.

No creative north star or mood language is recorded. That needs the owner's words and none exist in the repo.

**Key characteristics:**
- One green accent on green-tinted neutrals, in a light and a dark theme.
- One typeface stack led by Inter, six sizes as custom properties.
- Pills for controls (999 px radius), 12 px corners for cards and popovers, 20 px for sheets.
- Compact sizes for a mouse, 44 px targets for a finger, switched by pointer type and not by width.
- Phone layouts turn side panels and popovers into bottom sheets.
- Identify and Explore run in English and French.

## Colors

Neutrals are tinted green. The accent is a dark forest green in light theme and a pale green in dark theme. All tokens are defined in `page_nav.py` (`CSS`), except the three range colours in `identify_assets/identify_ranges.css`.

Theme selection (`page_nav.py:127-139`): light is the default. Dark applies under `@media (prefers-color-scheme:dark)` unless `data-theme="light"` is set, and under `:root[data-theme="dark"]`. No page has a theme switch. `identify.html` reads `?theme=light|dark` from the URL and sets `data-theme`, so a host page can pin an embedded frame.

### Primary

| Token | Light | Dark | Use |
|---|---|---|---|
| `--on` | `#2d5a27` | `#b8d8b8` | Fill of a selected control: active tab, pressed chip, checked segment, primary button, count badge, switch track when on. Also the underline of the current nav link and the border of a selected row or candidate. |
| `--onink` | `#fff` | `#0a1409` | Text and icons on `--on`. |
| `--bar` | `#2d5a27` | `#8fc48a` | Links (`a{color:var(--bar)}`), the focus ring, small data bars under group rows, checked checkbox in the area list. |

In light theme `--on` and `--bar` are the same value. In dark theme they differ.

### Secondary

| Token | Light | Dark | Use |
|---|---|---|---|
| `--warn` | `#8a4b00` | `#ffc27a` | Text of an excluded ("not") chip and of notices. |
| `--warnbg` | `#fdf0dc` | `#3a2a14` | Background behind `--warn`. Excluded chips also get a 1 px dashed `--warn` border. |
| `--share` | `#c2410c` | `#fb923c` | A range chip that flags a record outside the species' range (`.rchip.bad`), and the bar fill on Confused pairs. |
| `--good` | `#1a7f37` | `#57d17a` | The "done for today" state on the count line and the finished progress bar. |

### Tertiary

| Token | Light | Dark | Use |
|---|---|---|---|
| `--rlab` | `#3b78c4` | `#5b9bea` | Range map: where the labelled species is known. |
| `--rlook` | `#d97a12` | `#f0a04b` | Range map: where the look-alike is known. |
| `--rboth` | `#8a5fb0` | `#b48ad6` | Range map: where both are known. |

Taxon group colours are data colours, not tokens. They live in `map_assets/map_filter.js` as RGB triples: `MapFilter.BY` (one per iconic group), `MapFilter.PAL` (16-colour palette), with dark-theme overrides in `BYD` and `PALD`. A group icon at rest is drawn as `color-mix(in srgb, var(--c) 50%, var(--muted))` and takes its full colour on hover, focus or when pressed (`identify_bar.css:12-13`).

### Neutral

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#fdfdfb` | `#121a11` | Page background. Also the fill of the search input inside a panel. |
| `--panel` | `#fff` | `#1a2419` | Raised surfaces: header, search bar, panels, popovers, sheets, the compare panel. |
| `--ink` | `#1a2e1a` | `#f1f7f1` | Text. Hover border of a chip. |
| `--muted` | `#4f5f4b` | `#b9c7b5` | Secondary text, placeholders, resting nav links, resting icons. |
| `--line` | `#dce5d8` | `#33402f` | Borders, dividers, the switch track when off, the loading pulse. |
| `--chip` | `#f1f7f1` | `#222e20` | Resting fill of small controls and hover fill of rows and links. Background of a photo box before the photo loads. |
| `--total` | `#d1e7d1` | `#2a3d27` | Text selection, the pressed pair on Confused pairs, the highlighted row on the leaderboard. |
| `--shadow` | `0 4px 16px rgba(20,40,17,.16)` | `0 4px 16px rgba(0,0,0,.5)` | The one shadow. See Elevation & Depth. |
| `--dot` | `42,120,214` | `57,135,229` | Defined as an RGB triple. Not read anywhere in `src/`. |

Fixed colours that do not follow the theme, all on top of photos: tag and caption pills and the carousel arrows on a card use `rgba(255,255,255,.94)` with `#1b1b1b` text (`identify_ui.css:13,19`). Carousel dots are white at 55 % and 100 %. The compare panel's arrows use `rgba(0,0,0,.6)` with `#fff` (`identify_compare.css:43`). The sheet backdrop is `rgba(0,0,0,.45)`.

### Named Rules

**The one green rule.** Selection is `--on`, links and focus are `--bar`. `tests/test_site_polish.py` fails the build if `#22c55e` or `#2e7d32` appears in any `.css`, `.html` or `.py` under `src/what_to_id/`.

## Typography

**Typeface:** `Inter, system-ui, -apple-system, "Segoe UI", sans-serif`. Inter is the chosen face and stays. The repo has no `@font-face` rule and no font link, so Inter shows only where the reader has it installed. Everyone else gets the system face.

**Base:** `font:14px/1.4` on `body` (`identify.html`, `map.css`, `leaderboard.css`, `eating.css`) and on the header (`page_nav.py:156`). The How it works page uses `16px/1.55` for long reading (`terms_page.py:80`).

### Hierarchy

The scale is six custom properties on `:root` (`page_nav.py:141`). From body size up, each step is 2 px or more.

| Token | Size | Used for |
|---|---|---|
| `--fs-meta` | 12 px | Notes under controls, the second line of a card. |
| `--fs-label` | 13 px | Tab labels and counts, small text on the count line. |
| `--fs-body` | 14 px | Body. The first line of a card. |
| `--fs-title` | 16 px | Brand, search bar values, the count on the count line, sheet section headings, the compare panel heading, the lede. |
| `--fs-head` | 18 px | Popover headings (settings, sort). |
| `--fs-display` | 22 px | Sheet headings. |

Weights in use: 400 (body), 600 and 650 (emphasis, labels, headings, pressed state), 700 (brand, bold names in lists). 500 appears twice.

Numbers that change in place use `font-variant-numeric:tabular-nums` (counts beside the group bar, group shares, the position counter in the compare panel).

Long text is capped: `68ch` for prose in the compare panel, `60ch` for the lede, `58ch` for map hints, `55ch` for the How it works column. Several use `text-wrap:pretty`.

### Named Rules

**The scale rule.** A heading on Identify, the header or Explore uses a `--fs-*` token. `tests/test_site_polish.py` fails if `font-size:15px`, `18px` or `22px` is written as a literal in `page_nav.py`, `page_identify.py`, `embeddings_assets/split.html`, `identify_assets/*.css` or `identify.html`.

## Layout

**Page column.** Identify, its header and the footer cap at 1100 px with 12 px side padding (`identify.html`, `page_nav.py:400`). Other pages set their own cap: leaderboard 760 px, blind 640 px, How it works 55ch, food web 1500 px.

**Card grid.** `repeat(auto-fill,minmax(190px,1fr))` with gap `16px 12px`. From 600 px down it is two equal columns with gap `14px 10px` (`identify_ui.css:2-3`).

**Map page.** A CSS grid: a 300 px filter rail and the map (`map.css:4`). Embedded in Explore the rail is 280 px, or 36 px when folded. From 760 px down the rail becomes a bottom drawer.

**Compare panel.** Fixed to the right edge, `min(520px,100%)` wide. From 900 px the page column makes room with a 520 px right margin. From 1100 px the panel is `min(920px,64vw)` and splits into two columns. From 600 px down it is a bottom sheet.

**Spacing.** There are no spacing tokens in the shared layer. Values are literals. Gaps in order of use: 6, 8, 4, 2, 10 and 12 px. Common paddings: `0 12px`, `0 10px`, `6px 10px`, `0 14px`, `8px 12px`, `12px` for popovers, `16px 20px` for sheet headers. The food web page alone defines `--s1` to `--s5` (4, 8, 12, 16, 24 px) on its `main`.

**Reserved heights.** Rows that fill in late hold their height first so nothing below moves: the chip row (`.qchips:empty{min-height:36px}`), the tabs (27 px, 100 px on a phone), the group mix line (15 px), the toast line in the compare bar.

### Touch targets

One token: `--tap: 44px`, defined only under `@media (pointer:coarse)` (`page_nav.py:143`). With a mouse the token is empty and controls keep their compact sizes (24 to 36 px).

Under a coarse pointer, Identify applies it in one block at the end of its stylesheet (`identify.html`):
- Buttons, selects, summaries, text inputs, labels that wrap an input, and standalone links grow to `--tap` each way.
- A control that must keep its drawn size (on a photo, in a tight row, in running text) keeps it and gets a wider hit area from an absolutely positioned `::after` with `inset:min(0px,(100% - var(--tap))/2)`.
- A checkbox or radio counts as its label.

The header does the same for the info button, the language links and Menu (`page_nav.py:172,429`). Explore does it for its bar (`split.html:79`).

### Breakpoints

Width queries found in `src/what_to_id/`, with what each does:

| Query | Where | Effect |
|---|---|---|
| `max-width:480px` | `page_nav.py`, `page_identify.py`, leaderboard, atlas search, food web | Hide the outbound site link and the region suffix of the brand. Menu shows its icon only when the account is present. Short region labels. |
| `max-width:479px` | `map_area.css` | Area picker list becomes a fixed panel with 44 px rows. |
| `max-width:560px` | `map.css`, `embeddings.html` | Hide the share sentence in an embedded map. |
| `max-width:599px` and `hover:none` | `explain.css`, `identify_ranges.css` | Toggletips and the range popover become bottom sheets. |
| `max-width:599px` | `map.css` | Explore's sheet becomes a bottom sheet. |
| `max-width:600px` | `identify_ui.css`, `identify_shell.css`, `identify_compare.css`, `map.css`, `tree.html`, food web | The phone block: two-column cards, bottom sheets for dialogs, popovers and the compare panel, tabs two by two, the count line wraps. |
| `max-width:640px` | `page_nav.py` | Tighter header padding, edge fade on the scrolling nav, hide the account word. |
| `max-width:760px` / `min-width:761px` | `identify_bar.css`, `identify_suggest.css`, `map.css`, `map_area.css`, `split.html`, `confusion.html`, `embeddings.html`, food web | The search bar wraps to two rows and its panels open in a full-screen sheet. The map rail becomes a drawer. Above it, the Where and When panels are two columns. |
| `max-width:800px`, `max-width:960px` | `split.html` | Explore's bar wraps under the header. |
| `min-width:900px` | `page_nav.py`, `identify_compare.css` | Menu unfolds into inline links. The page makes room for the compare panel. |
| `min-width:1100px` | `identify_compare.css`, `toc.css` | Compare panel goes two-column. How it works shows its contents rail. |
| `min-width:700px`, `720px`, `1180px`, `max-width:699px` | `eating.css` | Food web layout only. |
| `max-width:30rem` | `page_method.py` | Method figures only. |

Input queries: `pointer:coarse` (touch sizes), `pointer:fine` (thin scrollbar, 24 px group rows), `hover:none` (carousel arrows always visible), `hover:hover` (exclude button appears on row hover). There are two container queries: `@container (min-width:600px) and (max-width:1180px)` on the embedded map header (`map.css:15`) and `@container (max-width:280px)` on the tree page (`tree.html:109`).

## Elevation & Depth

Flat by default. Cards have no shadow and, on Identify, no border. Depth is one shadow token, `--shadow`, on things that float: the search bar pill, its panels, popovers, sheets, the compare panel, the map legend, the map's record card, tooltips. A raised surface also gets `1px solid var(--line)`.

When the search bar opens, the bar goes flat and fills with `--chip`, and the active segment takes `--panel` and the shadow (`identify_bar.css:40,47`).

Selection is a border or a ring, not a lift: the selected candidate has `border-color:var(--on)` plus `box-shadow:0 0 0 1px var(--on)`. A selected group row has `box-shadow:inset 3px 0 var(--on)`.

Modal sheets dim the page with `rgba(0,0,0,.45)`.

Stacking order as written, low to high: 1 to 8 in-page controls and panels, 10 compare panel, 20 range popover, 30 toggletip, 40 Explore's suggestion list and bar, 60 header menus and the full-window map, 100 skip link. These are literals. There is no z-index scale.

## Shapes

Radii come from a fixed set, enforced by `tests/test_site_polish.py::test_radii_follow_the_scale`: `0`, `3px`, `6px`, `12px`, `20px`, `999px`, `50%`.

| Radius | Used for |
|---|---|
| 999 px | Pills: chips, toggles, segments, primary buttons, the search bar, the account button, badges. |
| 20 px | Sheets, search bar panels, the tab strip, the search bar when it wraps on a phone. Bottom sheets use `20px 20px 0 0`. |
| 12 px | Cards, photos, popovers, menus, suggestion rows, mission cards, the map legend. |
| 6 px | Inputs, selects, thumbnails, small badges, menu items, tooltips, the skip link. |
| 50 % | Round icon buttons and dots. |
| 3 px | The checkbox mark in the area list. |

Borders are 1 px `--line`. A dashed 1 px border means "excluded" or "drawn by hand" (excluded chips in `--warn`, an empty group in `--muted`).

Icons are inline SVG, stroked with `currentColor`, stroke width mostly 2 or 2.2. Group icons are filled glyphs from iNaturalist's icon font (`group_icons.js`).

## Components

### Navigation

Two headers, both in `page_nav.py`.

- **View switcher** (`nav`, `.site-shell`): a `--panel` row with a bottom `--line`. Brand at 16 px, weight 700. Links are 44 px tall, `--muted`, with a 3 px transparent bottom border. Hover gives `--ink` on `--chip`. The current page is `--ink`, weight 650, with the bottom border in `--on`. The row scrolls sideways without a scrollbar and fades at the edges from 640 px down. The outbound site link sits right, smaller, and hides at 480 px.
- **App bar** (`help_bar`, `.appbar`): used where Identify is the whole app. Brand, the language links (12 px, underlined, the current one plain `--ink`), the account button, then the page links. Below 900 px the links fold into a Menu button with a popover list. Menu items are 44 px rows with 6 px corners and `--chip` hover.
- **Account** (`.acctb`): a 44 px pill, weight 600, `--panel` with a `--line` border that turns `--ink` on hover or when open. Its count badge is `--on`. Its menu is a 12 px-corner popover of 44 px rows.
- **Skip link**: off-screen until focused, then a 6 px-corner `--panel` box at the top left.
- **Footer** (`.site-prov`): one 12 px `--muted` line with the build commit and date.

### Toolbar

The Identify toolbar is three stacked parts (`identify_bar.css`, `identify_shell.css`).

- **Group row**: a single line of icon-over-label buttons (24 px icon, 11 px label, 12 px corners, at least 46 px wide). Centred when it fits, scrolls with snap and a 28 px edge fade when not. Pressed is `--chip`, `--ink`, weight 650. Under it a 6 px mix bar shows each group's share in the group's colour.
- **Search bar**: a pill with three segments. Each segment is a 12 px label at weight 650 over a 16 px value. The open segment is `--panel` with the shadow. From 760 px down the bar wraps to two rows with 20 px corners.
- **Count line** (`.rline`): the count at `--fs-title`, then small chips and `--fs-label` notes. On a phone it wraps and the notes take their own lines.

### Chips and pills

All are pills with a 1 px `--line` border. Selected is always `--on` fill, `--onink` text, `--on` border. Excluded is always `--warnbg` fill, `--warn` text, dashed `--warn` border.

- **Quick chip and toggle** (`.qchip`, `.tog`): 34 px, padding `0 14px`, `--panel`. Hover border `--ink`. Icon-only variant is 34 px square.
- **Filter chip** (`.bpanel .chips button`, map `.chips button`): 12 px text, padding `3px 9px`, `--chip` fill.
- **Segmented control** (`.seg`, `.segb`): one pill outline, segments on `--chip` split by `--line`, checked segment `--on`.
- **Tabs** (`.tabs`, `.tab`): a 20 px-corner `--panel` strip with 3 px padding. Each tab is a pill with the name and a weight-650 count. Selected is `--on`. A tab with zero is `--muted`.
- **Primary button** (`.btn`): 30 px pill, `--on` fill, 13 px at weight 650. In a sheet footer it is 44 px with `0 20px` padding. Disabled is 50 % opacity.
- **Text button** (`.lnk`, `.link`, `.fclear`): underlined text, no border.
- **Action chip on a card** (`.act`, `.copy`): 24 px, 12 px or 11 px text, `--chip` fill.
- **Selection chip on the map** (`.schip`): `--on` fill with a remove button inside.
- **Switch** (`.swt`): 40 by 24 px track, 18 px knob, `--line` off and `--on` on.

### Cards

- **Record card on Identify** (`identify_ui.css`): the photo is the card. A square photo box with 12 px corners on `--chip`, no border, no card background. Frames stack and one shows. Over the photo: a tag pill at top left, a caption pill, dots at the bottom, and 32 px round arrows that appear on hover or focus and always show on touch. Under the photo: a 14 px weight-600 line and a 12 px `--muted` line, both cut with an ellipsis. The card being worked on gets a 2 px `--on` outline. A finished card's photo drops to 60 % opacity.
- **Mission card** (`.mcard`): 210 px wide in a snapping row, 12 px corners, `--line` border that turns `--ink` on hover, a 16:7 image, a two-line title at 13 px weight 650.
- **Candidate in the compare panel** (`.cpref`): 12 px corners, `--line` border, `--muted` on hover. Selected is `--chip` with an `--on` border and ring.
- **Record card on the map** (`map.css` `.card`): a fixed 320 px panel at the top right with the shadow. Photo at 4:3, a 16 px name, a definition list, round 30 px close and minimise buttons. On a phone it docks to the bottom at up to 60vh. Minimised it is a 48 px strip.

### Sheets and panels

- **Dialog sheet** (`dialog.sheet`): `--panel`, 20 px corners, `min(600px,100vw - 32px)` wide, up to 86vh. Header with a 22 px heading and a 36 px round close button. Scrolling body with 20 px side padding. Footer with a top `--line`, a text link left and the primary button right. From 600 px down it is full width, docked to the bottom, up to 90vh, with only the top corners rounded.
- **Search sheet on a phone** (`#bsheet`): full screen, no radius. The three search panels become accordion sections with 56 px headers.
- **Search bar panel** (`.bpanel`): drops 8 px under the bar. 20 px corners, padding `12px 14px`, up to 70vh. Widths 380 to 440 px, wider for Where and When from 761 px.
- **Compare panel** (`#cpanel`): see Layout. A sticky action bar at the foot with a top `--line`.
- **Explore's sheet** (`.xsheet`): centred over the foot of the map, up to 600 px wide and 60vh, 20 px corners.
- **Map filter rail** (`.side`): a column with 6 px gaps and folding sections. From 760 px down it is a bottom drawer up to 70vh.

### Popovers

Shared shape: `--panel`, `1px solid var(--line)`, 12 px corners, `--shadow`, 12 px padding.

- **Settings and sort** (`.pop`, `.setpop`, `.sortpop`): 280 px and 420 px wide, with an 18 px heading. From 600 px down they dock to the bottom as sheets with 20 px top corners.
- **Toggletip** (`explain.css` `.xpop`): 300 px wide, opened from any element with `data-explain`. Such text has a dotted underline that turns solid while open. Close button is a 32 px round "×". On a small touch screen it becomes a bottom sheet.
- **Range popover** (`.rpop`): 340 px wide, a small range map with a legend. Same phone behaviour.
- **Suggestion list** (`.sugg`): under an input, rows at least 36 px, selected row `--chip`.
- **Map tooltip** (`.ptip`): 6 px corners, 12 px text, up to 260 px wide.

### Inputs

Text inputs and selects have a `--line` border and 6 px corners. Heights run from 28 to 32 px with a mouse. Checkboxes are 24 px. Checkbox, radio and range accents use `accent-color:var(--on)`. Placeholders are forced to `--muted` at full opacity because the browser default fails contrast on dark panels (`page_nav.py:146`).

### Map controls

- **Legend** (`.lvleg`): bottom left over the map, `--panel`, 12 px corners, shadow, 12 px text, 9 px colour dots. From 760 px down on the map page it is one sideways-scrolling line.
- **Zoom to records** (`.zoomrec`): a pill at the top centre of the map with the shadow.
- **Area picker** (`map_area.css` `.area`): a small `--panel` box with pill buttons, a pill combo box and a checklist.
- **Group list** (`map_panels.css` `.gl`): rows of dot, name, count and share. The share is also a 2 px `--bar` line under the row. Rows are 28 px on touch and 24 px with a mouse.
- **Time controls**: a 64 px histogram and a 34 px overview strip, drawn on canvas, with a small tooltip.
- **Range toggle** (`.sdmbtn`): a pill that fills with `--on` when pressed.

### Empty and loading states

- **Loading text**: one `--muted` line with `aria-live="polite"`, starting as "Loading…" (`identify.html` `#status`).
- **Loading photo**: the photo box pulses between `--chip` and `--line`, `animation:wait 1.4s ease-in-out infinite alternate`, until the image arrives. It stops under reduced motion.
- **Empty**: one `--muted` sentence in place of the cards, for example "No records at this level here." No illustration.
- **More**: a "Show more" button, 36 px tall, 6 px corners, `--chip` fill, centred under the cards.
- **Unavailable item**: a suggestion row that cannot be used drops to 55 % opacity. Disabled buttons drop to 50 % in most places, with 40 % and 60 % once each.

### Focus

One ring everywhere: `:focus-visible{outline:3px solid var(--bar);outline-offset:2px}` (`page_nav.py:145`). Components that clip their overflow pull the ring inside with a negative offset.

### Motion

Motion is small and tied to state.

- Colour, fill and opacity changes: `.15s`.
- The switch knob: `left .12s`.
- Photo zoom in the compare panel: `transform .28s cubic-bezier(.16,1,.3,1)`.
- The loading pulse: `1.4s ease-in-out infinite alternate`.
- Nothing else animates. Sheets and popovers open without a transition.

Under `prefers-reduced-motion:reduce` a global rule sets every transition and animation to `.01ms` and turns off smooth scrolling (`page_nav.py:147-149`).

## Do's and Don'ts

### Do:
- **Do** take colours from the tokens in `page_nav.py`. Give any new token a value in all three theme blocks: `:root`, the `prefers-color-scheme:dark` block and `:root[data-theme="dark"]`.
- **Do** use `--on` with `--onink` for a selected control and `--warnbg` with dashed `--warn` for an excluded one.
- **Do** size text with `--fs-*`.
- **Do** make every control at least `--tap` each way under `pointer:coarse`, either by growing it or by widening its hit area with `::after`.
- **Do** turn a popover or side panel into a bottom sheet with `20px 20px 0 0` corners on a phone.
- **Do** hold the height of a row that fills in late.
- **Do** cut long names with an ellipsis or let them wrap. French lines are longer than English ones.

### Don't:

Each of these is enforced by a test today.

- **Don't** ship a control under 44 px on a touch device. `tests/test_tap_targets_browser.py` checks Identify, the filter sheet, the Canada page and Explore at 390 by 844 with touch on.
- **Don't** let the page scroll sideways at 390 px wide, and don't let a chip leave the count line. Same test.
- **Don't** grow controls for a mouse. With a fine pointer `--tap` must be empty and the help button stays 30 px tall. Same file.
- **Don't** use a radius outside `0`, `3px`, `6px`, `12px`, `20px`, `999px`, `50%`. `tests/test_site_polish.py`.
- **Don't** write a focus rule with `outline:2px`. The ring is 3 px. Same file.
- **Don't** add `#22c55e` or `#2e7d32`. Same file.
- **Don't** write `font-size:15px`, `18px` or `22px` as a literal in Identify, the header or Explore. Same file.
- **Don't** drop `"Segoe UI"` from the blind page's font stack. Same file.
- **Don't** pick a taxon colour under 3:1 against the dark chip surface, or one whose half-mix with muted is under 3:1 on light surfaces. Same file.
- **Don't** show the words "similarity", "novelty", "surprise", "recency", "gap first" or "gap_first" to a reader. `FORBIDDEN` in `tests/test_page_nav.py`, reused by the Identify, map and glossary tests.
- **Don't** say "BC" on the Canada pages outside the labels that are BC's own. `tests/test_national_wording.py`.
- **Don't** let the header take more than one short row on a phone, and keep the language links on the brand's row at 390 px. `tests/test_page_nav.py`, `tests/test_identify_i18n_browser.py`.
- **Don't** let the language or names setting change which cards show or their order. `tests/test_identify_i18n_browser.py`.

## Language

Identify and Explore run in English and Canadian French. The mechanism is in `identify_assets/identify_i18n.js` and the dictionary is `identify_assets/identify_fr.js`.

**The rule: every visible string goes through the French dictionary.** Modules write English. In French a `MutationObserver` replaces each text node and the attributes `aria-label`, `title`, `placeholder`, `alt` and `data-k` as they appear. A string with no entry stays English, so a new string needs a new entry.

- `I18N_FR.words` maps a line's English text to French. `I18N_FR.rules` holds `[regex, replacement]` pairs for lines with numbers or names in them.
- French output gets a no-break space before `%` and inside thousands.
- Language comes from `?lang=en|fr`, then `localStorage` key `wtid-lang`, then the browser language. The page sets `<html lang>` and formats with `en-CA` or `fr-CA`.
- A separate names setting (Latin, Common, Both) is stored under `wtid-names`.
- Changing either reloads the page.
- The language links sit beside the brand in the app bar.

The i18n script is referenced only from `identify_assets/`, `embeddings_assets/split.html`, three map modules, `page_identify.py` and `site_assets/carry.js`. The other page builders do not load it, so those pages are English only.

## Known inconsistencies

These are places where the shipped code uses two values or two patterns for the same job.

1. **The phone breakpoint has four values.** Dialogs, popovers, the compare panel and the card grid switch at 600 px. Toggletips and the range popover switch at 599 px and only with `hover:none`. The search bar and the map rail switch at 760 px. The header compacts at 640 px and again at 480 px. Between 601 and 760 px the search opens as a full-screen sheet while the sort popover is still a floating box.
2. **Most font sizes are literals, not tokens.** `var(--fs-*)` is used 21 times. Literal `font-size:12px` appears 128 times, `13px` 49 times, `14px`, `16px` and `18px` about 10 times each. The test only guards three literals in a few files.
3. **Sizes off the scale are in use.** 11 px appears 30 times (group labels, tags, badges, captions) and 10 px 3 times, both below `--fs-meta`. 15 px appears 11 times, plus 17, 20, 24 and 28 px, on the map, food web, leaderboard, tree and How it works pages. `page_method.py` sizes its figures in `rem`.
4. **Two touch rules.** Identify, the header and Explore use `var(--tap)`. `map.css:230-234` forces a literal `44px!important`. `min-height:44px` is written as a literal 38 times. `map_area.css` treats `max-width:479px` as "touch" and sets 44 px rows there, with a 40 px toggle.
5. **Two semibold weights.** 600 is used 54 times and 650 is used 33 times for the same emphasis, sometimes in the same component (card title 600, tab count 650).
6. **Pill controls have five resting heights.** 26 px (map chips), 28 px (panel chips, area buttons), 30 px (segments, primary button), 34 px (quick chips), 36 px (settings segments, Show more).
7. **Close buttons come in three forms.** A 36 px bordered circle with an SVG (sheets), a 32 px borderless "×" at 20 px (toggletip, range popover), and a 30 px circle (map card).
8. **Carousel arrows come in two forms.** White discs with dark icons on cards (`.flip`), dark discs with white icons in the compare panel (`.cpflip`). Neither uses tokens.
9. **Two card definitions stack.** `identify.html` defines a bordered `--panel` card on a 150 px grid. `identify_ui.css` then removes the border and background and sets a 190 px grid. The map page uses the same `.card` class for an unrelated fixed panel.
10. **Shadows outside the token.** `identify_inat.js:32` uses `0 8px 24px rgba(0,0,0,.2)`. `eating.css:120` uses `0 6px 18px rgba(0,0,0,.14)`. The card arrows use `0 1px 4px rgba(0,0,0,.3)`.
11. **Radii outside the tested scale.** `identify_inat.js` injects styles with `border-radius:8px` and `4px`. The radius test reads `.css`, `.html` and `.py` only, so it does not see `.js`. The same injected styles use `var(--line,#bbb)` fallbacks and a focus ring of `outline:2px solid var(--accent,Highlight)`, and `--accent` is not defined anywhere.
12. **Inter is named but not loaded.** No `@font-face` and no font link exist in `src/`. `page_blind.py` leaves Inter out of its stack altogether.
13. **Two body sizes.** `14px/1.4` everywhere except How it works, which uses `16px/1.55` with 28, 22 and 18 px headings as literals.
14. **`--dot` is dead.** It is defined in all three theme blocks and never read.
15. **Theme pinning is partial.** Only `identify.html` reads `?theme=`. `map_filter.js` and `identify_compare.js` honour `data-theme`. `map.js`, `map_sdm.js` and `embeddings_app.js` read the OS setting only, so their canvas colours can disagree with a pinned theme.
16. **Contrast tests use other surfaces.** `tests/test_site_polish.py` checks taxon colours against `#2c2c2a`, `#5f5e58`, `#fbfbf9` and `#f0efe9`. The shipped tokens are `#222e20` (`--chip` dark), `#4f5f4b` (`--muted`), `#fdfdfb` (`--bg`) and `#f1f7f1` (`--chip`). The test's docstring cites `what-to-id-docs/DESIGN.md`, a file outside this repo.
17. **A second green and a second palette.** `eating.css` defines `--first:#2e8b3a` for the food web. `page_method.py` gives its figures their own dark palette (`#0f1620`, `#e8eef5`, `#9fb2c6`, `#172230`, `#f0a000`) that does not follow the theme.
18. **Spacing tokens exist on one page only.** `--s1` to `--s5` in `eating.css`. Every other file uses literals.
19. **One checkbox uses another accent.** `.sortpop .pmix input` sets `accent-color:var(--ink)`. Every other checkbox, radio and range uses `--on`.
20. **Focus ring offsets vary.** 2 px by default, then 1, 3, -2 and -3 px by component. `terms_page.py:93` marks a targeted term with `outline:2px solid var(--bar)`.
21. **Reduced motion is handled twice.** A global rule in `page_nav.py` already zeroes every duration. `identify.html`, `identify_compare.css`, `leaderboard.css`, `eating.css` and `tree.html` repeat it per component.
22. **The app bar brand is set by string replacement.** `help_bar` takes a `region` argument and passes it to the glossary, but writes "· BC" in the brand as a literal (`page_nav.py:480`). `page_identify.py` then replaces that literal with the region name. `nav` uses `region` for the brand directly.
