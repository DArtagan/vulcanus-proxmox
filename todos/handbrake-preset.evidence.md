# handbrake-preset: evidence

Measurements behind [handbrake-preset.md](handbrake-preset.md) and
`docs/handbrake-preset.md`. All read-only. Captures are in reelbarrow's checkout,
`captures/handbrake-preset/` (gitignored).

## 2026-11-16: what ARM's transcodes hold

Stream sizes, from ffprobe's packet sizes summed per stream, in the reelbarrow
pod over ARM's `completed/` (`stream-sizes.txt`):

| transcode | source | video | audio | subtitles | file |
|---|---|---|---|---|---|
| *Downton Abbey* (2019) | Blu-ray | 738 MB | 1,192 MB in 7 tracks: 6 stereo at ~160 MB, 5.1 at 223 MB | 158 MB, 3 picture tracks | 2,107 MB |
| *Shrek the Third* | DVD | 299 MB | 719 MB in 5 tracks: stereo downmix 131 MB, 5.1 193 MB, three stereo ~131 MB | 7 MB | 1,035 MB |
| job 34, *Monte Carlo or Bust!* | DVD | 1,338 MB | 477 MB: 178 MB and 299 MB, both stereo, from one stereo AC3 track | 0.06 MB | 1,822 MB |

Downton's video is 0.81 Mb/s at 1080p. Job 34's second audio track is 319 kb/s:
the 5.1 entry's bitrate on a stereo mixdown.

Audio tracks and titles (`streams.txt`): Pale Rider's and Shrek's stereo
downmixes are titled *Surround 5.1*; Field of Dreams' source has English, French
and a second English stereo track, and its transcode two English stereo tracks
from the first, then French, then the second English.

Frame rates: job 34's transcode is 29.97 fps; Pale Rider's, Field of Dreams' and
Shrek's are 23.976, from sources whose MPEG-2 is 29.97 with soft pulldown.
`ffmpeg -vf idet` over 60 s at 15 min and 60 min of job 34's raw MKV
(`idet-job34.txt`): repeated fields in 466 and 323 of 1,799 frames (top and
bottom about equal); single-frame detection TFF 1,288 and 1,402, progressive
247 and 253.

## 2026-11-16: what HandBrake runs

