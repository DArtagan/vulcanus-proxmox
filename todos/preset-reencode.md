# Preset re-encode: bring jobs 76–104 to the current preset

## Opening prompt

> Re-encode the 21 discs ripped between the raw-copy overhaul and the current
> HandBrake preset, from their raw copies, so their transcodes get the preset's
> tuning, CRF and audio. Read this spec, then `docs/handbrake-preset.md` and
> *Rip and Transcode Pipeline* in `docs/automatic-ripping-machine.md`. Settle
> the open questions with Will before encoding anything.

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

## How

Not decided; settle it with Will first. Each title is to be encoded as ARM
would encode it today:
- its HandBrake command built by ARM's own `build_handbrake_command`, with
  the preset, `HB_ARGS_DVD` or `HB_ARGS_BD`, and the audio edit's
  per-title arguments;
- the titles chosen by the duplicate-titles skip, with the disc's type set
  right.

The options:

1. **Through ARM, one job a disc.** Correct each misfiled job's title and type
   in ARM's UI (`/updatetitle`, `updatetitle` in `arm/ui/jobs/jobs.py`, which
   sets `video_type_manual`), then run
   ARM's transcode stage for that job from its raw copy, so the skip, the
   record's `transcode` paths and the move into `completed/` all happen as
   on a new rip. ARM has no entry point that transcodes a finished job; one
   would be written, as a script in the pod calling `handbrake_all` with the
   job's record, or as an edit like the others.
2. **A script beside ARM.** In ARM's pod, for each title the record keeps
   (`titles[].transcode` not null, after the skip is recomputed), run the
   command `build_handbrake_command` gives, to a scratch folder, then replace
   each old transcode in place. Simpler, but the record's paths and the skip
   are this script's to keep right, not ARM's.

Either way:
- **One encode at a time, while ARM is idle**, on CPUs 1–5, as ARM runs them.
  A disc inserted mid-run would queue behind it; pause between discs if a rip
  is wanted.
- **Write to a scratch folder and swap in only a complete transcode.** An
  interrupted encode must not leave a partial file where a whole one was.
- **The old transcode goes when its replacement is checked** (below). No
  folder is deleted until then.
- **reelbarrow must not file a job mid-re-encode.** It is in dry run
  (`REELBARROW_DRY_RUN`), so nothing is filed today; if that changes first, the
  manifests of these jobs need holding back.

## Order

DVDs first, Pinky D1–D4 then Robin Hood, about 9 hours: they check the method
on short encodes and on the series and movie routes both. Then one Blu-ray,
*A New Era* (job 78), checked in full before the rest. Then the Downton
series discs in order, about 5 days of encoding for all 15 Blu-rays at the
10 fps a 1080p title runs under the preset, less what the corrected skip
leaves out.

## Checking each disc

- The HandBrake log's `json job:` for each title: quality 24 (DVD) or 26
  (Blu-ray), tune `psnr`, HandBrake's options, and the audio the edit chose.
- `ffprobe` on each new transcode: the first audio track the lossless track's
  layout and the default, no core beside it, stereo at 192 kb/s, the duration
  within a second of the old transcode's for the same title.
- The title count against the old: the same, except where the corrected type
  or the skip changes it, which the job log's `Skipping` lines say.
- The record's `titles[].transcode` paths name the new files.

## Open questions

- **Which way, 1 or 2**, and whether job 80's play-all and the misfiled discs'
  play-alls are dropped (option 1 drops them; option 2 only if its skip is
  recomputed).
- **The misfiled discs' identity**: series *Downton Abbey* with which season
  and disc, which ARM's UI can set; reelbarrow's episode matching is what
  files them by episode.
- **What happens to the old transcodes**: deleted once replaced, or kept
  until Will has watched some of the new ones.

## Done when

Every title kept from the 21 discs has a transcode made under the current
preset, checked as above, in `completed/` where the old one was or where the
corrected type puts it, and its record names it. The old transcodes are gone or
kept as Will decided. Then this spec is deleted and logged.
