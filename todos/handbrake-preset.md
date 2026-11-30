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

## Proposed changes, most effect first

**1. Audio** is decided and in the branch (*Decided*). What is left of it is
confirming it on a disc ripped after deploying (*Done when*).

**2. Video: HandBrake's own SVT-AV1 tuning.** HandBrake 1.11.2's built-in AV1
presets add
`enable-variance-boost=1:enable-qm=1:ac-bias=1:tf-strength=1:qp-scale-compress-strength=1:sharpness=1:keyint=10s`
with tune `psnr`; this preset has `lp=3` and, after import, tune `vq`
(*Video encoder* in the doc). **Measured** on nine kinds of source (*video
test encodes* in the evidence): at the same VMAF its files are 17–23% smaller
on animation and the clean film DVD, about the same on four, and 7–20% larger
on the grainy DVD, the TV DVD and the dark Blu-ray. At CRF 30 it is 1–90%
larger, the dark Blu-ray most, and encodes 28% slower. Its `vq`-tune form
costs far more for nothing, and is out. What VMAF can't say is whether
variance boost's work in dark and flat areas, which is what it is for, is
visible: *The Batman*'s clips in `captures/video-test/viewing/` (`2-tuning--`)
are for that. **For Will:** keep the current tuning, or take HandBrake's at
CRF 30, or at CRF 32–34 to hold sizes.

**3. Video: quality by source.** CRF 30 is near the lower-quality end of
HandBrake's SVT-AV1 range for DVDs (RF 22–32) and mid-range for 1080p (25–35);
*Downton Abbey*'s 1080p picture came out at 0.81 Mb/s. `HB_PRESET_DVD` and
`HB_PRESET_BD` can name different presets, so a DVD preset at a lower CRF costs
one more preset in the ConfigMap. **Measured:** from CRF 30 to 26 a DVD's video
grows 32–45% (film DVD 333 to 489 MB an hour) for about +1 VMAF; a Blu-ray's
22–27% for about +0.5. A 2 h DVD at CRF 26 is about 1 GB of video. The
`3-crf--` clips are for watching each pair on the largest screen they'll be
seen on. **For Will:** keep 30 for both, or a DVD preset at 26 or 28.

**4. Video: film grain synthesis.** `film-grain=8` suits live action with
normal grain (SVT-AV1's advice) and shrinks grainy films most, but would put
grain on animation, which gets 4. One preset can't tell them apart.
**Measured:** it saves next to nothing here. `film-grain=8` alone, as SVT-AV1
4.1 defaults its denoising off, changes no source's size by more than 2%; with
`film-grain-denoise=1` the grainy DVD (*Pale Rider*) saves 2% and the animated
Blu-ray 11%, and encoding is 3.9 times slower. DVDs' grain is mostly lost to
MPEG-2 already. **Proposed: leave it off.** The `4-grain--` clips are there if
you want to see it.

**5. Frame rate: hard-telecined DVDs.** Job 34's transcode is 29.97 fps
with decombed frames where the source has a pulldown pattern (*Frame rate and
interlacing* in the doc). Turning `PictureDetelecine` on helps such discs and
can harm truly interlaced ones (concert and TV discs). **Measured:** on job 34
it removes the duplicate fifth of the frames (1,816 to 1,485, 23% smaller) but
leaves 158 frames combed against 23 now, the pattern not being clean. On the
concert DVD, true 60-field video, it drops one frame in five, which judders.
On soft-telecined DVDs it does nothing. **Proposed: leave it off**, as
HandBrake's own presets do; the `5-detelecine--` clips show both discs.

**6. The preset file itself.**

- **Done in the branch:** re-exported from HandBrake 1.11.2 as format 72, the
  unused manual crop values zeroed. The job HandBrake builds from it is
  identical to the old file's.

**Not proposed:** the clean-up filters, crop, pixel aspect, container,
chapters, subtitles and `lp=3` are as good practice has them (the doc says why
for each).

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

The changes Will chooses are in the ConfigMap, ARM has restarted, and a disc
ripped after shows them in its transcode, measured with ffprobe on the share:
for the audio, a Blu-ray with a TrueHD or DTS-HD track whose transcode's first
track is that track's 7.1 or 5.1, no core beside it, and every stereo track at
192 kb/s. `docs/handbrake-preset.md` is updated to match and this spec deleted.