HandBrake 1.11.2 (nixpkgs, as ARM's image) with the preset from the ConfigMap,
on an ffmpeg-made MKV; its logged job JSON:

- Video: `svt_av1_10bit`, preset 4, quality 30, **tune `vq`**, options `lp=3`,
  `PasshtruHDRDynamicMetadata` 6 (all). SVT-AV1 reports **v4.1.0**, *"Level of
  Parallelism: 3"*. HandBrake 1.11.2's `contrib/svt-av1/module.defs` fetches
  SVT-AV1 v4.1.0, and ARM's own `/usr/local/bin/HandBrakeCLI` links it
  statically, its source paths in the binary reading `SVT-AV1-v4.1.0/Source/…`;
  Opus is the system `libopus.so.0`.
- Audio, from one mono source track: two outputs, mono 192 kb/s at −3 dB, and
  mono 256 kb/s (the 5.1 entry, capped for mono). The duplicate is the same
  mechanism as job 34's.
- Filters: comb detect, decomb mode 7, frame-rate shaper (VFR), crop and scale.
  No detelecine.

`HandBrakeCLI --preset-import-file preset.json --preset vulcanus-handbrake-preset
--preset-export vulcanus-handbrake-preset --preset-export-file out.json` writes
the preset as HandBrake holds it after import: `VersionMajor` 72, `VideoTune`
`vq`, `MetadataPassthru` true, `VideoPasshtruHDRDynamicMetadata` `all`,
`AudioTrackNamePassthru` true, no `MetadataPassthrough` or `VideoQSVDecode`,
and `PictureTopCrop` still 22.

HandBrake 1.11.2's import upgrades (`libhb/preset.c`): `import_svt_av1_tune_61_0_0`
sets an empty SVT-AV1 tune to `vq`; `import_passthru_preset_settings_57_0_0`
copies `MetadataPassthrough` to `MetadataPassthru`;
`import_dynamic_metadata_preset_settings_60_0_0` sets HDR dynamic metadata to
`all`; `import_track_names_preset_settings_64_0_0` turns on track name passthrough.

`add_audio_for_lang` in `libhb/preset.c` creates one output per `AudioList`
entry for each source track, the first entry only for secondary tracks when
`AudioSecondaryEncoderMode` is set, and skips a source track only when the same
entry already used it; nothing compares outputs with each other.
`sanitize_audio_codec` keeps an explicit encoder, so `AudioCopyMask` only
matters to `copy` entries.

## 2026-11-16: HandBrake's built-in presets (1.11.2)

From `preset/preset_builtin.json`, over all 106: `PictureDetelecine` `off` in
all; `PictureDeinterlaceFilter` `decomb` in 65, `off` in 41; denoise and
deblock `off` in all; `PictureCropMode` 0 (automatic) in 76, 2 (none) in 28;
`VideoFramerateMode` `pfr` in 76.

Their SVT-AV1 presets: tune `psnr`, options
`enable-variance-boost=1:enable-qm=1:ac-bias=1:tf-strength=1:qp-scale-compress-strength=1:sharpness=1:keyint=10s`
(PR #7286, merged 2026-01-24, which also lowered their quality values so files
came out smaller than the x264 presets'). *HQ 2160p60 4K AV1 Surround*: preset
4, quality 30.5; *Super HQ*: preset 3, quality 25; *Matroska/AV1 MKV 2160p60
4K*: preset 4, quality 35. Their audio: AAC or Opus stereo at 160 kb/s, gain 0,
with AC3 passed through in the surround presets.

## 2026-11-29: what Plex's clients play

Read-only, from Plex's database (`metadata_item_views`, `statistics_media`,
`devices`) and the decision lines of its six retained logs (2026-11-18 to
11-27). Each `/transcode/universal/decision` request logs the client's
direct-play profile (`adapting profile with augmentation data`), its codec
lists for each container.

Video plays since 2025-06: 19, on an iPhone (11), an Android projector, a
Nebula Capsule II (5), Firefox (2) and Chrome (1). Since 2026-06, 15 of them on
the iPhone.

| client | direct-play profile | AV1 | Opus |
|---|---|---|---|
| iPhone | MKV: h264, hevc, vp9, av1, mpeg2video and more; aac, ac3, eac3, dca, opus and more | yes | yes |
| Capsule II | MKV: `h264,hevc,vp8,vp9`; `aac,pcm,mp3,ac3,dca,eac3` | no | no |
| browsers | MPEG-TS: h264; aac | no | no |

The Capsule II's plays in the logs were direct plays of H.264 or HEVC files
with AC3 or AAC audio; none was AV1 or Opus. The logs' audio transcodes are all
music, ALAC to stereo Opus at 121 kb/s. Of the library's 37
AV1 items, the plays were in 2024 and early 2025, mostly on a Steam Deck, with
Firefox, an LG webOS TV and the iPhone; the logs from then are gone, so whether
they were transcoded is unknown.

Plex has no hardware transcoding: no `/dev/dri` in its pod, the host's
i7-6800K has no integrated GPU, and its logs show no hardware decoder or
encoder chosen. Its pod has no resource requests or limits.

## 2026-11-29: what a server transcode of AV1 costs

Over 30 days (Prometheus): `piraeus-worker-0`, Plex's node, 8 CPUs, averaged
7% busy, 19% at the 99th percentile. Plex's container peaked at 2.5 cores,
under 0.07 cores 99% of the time, and 1.1 GiB working set; around the Capsule
II's direct plays of 11-26 and 11-27 it stayed under 0.05 cores.

ffmpeg in ARM's pod (same i7-6800K, ARM idle, to the null muxer) over 60 s of
*Downton Abbey*'s 1080p AV1 10-bit transcode, from 900 s:

| work | CPU time | wall time |
|---|---|---|
| dav1d decode only | 8.2 s | 3.7 s |
| decode, x264 `veryfast` 1080p 8 Mb/s, to 8-bit | 66 s | 13.8 s |
| decode, scale to 720p, x264 `veryfast` 4 Mb/s | 51 s | 11.2 s |
| Opus 5.1 to AAC stereo 192 kb/s | 1.2 s | 1.3 s |

So one real-time 1080p AV1-to-H.264 stream costs about 1.1 cores, at 4.4×
real time; the decode is an eighth of it. This is ffmpeg's x264, not Plex's
transcoder, and one film; the first AV1 play on the Capsule II confirms it.

## 2026-11-29: 7.1 sources

ffprobe in ARM's pod over the largest `.m2ts` in each of the 71 Blu-ray raw
copies' `BDMV/STREAM/`, and the largest MKV in each of 80 other raw
directories. 7.1 (8 channels) in 10 Blu-ray copies of 9 discs: TrueHD on
*Downton Abbey: A New Era*, *The Batman*, *The Man from U.N.C.L.E.*; DTS-HD MA
on *The Cabin in the Woods*, *Downton Abbey* (2019), *Dredd*, *Frostbite*,
*Now You See Me* and *X-Men: Days of Future Past* (two copies). No DVD or ISO
source has more than 6 channels. The Blu-ray audio tracks seen: AC3 289, DTS
58, DTS-HD MA 108, TrueHD 12, DTS Express 12, LPCM 6, E-AC3 2. One stream file
per disc is a sample, so this is a floor.

## 2026-11-29: Blu-ray lossless tracks and their cores

HandBrake's scan (1.11.2, in ARM's pod) lists each Blu-ray lossless stream
twice, as its lossy core and as the full stream, from one PID: on *Dredd* track
1 `DTS, 5.1 ch, 1536 kbps` (id `0x711100`) and track 2 `DTS-HD MA, 7.1 ch`
(`0x1100`); on *Downton Abbey: A New Era* track 1 `AC3, 5.1 ch, 448 kbps`
(`0x761100`) and track 2 `Dolby TrueHD + Dolby Atmos, 7.1 ch` (`0x721100`)
(`libhb/bd.c`, `add_audio` called twice for TrueHD and DTS-HD). The 7.1 discs'
main features are all laid out so (`main-feature-audio.txt`): TrueHD + Atmos
on *The Batman*, *The Man from U.N.C.L.E.* and *A New Era*; DTS-HD MA 7.1, none
DTS:X, on the other six.

