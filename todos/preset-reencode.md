# Preset re-encode: bring jobs 76–104 to the current preset

## Opening prompt

> Re-encode the 21 discs ripped between the raw-copy overhaul and the current
> HandBrake preset, from their raw copies, so their transcodes get the preset's
> tuning, CRF and audio. Read this spec, then `docs/handbrake-preset.md` and
> *Rip and Transcode Pipeline* in `docs/automatic-ripping-machine.md`. Will
> starts each disc; ask which is next, and run nothing without his mark.

## Why

Jobs 76–104 (2026-10-21 to 11-09) were ripped with ARM's raw-copy record, each
disc's whole backup or ISO kept and checked, but transcoded under the preset
that `handbrake-preset` (PR #44) replaced. Their transcodes have its faults:
- SVT-AV1's default tuning at CRF 30, which smeared a DVD's detail and pumped;
- a stereo downmix as the default track, every other track folded to stereo;
- on every Blu-ray here, the main 5.1 track made from the DTS core rather than
  the DTS-HD lossless track.

Every raw copy is kept beside its film, so they can be encoded again. Will,
2026-11-30: *"we'll want to do an ad-hoc re-encoding of all their files, from
raw source, to benefit from all of our latest improvements."*

## The set

The first job with a raw-copy record is 76; job 105 (2026-11-30) was the first
under the current preset. Within 76–104, one raw copy per disc, the copy that
passed both checks (`raw.check`, `sizes` and `hashes`) and that the last
successful job of that disc used. Measured 2026-11-30 in ARM's database
(`job`, `reelbarrow_raw_copy`) and the share.

| disc (ARM label) | type | job | raw folder under `raw/` | transcodes now |
|---|---|---|---|---|
| PINKY_AND_THE_BRAIN_D1 | DVD, series | 89 | `Pinky-and-the-Brain_179336639882` | 5, 108 min |
| PINKY_AND_THE_BRAIN_D2 | DVD, series | 90 | `Pinky-and-the-Brain_179341181686` | 6, 128 min |
| PINKY_AND_THE_BRAIN_D3 | DVD, series | 91 | `Pinky-and-the-Brain_179341925540` | 7, 149 min |
| PINKY_AND_THE_BRAIN_D4 | DVD, series | 92 | `Pinky-and-the-Brain_179346952828` | 5, 98 min |
| ROBIN_HOOD, the film | DVD, movie | 88 | `Robin-Hood_179332820300` | 2, 296 min |
| ROBIN_HOOD, the bonus disc | DVD, movie | 87 | `Robin Hood` | 3, 83 min |
| DOWNTON_ABBEY_A_NEW_ERA | Blu-ray, movie | 78 | `Downton-Abbey--A-New-Era` | 3, 146 min |
| DOWNTON_ABBEY, the 2019 film | Blu-ray, movie | 79 | `Downton-Abbey` | 9, 199 min |
| DOWNTON_ABBEY_D1 | Blu-ray, series | 80 | `Downton-Abbey_179280640613` | 5, 414 min |
| DOWNTON_ABBEY_D2 | Blu-ray, series | 83 | `Downton-Abbey_179298456935` | 5, 180 min |
| DOWNTON_ABBEY_2_D1 | Blu-ray, series | 84 | `Downton-Abbey_179306029568` | 3, 180 min |
| DOWNTON_ABBEY_SEASON_2_D2 | Blu-ray, **misfiled as a movie** | 85 | `Downton-Abbey-Season-4-Promo` | 1, 221 min |
| DOWNTON_ABBEY_SEASON_2_D3 | Blu-ray, **misfiled as a movie** | 86 | `Downton-Abbey-Season-4-Promo_179315948670` | 4, 201 min |
| DOWNTON_ABBEY_3_D1 | Blu-ray, series | 93 | `Downton-Abbey_179347764453` | 4, 217 min |
| DOWNTON_ABBEY_SEASON_3_D2 | Blu-ray, **misfiled as a movie** | 94 | `Downton-Abbey-Season-4-Promo_179354346920` | 1, 198 min |
| DOWNTON_ABBEY_SEASON_3_D3 | Blu-ray, **misfiled as a movie** | 95 | `Downton-Abbey-Season-4-Promo_179359852278` | 7, 244 min |
| DOWNTON_ABBEY_SEASON_4_D1 | Blu-ray, **misfiled as a movie** | 96 | `Downton-Abbey-Season-4-Promo_179366402155` | 1, 169 min |
| DOWNTON_ABBEY_SEASON_4_D2 | Blu-ray, **misfiled as a movie** | 97 | `Downton-Abbey-Season-4-Promo_179376415594` | 1, 198 min |
| DOWNTON_ABBEY_SEASON_4_D3 | Blu-ray, **misfiled as a movie** | 98 | `Downton-Abbey-Season-4-Promo_179383964069` | 4, 201 min |
| DOWNTON_ABBEY_SEASON_6_D1 | Blu-ray, series | 103 | `Downton Abbey_179417475679` | 3, 169 min |
| DOWNTON_ABBEY_SEASON_6_D3 | Blu-ray, series | 104 | `Downton Abbey_179425368458` | 4, 199 min |

Left out, each another rip of a disc above: 76 and 77 (Pinky D2, the same disc
CRC as 90); 81 (no raw copy), 82 (failed; Downton D2, as 83); 99 and 100
(failed; S6 D1, as 103); 101 and 102 (partial raw copies, tracked in
reelbarrow's `superseded-sources`). Every raw folder above is under
`import/automatic-ripping-machine/raw/`.

All 15 Blu-rays carry DTS-HD MA, so their main track changes most.

## What is wrong besides the preset

- **Seven Downton series discs ran as a movie**, identified as
  *Downton-Abbey-Season-4-Promo*. On a movie disc the duplicate-titles skip
  keeps a play-all and skips its parts, so jobs 85, 94, 96 and 97 each kept
  one 170–220-minute title rather than its episodes, and 86, 95 and 98 kept a
  mix. Re-encoded as a series, the episodes are kept and the play-all skipped.
- **Job 80 ran before the duplicate-titles skip** (2026-10-24) and transcoded
  its play-all beside its four episodes: 207 of its 414 minutes. Run now, the
  play-all is skipped.

## Decisions

Will, 2026-11-30, on the questions this spec left open:
1. *"Yes, let's proceed with the Option 1 approach - pairing with that an
   attempt at fixing up the metadata as much as we can."* Through ARM, one
   job a disc, so ARM's skip drops job 80's play-all and the misfiled discs'.
2. *"Yes, update all the fields you can."* Every Downton series disc takes
   the identity job 103 was given in ARM's UI: title *Downton Abbey*, year
   2010–2015, type series, IMDb `tt1606375`, its poster. ARM's UI sets
   nothing else, and the `job` table has no season or disc column; the label
   carries both, and reelbarrow's episode matching files the episodes.
3. *"Yes, delete once we have the new transcode."* Each disc's old transcodes
   go once its new ones pass the checks below.
4. *"In order to manage timing against the ARM VMs resources, discs will be
   launched one at a time - on my mark."* No disc starts until Will says so.

Job 98 already reads *Downton Abbey*, series, set by hand after it ran, but
it ran as a movie: its log says `video_type: movie`, it kept its play-all
(title 6) beside three extras, and its files are in
`completed/movies/Downton-Abbey-Season-4-Promo (2013)_179383964069/`. It is
re-encoded like the other six.

## How

`tools/arm-reencode/reencode.py`, one job a call, run from a checkout with
kubectl: it copies itself into ARM's container and runs there. It
refuses unless ARM is idle (no HandBrake, no MakeMKV, no unfinished job), the
job is one of the 21 and successful, and its raw copy passed both checks. A
run then:
- gives the job today's `HB_ARGS_DVD` and `HB_ARGS_BD`, which every job here
  holds from before the preset, as ARM reads its job's own copy of the
  configuration, and for a Downton series disc the identity above;
- clears the job's HandBrake tracks and the record's comparison, since
  `handbrake_all` adds a track per title its scan finds and encodes every
  HandBrake track the job has;
- for a DVD, extracts its titles again from its image with ARM's own
  extraction, at today's `MINLENGTH`, into a folder of its own beside
  `titles/`: the rip's `titles/` holds only what that day's `MINLENGTH` kept,
  seven minutes before 2026-12-08 and a minute since, and HandBrake's numbers
  for a DVD's titles follow what was extracted, so the record's are rewritten
  with it. `--check` matches a title to its old transcode by the disc's own
  title number, or a Blu-ray's playlist, for that reason;
- calls ARM's own `handbrake_all` into a scratch folder under `transcode/`,
  then `move_files_post` into a completed folder of its own, beside the old,
  so the skip, the audio edit and the record's `transcode` paths are ARM's
  patched code's. ARM's `move_files_main` won't move onto a file already
  there, so a new folder is what lets the new transcodes land at all.

It runs detached, on CPUs 1 to the last, as ARM's disc wrapper runs a job, and
logs to the job's log with `_reencode` added. What a run changes is saved
first under `/root/logs/reencode/`, which outlives the pod; a run that fails
restores it, and `--restore` does the same for one killed outright, so a
SIGTERM from a roll of ARM's pod leaves the job as it was. `--check` runs the
checks below, and `--finish` deletes the old transcodes, never a file another
successful job's record names, and where the job's identity is unchanged
gives the new folder the old one's name back. For a DVD it then puts the
fresh extraction in `titles/`'s place.

A running disc is looked at within every 50 minutes, Will's ask:
`--watch` waits up to 45 minutes, returning early when the run ends, and
prints `--status`, the run's phase, its titles taken and skipped, and
HandBrake's latest progress. It waits from the checkout in short looks
because a single exec held 45 minutes in the pod was killed partway.

A disc inserted mid-run queues behind it, by ARM's one-transcode limit.
reelbarrow is in dry run (`REELBARROW_DRY_RUN`), so nothing is filed
mid-re-encode; if that changes first, these jobs' manifests need holding back.

Done on a copy of ARM's database in the pod: a snapshot, the preparation and
a restore of jobs 85 and 89 put back their fields, configuration, tracks and
record exactly. Every one of the 21 reads `ready`.

## Order

Run order, by job: 89, 90, 91, 92, 88, 87; 78; 79, 80, 83, 84, 85, 86, 93, 94,
95, 96, 97, 98, 103, 104. Each on Will's mark.

Done and finished, each passing `--check` with the same titles as before:
the six DVDs, jobs 89–92 (2026-12-01) and 88 and 87 (2026-12-02). Both the
series route and the movie route, main feature and `extras/`, came through
ARM's code and `--finish`'s rename as intended.

*A New Era* (job 78) finished 2026-12-03 and was checked in full: the film's
Dolby TrueHD Atmos 7.1 track first and the only default, its AC3 core left
out, Spanish and French 5.1 and both English stereo tracks kept, 20 chapters
as before, the duration to the millisecond, and the film at 2.5 GB against
2.2 GB. Its main feature now keeps its `title_57.mkv` name. Next are the 2019
film and the Downton series discs, from job 79.

**Redone for the one-minute `MINLENGTH` and TheDiscDB's labels.** ARM's
`MINLENGTH` fell from seven minutes to one on 2026-12-08, and its choice of
titles takes TheDiscDB's labels where TheDiscDB knows the disc (*Which short
titles* and *Titles that repeat other titles* in
`docs/automatic-ripping-machine.md`). Will, 2026-12-11: *"we probably need
to re-process all of the re-encodes we already did (except for 79)"*. Job 79
was redone with both on 2026-12-10. *A New Era* (job 78) was redone
2026-12-11, its first attempt killed at 33% by a release that rolled ARM's
pod and restored by the tool. TheDiscDB doesn't know its disc, so every title
of a minute or more was kept: 10 against 3, the film and the two featurettes
as before, plus four short featurettes (111, 113, 115, 116: 142–249 s,
behind-the-scenes and interviews) and three pieces of junk, the multilingual
interview disclaimer (title 1, five seconds of one card repeated to 330) and
two menu loops (54, 55, about a minute each). The six DVDs gain their short
titles only by a fresh extraction, which the tool does from 2026-12-11; their
ISOs hold 1–7-minute titles their rips left out, by MakeMKV's listing at a
minute: job 89 two (77 s, 144 s), 90 one (77 s), 91 one (77 s), 92 six (77 s
to 383 s), 88 one (102 s), 87 seven (65 s to 190 s).

Redone with a fresh extraction and finished, each passing `--check` with every
old title kept: jobs 92, 89, 90, 91 and 88 (2026-12-15). The
77-second title on every Pinky disc is Warner's multilingual copyright
warning, and job 92's others are trailers for other Warner DVDs; job 88's is
a 102-second extra with stereo audio. Job 88's main feature is still the
same cut, disc title 1. Job 87 followed on 2026-12-17: 10 titles against 3,
the documentary still kept whole and its parts skipped, seven short extras
added. That is every DVD.

The Downton series discs, from 2026-12-17, each passing `--check`: job 80
(S1 D1) four episodes, its 207-minute play-all skipped as planned; job 83
(S1 D2) and job 84 (S2 D1) the same titles as before, five and three. Job 83
was the first with its folder chosen after its corrected identity, `tv/Downton
Abbey (2010-2015)_<stage>`; job 80's, chosen before, keeps the old spelling,
`Downton-Abbey`. Job 85 (S2 D2), the first of the seven ARM filed as a movie,
finished 2026-12-22: its four episodes in `tv/` replace the one 221-minute
play-all in `movies/`, their lengths summing to its within a second.

Job 105, *Shrek the Third*, redone in full 2026-12-22: 20 titles against 5,
the film and 15 short extras, of the 18 its ISO held at a minute. One old
extra, disc title 25, is now skipped as played by a kept whole, disc title
28, which plays it and two short titles in turn.

**Jobs 105 on, surveyed 2026-12-17.** Every job from 105 ran under the current
preset; jobs 114 on ran at the one-minute `MINLENGTH`, and each failed one
(112, 114, 115, 117, 118, 119, 122) has a later successful rip of its disc.
Eight lack titles of a minute to seven, by their logs' skips, or for job 105
MakeMKV's listing of its ISO: 105 *Shrek the Third* 18 (a DVD, so all would be
kept), 106–108 Downton S5 3, 3 and 5, 109–111 *Cowboy Bebop* D1–D3 1, 1 and
12, 113 *Into the Spider-Verse* 4. TheDiscDB knows all seven Blu-rays, so
only the titles it labels as extras would be kept. None of the eight is
filed: reelbarrow's run of 2026-12-17 left every job from 1 on, bar those
filed, for review. Jobs 1–75 are left out: Will, 2026-12-17, *"For jobs
1-75, we are just planning on re-ripping - so that we'll get the image files
this time."*

