# HandBrake preset: changes worth making

## Opening prompt

> Review ARM's HandBrake preset against the changes this spec proposes, and make
> the ones Will chooses. Read `todos/handbrake-preset.md`, then
> `docs/handbrake-preset.md`, which explains every setting as it stands, and
> *Encoding* in `docs/automatic-ripping-machine.md`. Test each change by
> transcoding part of a raw copy before it is deployed.

## Why

Will built the preset as *"the best I was able to put together at the time"*
and asked for a full review of it (2026-11-16). `docs/handbrake-preset.md` is
that review: every setting, grouped by purpose, with the accepted practice and
where this preset departs. This spec holds what the review suggests changing.
None of it is decided. The measurements are in
[handbrake-preset.evidence.md](handbrake-preset.evidence.md).

Every disc's raw copy is kept beside its film (reelbarrow's design), so any
change can be applied to titles already transcoded.

## The changes

All six are decided and in the branch (*Decided*); what is left is confirming
them on discs ripped after deploying (*Done when*). The measurements are in the
evidence's *video test encodes*, and the clips Will watched in this checkout's
`captures/video-test/viewing/`.

1. **Audio**: every track once, as Opus in its own layout, from each Blu-ray
   lossless track rather than its core.
2. **Video: HandBrake's own SVT-AV1 tuning**, tune `psnr` with
   `enable-variance-boost=1:enable-qm=1:ac-bias=1:tf-strength=1:qp-scale-compress-strength=1:sharpness=1:keyint=10s`.
3. **Video: CRF 24 for DVDs, 26 for Blu-rays**, from 30 for both.
4. **Film grain synthesis stays off.** It saved 0–2% on the DVDs (11% on the
   animated Blu-ray) at 3.9 times the encoding time, and looked the same.
5. **Detelecine stays off.** On job 34 it removed the duplicate frames but left
   seven times as many combed; on the interlaced concert DVD it dropped one
   frame in five. Neither difference was visible.
6. **The preset file**, re-exported from HandBrake 1.11.2 as format 72, the
   unused manual crop values zeroed. The job HandBrake builds from it was
   identical to the old file's.

**Not changed:** the clean-up filters, crop, pixel aspect, container,
chapters, subtitles, preset 4 and `lp=3` are as good practice has them (the doc
says why for each).

## Decided

- **AV1 and Opus stay** (2026-11-29). Will: *"For the sake of open
  standards, I prefer AV1 (and Opus) over HEVC."* Of the clients that played
  video in the last year, the iPhone plays both directly; the Capsule II
  projector and the browsers play neither, so Plex re-encodes for them. That
  costs about one of worker-0's eight cores per 1080p stream, against a node
  that averages 7% busy, so nothing in the preset is tuned for it. If the
  Capsule II stutters, the remedies are on Plex's side (a CPU request for its
  pod, or Optimized Versions), not the library's codec.
- **Audio** (2026-11-29 and 30), as `docs/handbrake-preset.md`'s *Audio* now
  describes it, in the branch:
  - **No stereo downmix.** Will: *"That seems to put the nail in the stereo
    downmix's coffin. I agree with your assessment - let's stop doing it."*
    Players and Plex downmix as well as HandBrake does, and every client seen
    here can.
  - **Every track kept, dubs and commentaries included.** Will: *"we cannot
    drop dubs and commentaries."* So selection stays `all`, which with
    HandBrake 1.11 keeps a Blu-ray lossless track's lossy core as a track of
    its own, first.
  - **Opus, not lossless.** Will: *"Opus 7.1 over a lossless copy is
    acceptable."* Each track in its own layout up to 7.1; the raw copy keeps the
    originals.
  - **The cores are dropped by an edit to ARM**, not by a patched HandBrake.
    Will: *"I don't know how quickly this will be handled - therefore let's
    pursue option A for this project: the ARM patch."* A HandBrake fix is
    drafted for upstream (below), and the edit's core-dropping can go once
    ARM's image ships one.
  - **Bitrates: 96 mono, 192 stereo, 320 for 5.1, 384 for 7.1.** The family
    are audiophiles with good speaker systems. Every stereo track gets 192.
    Will: *"we can't know whether it's a director's commentary or a
    high-quality language dub. And for a foreign film, that might make quite
    the difference."* It adds 29 MB an hour per stereo track over 128. Mono
    gets stereo's rate a channel, raised from 64 (Will, 2026-11-30: *"yes
    please, make the change to raise mono's bit rate"*); the mono tracks here
    are old films' dubs and secondary tracks.