`best_linked_audio` in `libhb/preset.c` swaps a core for its lossless stream
only when `AudioTrackSelectionBehavior` is not `all`. With `all`, both are
kept, and the core, listed first, becomes the first track and gets every
`AudioList` entry. ARM's job logs for every disc with a lossless stream (19)
show it: *Downton Abbey*'s 5.1 Opus is made from the 1536 kb/s DTS core and
its lossless 7.1 becomes only a −3 dB stereo track; *A New Era*'s 5.1 Opus is
made from the 448 kb/s AC3 core.

Test encodes in ARM's pod (60 s from 600 s of the main feature, to `/tmp`;
`round1.txt`), MB per minute of audio:

| preset | *Dredd* (DTS-HD MA 7.1) | *A New Era* (TrueHD Atmos 7.1) |
|---|---|---|
| current | stereo 1.41 + 5.1 2.16, both from the core; stereo 1.41 from the lossless; 2 more stereo at 1.4 | (not run) |
| one entry, `7point1`, bitrate auto, `all` | 5.1 2.16 from the core; 7.1 2.35 from the lossless; Dolby Surround 2.0 0.67; Spanish 5.1 2.08 | 5.1 2.03 from the core; 7.1 2.13; two 5.1 dubs ~2.05; two stereo ~0.65 |
| the same, `first` | 7.1 2.35 from the lossless, nothing else | |
| lossless passed through (`copy`, `all`) | DTS-HD MA 33.5 | TrueHD + Atmos 27.7 |
| FLAC 24-bit 7.1, `first` | 27.8 | 19.1 |

Automatic bitrate (`AudioBitrate` −1) survives import and gives Opus 96 kb/s
stereo, 320 for 5.1 and 384 for 7.1. A 2.0 Dolby Surround source comes out with
mixdown *Dolby Surround*, its matrix kept. With one entry the first track kept
is the default; the current preset makes its stereo downmix the default. A
stereo DVD (job 34) comes out as one stereo track at 96 kb/s. For comparison,
*Downton Abbey*'s AV1 video is about 6 MB/min.

Upstream: HandBrake commit `3215c7ee9` (2024-04-17, first in 1.8.0), *"Fix
audio selection when behavior is 'All' tracks: Do not follow linked audio
tracks as that will result in the same track being selected multiple times"*,
added the `behavior != 2` condition; `master` still has it. No issue about the
core being kept beside its lossless stream was found (GitHub issue search and
web search, 2026-11-29). A core and its lossless stream share a PID: the scan's
ids are `0x711100`/`0x1100` on *Dredd* and `0x761100`/`0x721100` on *A New
Era*, equal in the low 16 bits.

