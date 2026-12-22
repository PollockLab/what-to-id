# The Food web study: what changed in December 2026 and why

## Why it changed

The Food web study asks annotators about photos of BC predators: is the predator there, is it
eating, and what is it eating. Until now it showed 3,195 photos that a vision model flagged as
possibly showing a meal. Those answers are useful on their own, but they cannot evaluate the
photo-search method they were meant to help evaluate (Ekim et al., "Guided Search for
Photographic Evidence of Predicted Species Interactions", in preparation). That paper is graded
on a fixed, frozen set of photos, and the 3,195 overlapped it very little: 12 of its 1,093
search photos, 253 of its 3,712 census photos and none of its 2,516 random-sample photos.

So the study now shows the paper's own set, and each answer records what the paper needs to
use it. Every answer an annotator gives now counts toward the paper.

## What the annotator sees

- **The photos.** 7,254 photos of 15 BC predators, one at a time, in a fixed predator order:
  American Kestrel, Northern Pygmy-Owl, Coyote, Merlin, Common Garter Snake, Sharp-shinned Hawk,
  Short-eared Owl, Barred Owl, Common Raven, Peregrine Falcon, Red-tailed Hawk, Red Fox, Great
  Horned Owl, Black-billed Magpie, Northwestern Garter Snake. One predator is finished before the
  next starts, so stopping early still leaves whole predators. Within a predator the order is
  scrambled per annotator.
- **The card is blind.** It names the predator, never which part of the set the photo came from,
  which prey the search was looking for, or its weight. A photo is judged on its own, so the card
  shows only that one photo (no flipping through the observation's other photos).
- **Four answers.** Predator not here, Not eating, Cannot tell, Eating (then name the animal).
  Eating covers an animal alive or dead, and eggs: whether a predator killed its food or found it
  dead usually cannot be seen in a photo, and eggs are too rare for their own answer (an egg
  names its bird as the prey). So a confirmation means "the photo shows X eating Y", which is
  what a food web records. Four of the fifteen predators scavenge often (Common Raven,
  Black-billed Magpie, Coyote, Red Fox); results can be reported with and without them.
- **The shared set.** The 50 photos every annotator answers first, to measure agreement between
  annotators, now come from the first predator, so they also count toward finishing it.

## Where the photos come from

The file `src/what_to_id/foodweb_bc15_manifest.csv` is the frozen set (`pools_fifteen_v7`,
version in its `manifest_version` column). One row per photo, and for search photos one row per
(photo, pair). It has three parts:

| part | what it is | photos | weight |
|---|---|---|---|
| draw | the top ten photos the search returned for each predator's first ten predicted prey | 1,093 (1,500 rows) | 1 |
| census | every photo of the predator in BC that a screening model scored above its cut | 3,712 | 1 |
| sample | a random sample of the photos below that cut | 2,516 | the inverse of its chance of being sampled |

The census and the weighted sample together give an unbiased count of how many photos of each
predator show it eating, which is the denominator the search is measured against. The draw part
measures what the search finds. All 7,254 photos are in the October 2024 search index and all
have an open licence.

`python -m what_to_id.foodweb_study` turns the manifest into `foodweb-study.json`, keyed by
photo id. `foodweb_obs --ids` on the same CSV fetches the observations' details (taxon, date,
place) from iNaturalist. The page builds one card per photo from the two.

## What each answer records

The Sheet row keeps everything it kept before, plus:

| column | meaning |
|---|---|
| observation_id | the iNaturalist observation (as before) |
| photo_id | the exact photo judged (an observation can have up to 20 photos) |
| photo_position | where that photo sits in the observation |
| slice | which part of the set: census, sample, draw, or a combination such as sample+draw |
| weight | the sampling weight for the census and sample (1 for search photos) |
| pairs | for search photos, the predicted prey and which draw and rank returned the photo |
| in_index | 1 if the photo is in the search index |
| manifest | the frozen set's version |

With these, "wrong prey" (the annotator names a prey other than the one the search was asking
about) and "nothing relevant found" (all ten photos of a draw are not eating) follow from the
answers, so they need no extra buttons.

The Apps Script behind the Sheet is `scripts/foodweb-sheet.gs`. It writes these columns and keys
the shared "done" and "more" queue on `photo_id`; until the first row with a photo id arrives it
keeps the queue of the earlier page, keyed on `observation_id`. A change to the script reaches the
Sheet only when an editor of the Sheet pastes it into the bound project and deploys a new version
of the existing web app. `node scripts/foodweb-sheet.check.js scripts/foodweb-sheet.gs` runs it
against a stand-in Sheet.

## Still to do

**Four photos are missing.** Five draw rows name their observation by UUID, not number, and
cannot be fetched by id; their four photos are skipped until the manifest gives the numeric id.

## Older study

The 3,195 vision-model photos (`foodweb_vlm_bc.csv`, `foodweb-vlm.json`) are no longer shown. The
files stay in the repository so earlier answers on them can still be read.

## Which Sheet rows count

Only rows with a `photo_id` belong to this study. Rows without one come from the old page and the
3,195 vision-model photos (in December 2026 these were test clicks, some marked DISCARD in the
name). They stay in the Sheet but are left out of every count for the paper, as are their Eggs and
Carrion answers.

## Changes after the first try-out (late December 2026)

Suggestions from the Pollock lab's first run through the page, and what changed:

- **Zoom inside the card.** A click on a study photo zooms in where it lands, the mouse wheel goes
  from 1.5x to 8x and the pointer pans; another click or Escape puts it back, and so does moving
  to the next photo. On a phone a tap zooms and a finger drags the photo. The zoom loads the
  original photo from iNaturalist, the largest size it serves. The Zoom button's full-screen view
  loads the original too.
- **The iNaturalist observation.** The link appears once the photo is answered, and the card says so
  before that. The first judgement stays on the photo, because the observer's comments often name
  what the animal is eating; after answering, the annotator can check the observation and change
  the answer.
- **Comparing look-alike prey.** Once an animal is picked as the prey, a link opens research-grade
  iNaturalist photos of it within 50 km of where this photo was taken, to compare it with
  look-alikes (a squirrel against a marmot). A second link opens its relatives in the same area, one tile per species (the other squirrels recorded there), and a pick above species level is shown per species too.
- **Photos taken outside BC.** The study's predators all live in BC, but its photos were drawn from
  all of iNaturalist, so some were taken elsewhere. Where a photo was taken does not change what it
  shows, so they stay; the line above the photos says so without unfolding anything, and each card shows the place.
  Measured on the 3,432 model-picked observations of the frozen list (22 December 2026, from place names and coordinates): 868 (25%) were taken outside BC, from 14% for Northwestern Garter Snake to 52% for Short-eared Owl. A pooled result therefore weighs predators unevenly by place; the coordinates allow reporting inside and outside BC separately.
- **A quieter page.** While labelling, the Predation and Pollination switch, the intro, the class
  and order filters and the predator grid fold behind one button, Show filters and options. The
  choice is remembered in the browser. The study's predator picker folds with them, and while a class, order or predator is picked the status line names it ("249 photos left for Red Fox.").
- **Wording.** The intro now says "We predicted predator-prey interactions in BC", not that a food
  web was transferred from another region.
