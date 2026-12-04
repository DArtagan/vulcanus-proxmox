# ARM title identification: name a disc from what is known of it, or not at all

## Opening prompt

> ARM names each video disc from OMDb's first search result and takes its type,
> movie or series, from the same result. Read this spec, then *Title
> identification gate* and *Titles that repeat other titles* in
> `docs/automatic-ripping-machine.md`, and `arm/ripper/identify.py` in ARM's
> pod. This builds on PR #50 (`video-library-ingest`), which records each
> disc's TheDiscDB content hash: confirm it is on `main` and in the pod
> (`source-patches: applied content-hash-identify` in `arm.log`) before
> starting, and if it isn't, stop and ask.
> Implement *The design*, the notification's type and the removal of ARM's
> identity copy included, as source patches beside the others, with tests
> from *Test cases*, and before deploying replay the patched code over the
> corpus in `captures/arm-ident/` and confirm it matches the strategy
> `design` disc by disc. Open `arm-title-identification.evidence.md` only to
> re-examine a conclusion.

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
- **After identification**, `job_dupe_check` (`main.py`) copies the title,
  year, type and `hasnicetitle` of the one earlier successful job with the
  same label, if there is exactly one. Re-inserting a disc already ripped
  therefore does not exercise identification. Its answer, `have_dupes`, also
  feeds `check_for_dupe_folder`, which refuses the rip only when
  `ALLOW_DUPLICATES` is false; here it is true. Rule 13 says why the copy
  goes.

## The design

Measured over 225 discs (*Results*). Every OMDb rule below was removed in turn
and the cost rose each time; the figures are in the evidence. The design is the
strategy `design` in `captures/arm-ident/scripts/sim.py`, which is the
reference: where this prose and that code disagree, the code was measured.

In order, for each disc, each step running only if the one before named
nothing:

- **TheDiscDB, by content hash** (rule 14).
- **ARM's CRC64 database**, for a DVD (rule 10).
- **OMDb**, by rules 1–9.

**Searching**

1. **A label or Blu-ray title carrying a series marker searches OMDb as a
   series first**: "Season", `S<n>D<n>`, or `V<n>`/`Vol <n>`, matched
   case-blind after `_` becomes a space. The show's name is the text before the
   marker; the search is `s=<name>&type=series`, no year. The Blu-ray title is
   checked before the label. If no matching show is found (rules 6–8), the
   disc is left unnamed, not passed to the ordinary search: falling back named
   `PIXAR_SHORT_FILMS_VOL_1` as the wrong film.
2. **Otherwise ARM's search loop runs as it does now**, with four additions:
   - ARM's `-` loop, the one a Blu-ray title takes, also tries each
     shortening without the year, as its `+` loop already does. Without it
     `Cowboy-Bebop-Disc-1` (2014) reaches `Cowboy` before ever searching
     `Cowboy-Bebop` yearless: job 109, ripped on 2026-12-04, was named
     *Perfect Cowboy* until corrected by hand. It changes nothing else in the corpus;
   - a single word with a number glued on (`ANIMUSIC1`) is also tried as two
     words, then as the word alone, since ARM splits only on `-` and `+`;
   - a DVD label ending in a year (`OCEANS_ELEVEN_2001`) searches with it as the
     year;
   - once a disc, the first search of two or more words, with no year, that
     finds nothing or nothing acceptable is retried with an apostrophe before
     the `s` of the first word of four or more letters ending in a single `s`
     (`OCEANS_THIRTEEN` becomes `OCEAN'S_THIRTEEN`). OMDb's search does not
     match `Oceans` to *Ocean's*, and no label carries an apostrophe.
3. **A refused result does not end the loop.** It goes on shortening as if the
   search had found nothing. This keeps one disc and costs half a search a disc
   (3.3 against 2.7; ARM makes 3.6).

**Choosing a result**, from anywhere in `Search`, not only `[0]`:

4. **The disc's words**, which every result is compared with, are those of the
   Blu-ray title if the disc has one, or else the label, not the shortened
   search that found the result. Packaging is removed: everything from a disc,
   volume or season marker on (`D2`, `DISC_1`, `S1D2`, `V3`), and trailing
   aspect ratios (`16X9`), region and edition codes (`FF`, `NA`, `WS`, `LB`,
   `DOLBY`, `DD`, `USA`) and `BONUS`. Case, punctuation and apostrophes are
   ignored, as are *the*, *a*, *an*, *and*, *of*, *in*, *on*, *to*, *for*,
   *with*, and a word's trailing `s` (`ies` becomes `y`). The full lists are
   `words()`, `STOP` and `DISC_TOKEN` in `sim.py`.
