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

| What | State |
|---|---|
| A whole or its parts, by TheDiscDB's labels | built on the branch, tested; not deployed |
| MINLENGTH a minute, short titles by TheDiscDB's labels | built on the branch, tested; not deployed |
| Two jobs given one completed folder | built on the branch, tested; not deployed |
| Black, silent padding as no content, in a whole and in a group | built on the branch, tested against job 79's playlists; not deployed |
| Clips TheDiscDB labels that no playlist plays alone | measured: none on our discs; nothing to build |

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
`00351`); `01223`, `01224`, `01235` and `01236` are the same featurettes
padded other ways. `00347`, `00348` and `00351` are black and silent
throughout (ffmpeg's `blackdetect` and `volumedetect` on the raw backup,
2026-12-09: every frame black, −91 dB). The first rule built missed it two
ways: the group kept its first, unlabelled member (`01223`), so the whole's
parts weren't the labelled titles; and the whole, its opening black played
by no part, came to 98.98% played, under 99%, so it wasn't a whole at all.
ARM transcoded all eight titles in October. Will, 2026-12-09, on the
padding: black clips are no loss, and *"you can improve on the ARM rule fix
that way"*. So a group keeps the one TheDiscDB labels, and a whole's still
pieces, before a part's chapter or played by no part, count as played. Job
79 now keeps `01227` and `01228` where TheDiscDB knows the disc, and the
play-all whole where it doesn't.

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
lost, and ARM needs no change for clips. The data is reelbarrow's
`captures/manifest-loop/clips/`.

## Doing it

1. Deploy, while ARM is idle. Confirm 25 `source-patches: applied` lines in
   `arm.log`, `title-labels-code` and `completed-folder-unique` among them.
2. The next Blu-ray TheDiscDB knows: its job log names TheDiscDB's labels
   (`TheDiscDB labels N titles of <hash>`), and a whole decided by them is
   recorded with `parts` as before.
3. Job 79's backfill, after the deploy and once ARM is idle (Will says
   when): `tools/arm-reencode/reencode.py 79` with `--run`, `--check`,
   then `--finish`. The tool runs ARM's own patched code, so the deployed
   rule picks `01227` and `01228`, skips `01226`, and rewrites the record;
   `--finish` deletes the December `title_75.mkv` with the rest of the old
   transcodes (Will, 2026-12-09: option b, *"delete `title_75.mkv`
   afterwards"*). It re-encodes the film too, about 2.5 hours (Will:
   *"Re-encoding the film is a cost I accept, for the ability to use
   reencode.py."*). Job 79's last run is `checked` in the tool's state,
   which `--run` refuses: clear it first. Black, silent padding (above)
   means nothing is lost.

   Left alone: `completed/movies/Downton-Abbey (2019)/`, the October run's
   film and eight extras, padded duplicates among them, which the December
   re-encode superseded. It is reelbarrow's superseded-sources' to delete
   (Will, 2026-12-09: *"Leave it for superseded-sources."*).
4. Retire: the permanent facts are already in the docs; delete this spec,
   log the slug.

## Done when

- A disc TheDiscDB knows, ripped after the deploy, has its labelled short
  extras transcoded and its unlabelled short titles not, read from its
  `completed/` folder.
- A job corrected to a name a completed folder already has gets a folder of
  its own, or fails; none succeeds with a transcode left in `transcode/`.
- Job 79's featurettes are two transcodes, of `01227` and `01228`, its
  record saying so, and `title_75.mkv` is gone.

## Prompt to open with

> Deploy and verify `arm-title-selection`: read `todos/arm-title-selection.md`,
> then *Stage 2* and *Titles that repeat other titles* in
> `docs/automatic-ripping-machine.md`. Deploy only while ARM is idle, confirm
> the patches applied, and check the next known disc against *Done when*.
