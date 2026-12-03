# ARM title identification: name a disc only from a title it matches

## Opening prompt

> ARM names each video disc from OMDb's first search result and takes its type,
> movie or series, from the same result. Read this spec, then *Title
> identification gate* and *Titles that repeat other titles* in
> `docs/automatic-ripping-machine.md`, and `arm/ripper/identify.py` in ARM's
> pod. Implement *The design* as source patches beside the others, with tests
> from *Test cases*, and before deploying run the patched identification
> against the corpus in `captures/arm-ident/` and confirm it scores as below.
> Open `arm-title-identification.evidence.md` only to re-examine a conclusion.

## Why

Of ARM's 103 video jobs to 2026-12-03, 33 had their title or type corrected by
hand. A wrong type matters most: the duplicate-titles skip keeps a movie
disc's play-all and skips its parts, so a season disc filed as a movie
transcodes one long file rather than its episodes unless it is corrected
before the transcode starts. Seven *Downton Abbey* discs went through that way
(jobs 85, 86, 94–98) and are being re-encoded under `preset-reencode`; jobs
99–104 and 106–108 were corrected by hand.

## How ARM 2.25.0 identifies a disc

Read from `identify.py` in ARM's pod, 2026-12-01.

- **The text.** A Blu-ray searches `di:name` from
  `BDMV/META/DL/bdmt_eng.xml`, with that file's modification time as the
  year: the disc's mastering year. Without the file it searches the label,
  title-cased, with no year. A DVD asks ARM's crowd-sourced CRC64 database
  first, then searches OMDb with its label whatever the database said.
- **The search.** `identify_loop` tries the text with its year, the year less
  one, and no year, then drops the last word, splitting on `-` and then `+`,
  until a search returns anything.
- **The choice.** `update_job` takes `Search[0]`: title, year, IMDb ID, type
  and poster, and sets `hasnicetitle`. Nothing compares it with the disc, and
  it overwrites the CRC64 database's answer.
- **After identification**, `job_dupe_check` copies the title, year, type and
  `hasnicetitle` of the one earlier successful job with the same label, if
  there is exactly one. Re-inserting a disc already ripped therefore does not
  exercise identification.

## The design

Measured over 225 discs (*Results*). Every rule below was removed in turn and
the cost rose each time; the figures are in the evidence.

**Searching**

1. **A label or Blu-ray title carrying a series marker searches OMDb as a
   series first**: "Season", `S<n>D<n>`, or `V<n>`/`Vol <n>`. The show's name
   is the text before the marker; the search is `s=<name>&type=series`, no
   year. If it finds no matching show, the disc is left unnamed, not passed to
   the ordinary search: falling back named `PIXAR_SHORT_FILMS_VOL_1` as the
   wrong film.