Linked tracks came in pull request #4384, *Improve Presets audio track
selection logic* (opened 2022-05-28, merged 2024-04-17, so first in 1.8.0).
Its author's reason: *"if you use 'First Track Matching Selected Language', it
currently selects the AC3 or DTS track … This PR allows it to know that TrueHD
is also the 'first' track and selects it … This way, the user gets the best
audio when doing auto-passthru or when transcoding."* `3215c7ee9` was pushed to
`master` 31 minutes after the merge, with no pull request or issue. Within the
PR's own code the `all` path substituted the lossless stream for the core as
`first` does, and `source_audio_track_used` then skipped the lossless stream on
its own turn, so a pair gave one output, from the lossless stream; what the
follow-up fixed is not recorded. HandBrake 1.7.3 had no linking (`bd.c` added
the core and the full stream as plain tracks, `preset.c` has no `linked`), so
`all` has kept both, core first, in every release. In 1.11.2
`AudioTrackSelectionBehavior` is `none`, `first` or `all`
(`hb_preset_job_add_audio`), and the CLI's `--first-audio` and `--all-audio` set
the same; the substitution runs for `first` alone.

Where pairs come from (`libhb/bd.c`, `stream.c`): a Blu-ray TrueHD stream is
added as its AC3 core then the TrueHD, a DTS-HD MA or HRA stream as its DTS
core then the full stream, the core always immediately before; a transport
stream links tracks sharing a PID; MKV and MP4 link declared fallback tracks.
DVDs have none. DTS, AC3, E-AC3, LPCM and DTS Express (no core) are single
tracks.

Opus defaults (`hb_audio_bitrate_get_default`, from HandBrake's Opus support
in `fb78eca4a`, 2016): 96 kb/s per coupled (stereo) stream plus 64 per mono
stream, FFmpeg's own `libopusenc` default (64 per stream plus 32 per coupled
one). Mono 64, stereo 96, 5.1 320 (two pairs, centre, LFE), 7.1 416, rounded
down to 384 by HandBrake's bitrate table (… 320, 384, 448, 512 …). HandBrake
feeds libopus float samples; the lossless streams decode as 24-bit
(`bits_per_raw_sample` 24 on *Dredd*'s DTS-HD MA and *A New Era*'s TrueHD).

The JSON scan carries no stream ids, but the same run's log (stderr) does: per
title, `bd: scanning title N` then one `bd: audio id=0x…, lang=…` line per
entry of HandBrake's audio list, in the list's order (`libhb/bd.c`). A track
HandBrake later drops is logged as `scan: removing audio 0x…` by its full id
(`libhb/scan.c`). On *Dredd*, *A New Era* and *The Batman* (`-t 0 --scan
--min-duration 420`, 12 titles), every title's log entries matched its JSON
`AudioList` one for one, and none was removed.

Naming the source tracks on the command line (`--audio 2,3,4 --aencoder opus
--mixdown 7point1`, the rest from the preset) skips the preset's selection: on
*Dredd* it gives the lossless stream as Opus 7.1 384 kb/s, default, then the
Dolby Surround commentary at 96 and the Spanish 5.1 at 320, and no core. Every
track is then titled *Stereo*, so names would be set too (`--aname`).

HandBrake's downmix (`libhb/audio_resample.c`, `decavcodec.c`): centre and
surrounds at −3 dB, LFE dropped, AC3 and E-AC3 sources' own mix levels used
where the stream carries them, DTS's and TrueHD's not; without
`AudioNormalizeMixLevel` it is not scaled against clipping. Plex's transcoder,
for the music it converted in the logs, ran `aresample` with
`rematrix_maxval=0dB`, a normalised downmix.

## 2026-11-30: the raw copies' scans

Every raw copy under `raw/` with a `BDMV/` or a DVD image, 79, scanned as ARM
scans (`HandBrakeCLI --json -i <raw> -t 0 --scan --min-duration 420`) in ARM's
pod while it was idle; JSON and log kept per copy in ARM's `/tmp/hbscan`, and
checked with `captures/audio-test/check-scans.py`.

- **The log and the JSON agree on every Blu-ray title scanned**, 2,146 in 76
  copies: the log's `bd: audio id=` lines for a title are its JSON
  `AudioList`, one for one, in order, codec and language. The log names E-AC3,
  DTS Express and LPCM *Unknown FFmpeg* or *BD LPCM* before decoding; only the
  count and order are compared for those.
- **1,837 linked pairs**, every lossless track (`Codec` DTS-HD `0x40000` or
  TrueHD `0x2000000`) directly after a core sharing its id's low 16 bits, in
  its language. No other track shares an id's low bits with another.
