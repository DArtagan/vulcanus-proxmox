# ARM title identification: the evidence

What [`arm-title-identification.md`](arm-title-identification.md) rests on: the
corpus, how it was replayed, every variant measured and what each changed, and
the wrong turns. Read the spec first, and open this to re-examine one of its
conclusions.

## The harness

Built 2026-12-01 to 12-03 in the primary checkout's
`captures/arm-ident/`, which `.gitignore` excludes and which outlives this
worktree. Nothing in it is a secret except `.omdb-key` (ARM's OMDb key, read
from its pod, mode 0600), which the scripts read and never write into the
cache.

- `corpus.json`, built by `scripts/corpus.py`: one entry a distinct disc, with
  what ARM sees at identification and the right answer.
- `scripts/sim.py`: ARM 2.25.0's `identify.py` replayed in Python against live
  OMDb, with each design as a named strategy. Unchanged, it reproduces the
  `imdb_id_auto` ARM recorded for all 57 of its own discs that have a log.
- `omdb-cache.json`: every OMDb response fetched, about 1,250 of them. A rerun
  of every strategy costs nothing. `scripts/omdb.py` enforces a call budget
  (`OMDB_BUDGET`), and `DRY=1` counts the calls a run would make.
- `sim-<strategy>.json`: each strategy's outcome per disc, with every search it
  made.
- `scripts/isoread.py`, `udfread.py`, `txtdt.py`, `rawlen.py`: readers for an
  image's label, Blu-ray title, DVD file dates, pydvdid CRC64 and title lengths
  without mounting it, through `dd` in a pod. The CRC64 matched ARM's recorded
  value for jobs 89, 88 and 105.

## The corpus

225 discs with a known answer, from three sources.

- **ARM's jobs, 59 distinct discs** (jobs 1–107, deduplicated by label, type
  and CRC64; jobs with no log and no CRC dropped). What ARM saw comes from its
  job logs; the answer is the job's final IMDb ID, corrected by hand or kept.
  Kept answers known wrong were overridden: the six uncorrected *Downton Abbey*
  season 2–4 discs are the series, *Willy Wonka* is the 1971 film, and every
  `Sherlock` DVD is *Sherlock Holmes in the 22nd Century* (the user,
  2026-12-03). Of `LOGICAL_VOLUME_ID`, only job 25, *The Polar Express*, is
  known.
- **The Plex library's images, 106 discs** (96 DVD, 10 Blu-ray). Label,
  Blu-ray title, DVD mastering year (earliest `VIDEO_TS` file time), CRC64 and
  title lengths read from each image; the answer from the folder's NFO, or for
  three shows with none, by title. The CRC64 database holds none of the 96
  DVDs. `FELLOWSHIPOFTHEKING1`, in the *Return of the King* folder, is
  excluded: its label is wrong, and the Lord of the Rings discs are to be
  re-ripped (the user). The *Ghost in the Shell Arise* discs count as right
  when named as any of the four Border films, which is how IMDb lists them; the
  library's filing as one series was a manual guess (the user: "follow whatever
  is canonically true in online databases").
- **The 2024 raw copies with no job record, 60 discs.** The answer from the
  user's list (2026-12-03) or the disc's own Blu-ray title; the label
  reconstructed from the folder name. Their files carry the rip date, so they
  have no mastering year, and the DVDs no image, so no CRC64. These were added
  after every rule was designed and are the held-out test.

Scoring: a disc with no single answer (`MUMMY_ULTIMATE_BD_COLLECTION`,
`RIDDICK_TRILOGY`) or no IMDb entry (Electric Sheep, BMW GS) is right when left
unnamed; a bonus disc is right named as its film (the user). "Cost" counts a
wrong name as two unnamed discs, since the user judged a wrong name "definitely
costs more than an unnamed one".

## Results

| Strategy | Right | Unnamed | Wrong | Cost | Searches a disc |
|---|---|---|---|---|---|
| ARM 2.25.0 | 131 | 21 | 73 | 167 | 3.6 |
| The first spec's edit 2 alone (match the search text) | 120 | 61 | 44 | 149 | |
| The first spec's edits 1 and 2 | 130 | 42 | 53 | 148 | |
| OMDb and the CRC64 database (`design-omdb`) | 149 | 69 | 7 | 83 | 3.3 |
| The design in the spec (`design`), TheDiscDB first | 152 | 66 | 7 | 80 | 3.0 |

By source, the design against ARM:

| Source | ARM right/unnamed/wrong | Design right/unnamed/wrong |
|---|---|---|
| ARM's jobs (59) | 29 / 4 / 26 | 43 / 13 / 3 |
| Library (106) | 52 / 12 / 42 | 55 / 47 / 4 |
| 2024 raw copies (60) | 50 / 5 / 5 | 51 / 9 / 0 |

Of 59 series, ARM gives 31 a type other than series, and the design 21: 20
unnamed and `GHOST_IN_THE_SHELL`, named as the 1995 film. With unnamed discs typed from the series evidence (the spec's open
decision), 4; films typed as series rise from 6 to 10.