2. **Otherwise ARM's search loop runs as it does now**, with three additions:
   - a single word with a number glued on (`ANIMUSIC1`) is also tried as two
     words, then as the word alone, since ARM splits only on `-` and `+`;
   - a DVD label ending in a year (`OCEANS_ELEVEN_2001`) searches with it as the
     year;
   - once a disc, the first multi-word search that finds nothing is retried
     with an apostrophe before a word's final `s` (`OCEAN'S_THIRTEEN`). OMDb's
     search does not match `Oceans` to *Ocean's*, and no label carries an
     apostrophe.
3. **A refused result does not end the loop.** It goes on shortening as if the
   search had found nothing. This keeps one disc and costs half a search a disc
   (3.2 against 2.7; ARM makes 3.6).

**Choosing a result**, from anywhere in `Search`, not only `[0]`:

4. **The disc's words**: the Blu-ray title, or the label, with packaging
   removed: disc, volume and season numbers, aspect ratios (`16X9`), region and
   edition codes (`FF`, `NA`, `WS`, `DOLBY`), and `BONUS` and `DISC`, so a bonus
   disc is named as its film. Case, punctuation, apostrophes and the words
   *the*, *a*, *of*, *and* are ignored, and a trailing `s` is dropped.
5. **A film must match exactly**, word for word or as one run of letters
   (`SPIRITEDAWAY`). A trailing number may also be dropped (`ANIMUSIC1`).
6. **A series may also match a name the label cuts short**, but only when one
   show starts that way. `GHOST_IN_THE_SHELL_V2` finds *Ghost in the Shell:
   Stand Alone Complex*; `LUCY_S1D2` fits several Lucy shows and is left
   unnamed.
7. **No result newer than the disc**: a result whose start year is after the
   disc's mastering year is dropped. A Blu-ray's year is ARM's own; a DVD's is
   the earliest `VIDEO_TS` file time, which pydvdid already reads for the
   CRC64. The CRC64 the harness computed from those times matched ARM's for
   three discs, so the mounted disc reports the same times.
8. **On an episodic DVD, a series whose episodes are a different length is
   dropped.** Episodic: three or more titles of 18–65 minutes within 10% of one
   another. A series is dropped when its OMDb runtime differs from their median
   by more than half: *Sherlock* (2010) runs 88 minutes, the *22nd Century*
   discs 20. This needs the title lengths before the search (`identify_dvd`
   runs `lsdvd` only afterwards, and whether its `-Oy` output carries lengths
   is not yet read) and one OMDb lookup by ID a candidate series. Blu-ray
   lengths changed no outcome, so Blu-rays need none.
9. **Among equal matches, OMDb's order decides.**

**Keeping**

10. **The CRC64 database's answer stands** when it has one, and no OMDb search
    runs for that DVD. Overwriting it costs *An American Tail* and `FIELD`.
11. **A disc with no match keeps its label** as its title and `hasnicetitle`
    false, and waits in the manual-wait window for a correction, as now.

## Results

Over the corpus, 2026-12-03 (cost counts a wrong name as two unnamed discs):

| | Right | Unnamed | Wrong | Cost |
|---|---|---|---|---|
| ARM 2.25.0 | 131 | 21 | 73 | 167 |
| This design | 149 | 69 | 7 | 83 |

On the 60 discs added after the design was fixed, ARM is 50 right, 5 unnamed,
5 wrong; the design 51, 9, 0. Every *Downton Abbey* disc identifies as the
series.

**Still wrong**, each a same-named work of another year or kind, which nothing
measured separates without losing more elsewhere: `Sherlock` job 54 (two
episodes, so not episodic), `TRUE_CRIMES` (the series), `TEN_COMMANDMENTS_SE`
(1956, not 1923), `HAMLET` (1996, not 2009), `ROBIN_HOOD` (2010, not 1973),
`WILD_THORNBERRYS` (the series, not the film), `GHOST_IN_THE_SHELL` (the 1995
film).

**Left unnamed that ARM gets right**: `THOSE_DARING_YOUNG_MEN`, `SINBAD`,
`PRINCESS_MONOKE`, `NARNIA_1_…`, `PIRATES_OF_THE_CARRIBEAN`, `Baccano_CS_D*`
and others whose labels are cut short or misspelled. This is the price of the
exact match for films; the alternative names 12 more discs wrongly.

## Decisions

From the user, 2026-12-03:

- "A wrong name definitely costs more than an unnamed one. We always have the
  opportunity to re-run the rip and manually enter a better label at that
  time." The design is scored and chosen on that basis.
- Discs with no IMDb entry are left unnamed. A bonus disc is identified as its
  film. Where a disc's identity is in doubt, follow "whatever is canonically
  true in online databases".
- ARM's OMDb key is free tier, 1,000 calls a day, shared with ARM itself.

Not chosen, with the figures in the evidence: TMDB (ARM's `METADATA_PROVIDER`
alternative, movies-only as ARM uses it, unmeasured); runtime as a preference
or veto for films; refusing ties; the nearest year; OMDb's exact-title lookup;
NFKD; more packaging words; MakeMKV's disc name, which is the best text there is
but is read only after identification.

## Open

- **The type of an unnamed disc.** Unnamed, it gets ARM's `unknown`, handled as
  a movie, so 20 of 59 series are unnamed and need their type set by hand (a
  21st is named as the 1995 film). Typing an
  unnamed disc `series` when it has a marker or is episodic cuts that to 4, and
  types 4 more films as series (*The Animatrix*, Johnny Carson, Pixar Shorts).
  For the user to decide.
- **Whether the identification notification should state the type.** ARM's
  "Found disc" message gives the title only; a series left as a movie would
  then show before its transcode.
- **`lsdvd -Oy`'s lengths.** Read one real output before relying on it for
  rule 8.

## Doing it

- The code is an appended module to `identify.py` plus edits to
  `get_video_details`, `identify_loop`, `update_job` and `identify_dvd`,
  applied by `scripts/arm-source-patches.py` like the others. Each edit is
  skipped and logged if ARM moves its text, so the count of `applied` lines
  after an image bump, thirteen now, rises.
- **Replay before deploying.** `captures/arm-ident/scripts/sim.py` implements
  the design as strategy `final`; the patched module should score the same over
  `corpus.json` with OMDb answered from `omdb-cache.json`. A difference is a
  bug in one or the other.
- **Test it live without a disc** by calling the patched identification on a
  stand-in job in ARM's pod, against OMDb. Inserting a disc ARM has ripped
  before tests `job_dupe_check`, not this.
- **Deploying rolls ARM**, killing a running job: merge only while ARM is idle,
  and see the doc's note on waiting out the next scheduled reconcile.
- **OMDb calls.** The design makes 3.2 searches a disc, at most 13, plus at most
  one lookup a candidate series on an episodic DVD. Testing shares ARM's daily
  1,000.

## Test cases

From the corpus; each is a disc's words, what OMDb returns, and the outcome.

- `DOWNTON_ABBEY_SEASON_2_D2` (no year) and *Downton Abbey Season 5 Disc 2*
  (2014) find *Downton Abbey* (2010–2015), series, via the series search.
- `THE_TRAIN` takes *The Train* (1964) from `Search[5]`, under *The Girl on the
  Train*; `DUEL` takes *Duel* (1971) from `Search[1]`.
- `LEMANS` is left unnamed: OMDb has only *Project Lemans*.
- `SYLVESTER_TWEETY_MYSTERY_D1` is named only through the CRC64 database or not
  at all; searching `Sylvester` must not take the 1985 film.
- `GHOST_IN_THE_SHELL_V2` (DVD of 2004) finds *Stand Alone Complex*, not *The
  Ghost in the Shell* (2026).
- `LUCY_S1D2` is left unnamed.
- `OCEANS_THIRTEEN` is named through the possessive retry; `OCEANS_ELEVEN_2001`
  through the label year; `ANIMUSIC1` through the digit split.
- A `Sherlock` disc of six 20-minute titles refuses *Sherlock* (2010, 88 min).
- `THE_DARK_KNIGHT_BONUS_DISC` is named *The Dark Knight*.
- `WILLY_WONKA` keeps the CRC64 database's 1971 film.
- `IP_MAN_2` is left unnamed: OMDb dates it 2025, after the disc.
- Boundaries: a result whose start year equals the disc's year is kept; three
  episode-length titles make a disc episodic and two do not; a runtime exactly
  half the median away is kept.

## Done when

A season disc identifies as its series and a disc with no match keeps its
label, the patched module scores on the corpus as the design does, and *Title
identification gate* in `docs/automatic-ripping-machine.md` describes how ARM
now chooses among OMDb's results and what it leaves unnamed.