The seven Blu-rays among them take their extras alone, `--extras`: Will,
2026-12-17, *"Let's build the extras only mode."* A full run would encode
their films and episodes again, a Downton S5 disc about seven hours, for a few
titles of 60–92 seconds. Job 105, a DVD, is redone in full instead: its fresh
extraction renumbers its titles, so its new extras would take the names of
the transcodes it keeps, and a full run costs under two hours. Will,
2026-12-21, on the order, ahead of the Downton discs and before filing
reaches them: *"Let job 85 finish, then run job 113 (extras), then 105
(full)"*.

The mode encodes only the titles its rip's `MINLENGTH` passed over, and
keeps every choice the rip made among the rest. Its first form instead
skipped the titles the job already held a transcode of, which assumes ARM
keeps today what it kept then. On job 113 it doesn't: TheDiscDB names the
film with its end credits, title 117, where the rip kept title 1, and that
form would have encoded the 4K film again, into `extras/`. It was stopped at
its first title, 2026-12-22, and undone. Will: *"Please change --extras"*.
Today's choice applies to the short titles alone.

The mode refuses a job whose transcodes another job's record also
names, which stops two: jobs 109 and 110, the first two *Cowboy Bebop* discs,
record the same nine files, as ARM refused job 110's moves onto job 109's
files of the same names. Which disc those nine are, and whether job 110 needs
a full run, is still to establish.