5. **A film must match exactly**, word for word or as one run of letters
   (`SPIRITEDAWAY`). A trailing number may also be dropped (`ANIMUSIC1`).
6. **In the series search only, a name the label cuts short also matches**,
   but only when exactly one show starts that way. `GHOST_IN_THE_SHELL_V2` finds *Ghost in the Shell:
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
   discs 20. A series with no runtime on OMDb is kept. This needs the title
   lengths before the search: `identify_dvd` already runs `lsdvd -Oy`, after
   its search, and its output carries each title's `length` in seconds (read
   from job 92's ISO, 2026-12-04), so the run moves ahead of the search. It
   also needs one OMDb lookup by ID (`i=`) for each candidate series: at most
   six a disc in the corpus, and none on 193 of 225 discs. Blu-ray lengths
   changed no outcome, so Blu-rays need none.
9. **Among equal matches, the first in OMDb's order wins.**

**Keeping**

10. **The CRC64 database's answer stands** when it has one, and no OMDb search
    runs for that DVD. Overwriting it costs *An American Tail* and `FIELD`.
    It still answers what TheDiscDB doesn't: of the corpus's DVDs TheDiscDB
    knows 2, and the CRC64 database names about ten more (*Pinky and the
    Brain*, *Willy Wonka*, *Field of Dreams*, *Mad Max*, *Shrek the Third*).
11. **A disc with no match keeps its label** as its title and `hasnicetitle`
    false, and waits in the manual-wait window for a correction, as now. Its
    `video_type` stays ARM's `unknown`, which files it under
    `completed/unidentified/` and treats it as a movie for extras and the
    duplicate-titles skip.
12. **The "Found disc" notification states the type** (the user,
    2026-12-04): movie, series, or unidentified for a disc left unnamed, so a
    series filed otherwise shows before its transcode rather than after.
    ARM sends it from `notify_entry` in `utils.py` after identification and
    before the manual wait. Nothing matches its text: `arm-audio-handoff.sh`
    matches only `Music CD: …processing complete.`.
13. **ARM's identity copy is removed.** `job_dupe_check` stops copying an
    earlier job's title, year, type and `hasnicetitle`; every disc is
    identified afresh, a re-rip included. It still returns `have_dupes` for
    `check_for_dupe_folder`. The copy matches by label, which different
    discs share (two *Robin Hood* DVDs, three `LOGICAL_VOLUME_ID` Blu-rays),
    and copies an answer whether it was right or not. Of 104 jobs it copied
    14: 11 changed nothing, 1 carried a wrong *Sherlock* (2010) to another
    disc, and 2 carried a hand correction (*The Rescuers*, *Le Mans*). Those
    two cases are what the removal gives up, by the user's choice: a
    re-ripped disc ARM can't identify takes its correction again by hand.
14. **TheDiscDB, by content hash, is asked first.** PR #50 reads the hash
    while `identify()` has the disc mounted and keeps it per job, read back
    through `utils.arm_disc_identity(job)` (in `arm-raw-copy.py`); this asks
    TheDiscDB's
    GraphQL (`https://thediscdb.com/graphql`, no key) for every media item
    with a release holding a disc of that hash, and takes the item when all
    the records name one: its title, year, type (`Movie` or `Series`) and
    IMDb ID. Records naming two items, or none, fall through to the next
    step, as does any failure to reach TheDiscDB. A record may lack an IMDb
    ID (*Casino Royale*'s does): the title and year are still taken, and the
    ID left empty. The query is reelbarrow's (`src/reelbarrow/thediscdb.py`
    on its `extras` branch), trimmed to the fields this reads. Of the
    corpus's discs with a hash it knows 35 of 56 Blu-rays, every one right,
    and 2 of 102 DVDs; 67 discs have no hash, being MKV-only DVD rips or
    images reelbarrow couldn't read. The live API answered in 0.15–2.2 s
    (2026-12-04).

## Results

Over the corpus, 2026-12-04 (cost counts a wrong name as two unnamed discs):

| | Right | Unnamed | Wrong | Cost |
|---|---|---|---|---|
| ARM 2.25.0 | 131 | 21 | 73 | 167 |
| Rules 1–12 alone, OMDb with the CRC64 database | 149 | 69 | 7 | 83 |
| This design, TheDiscDB first | 152 | 66 | 7 | 80 |

On the 60 discs added after the OMDb rules were fixed, ARM is 50 right, 5
unnamed, 5 wrong; the design 52, 8, 0. Every *Downton Abbey* disc identifies
as the series, from TheDiscDB. TheDiscDB adds *Edge of Tomorrow* and both
*Fellowship* discs, and removes none of the wrong names, which are DVDs or
discs it doesn't hold; where it answers, OMDb's search isn't needed at all.
The corpus replays one rip a disc, so rule 13 is counted from ARM's
database, not scored.