### Each rule removed in turn

Measured against `final` in `sim.py`, which is the strategy `design` less two
things added on 2026-12-04 that change no outcome in the corpus: the CRC64
answer checked before the series search rather than after, and the yearless
retry in ARM's `-` loop. The latter was found on job 109, *Cowboy Bebop Disc
1* (Blu-ray, 2014), which ARM named *Perfect Cowboy* (corrected by hand) when
ripping it that day: its loop shortened `Cowboy-Bebop-Disc-1` to `Cowboy` with the year on and
never tried `Cowboy-Bebop` without it. `final` leaves it unnamed; `design`
names it *Cowboy Bebop*, series. Removing any one rule raises the cost.

| Removed | Right | Unnamed | Wrong | Cost | What changes |
|---|---|---|---|---|---|
| none | 149 | 69 | 7 | 83 | |
| series search | 139 | 72 | 14 | 100 | Downton's season discs and Ghost in the Shell SAC go back to specials and the 1995 film |
| mastering-year bound | 144 | 66 | 15 | 96 | *Sinbad* (TV series), *Ocean's 11* (2001), Ghost in the Shell SAC ×6 (*The Ghost in the Shell*, 2026); gains *Ip Man 2*, whose OMDb year is 2025 |
| series marker beyond "Season" | 143 | 68 | 14 | 96 | `GHOST_IN_THE_SHELL_V2` and the rest stay films |
| exact match for films | 153 | 53 | 19 | 91 | gains *Those Daring Young Men*, *Sinbad*, *Horatio's Drive*, two Arise discs; wrongly names Sherlock ×4 (*Sherlock Holmes*, 2009), *Meat Loaf*, *Pirates 2* (as the first film), *Phil Collins*, *Animatrix: Kid's Story*, *Alien 3: Enhancement Pods* |
| unique-show rule | 149 | 64 | 12 | 88 | `LUCY_S1D*` ×5 become *The Lucy Show* or *Lucy: The Daughter of the Devil* |
| CRC64 answer kept | 147 | 69 | 9 | 87 | *An American Tail* (the 1986 film), `FIELD` (*The Field*) |
| bonus words | 146 | 72 | 7 | 86 | three bonus discs unnamed |
| episode-length veto | 150 | 64 | 11 | 86 | Sherlock ×4 named *Sherlock* (2010); gains *The Animatrix*, which OMDb lists as a series |
| digit split | 147 | 71 | 7 | 85 | *Animusic* 1 and 2 unnamed |
| possessive retry | 144 | 74 | 7 | 88 | *Ocean's Twelve*, *Ocean's Thirteen*, *Kelly's Heroes*, *Horatio's Drive* unnamed |
| label year | 148 | 70 | 7 | 84 | *Ocean's Eleven* (2001) unnamed |
| stop after a refusal (kept: go on) | 148 | 70 | 7 | 84 | `MONTY_PYTHON_THE_HOLY_GRAIL1` unnamed; 2.7 searches a disc against 3.2 |
| fallback from the series search (added) | 149 | 68 | 8 | 84 | `PIXAR_SHORT_FILMS_VOL_1` named *Pixar Short Films* (2018) |

Title lengths from Blu-rays change nothing: with them withheld, every disc
scores the same. Only DVDs need them at identification.

### Variants measured and rejected

Each against the design of its day; the figures are what it changed.