Encoding speed, measured under the current preset on CPUs 1–5: a DVD episode
about 35 fps, about 0.9 minutes of encoding a minute of video; a DVD film
about 46 fps, about 0.5; a 1080p Blu-ray 8–9 fps, about 2.75 (Downton S5's
episodes, jobs 106 and 107). *A New Era*'s film, cropped to 1920×804, ran at
11 fps: 4 h 24 min for its 125 minutes, and 5 h 21 min for the disc. At
2.75, the remaining 14 Blu-rays are about five and a half days of encoding,
less what the corrected skip leaves out.

## Checking each disc

`--check` does each of these, and prints the job log's `Skipping` lines:
- The HandBrake log's `json job:` for each title: quality 24 (DVD) or 26
  (Blu-ray), tune `psnr`, the preset's options, and the audio the edit chose
  with its bitrates.
- `ffprobe` on each new transcode: Opus throughout, each track's channels at
  the edit's bitrate for them, the first track the lossless track's layout
  and the only default, no core chosen beside its lossless track, the
  duration within a second of the old transcode's for the same title.
- The title count against the old: the same, except where the corrected type
  or the skip changes it.
- The record's `titles[].transcode` paths name the new files, and no file in
  the new folder goes unrecorded.

Run against job 105's transcodes, the first under the current preset, it
passes every title; against job 104's, under the old preset, it reports
quality 30, tune `vq`, and the audio left to the preset.

## Done when

Every title kept from the 21 discs has a transcode made under the current
preset, checked as above, in `completed/` where the old one was or where the
corrected type puts it, and its record names it. The old transcodes are gone or
kept as Will decided. Then this spec is deleted and logged.
