# ARM title selection: which titles are transcoded, and where they land

Which of a disc's titles ARM transcodes, and that each lands where its job
says. Three changes to ARM's source patches, from what reelbarrow's planner
met on the share (its `manifest-loop` spec, 2026-12-08), and one measurement.
How ARM is built and run is
[`docs/automatic-ripping-machine.md`](../docs/automatic-ripping-machine.md)
(*Stage 2*, *Titles that repeat other titles*).

Slug `arm-title-selection`. Branch `arm-title-selection`, worktree
`.worktrees/arm-title-selection`.

## Status

Deployed 2026-12-10 (`main` at `52f5712e`): the labels rule for a whole or
its parts, a play-all's parts looked for among the titles TheDiscDB labels,
MINLENGTH a minute with short titles by TheDiscDB's labels, a corrected
title's folder of its own, OMDb's name and poster for a disc TheDiscDB
names, and a re-encode's content hash filled from the backup. Job 79 was
re-encoded under it the same day.

Built on the branch, not deployed:

| What | Why it's needed |
|---|---|
| A playlist that plays one clip whole takes the clip's label | TheDiscDB labels many short extras by clip; job 79's re-encode skipped four as unlabelled |
| A title skipped as short and unlabelled is recorded as `short_and_unlabelled` | recorded as played by kept titles, which nothing played, reelbarrow's model refuses the manifest, and the exporter has skipped job 79 since |