- **Match the result against the search text** (the first spec's edit 2).
  ARM's loop shortens the search, so a shortened search matches the wrong title
  exactly: `SYLVESTER_TWEETY_MYSTERY` searched as `Sylvester` matches the 1985
  film. Worse than ARM on right answers.
- **Accept a title the label extends** (the label says more than the title):
  15 more wrong, *Pirates of the Caribbean 2* as the first film among them.
- **Accept a title containing every label word**: +2 right, +1 wrong.
- **Refuse when two titles match equally**: right fell to 61 of 164, then 124 of
  225. Ordinary titles are seldom unique: *Dune*, *Alien*, *Firefly*, *The
  Batman*.
- **Pick the match nearest the disc's year**: fixes *Hamlet*, *Pirates 2*,
  *Phil Collins*; breaks *Iron Man* and *Hunchback*.
- **Runtime as a tie-break** among equal matches: no change.
- **Runtime as a preference over all matches**: +3 −3. Fixes *Robin Hood*
  (1973), *Ten Commandments* SE, *Wild Thornberrys*; breaks *Cowboy Bebop* (the
  movie), *Ten Commandments* disc 1 (1923), *Chronicles of Riddick*.
- **Runtime veto on every candidate**: 8 wrong but 80 unnamed (cost 96); loses
  *Ten Commandments* 1 and 2, *Shawshank* disc 2, *Riddick*, *Monty Python*
  disc 2. **On films only**: cost 91. **On series by overall runtime**: cost
  100; refuses Downton on its shuffled discs (one 169-minute playlist against a
  58-minute show), *Guns, Germs and Steel*, and makes *Cowboy Bebop* the movie.
- **Allow a series only with a marker or an episodic disc**: cost 103; fixes
  *True Crime*, loses *Guns, Germs and Steel*, *Schoolhouse Rock*, two Downton
  discs.
- **Exact match in the series search**: Ghost in the Shell SAC ×6 become the
  1995 film. The unique-show rule keeps them and still refuses `LUCY`.
- **OMDb's exact-title lookup (`t=`)**: fails the same way as search on a
  missing apostrophe (`t=Oceans Thirteen` finds nothing) and was not taken
  further.
- **NFKD on titles** (`Alien³`): no change; OMDb finds nothing for "Alien3".
- **More packaging words** (`EXT`, `CS`, `STANDARD`): fixed *Baccano*, broke
  *Fellowship* (as *The Fellowship of the Ring*, 2019). Tuning to the corpus.
- **`lsdvd -Oy`** on job 92's ISO, 2026-12-04, gives each title's `length` in
  seconds (5171.567 for the play-all, 1267–1342 for episodes), so rule 8 can
  take its lengths from the run `identify_dvd` already makes.
- **The DVD's own text (`TXTDT_MG`)** and **MakeMKV's disc name**: read, not
  simulated. 20 of 96 library DVDs carry a title; MakeMKV's name is the best
  text of all ("PINKY AND THE BRAIN VOL 3 DISC 4") but is read only after
  identification, by another command to a drive with a link-loss history.
- **Episodic lengths as the deciding test for series**: 29 of 46 series found,
  3 films flagged at 18–35 min; 34 and 5 at 18–65. A hint, not a rule.

## TheDiscDB (2026-12-04)

`scripts/discdb_cover.py` joins the corpus to reelbarrow's content hashes of
the share's copies (`rb-hash2.jsonl`, 2026-12-03) by path, an ARM job by its
raw folder in `reelbarrow_raw_copy`, and looks each hash up in TheDiscDB's
data at `9586ddb` (6,416 hashes). Of scored discs with a hash, it knows 35 of
56 Blu-rays and 2 of 102 DVDs; 67 have none. Every answer is the right one;
*Casino Royale*'s record carries no IMDb ID and is scored by title and year.
The live GraphQL, asked from ARM's pod for Downton S2D2, Casino Royale, Dredd
and Edge of Tomorrow, gave the same items. As a first step it moves three
discs from unnamed to right (*Edge of Tomorrow*, *Fellowship* discs 1 and 2)
and changes no wrong name. `arm-raw-copy.py`'s hash function, run in ARM's
pod over Dredd's, the Rescuers' and a Downton backup, gave the hashes
reelbarrow measured, and once deployed, over *Downton Abbey* S5D2's backup,
`DE6804A855F78868CDECD30D3428C339`, reelbarrow's for that folder
(2026-12-04).

## ARM's identity copy (2026-12-04)

From upstream's history (a partial clone in the primary checkout's
`captures/arm-upstream/`): `bba464b` (2021-01-15) added the check, matching
by CRC64 and copying the earlier job's title and year; `80567f8` (2021-03)
limited it to jobs identified; PR #784 (2023-04) matched by label, so Blu-rays
would be caught; PR #980 (2023-11) copied only when exactly one job matches.
The copy outlived the CRC64 match that made it safe.

From ARM's database and logs: 104 video jobs are 62 distinct discs (DVD by
CRC64, Blu-ray by label); 42 are re-rips, 29 of them after a failed job, which
the copy ignores. It copied an identity 14 times: 11 changed nothing, job 50
took job 49's wrong *Sherlock* (2010), and jobs 27 and 61 took a hand
correction (*The Rescuers*, *Le Mans*). 13 re-rips came after a hand
correction; the copy reached 2, the other 11 following failed jobs (Downton
S6D1, jobs 99–103, was corrected five times). The user declined keeping
corrections: rule 13 gives up the two the copy caught.

## Wrong turns

- **The first spec tested its matching rule only against discs ARM got wrong.**
  Run over the discs ARM gets right, it was worse than ARM.
- **"Stop or go on after a refusal makes no difference"** held on the first
  design and not the last: going on keeps one disc (`MONTY_PYTHON_THE_HOLY_GRAIL1`)
  for half a search a disc.
- **The runtime experiments of 2026-12-02 read ARM's track table through a
  `set()`**, which merged a DVD's six 20-minute episodes into one length and
  hid that the Sherlock discs are episodic. The film-runtime variants were
  re-run after the fix and still do not pay; the episode veto was found only
  after it.
- **The apostrophe-splitting bug**: "Ocean's" was split into "ocean s", which
  never matches `OCEANS`. Fixed 2026-12-03; it hid one right answer.
- **Rebuilding the corpus once dropped the DVD mastering year**, switching the
  year bound off for library DVDs, until it was noticed by a fall in score.

## OMDb

ARM's key is free tier, 1,000 calls a day (the user). The harness made about
720 calls on 2026-12-02 and about 620 on 12-03, while ARM ripped Downton discs
on the same key. Every response is cached; a free key also rate-limits by the
day, so a large new experiment should check `DRY=1` first.