**Still wrong**, each a same-named work of another year or kind, which nothing
measured separates without losing more elsewhere: `Sherlock` job 54 (two
episodes, so not episodic), `TRUE_CRIMES` (the series), `TEN_COMMANDMENTS_SE`
(1956, not 1923), `HAMLET` (1996, not 2009), `ROBIN_HOOD` (2010, not 1973),
`WILD_THORNBERRYS` (the series, not the film), `GHOST_IN_THE_SHELL` (the 1995
film).

**Left unnamed that ARM gets right**: `THOSE_DARING_YOUNG_MEN`, `SINBAD`,
`PRINCESS_MONOKE`, `NARNIA_1_…`, `PIRATES_OF_THE_CARRIBEAN`, `Baccano_CS_D*`
and others whose labels are cut short or misspelled, 16 in all. This is the
price of the exact match for films; the alternative names 12 more discs
wrongly.

## Decisions

From the user, 2026-12-03:

- "A wrong name definitely costs more than an unnamed one. We always have the
  opportunity to re-run the rip and manually enter a better label at that
  time." The design is scored and chosen on that basis.
- Discs with no IMDb entry are left unnamed. A bonus disc is identified as its
  film. Where a disc's identity is in doubt, follow "whatever is canonically
  true in online databases".
- ARM's OMDb key is free tier, 1,000 calls a day, shared with ARM itself.

From the user, 2026-12-04:

- The notification states the disc's type.
- TheDiscDB's content hash identifies a disc, as reelbarrow's `extras` makes
  it the disc's identity there.
- PR #50 merges before this is built, rather than this taking its hash
  function and PR #50 being rebuilt after.
- ARM's identity copy goes, and no record of hand corrections replaces it:
  "It's extra functionality to build, that can occasionally perturb the
  user's expectations, that's rarely needed in practice."

Not chosen, with the figures in the evidence: TMDB (ARM's `METADATA_PROVIDER`
alternative, movies-only as ARM uses it, unmeasured); runtime as a preference
or veto for films; refusing ties; the nearest year; OMDb's exact-title lookup;
NFKD; more packaging words; MakeMKV's disc name, which is the best text there is
but is read only after identification; keeping a disc's latest hand correction
by its content hash, which would cover the 13 re-rips of a corrected disc and
which the user declined (above); TheDiscDB in place of the CRC64 database,
which would lose about ten DVDs only the CRC64 database knows.

## Open

- **The type of an unnamed disc.** Unnamed, it gets ARM's `unknown`, handled as
  a movie, so 20 of 59 series are unnamed and need their type set by hand (a
  21st is named as the 1995 film). Typing an unnamed disc `series` when it has
  a marker or is episodic cuts that to 4, and types 4 more films as series
  (*The Animatrix*, Johnny Carson, Pixar Shorts). For the user to decide;
  until then, rule 11 stands.
- **Upstream PR #1900**, open, re-applies corrections made in ARM's UI after
  `job_dupe_check`'s copy. If it merges, its call after `job_dupe_check`
  stays useful (a correction typed during identification), and the text
  rule 13 edits will have moved.

## Doing it