- **Two titles whose lossless track reads as lossy:** *Now You See Me*'s title
  1 and *X-Men: First Class*'s title 187, DTS-HD as *"DTS-HD DTS, 5.1 ch,
  1536 kbps"* (HandBrake issue #5948 is the same on *Alien*'s UHD). They are
  still `Codec` DTS-HD after a linked core, so the rule is the codec and the
  id, not the bitrate of 1 the other lossless tracks report.
- **No `scan: removing audio` in any log**, the one case that would put the log
  and the JSON out of step.
- **Ten copies are missing stream files** their clip info lists, and HandBrake
  logs *error opening file BDMV/STREAM/<clip>.m2ts* for those it reads; three
  more (*Downton Abbey* S6 D1 `_179416168414`, *Dune*, *The Polar Express*)
  give no titles at all. Clips without a stream, of the clips listed:
  `Downton Abbey_179416168414` 21 of 31, `The-Polar-Express` 21 of 27,
  `Scott Vs World R_170830686107` 129 of 157, `X-Men Days Of Future Past` 81 of
  112, `Despicable Me` 8 of 887, `Alien3 Ww` 7 of 116, `X-Men - Days Of Future
  Past` 6 of 537, `Mummy 3Tode` 5 of 62, `Edge Of Tomorrow` 2 of 49, `Now You
  See Me` 2 of 111, `Aliens Ww` 1 of 119, `Downton Abbey_179416290776` 1 of
  31, `Dune` 1 of 16. Of these, only the two Downton S6 D1 copies have
  manifests (jobs 101 and 102), both `failed` with checks `not_run`; the rest
  are 2024's, before the record.

The patched command, run in ARM's pod against the raw copies with the
one-entry preset (`captures/audio-test/e2e.txt`), 30 s from 600 s to `/tmp`:

| title | `--audio` | out |
|---|---|---|
| *Dredd* 48 | 2,3,4 | Opus 7.1 384 from DTS-HD MA (default); Dolby Surround 192; Spanish 5.1 320 |
| *A New Era* 57 | 2–6 | Opus 7.1 384 from TrueHD (default); two 5.1 dubs 320; two stereo 192 |
| *Cabin in the Woods* 23 | 2,3 | Opus 7.1 384 from DTS-HD MA; DTS Express commentary 192 |
| *Pinky and the Brain* DVD title 1 | 1,2 | 5.1 320; Dolby Surround 192 |

*Now You See Me*'s title 1 gave the right command and failed to encode on its
missing `00824.m2ts`.

## 2026-11-30: video test encodes

