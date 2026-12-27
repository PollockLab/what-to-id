"""The site's glossary: a plain sentence a term, shown by the toggletips, site_assets/explain.js.

Tag an element with ``data-explain="<key>"`` to explain it; page_nav puts this table on every page.
Each entry is (definition, use when or None); page_nav adds the More link.
Every sentence restates wording already on the site or in the repo: no new facts here. Stdlib
only, no imports, as page_nav runs on a bare python3.
"""

# where-to-blitz rule of thumb for a complete checklist; identify_gaps.js LIT0 repeats it
SURVEY_DAYS_TARGET = 30

GLOSSARY: dict[str, tuple[str, str | None]] = {
    "identify-keys": (
        "Click or tap a card to compare. In the compare panel, j and k go to the next and"
        " previous card, Enter opens iNat with the name copied (press i there to suggest an ID),"
        " s skips and u undoes.",
        None,
    ),
    "needs-id": (
        "A record on iNaturalist that still needs an ID. It stops needing one once it becomes"
        " Research Grade or casual.",
        None,
    ),
    "research-grade": (
        "A quality grade on iNaturalist: a Research Grade record no longer needs an ID.",
        None,
    ),
    "left-needs-id": (
        "Records that stopped needing an ID in the last 7 or 30 days, for example by becoming"
        " Research Grade.",
        None,
    ),
    "batch": (
        "A block of up to 200 records that opens as one iNaturalist Identify page.",
        "Use it when a selection holds more than 200 records: each click on Identify opens the"
        " next batch in a new tab.",
    ),
    "identify-only": (
        "A project added for Identify only goes into the Identify link but does not change the"
        " map or its counts.",
        None,
    ),
    "closest-matches": (
        "The photos that look most like this one to the model, found in the full image space."
        " 1 is the most alike.",
        None,
    ),
    "match-n": (
        "Its place among the closest matches, where 1 is the most alike. The numbers match the"
        " map markers.",
        None,
    ),
    "cosine": (
        "The model's match score: how alike two things look to it. Higher means more alike.",
        None,
    ),
    "globi": (
        "GloBI (Global Biotic Interactions) lists species found together, like a rust on its rose,"
        " so pairs often photographed together are skipped.",
        None,
    ),
    "life-groups": (
        "Big groups of life, such as birds, plants and fungi. Each has its own colour on the map"
        " and in the photo space. The bar shows each group's share of the records in view, or in"
        " all of BC with All of BC on. Click a group to pick it, again to clear it; groups combine"
        " with each other and with the taxa.",
        None,
    ),
    "taxa-filter": (
        "Pick several to combine. A taxon keeps everything below it, so Bryophyta keeps all"
        " mosses.",
        None,
    ),
    "your-selection": (
        "What the map keeps. Click a chip to flip it, between keep and leave out.",
        None,
    ),
    "location-hidden": (
        "The exact place is hidden (obscured), so the map draws the record at a rounded spot.",
        None,
    ),
    "location-uncertain": (
        "The observer or device reported that the location could be more than 1 km off.",
        None,
    ),
    "location-accuracy": (
        "How accurate the observer or device reported the location to be. Picking a distance"
        " also hides records whose location is hidden.",
        None,
    ),
    "introduced": ("A species introduced to BC, per iNaturalist.", None),
    "threatened": ("A species at risk, listed in Canada or BC S1-S3.", None),
    "observer-filter": (
        "Keeps only the records this user observed. "
        "Off while Hide records the user identified is ticked.",
        None,
    ),
    "my-taxa-first": (
        "With a login, the records inside the user's genera come first and the rest are dimmed on"
        " the map: by default the genera holding about 80% of their identifications in BC, or under"
        " Adjust those with a set number of IDs. Nothing is hidden by this;"
        " the iNaturalist link still leaves out records they identified.",
        None,
    ),
    "my-taxa": (
        "Keeps only the records inside the user's genera.",
        None,
    ),
    "not-identified-by-me": (
        "Hides the records this user has already identified. Remembered for the next login.",
        None,
    ),
    "colour-by-levels": (
        "Colours each dot by its Identify level. Dots without a level stay faint grey.",
        None,
    ),
    "colour-by-groups": (
        "Colours each dot by its life group. With one group or taxon picked, the groups below it"
        " get their own colours.",
        None,
    ),
    "levels": (
        "A level sorts records for review. It does not say that a label is right or wrong.",
        None,
    ),
    "level-clear-matches": (
        "Labelled at species, and the photo matches its label best among the pool's species.",
        "Use it when you want to confirm many in one go.",
    ),
    "level-close-calls": (
        "Another species matches the photo slightly better than the label does (by the model's"
        " match score).",
        "Use it when you have time for a careful look.",
    ),
    "level-narrow-it-down": (
        "Labelled above species, and the photo points to one species of it, unless it is an odd"
        " shot. To keep the list short, the tab opens on the best 5%: the records where the model"
        " is most sure which species it is. Show all, beside the count, shows the rest, and the"
        " Best slider under Prioritize sets another share.",
        "Use it when you can take a record to species.",
    ),
    "level-odd-shots": (
        "Photos that match no species well (often hands, eggs, close-ups).",
        "Use it when you feel lucky.",
    ),
    "level-might-be-mislabelled": (
        "The photo matches another species clearly better than its label.",
        "Use it when you want to check whether a label is wrong.",
    ),
    "level-might-be-wrong": (
        "Records whose photo may not support the label: might-be-mislabelled records first, then"
        " odd shots, then close calls.",
        "Use it when you want to check whether a label is right.",
    ),
    "photo-space": (
        "Every photo placed so that photos the model finds alike sit together. Distance is not"
        " confidence.",
        None,
    ),
    "taxonomy": (
        "Every BC record that still needs an ID, counted at the taxon iNaturalist shows for it"
        " and rolled up iNaturalist's taxonomy.",
        None,
    ),
    "confused-pairs": (
        "A photo is confused when, to the model, it matches another species' name better than"
        " its own label.",
        None,
    ),
    "in-view": ("Counts the records in the map view.", None),
    "all-of-bc": ("Counts every record in BC, wherever the map is.", None),
    "observed": ("The date the photo was taken.", None),
    "seasonality": (
        "Monthly count of dated BC records that still need an ID for that species, shown when"
        " at least 10 exist. An unusual month is flagged when under 5% fall in that month and"
        " under 15% in the three-month window around it (with at least 20 dated records)."
        " Needs-ID counts are not Research Grade phenology, and an off-season sighting can still"
        " be real.",
        None,
    ),
    "uploaded": ("The date the record was added to iNaturalist.", None),
    "backlog-per-identifier": (
        "The records here that need an ID, divided by the number of people who have ever"
        " identified this taxon in BC.",
        None,
    ),
    "share-needing-id": (
        "This taxon's share of all the records that need an ID.",
        None,
    ),
    "clade": (
        "A branch of the tree of life: one group and everything below it, such as a genus, family"
        " or order.",
        None,
    ),
    "agreeing-ids": ("How many of the IDs agree with the record's community ID.", None),
    "your-groups": (
        "The map shows only the groups you saved. Show all brings back every group.",
        None,
    ),
    "identified-to-rank": (
        "Records whose ID stops at this taxon and goes no further down.",
        None,
    ),
    # survey-days restates where-to-blitz (observer-day in its METHODOLOGY.md, the rule of thumb of
    # about 30 for a complete checklist in its popup); best-match is new
    "survey-days": (
        "How well a 25 km cell is recorded for this group, in observer-days: one person"
        " recording on one day, Research Grade only. By rule of thumb, about"
        f" {SURVEY_DAYS_TARGET} make a complete checklist.",
        "Use it when you want to fill a gap. Where days are few, a photo you name can add one"
        " once it is Research Grade. So can going there to record.",
    ),
    "level-order": (
        "How strongly the record fits its level's rule"
        " (on Narrow it down: how closely the photo points to one species).",
        None,
    ),
    "best-match": (
        "How closely the photo points to one species, ranked among all records of this level."
        " It is a rank, not a measured accuracy: Narrow it down is not yet evaluated. Best 5%"
        " keeps the top 5%. Show all lifts the cut, and the Best slider under Prioritize sets"
        " another share.",
        None,
    ),
}