The second changes the manifest's contract, so reelbarrow's image that
accepts the reason (`manifest-loop`'s `a7232d8`, pull request 49) is
released before this branch is deployed: the exporter runs that image.
Deploy only while ARM is idle: a changed script renames the init-scripts
ConfigMap and Flux rolls ARM (*Stage 2* in the docs).

## Why

**Play-alls kept as one extra.** ARM keeps a movie disc's whole when its parts
follow one another with a chapter at each join, which is a documentary in
parts and equally a play-all of featurettes. Job 79's `01226.mpls` is the
second: TheDiscDB names its parts *Upstairs Cast* and *Downstairs Cast* and
the whole only *Play All*, and filed whole it shows in Plex as one extra
called "Play All". Will, 2026-12-08: *"We'll want to address the root of the
"Play All" behavior in the deployment repo."* Across TheDiscDB's 7,070 discs
(its data repository at `9586ddb`), of the Blu-ray wholes of two or more
parts: 473 have every part labelled and the whole not, 69 the whole "Play
All" with every part labelled, 211 the whole labelled by name and the parts
not, 4,875 nothing labelled.

**Seven minutes dropped most extras.** Of the 13,418 extras TheDiscDB labels
as titles, MINLENGTH 420 kept 41.9%; 60 s keeps 88.6%, 30 s 96.4%. Under 30 s
almost every title is a menu or a logo (47,521 of 48,049 under 15 s
unlabelled). Trailers (91% under seven minutes), deleted scenes (72%) and
music videos (94%) were nearly all lost. On a disc TheDiscDB knows, an
unlabelled title of 60–419 s is a stinger or a menu two times in three
(14,410 of 21,015).

**Jobs 109 and 110 shared a folder.** Both were corrected by hand to *Cowboy
Bebop (1998-1999)*. ARM gives a job's first folder a `_<stage>` suffix when
the name is taken, but rebuilds the folder from a corrected title without
that check (`arm_ripper.py`'s `rip_visual_media`), and `move_files_main`
logs a move onto a file already there and carries on. Job 110 succeeded with
its nine transcodes left in `transcode/`, and its record naming job 109's
files. Five such groups are on the share (jobs 2–3, 38/50/51/53/54, 99/103/104,
106–108, 109–110); reelbarrow's pairing catches each, and they go to review
there.

## Decisions

- **TheDiscDB's labels first, ARM's structure where it says nothing**
  (Will, 2026-12-08: *"what you've written there is good, proceed."*):
  - the parts, when each is labelled and the whole is unlabelled or "Play
    All";
  - the whole, when it is labelled by another name and no part is, or it or
    a part is `MainMovie` (*Spider-Verse*'s film is `00001.mpls` and its
    credits `00340`, which TheDiscDB labels whole as `00249.mpls`);
  - interleaved parts are kept apart whatever is labelled;
  - otherwise ARM's rule, and a disc TheDiscDB doesn't know, or can't be
    asked about, keeps ARM's rule.
- **MINLENGTH 60 s, and on a known disc a title under seven minutes only if
  labelled other than `Other`.** Unknown discs transcode every title of a
  minute or more. Will, 2026-12-08: *"The extra encoding time is just fine.
  The extra files are a bit annoying from a playback user-experience
  perspective (e.g. I don't want menu stingers), but I suppose an acceptable
  cost."*
- **A refused move fails the job; a corrected title takes a folder of its
  own.** Will, 2026-12-08: *"just the fix then"*: the folders already shared
  are left to reelbarrow's review.
- **No splitting or joining in reelbarrow.** With ARM keeping the right
  side, job 79's whole is a one-time backfill split (Will, 2026-12-08:
  *"if we want to do a one-time backfill splitting of titles: that's
  fine"*).

## Job 79: what the labels rule first missed

Its featurette play-all, `01226.mpls`, is `00347` (3.2 s), `00349`
(*Upstairs*), `00348` (2.7 s), `00350` (*Downstairs*), `00351` (4.5 s).
TheDiscDB labels `01227` (`00349` + `00351`) and `01228` (`00350` +
`00351`); `01223` and `01224` are the featurettes alone, `01235` is
`00347` + `00349`, and `01236` is `00348` + `00350` + `00351`. No playlist
plays a featurette with both its title card and the copyright card.

**The short clips are title cards, not padding.** `00347` reads "Upstairs
Cast", `00348` "Downstairs Cast", `00351` "© 2019 Universal Studios. All
Rights Reserved.": dim text fading in and out of black over silence
(frames brightened, 2026-12-10, in `captures/job-79-padding/`). ffmpeg's
`blackdetect` counted every frame black, which is how they were first
taken for padding, and what a fix for padding was built on: a whole's and a
group's still pieces counted as played. Decoded in one pass, every frame
measured, their middle frames differ from their first by 0.15–0.25 in
1 − SSIM, against the 0.01 a still picture is, so that fix could never
apply to them; it is taken out.

**Why job 79 kept its play-all, 2026-12-10.** `reencode.py 79 --run`
kept `01226` again, and transcoded a 330 s title too; stopped three
minutes in and restored. Two causes, each enough alone:

- Job 79's record has no content hash, ripped before ARM recorded one, so
  TheDiscDB was never asked. Nor do the 13 Downton discs queued for
  re-encode. Computed from the backup it is `6586016A…`, reelbarrow's.
- With labels, the parts were found by length, the longest versions
  inside the whole: `01227` and `01236`. TheDiscDB doesn't label `01236`,
  so the labels said nothing and ARM's movie rule kept the whole.

Will, 2026-12-10, asked why TheDiscDB's labels couldn't decide the parts:
they can, by looking for the parts among the titles it labels first. That
is built: `01227` and `01228` play 99.42% of the play-all, and are
transcoded, the other four versions skipped as played by them. The two
title cards, 5.8 s, are not transcoded. Weighed and set aside the same
day: keeping the versions that between them play the whole (`01235` and
`01236`), which needs a coverage search in ARM and naming by near-copies
in reelbarrow, for one disc.

## Measured: clips no playlist plays alone

TheDiscDB lists many extras by clip (`00357.m2ts`) rather than playlist:
18,510 of its labelled extras, 72% under seven minutes. HandBrake transcodes
playlists, so a clip no playlist plays alone would be lost. On the 79
Blu-ray discs on the share (92 backups, every `BDMV/` under the video root,
read 2026-12-09), TheDiscDB's data knows 47, and labels 311 extras on them
by clip: a playlist plays 301 alone, 10 only inside a longer one, none in
no playlist. The 10 are Downton Abbey Season 4 and Christmas-special
featurettes (116 min), each in a two-clip playlist of its own: the clip and
a few seconds' studio card, so the playlist is the featurette. Nothing is
lost for want of a playlist.

That measured whether each clip has a playlist, not whether ARM finds the
label: ARM looked labels up by playlist alone. Job 79's re-encode,
2026-12-10, skipped four featurettes TheDiscDB labels by clip as short and
unlabelled: *The Royal Visit*, *True to the Twenties*, *Welcome to Downton
Abbey* and *The Brilliance of Julian Fellowes*, 2–3 minutes each, each the
only clip of its own playlist. A playlist now takes the label of a clip it
plays whole and alone: one play item whose IN and OUT times are the clip's
presentation start and end, read from its CLIPINF. Job 79's playlists then
keep all four; they are in its raw backup, for a re-encode of the job. The
data is reelbarrow's `captures/manifest-loop/clips/`.

**Whole, not by length.** A play item can play any stretch of a clip. Of
the 5,043 play items on the four backups read locally (jobs 78, 79, 80 and
83), 4,598 play their clip's span to the tick, 145 stop one frame (1,876
ticks) short of its end, and 300 play part of it: a menu loop playing a
330 s clip five seconds at a time, and menu transitions playing 7.007 s of
a 7.049 s or 14.056 s clip. The one-frame-short items are menu
transitions too, so the span is matched to the tick. A first version took a
clip's label when the playlist ran within a second of TheDiscDB's length
for the clip; on the 38 Blu-rays on the share TheDiscDB knows, all 372
one-clip playlists of a labelled clip were within that second (2026-12-10,
`captures/manifest-loop/clip-length/`), so the length decided nothing there
and stood in for the question. Will, 2026-12-10: *"We're looking to build
the most correct solution."* So the clip's own span decides, and
TheDiscDB's lengths aren't asked for.

## Doing it

1. Release reelbarrow's image with `short_and_unlabelled`, then deploy this
   branch while ARM is idle. Confirm 25 `source-patches: applied` lines in
   `arm.log` and none `cannot apply`.
2. Re-encode job 79 again (Will, 2026-12-10: *"We'll be re-encoding job
   79."*): `tools/arm-reencode/reencode.py 79` with `--run`, `--check`,
   then `--finish`. Before the film is left to encode, check that the log
   names TheDiscDB's labels and keeps `01229`, `01230`, `01232` and
   `01233`; afterwards, that the exporter writes the job's manifest again.
   Then recapture its reelbarrow fixture as `manifest-loop`'s spec says.
3. The 13 Downton series discs queued for re-encode (`preset-reencode`),
   each now asking TheDiscDB by the hash the tool fills in.
4. The next Blu-ray TheDiscDB knows, ripped new: its log names TheDiscDB's
   labels and OMDb's name, and its labelled short extras are transcoded.
5. Retire: the permanent facts are already in the docs; delete this spec,
   log the slug.

Done 2026-12-10, job 79's first re-encode under the deployed rule: its
featurettes `01227` and `01228`, *Deleted Scenes* and the recap
transcoded, the play-all skipped, `--check` passed, and `--finish`
deleting the December transcodes, `title_75.mkv` among them. Before it,
the December run's `--finish` deleted the October run's film and eight
extras in `completed/movies/Downton-Abbey (2019)/`; Will chose that over
leaving them to superseded-sources once they were found to be that run's
unfinished deletion.

## Done when

- A disc TheDiscDB knows, ripped after the deploy, has its labelled short
  extras transcoded and its unlabelled short titles not, read from its
  `completed/` folder.
- A job corrected to a name a completed folder already has gets a folder of
  its own, or fails; none succeeds with a transcode left in `transcode/`.
- Job 79's extras are transcodes of `01227`, `01228`, `01229`, `01230`,
  `01231`, `01232`, `01233` and `01234`, its record saying so and its
  manifest exported.

## Prompt to open with

> Deploy and verify `arm-title-selection`: read `todos/arm-title-selection.md`,
> then *Stage 2* and *Titles that repeat other titles* in
> `docs/automatic-ripping-machine.md`. Deploy only while ARM is idle, confirm
> the patches applied, and check the next known disc against *Done when*.