- **Video** (2026-11-30), after Will watched the clips:
  - **HandBrake's own SVT-AV1 tuning.** Will: *"Let's use Handbrake's
    tuning."* On *Field of Dreams* at CRF 30, SVT-AV1's defaults were
    *"almost unwatchably bad"* in playback, though stills of the same frames
    looked alike: VMAF's frame-to-frame swing was 1.5 times the tuning's.
  - **CRF 24 for DVDs.** Will: *"24 was better than 26. 22 is better yet.
    22->20 is possible to notice, but effectively not worth while. Field of
    Dreams is the extreme case though, and returns would be much less
    pronounced between 24->22 for other films."* Then: *"DVD: CRF 24"*. About
    1.6 GB for a typical two-hour DVD, from 1.3 GB: video 1.1 GB (0.85–1.45 by
    kind of film), audio 0.5 GB.
  - **CRF 26 for Blu-rays.** Will: *"Let's do 26 for blu-ray."* Video about
    1.6 GB for a two-hour Blu-ray (1.5–2.1), from 1.0 GB. Its audio is set by
    its track count: about 0.8 GB for *Dredd*'s three, 1.3 GB for *A New
    Era*'s five, so 2.5–3 GB in all. Reconsidered against 30, which looked
    nearly the same: 26 costs no encoding time (the tuning's slowdown is the
    same at either) and about 0.2 GB more video a film, about 10 GB across the
    48 Blu-ray discs in `raw/`, for +0.3 VMAF. Will: *"Great, given those very
    mild costs now in context: 26 is fine."*
  - **One preset.** It carries the Blu-ray CRF, and `HB_ARGS_DVD` passes
    `--quality 24`, which HandBrakeCLI applies over the preset: checked in
    ARM's argument order, the job reads quality 24 for a DVD and 26 for a
    Blu-ray, the tuning in both.
  - **Film grain off.** Will: *"Great, keeping film grain off."*
  - **Detelecine off.** Will: *"Okay, we'll leave it off - per the
    default."*
  - **Preset 4 stays.** Encoding is SVT-AV1 preset 4, *HQ*'s. HandBrake's
    tuning makes a Blu-ray about a quarter slower to encode, a DVD a fifth;
    the lower CRFs add nothing to that.
- **Community recommendations beyond HandBrake's tuning** (2026-11-30), each
  measured on top of the decided settings (*video test encodes* in the
  evidence):
  - **No luminance QP bias.** Its gain was what a lower CRF gives at the same
    size, dark frames included.
  - **No tiles.** Will: *"tile-columns: let's leave out."* They made software
    decoding 22% faster on four cores and no faster on one or two, and no
    client here decodes AV1 in software.
  - **`qm-min` left at SVT-AV1's 8.** At 4, files were 0.4–7.1% smaller at
    the same VMAF, with encoding and decoding unchanged; the cost, if any, is
    in fine texture, which VMAF doesn't see. Will: *"Let's leave it out for
    now."* Worth a look at frames from the grainy DVD and the animated Blu-ray
    before taking it up.
- **A review of the preset whenever ARM's image brings a new HandBrake**
  (2026-11-30). Will: *"Yes, write the procedure and version tripwire into
  this PR."* The preset records the HandBrake it was reviewed against
  (`ReviewedWithHandBrake`), and `arm-handbrake-version.py` says at container
  start, in `arm.log` and by Pushover, when the image's differs; the procedure
  is `docs/handbrake-preset.md`'s. On how to test a change, Will: *"the
  original movies are also likely to move in the library. So in this very
  particular case, specifying what makes for a good test is more important
  than capturing the mechanisms of that test."* So the doc says what a good
  test covers, by kind of source, and no test harness is kept.

## Open questions

- **Whether an AV1 play on the Capsule II is smooth.** None has happened in the
  logs; the first one, watched in Plex's dashboard, confirms the cost measured.
- **The upstream report.** The issue and the change that fixes it, built and
  tested on two discs, are drafted in this checkout's
  `captures/upstream/handbrake-issue.md` for Will to post. Once a fixed HandBrake
  is in ARM's image, the edit to ARM stops needing to drop cores, and keeps
  only the bitrates.
- **Ten raw copies are missing stream files** (*2026-11-30: the raw copies'
  scans* in the evidence): ARM's checks would have failed them, but they
  predate the checks or come from failed jobs, and whether to re-rip each is
  not this spec's.

## How to test a change

Transcode two minutes of a raw copy in ARM's pod while ARM is idle, writing to
the container's `/tmp` rather than the share, with the candidate preset
imported from a file copied there:

```bash
HandBrakeCLI -i <raw MKV or BDMV folder> -o /tmp/test.mkv \
  --preset-import-file /tmp/candidate.json --preset <name> \
  --subtitle-default=none --start-at seconds:600 --stop-at seconds:120
```

Compare against the same two minutes under the current preset: size per
stream (`ffprobe -show_entries packet=stream_index,size`), frame rate, the
audio tracks and names, and the picture by eye, ideally on the TV the library
is watched on. Then `kubectl cp` the clips off to watch them.

## Done when

The changes Will chooses are in the ConfigMap, ARM has restarted, and discs
ripped after show them in their transcodes, measured with ffprobe on the share
and in the job's HandBrake log (`json job:`): a DVD encoded at quality 24 and a
Blu-ray at 26, both with tune `psnr` and HandBrake's options; and for the
audio, a Blu-ray with a TrueHD or DTS-HD track whose transcode's first track
is that track's 7.1 or 5.1, no core beside it, and every stereo track at
192 kb/s. `docs/handbrake-preset.md` is updated to match and this spec deleted.