- **PR #50 lands first** (the user, 2026-12-04), so it is reviewed and
  checked in production on its own, and every disc ripped meanwhile records
  its hash. Rule 14 reads the hash it keeps per job through
  `utils.arm_disc_identity(job)`, its `thediscdb_content_hash` or nothing,
  and does not compute it again. A function another file calls is public,
  without the `_arm_` prefix (the user, on PR #50); the dict behind it stays
  private. PR #50's edit
  `content-hash-identify` rewrites the `if mounted:` block of `identify()`,
  so an edit of this project's touching that block matches the text as
  PR #50 leaves it, and its tests stub the call it adds. Rule 14's lookup goes
  after that call, while the disc is still mounted, or wherever the hash is
  read back; either way it must run after the hash is read.
- The code is an appended module to `identify.py` plus edits to `identify`,
  `get_video_details`, `identify_loop`, `update_job` and `identify_dvd`, to
  `notify_entry` (rule 12) and `job_dupe_check` (rule 13) in `utils.py`,
  applied by
  `kubernetes/apps/automatic-ripping-machine/scripts/arm-source-patches.py`
  like the others, with tests beside theirs in `scripts/tests/`. Each edit is
  skipped and logged if ARM moves its text, so the count of `applied` lines
  the doc asks for after an image bump rises with them.
- **The harness** is in the repository root's `captures/arm-ident/`, outside
  git and outside this worktree; its layout is in the evidence. `sim.py`
  replays ARM 2.25.0 and each design over `corpus.json`, answering OMDb from
  `omdb-cache.json` and TheDiscDB from `discdb-cover.json`, and the strategy
  `design` is this spec's. `DRY=1 python3 -I scripts/sim.py arm design`
  reproduces *Results* without a call. `scripts/discdb_cover.py` rebuilds
  `discdb-cover.json` from reelbarrow's hashes of the share's copies and its
  checkout of TheDiscDB's data (`~/repositories/reelbarrow/captures/extras/`).
- **Replay the patched module before deploying.** Run the module's matching
  and search code, outside ARM, over `corpus.json` with OMDb answered from the
  cache, and compare it disc by disc with `sim-design.json`. This needs a small
  adapter giving it a stand-in job and OMDb and TheDiscDB clients; ARM's own
  imports are not available outside its pod. A difference is a bug in one or
  the other.
- **Test it live without a disc** by calling the patched identification on a
  stand-in job in ARM's pod, against OMDb and TheDiscDB. Once rule 13 is in,
  re-inserting a disc ARM has ripped exercises identification too.
- **Deploying rolls ARM**, killing a running job: merge only while ARM is idle,
  and see the doc's note on waiting out the next scheduled reconcile.
- **OMDb calls.** The design makes 3.3 searches a disc, at most 13, plus the
  runtime lookups of rule 8. Testing shares ARM's daily 1,000; run `DRY=1`
  first, and set `OMDB_BUDGET` for anything new.

## Test cases

From the corpus; each is a disc's words, what OMDb or TheDiscDB returns, and
the outcome.

- `DOWNTON_ABBEY_SEASON_2_D2`, content hash `12E5470F35E4521C4DF6D8AE6FECF6EE`,
  is *Downton Abbey* (2010), series, `tt1606375`, from TheDiscDB. With
  TheDiscDB unreachable, the label (no year) and *Downton Abbey Season 5
  Disc 2* (2014) find the same series through OMDb's series search.
- *Casino Royale*'s Blu-ray, `16E714FEED2D2FF86423EB4437CE618C`, is named
  from TheDiscDB with an empty IMDb ID.
- A content hash TheDiscDB doesn't hold falls through to the CRC64 database
  and then OMDb; so does any error reaching it.
- A re-ripped disc whose only earlier successful job had another title is
  identified afresh, not given that title; `have_dupes` is unchanged.
- `THE_TRAIN` takes *The Train* (1965) from `Search[5]`, under *The Girl on the
  Train*; `DUEL` takes *Duel* (1971) from `Search[1]`.
- `LEMANS` is left unnamed: OMDb has only *Project Lemans*.
- `SYLVESTER_TWEETY_MYSTERY_D1` is named *The Sylvester & Tweety Mysteries*
  when the search shortens to `SYLVESTER+TWEETY`, an exact match once
  *Mysteries* loses its plural; one step shorter, `Sylvester` must not take the
  1985 film.
- *Cowboy Bebop Disc 1* (Blu-ray, 2014) is named *Cowboy Bebop*, series,
  through the yearless `-` shortening, not *Perfect Cowboy* (job 109).
- `GHOST_IN_THE_SHELL_V2` (DVD of 2004) finds *Stand Alone Complex*, not *The
  Ghost in the Shell* (2026).
- `LUCY_S1D2` is left unnamed.
- `OCEANS_THIRTEEN` is named through the possessive retry;
  `OCEANS_ELEVEN_2001` through the label year, which takes `2001` off the
  search text so that the possessive retry searches `OCEAN'S_ELEVEN` and takes
  the 2001 film, first in OMDb's order; without it the disc is unnamed.
  `ANIMUSIC1` is named through the digit split.
- The notification reads the type: "series" for a Downton season disc,
  "unidentified" for `LUCY_S1D2`.
- A `Sherlock` disc of six 20-minute titles refuses *Sherlock* (2010, 88 min).
- `THE_DARK_KNIGHT_BONUS_DISC` is named *The Dark Knight*.
- `WILLY_WONKA` keeps the CRC64 database's 1971 film.
- `IP_MAN_2` is left unnamed: OMDb dates it 2025, after the disc.
- Boundaries: a result whose start year equals the disc's year is kept; three
  episode-length titles make a disc episodic and two do not; a runtime exactly
  half the median away is kept.

## Done when

A season disc identifies as its series and a disc with no match keeps its
label, a re-rip is identified afresh, the notification states each disc's
type, the patched module scores on the corpus as the design does, and *Title
identification gate* in `docs/automatic-ripping-machine.md` describes the
order ARM asks TheDiscDB, the CRC64 database and OMDb in, how it chooses
among OMDb's results, what it leaves unnamed, and what the notification
tells the person correcting it.
