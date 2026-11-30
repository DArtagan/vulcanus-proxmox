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

HandBrake's downmix (`libhb/audio_resample.c`, `decavcodec.c`): centre and
surrounds at −3 dB, LFE dropped, AC3 and E-AC3 sources' own mix levels used
where the stream carries them, DTS's and TrueHD's not; without
`AudioNormalizeMixLevel` it is not scaled against clipping. Plex's transcoder,
for the music it converted in the logs, ran `aresample` with
`rematrix_maxval=0dB`, a normalised downmix.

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
