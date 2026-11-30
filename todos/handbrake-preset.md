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

**1. Audio: stop it outweighing the picture.** Audio is 57% of *Downton
Abbey*'s transcode and 70% of *Shrek the Third*'s, against 35% and 29% for
video. Four separate faults add up (*Audio* in the doc):

- A stereo source becomes two stereo tracks, the second at 320 kb/s (job 34:
  178 MB and 299 MB of the same sound). HandBrake has no option to drop a
  duplicate. The ways out are to accept it, or to keep one `AudioList` entry
  and give up either the 5.1 or the separate stereo downmix.
- Every secondary track (other languages, commentaries) is 192 kb/s stereo.
  Xiph puts stereo Opus at transparent by 128 kb/s, and a commentary needs far
  less.
- Every language is kept (`AudioLanguageList` `any`). Keeping English and the
  original language would drop most dubs.
- The −3 dB gain, there to keep a downmix from clipping, also quietens stereo
  sources and every secondary track.

A preset can't vary bitrate by track, beyond first and secondary. The
choices for Will:

- the main track's outputs: 5.1 and a stereo downmix as now, or 5.1 only
  (players and Plex downmix), or a lower stereo bitrate;
- secondary tracks: their bitrate, and which languages to keep;
- the gain: 0 dB with `AudioNormalizeMixLevel` on for downmixes, or −3 dB
  kept.

**2. Video: HandBrake's own SVT-AV1 tuning.** HandBrake 1.11.2's built-in AV1
presets add
`enable-variance-boost=1:enable-qm=1:ac-bias=1:tf-strength=1:qp-scale-compress-strength=1:sharpness=1:keyint=10s`
with tune `psnr`; this preset has `lp=3` and, after import, tune `vq`
(*Video encoder* in the doc). Test on a clip of each kind: a grainy film DVD,
a clean Blu-ray, and animation. Compare size and appearance at the same CRF,
and against the current preset. Variance boost makes files larger at a given
CRF, so the CRF may need moving with it.

**3. Video: quality by source.** CRF 30 is near the lower-quality end of
HandBrake's SVT-AV1 range for DVDs (RF 22–32) and mid-range for 1080p (25–35);
*Downton Abbey*'s 1080p picture came out at 0.81 Mb/s. `HB_PRESET_DVD` and
`HB_PRESET_BD` can name different presets, so a DVD preset at a lower CRF costs
one more preset in the ConfigMap. Settle it by watching test clips on the
largest screen they will be seen on. Disc size matters less than it seems
while audio is most of the file (item 1).

**4. Video: film grain synthesis.** `film-grain=8` suits live action with
normal grain (SVT-AV1's advice) and shrinks grainy films most, but would put
grain on animation, which gets 4. One preset can't tell them apart. Worth a
test on a grainy DVD, and on animation, before deciding whether the gain
justifies the mismatch.

**5. Frame rate: hard-telecined DVDs.** Job 34's transcode is 29.97 fps
with decombed frames where the source has a pulldown pattern (*Frame rate and
interlacing* in the doc). Turning `PictureDetelecine` on helps such discs and
can harm truly interlaced ones (concert and TV discs). Test it on job 34's raw
copy, and on an interlaced TV disc, before choosing.

**6. The preset file itself.**

- Fix `PresetDescription`, which claims TrueHD and DTS-HD MA passthrough that
  doesn't happen.
- Re-export the preset from HandBrake 1.11.2 so the file says what runs: it
  comes out as format version 72 with tune `vq` and the other keys import adds
  written down, and without `MetadataPassthrough` and `VideoQSVDecode`
  (verified 2026-11-16). The unused manual crop values survive the export,
  and would go by hand. Export with `HandBrakeCLI --preset-import-file <file>
  --preset <name> --preset-export <name> --preset-export-file <out>`.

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

## Open questions

- **Whether an AV1 play on the Capsule II is smooth.** None has happened in the
  logs; the first one, watched in Plex's dashboard, confirms the cost measured.
- **7.1 sources.** At least nine Blu-rays here have 7.1 TrueHD or DTS-HD MA,
  which the 5.1 entry downmixes; no DVD does. Whether to keep 7.1 belongs to
  item 1.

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
ripped after shows them in its transcode, measured with ffprobe on the share.
`docs/handbrake-preset.md` is updated to match and this spec deleted.
