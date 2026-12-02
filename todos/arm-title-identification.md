# ARM title identification: stop taking OMDb's first result

## Opening prompt

> ARM names each video disc from OMDb's first search result and takes its type,
> movie or series, from the same result, so a season disc of a series is often
> filed as a movie, and a film as a different film. Read this spec, then
> *Title identification gate* and *Titles that repeat other titles* in
> `docs/automatic-ripping-machine.md`, and `arm/ripper/identify.py` in ARM's
> pod. Write the two edits under *The change* as source patches, with tests
> from the cases below, and confirm each against OMDb before deploying.

## Why

Of ARM's 102 video jobs to 2026-12-01, 32 had their title or type corrected
by hand in ARM's UI. A wrong type matters most. The duplicate-titles skip keeps
a movie disc's play-all and skips its parts, so a season disc filed as a movie
transcodes one long file rather than its episodes, unless it is corrected
before the transcode starts. Seven Downton Abbey discs went through that way
(jobs 85, 86, 94–98) and are being re-encoded under `preset-reencode`. Jobs
99–104, 106 and 107 were corrected by hand before their transcodes.

## How ARM identifies a disc

Read from ARM's `identify.py` and the job logs, 2026-12-01.

- **The search text.** A Blu-ray's title is `di:name` from
  `BDMV/META/DL/bdmt_eng.xml`, and its year is that file's modification time,
  which is the disc's mastering date and not the work's. A Blu-ray without
  the file (the Season 2 discs) uses its label, with no year. A DVD first asks
  ARM's crowd-sourced CRC64 database, which named *Pinky-and-the-Brain*
  correctly, then searches OMDb with its label.
- **The search.** `identify_loop` tries the text with its year, with the year
  less one, and without a year. It then drops one word from the end at a time
  and searches again until something answers.
- **The choice.** `update_job` takes `Search[0]`: its title, year, IMDb ID,
  poster and `Type`. Nothing compares the result with what was searched, and
  `video_type` is whatever that result happens to be.

## What goes wrong

From the job logs, 2026-12-01:

| Job | Searched first | Searched last | Taken |
|---|---|---|---|
| 107, `DOWNTON_ABBEY_SEASON_5_D2` | `Downton-Abbey-Season-5-Disc-2`, year 2014 | `Downton-Abbey`, year 2014 | *Downton Abbey Rediscovered* (2014), movie |
| 85, `DOWNTON_ABBEY_SEASON_2_D2` | `Downton+Abbey+Season+2+D2`, no year | `Downton+Abbey+Season` | *Downton Abbey Season 4 Promo* (2013), movie |
| 103, `DOWNTON_ABBEY_SEASON_6_D1` | `Downton-Abbey-Season-6-Disc-1`, year 2015 | `Downton-Abbey`, year 2015 | *The Manners of Downton Abbey* (2015), movie |
| 80, `DOWNTON_ABBEY_D1` | `Downton+Abbey+D1`, no year | `Downton+Abbey` | *Downton Abbey* (2010–2015), series, which is right |

Job 80 came out right only because its label has no "Season" and its disc no
year. The same first-result choice explains the films corrected by hand:
`THE_TRAIN` became *The Girl on the Train*, `DUEL` *The Last Duel*, `LEMANS`
*Project Lemans: The Race to the Race*, `MADMAX` *Mad Max (1979)*.
`MUMMY_ANIMATED` became a movie and `TRUE_CRIMES_16X9_FF_NA` a series, each
the wrong way round. The rest of the 32 are mostly re-rips of a disc corrected
the first time, or discs with no usable label (`LOGICAL_VOLUME_ID`), which no
search would fix.

OMDb, queried 2026-12-01 from ARM's pod with ARM's key:

| Search | Result |
|---|---|
| `Downton Abbey`, year 2014 | *Downton Abbey Rediscovered*, 2014, movie, alone |
| `Downton Abbey`, year 2015 | *The Manners of Downton Abbey* first, then three more 2015 specials |
| `Downton Abbey Season` | *Downton Abbey at 54 Below: Season 4…*, *Downton Abbey Season 4 Promo* |
| `Downton Abbey`, type series | *Downton Abbey*, 2010–2015, series |
| `Downton Abbey`, year 2014, type series | not found: the year is the series' start or nothing |
| `Downton Abbey Season 5`, type series | not found |
| `Pinky and the Brain`, type series | *Pinky and the Brain*, 1995–1998, series |

## The change

Two edits to `identify.py`, as source patches beside the others
(`scripts/arm-source-patches.py`), not yet written:

1. **A label or disc title that says "Season" is a series.** Strip the season
   and disc words (`Season 5`, `Disc 2`, `D2`), search OMDb with
   `type=series` and no year, and take the type from that. That finds the show
   in one search, as above. Key it on "Season" alone: a disc number without a
   season also marks films (`TEN_COMMANDMENTS_DISC1`, `MEAT_LOAF_DISC_1`), and
   *The Ten Commandments* searched as a series would likely find the 2006
   miniseries. Check both the label and `bdmt_eng.xml`'s title, since Season 5's
   label and disc title both say it, and Season 2's has only its label.
2. **Take only a result whose title matches what was searched**, after
   normalising case, punctuation and a leading "The", and choose it from
   anywhere in `Search`, not only `[0]`. That refuses *Rediscovered*,
   *Manners of*, *Season 4 Promo*, *The Girl on the Train*, *The Last Duel*
   and *Project Lemans*. Whether picking the exact match from further down
   finds *Duel* (1971), *Le Mans* (1971) and *The Train* (1964) is not yet
   checked; OMDb returns ten results a page, and an older film may not be on
   the first.

A disc with no matching result keeps its label as its title and
`hasnicetitle` false. It is then refused rather than misnamed, and still waits
in the ten-minute manual-wait window (*Title identification gate*) for a
correction. The cost is that an unmatched disc gets no type, and ARM treats
anything not `series` as a movie, so a series disc whose label lacks "Season"
still needs correcting by hand before its transcode. The notification ARM
already sends on identification is what makes that visible.

## Not chosen, and not measured

- **TMDB.** ARM supports it (`METADATA_PROVIDER`), with no key set here. Its
  comment in `arm.yaml` calls it movies-only in ARM's use, and nothing here
  measures whether it would choose better. Not a fix for series discs as ARM
  uses it.
- **Dropping the year from Blu-ray searches.** It would have saved job 107 and
  103, but not 85, whose search had no year. The year also narrows searches for
  films, where the disc's mastering year is often the film's, and the edits
  above make it harmless.

## Done when

A season disc of a series identifies as that series without a hand
correction, and a label with no exact match keeps its label rather than taking
another title. The patches are tested against the searches above, and
*Title identification gate* in `docs/automatic-ripping-machine.md` describes
what ARM now does with OMDb's results.