Nine 60 s cuts, stream-copied from raw copies (`captures/video-test/src/`):
*Field of Dreams* (film DVD), *Pale Rider* (grainy film DVD), *Shrek the
Third* (animated DVD), *Sylvester and Tweety* (TV DVD), job 34 *Monte Carlo or
Bust!* (hard-telecined DVD), *Meat Loaf: Three Bats Live* (interlaced concert
DVD), *Downton Abbey* 2019 (clean Blu-ray), *The Batman* (dark Blu-ray), *Howl's
Moving Castle* (animated Blu-ray). Each encoded with HandBrakeCLI 1.11.2 and
SVT-AV1 4.1.0 (nixpkgs, as ARM's image) on this workstation, the branch's preset
with one change at a time, audio off. Scored with libvmaf (FFmpeg 9.0.2, VMAF
model 0.6.1) against the source cropped, deinterlaced (bwdif) and resampled to
the output's frame rate as the encode was. `captures/video-test/run.py`; results
in `matrix.jsonl`, `matrix2.jsonl`, `detelecine.jsonl`, `grain-tuned.jsonl`.

MB an hour of video, then mean VMAF / 5th-percentile frame VMAF:

| source | CRF 24 | 26 | 28 | **30 (now)** | 32 | HB tuning, CRF 30 | tuning 32 | tuning 34 |
|---|---|---|---|---|---|---|---|---|
| film DVD | 631 95.9/91.7 | 489 95.3/91.2 | 398 94.8/90.7 | **333 94.3/90.2** | 270 93.8/89.7 | 329 94.9/91.1 | 263 94.3/90.6 | 221 93.8/90.3 |
| grainy DVD | 908 98.8/94.9 | 735 98.3/94.1 | 613 97.8/93.1 | **521 97.3/92.3** | 427 96.5/91.5 | 592 97.5/92.8 | 483 96.8/91.8 | 409 96.0/90.8 |
| animated DVD | 367 95.0/93.1 | 317 94.5/92.3 | 282 94.0/91.6 | **254 93.5/91.0** | 222 92.8/89.9 | 268 94.6/92.5 | 238 94.0/91.7 | 215 93.5/90.8 |
| TV DVD | 514 96.4/93.5 | 405 95.9/92.8 | 338 95.6/92.2 | **292 95.2/91.6** | 246 94.8/90.9 | 428 95.8/93.0 | 357 95.4/92.2 | 304 95.1/91.6 |
| telecined DVD | 1321 95.2/89.6 | 1053 94.7/88.9 | 866 94.2/88.1 | **726 93.8/87.4** | 577 93.1/86.4 | 752 93.9/87.8 | 592 93.3/86.8 | 486 92.7/86.0 |
| concert DVD | 691 94.5/89.6 | 566 94.0/89.2 | 480 93.6/88.8 | **416 93.1/88.3** | 347 92.5/87.6 | 526 93.8/89.0 | 451 93.3/88.5 | 396 92.8/88.1 |
| clean BD | 233 96.9/95.0 | 204 96.6/94.8 | 183 96.4/94.3 | **167 96.1/93.9** | 147 95.7/93.3 | 236 97.0/95.1 | 215 96.8/94.9 | 200 96.6/94.5 |
| dark BD | 169 91.2/86.6 | 146 90.8/86.2 | 129 90.5/85.7 | **118 90.2/85.2** | 103 89.8/84.7 | 214 91.3/86.5 | 197 91.1/86.3 | 184 90.9/86.0 |
| animated BD | 715 93.6/89.3 | 606 93.2/88.8 | 534 93.0/88.3 | **479 92.7/87.8** | 414 92.3/87.2 | 590 93.7/89.9 | 520 93.5/89.6 | 469 93.2/89.3 |

"HB tuning" is HandBrake 1.11.2's built-in AV1 presets' tune `psnr` and
`enable-variance-boost=1:enable-qm=1:ac-bias=1:tf-strength=1:qp-scale-compress-strength=1:sharpness=1:keyint=10s`,
with `lp=3`. The same options under tune `vq` made files 25–190% larger than
under `psnr` for about the same score, and are not a candidate. At equal mean
VMAF, read off each source's two size/score curves, the tuning's files are
smaller on the animated Blu-ray (−23%), the film DVD (−20%) and the animated
DVD (−17%), about the same on the telecined, concert and clean Blu-ray sources
(−2 to +1%), and larger on the grainy DVD (+7%), the TV DVD (+12%) and the dark
Blu-ray (+20%). Under it, no 2 s stretch of the four sources compared frame by
frame scored more than 0.4 below the current preset's.

VMAF 0.6.1 is trained for 1080p viewing at three picture heights; its
scores for upscaled DVD resolution, and for grain, are a guide rather than a
verdict, and synthesised grain scores low by construction, as it is not the
source's grain.

Film grain, at CRF 30: `film-grain=8` with `film-grain-denoise=0` (SVT-AV1
4.1's default, which adds grain on top of the source and removes none) changed
no source's size by more than 2%. With `film-grain-denoise=1`:

| source | none | grain 4 + denoise | grain 8 + denoise |
|---|---|---|---|
| grainy DVD | 521 97.3 | 523 97.2 | 511 97.1 |
| film DVD | 333 94.3 | 335 94.2 | 328 94.0 |
| animated DVD | 254 93.5 | 252 93.2 | 239 92.6 |
| animated BD | 479 92.7 | 470 92.6 | 425 92.6 |
| dark BD | 118 90.2 | 121 89.7 | 122 89.1 |

The grainy DVD saved 2%. Single encodes of the clean Blu-ray cut on five CPUs
here: 65.8 fps now, 47.6 fps with HandBrake's tuning (−28%), 17.0 fps with
grain 8 and denoise (−74%).

Detelecine, from HandBrake's logs and FFmpeg's `idet` and `mpdecimate` over the
outputs:

| source | now | `--detelecine` |
|---|---|---|
| telecined DVD (job 34) | 29.97 fps, 1,816 frames, 726 MB/h | 29.97 fps (VFR), 1,485 frames, 557 MB/h; `idet` finds 158 of them still interlaced against 23 now |
| concert DVD | 29.97 fps, 1,814 frames, 108 near-duplicates | 1,446 frames, one in five dropped from true 60-field video |
| TV and film DVDs | unchanged frames | unchanged: soft telecine is undone without it |

Detelecine's VMAF is not comparable (34–61), as its frames no longer line up
with the reference's.

HandBrake's tuning at lower CRFs (`matrix3.jsonl`), MB an hour, VMAF, and the
mean frame-to-frame change in VMAF, which a still frame can't show and playback
does:

| source | CRF 20 | 22 | 24 | 26 | 28 | 30 | 32 |
|---|---|---|---|---|---|---|---|
| film DVD | 841 97.0 0.78 | 720 96.7 0.80 | 621 96.3 0.82 | 486 95.8 0.85 | 395 95.3 0.87 | 329 94.9 0.88 | 263 94.3 0.92 |
| grainy DVD | 1275 99.2 0.28 | 1145 99.0 0.33 | 1015 98.8 0.39 | 835 98.5 0.56 | 697 98.0 0.71 | 592 97.5 0.86 | 483 96.8 1.13 |
| animated DVD | 432 96.2 0.50 | 397 96.0 0.50 | 368 95.8 0.50 | 327 95.4 0.53 | 294 95.0 0.57 | 268 94.6 0.61 | 238 94.0 0.71 |
| TV DVD | 947 97.2 0.76 | 823 97.0 0.80 | 718 96.8 0.84 | 592 96.5 0.95 | 500 96.1 1.03 | 428 95.8 1.08 | 357 95.4 1.22 |
| telecined DVD | 1729 95.8 2.54 | 1534 95.6 2.58 | 1368 95.3 2.66 | 1098 94.8 2.76 | 899 94.4 2.88 | 752 93.9 2.95 | 592 93.3 3.05 |
| concert DVD | 972 95.2 2.57 | 873 95.0 2.58 | 790 94.8 2.58 | 676 94.5 2.59 | 592 94.2 2.58 | 526 93.8 2.57 | 451 93.3 2.58 |
| clean BD | 350 97.7 0.33 | 321 97.6 0.33 | 298 97.5 0.33 | 271 97.3 0.35 | 251 97.2 0.36 | 236 97.0 0.37 | 215 96.8 0.41 |
| dark BD | 340 92.1 0.63 | 301 91.9 0.64 | 273 91.8 0.65 | 245 91.6 0.65 | 228 91.4 0.67 | 214 91.3 0.68 | 197 91.1 0.69 |
| animated BD | 1048 94.6 0.61 | 930 94.4 0.63 | 840 94.3 0.63 | 721 94.1 0.65 | 648 93.9 0.67 | 590 93.7 0.67 | 520 93.5 0.70 |

At CRF 30, SVT-AV1's defaults swung 1.34 on the film DVD and 1.48 on the grainy
one, against the tuning's 0.88 and 0.86 at about the same size.

Whole films, for sizes: ARM's feature transcodes over an hour in `completed/`,
one copy a film (`library-rates.tsv`), 28 DVDs at a median 292 MB an hour of
video and 346 of audio, 10 Blu-ray titles at 505 and 305. Scaled by the test
sources' size ratios, a typical two-hour DVD's video goes from 0.58 GB to
1.10 GB at CRF 24 (0.84–1.43 by kind), a Blu-ray's from 1.01 GB to 1.64 GB at
CRF 26 (1.52–2.10). Audio under the new rules, from the raw copies' tracks: a
DVD's median 0.52 GB for two hours, from 0.69.

Single encodes on five CPUs here, before and after HandBrake's tuning and the
new CRF: the film DVD cut 185 to 148 fps (−20%), the clean Blu-ray cut 65 to
50 fps (−24%). Peak memory on the Blu-ray was 2.05 GiB either way.

Community recommendations, each on top of the decided settings (HandBrake's
tuning, CRF 24 on the DVDs, 26 on the Blu-rays; `matrix4.jsonl`), from the
*Codec Wiki*'s SVT-AV1 v3.0 parameter study (av1.wiki, *Deep Dive into
SVT-AV1's Evolution (Part 2)*, 2025-07-02) and the JET encoding guide's
SVT-AV1 page. Size against the decided encode, VMAF difference:

| source | `luminance-qp-bias=25` | `qm-min=4` | `tile-columns=1` |
|---|---|---|---|
| film DVD | +20.0%, +0.41 | −3.9%, +0.02 | +0.3%, 0.00 |
| grainy DVD | +14.1%, +0.22 | −3.3%, 0.00 | +0.2%, −0.01 |
| animated DVD | +8.2%, +0.26 | −3.5%, −0.06 | +0.3%, −0.02 |
| TV DVD | +15.5%, +0.26 | −7.1%, +0.01 | +0.6%, −0.01 |
| telecined DVD | +13.2%, +0.29 | −4.5%, 0.00 | +0.2%, 0.00 |
| concert DVD | +12.9%, +0.23 | −2.4%, −0.01 | +0.5%, 0.00 |
| clean BD | +9.6%, +0.16 | −1.5%, −0.02 | +0.4%, −0.01 |
| dark BD | +14.3%, +0.22 | −0.4%, −0.01 | +1.2%, −0.01 |
| animated BD | +13.2%, +0.20 | −2.6%, −0.01 | +0.3%, 0.00 |

Luma bias's gain is exactly what a lower CRF gives at the same size, on every
source to within 0.03 VMAF, on dark frames too. `qm-min=4` saves 0.4–7.1% at
the same score. Tiles cost 0.2–1.2% in size; decoding the animated Blu-ray
cut with dav1d (FFmpeg 9.0.2) on four cores took 1.46 s against 1.87 s
without (−22%, three runs each within 2%), and on one or two threads the same
within 3%.

`qm-min`, from SVT-AV1 4.1.0's source: with `enable-qm`, each frame's
quantisation matrix level is `first + qindex * (last + 1 - first) / 256`
(`aom_get_qmlevel`, `Source/Lib/Codec/md_config_process.c`), level 15 flat, and
CRF *n* is qindex 4*n* (`quantizer_to_qindex`, `md_process.c`). At CRF 24 and 26
(qindex 96 and 104) the main frames get level 11 with `qm-min` 8, level 8 with
4; the most compressed frames 13 and 11–12. SVT-AV1's tunes *IQ* and *MS-SSIM*
set `qm-min` 4 themselves (`enc_handle.c`). On the clean Blu-ray cut, five
CPUs: encoding 49.6 and 50.0 fps at 8, 49.6 and 49.5 at 4; decoding with dav1d
on one thread 2,145/2,133/2,116 ms against 2,144/2,138/2,122 ms.

Re-exported from HandBrake 1.11.2 (`--preset-export`), the preset is format 72
with the keys import adds written down, and `MetadataPassthrough` and
`VideoQSVDecode` gone. The job HandBrake builds from it, with the unused manual
crop values set to 0, is identical, key for key, to the one built from the
format-53 file.

## 2026-11-30: the first production rip, job 105

Deployed as `067d525c` (pod from 18:12 UTC; Flux's next reconcile at 18:21
did not roll it again). 13 `applied` lines, no `cannot apply`, no
`handbrake-version:` line (image and preset both HandBrake 1.11.2).

*Shrek the Third* (DVD, `SHREK_THE_THIRD`), 18:23–20:25 UTC: backup to 18:46,
five titles transcoded, the film (title 3, 92.7 min) from 19:06 to 20:03, at
an average 39.4 fps. Its HandBrake job: quality 24, tune `psnr`, preset 4,
HandBrake's options; audio as ARM's edit named it, tracks 1–4 at 320, 192,
320, 192 kb/s, *Surround 5.1*, *Stereo*, *Surround 5.1*, *Stereo*.

Against job 28's transcode of the same disc under the old preset (ffprobe
packet sizes, `completed/movies/`):

| | old preset | new |
|---|---|---|
| file | 1,035 MB | 1,134 MB |
| video | 299 MB | 469 MB (+57%) |
| audio | 718 MB in 5 tracks: English stereo downmix (default, titled *Surround 5.1*), English 5.1, English stereo, French stereo downmix of its 5.1 (titled *Surround 5.1*), Spanish stereo | 648 MB in 4: English 5.1 (default), English stereo, French 5.1, Spanish stereo |
| frame rate | 23.976 | 23.976 |

The extras grew 16–34% (110 to 148 MB the largest step).

## Sources read

- SVT-AV1 v4.1.0 `Docs/Parameters.md`, `Docs/CommonQuestions.md`,
  `Docs/Appendix-Variance-Boost.md`, `Docs/Appendix-Film-Grain-Synthesis.md`
  (gitlab.com/AOMediaCodec/SVT-AV1, tag v4.1.0).
- HandBrake's documentation source, github.com/HandBrake/handbrake-docs,
  `source/docs/en/latest/`: `workflow/adjust-quality`, `technical/frame-rates`,
  `technical/filters-summary`, `technical/video-presets-tunes`; its audio pages
  are placeholders.
- Xiph's *Opus Recommended Settings*, through web.archive.org, as
  wiki.xiph.org's certificate had expired.
- Plex's *What media formats are supported?* lists some devices only; no
  device list for AV1 or Opus was found.
