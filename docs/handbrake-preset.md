# HandBrake preset

ARM transcodes every title it keeps with one custom HandBrake preset,
`vulcanus-handbrake-preset`. It is the JSON file `vulcanus-handbrake-preset.json`
in ARM's ConfigMap (`kubernetes/apps/automatic-ripping-machine/config-map.yaml`),
loaded for DVDs and Blu-rays alike by `--preset-import-file` in `HB_ARGS_DVD`
and `HB_ARGS_BD`. Four things sit beside it and change what it produces: DVDs
get a lower CRF from `HB_ARGS_DVD` (*Video encoder*), a 2160p title gets a
lower level of parallelism from an edit to ARM (*Video encoder*), every title's
audio tracks are chosen and set by that edit (*Audio tracks named per title*),
and subtitle flags are cleared (*Arguments beside the preset*). This page
explains every setting in the preset and those four, grouped by what the
group is for: what the setting does, what is considered good practice, and
where this preset departs from it. How ARM runs the encode (one at a time, on
CPUs 1–5 of `piraeus-worker-1`) is in
[automatic-ripping-machine.md](automatic-ripping-machine.md).

| setting | value | notes |
|---|---|---|
| Video codec | AV1, SVT-AV1 10-bit | royalty-free; 10-bit for smoother gradients even from 8-bit discs |
| Encoder tuning | HandBrake 1.11.2's own AV1 tuning: tune `psnr`, variance boost, quantisation matrices, `ac-bias`, `tf-strength` 1, `qp-scale-compress-strength` 1, `sharpness` 1 | keeps texture, flat areas and dark scenes, and steadies quality from frame to frame (*Video encoder*) |
| Quality | CRF 24 for DVDs, 26 for Blu-rays (constant quality) | a lower CRF is higher quality and a larger file; a DVD is enlarged several times to fill a screen, so it gets the lower number |
| Encoder preset | 4 (SVT-AV1's scale: 0 slowest, 13 fastest) | quality-focused; hours per film |
| Frame rate | the source's, variable; decomb on combed frames only | detelecine and film grain synthesis off |
| Audio | every track once, as Opus in its own layout up to 7.1: 96 kb/s mono, 192 stereo, 320 for 5.1, 384 for 7.1 | a Blu-ray's TrueHD or DTS-HD track is the source, not its lossy core; no stereo downmix; the first track is the default (*Audio*) |
| Subtitles | every track, soft | default flags cleared, so subtitles stay off until chosen |
| Container | MKV | chapters and metadata kept |
| Typical two-hour film | DVD about 1.6 GB (1.1 GB video); Blu-ray about 2.5–3 GB (1.6 GB video) | a Blu-ray's audio grows with its tracks, each from its lossless source |

The raw copy of every disc is kept beside its film, so any change can be
applied to past titles by transcoding again.

## The file and the HandBrake that runs it

ARM's image runs **HandBrake 1.11.2**, which bundles **SVT-AV1 4.1.0**. The file
is HandBrake 1.11.2's own export of the preset (`--preset-export`), preset
format 72, so it holds every key HandBrake reads, with the values it runs. An
older file is upgraded on import (`libhb/preset.c`, the `import_*` functions),
filling in what its format lacked; a re-export writes that down.

HandBrake logs the job it actually runs, as JSON, at the top of each encode
(`json job:`). That log, not the preset file, is the authority on what a
transcode was made with.

### When ARM's image brings a new HandBrake

HandBrake arrives inside ARM's image, which Flux updates by itself, so a new
HandBrake can arrive with nothing to show for it: the preset keeps encoding,
while HandBrake's defaults and SVT-AV1's may have moved beneath every setting
it leaves to them. The preset's `ReviewedWithHandBrake` records the version it
was last reviewed against. At every container start,
`arm-handbrake-version.py` compares it with what `HandBrakeCLI --version`
reports and, when they differ, logs `handbrake-version:` to `arm.log` and sends
a Pushover notification through ARM's own keys. It does so at each restart
until the review is done.

The review:

1. **Read what changed** since the reviewed version: HandBrake's `NEWS.markdown`
   for each release in between, the AV1 presets in its
   `preset/preset_builtin.json` (tune, `VideoOptionExtra`, quality), and the
   changelog of the SVT-AV1 it bundles (`contrib/svt-av1/module.defs` names the
   version).
2. **Re-export the preset** with the new HandBrakeCLI, and compare the job it
   builds, from a short encode's `json job:`, with the old one's:

   ```bash
   HandBrakeCLI --preset-import-file <file> --preset vulcanus-handbrake-preset \
     --preset-export vulcanus-handbrake-preset --preset-export-file <out>
   ```

   A re-export drops `ReviewedWithHandBrake`, as a key HandBrake doesn't know;
   put it back.
3. **Retire workarounds the release fixes.** `--subtitle-default=none` goes
   once HandBrake's PR #8187 is in (*Arguments beside the preset*). Once
   HandBrake keeps only a lossless track and not also its core when every track
   is selected, the edit to ARM need not drop cores, and keeps only its
   bitrates (*Audio tracks named per title*).
4. **Test encodes, if HandBrake's AV1 presets or SVT-AV1's defaults moved** in
   anything this preset leaves to them, or a change is proposed (below).
5. **Set `ReviewedWithHandBrake`** to the new version, whatever the outcome,
   and record what changed and why in the commit.

### Testing a change to the preset

The raw copies a test is cut from move and are renamed as the library is
filed, so what matters is the kind of material, not the titles. A test needs:

- **Each kind of source the library holds**, as each responds to settings
  differently: a clean film DVD, a grainy film DVD, an animated DVD, a TV DVD,
  a hard-telecined DVD, an interlaced concert or video DVD, a clean Blu-ray, a
  dark Blu-ray, and an animated Blu-ray. A setting that helped one kind has
  hurt another: HandBrake's tuning was 23% smaller than the defaults at equal
  quality on animation and 20% larger on a dark film.
- **The hard minute of each**: fine detail, motion, a dark scene, grain,
  small text. A quiet minute shows nothing. *Field of Dreams*' magazine page
  of small type was what showed CRF 30 too low for DVDs.
- **One change at a time**, against the current preset, at the CRF each kind
  of disc gets (24 DVD, 26 Blu-ray), with audio off, so sizes are the
  picture's.
- **Measures:** video size an hour; VMAF mean and its worst 5% of frames,
  against the source cropped and deinterlaced as the encode was; and VMAF's
  frame-to-frame change, as quality that pumps from frame to frame showed in
  playback where stills of the same frames looked alike. VMAF is a guide, not
  a verdict, and reads grain and DVD-resolution sources poorly.
- **Will's eyes on the result**, in playback on the screen the library is
  watched on, not on stills, before anything is adopted: they overruled VMAF
  on *Field of Dreams*.
- **Encoding speed**, from single encodes on five CPUs, as ARM has, and memory,
  against ARM's 8 GiB limit.

What to measure again after a HandBrake or SVT-AV1 upgrade, as the encoder's
behaviour under them can move:

- **HandBrake's tuning against SVT-AV1's defaults**, at the same CRF. Here:
  17–23% smaller at equal VMAF on animation and a clean film DVD, the same on
  four kinds, 7–20% larger on grainy, TV and dark sources, a quarter slower,
  and steadier from frame to frame on every kind.
- **The CRF curve**: 20 to 32 in steps of 2, for size and VMAF, with HandBrake's
  tuning. From 30 to 24 a DVD's video grew 1.4–1.9 times for +1.0 to +1.5
  VMAF; from 30 to 26 a Blu-ray's grew 1.14–1.22 times for +0.3 to +0.4.
- **Film grain synthesis**, `film-grain` 4 and 8 with `film-grain-denoise=1`:
  0–2% smaller on DVDs, 11% on animated Blu-ray, 3.9 times slower.
- **Detelecine** on a hard-telecined DVD and an interlaced one: duplicate frames
  removed against combed frames left, and frames dropped from true interlace.
- **The options left at SVT-AV1's defaults** (*Video encoder*):
  `luminance-qp-bias` 25, `qm-min` 4 and `tile-columns=1`, each on top of the
  current settings.

Reference sizes, video only, MB an hour, under the current settings (CRF 24
DVD, 26 Blu-ray): film DVD 621, grainy DVD 1,015, animated DVD 368, TV DVD 718,
hard-telecined DVD 1,368, concert DVD 790; clean Blu-ray 271, dark Blu-ray 245,
animated Blu-ray 721. They are one-minute cuts of the hard parts, so larger
than whole films run.

## Video encoder and rate control

The picture is encoded as AV1 by SVT-AV1, at a constant quality.

| setting | value | what it does |
|---|---|---|
| `VideoEncoder` | `svt_av1_10bit` | SVT-AV1, 10 bits per sample even from 8-bit sources |
| `VideoQualityType` | `2` | constant quality (CRF), not a target bitrate |
| `VideoQualitySlider` | `26` | the CRF for Blu-rays; lower is higher quality and larger. DVDs get 24, from `--quality 24` in `HB_ARGS_DVD` |
| `VideoPreset` | `4` | SVT-AV1's speed/efficiency trade, 0 slowest to 13 fastest |
| `VideoTune` | `psnr` | the rate-distortion target; the options below add the perceptual work back |
| `VideoOptionExtra` | `lp=6:enable-variance-boost=1:enable-qm=1:ac-bias=1:tf-strength=1:qp-scale-compress-strength=1:sharpness=1:keyint=10s` | options passed to SVT-AV1 as written: the level of parallelism, then HandBrake's own AV1 tuning |
| `VideoProfile`, `VideoLevel` | `auto` | chosen by the encoder from the stream |
| `VideoMultiPass`, `VideoTurboMultiPass` | `false` | one pass |
| `VideoAvgBitrate` | `15000` | unused: only read when `VideoQualityType` is a bitrate |
| `VideoHWDecode` | `0` | sources decoded on the CPU |
| `VideoColorMatrixCodeOverride` | `0` | colour tags taken from the source |
| `VideoColorRange` | `limited` | studio range, as every disc is |
| `VideoPasshtruHDRDynamicMetadata` | `all` | HDR10+ and Dolby Vision metadata kept where a source has it (the key's spelling is HandBrake's) |

**Good practice, and where this preset stands:**

- **AV1 and Opus, for open standards**, over HEVC, which more players decode.
  Plex re-encodes for a client that can't play them, on the CPU, as Plex's
  server has no GPU: at 1080p about one of `piraeus-worker-0`'s eight cores a
  stream, almost all of it the H.264 encode, the AV1 decode an eighth. Of the
  clients that play video here, the iPhone plays both directly, and the Nebula
  Capsule II projector and the web browsers play neither, as each client's
  profile in Plex's logs says (`adapting profile with augmentation data`). If a client stutters,
  the remedies are on Plex's side, a CPU request for its pod or Optimized
  Versions, not the library's codec.
- **Constant quality is right** for a library: HandBrake's own advice is
  *"Always use constant quality unless you have a specific reason not to"*
  (`workflow/adjust-quality` in HandBrake's docs), and SVT-AV1 says multi-pass
  *"is not critical in most situations"* in CRF mode
  (`Docs/CommonQuestions.md`). One pass at a CRF is the accepted approach.
- **10-bit AV1 from 8-bit sources** is the common choice: it reduces banding
  in gradients for little cost, and every AV1 decoder handles Main profile
  10-bit.
- **Preset 4** sits in the range SVT-AV1 calls *"commonly used by home
  enthusiasts as they represent a balance of efficiency and reasonable
  compute time"* (presets 4–6), with the advice to *"use the lowest preset
  that is tolerable"*. Before HandBrake's tuning, a 1080p Blu-ray encoded at
  about 13 fps here, nearly four hours for a two-hour film; on a test machine
  the tuning slows a Blu-ray by about a quarter and a DVD by a fifth. The CRF
  barely changes encoding time.
- **CRF 24 for DVDs, 26 for Blu-rays.** HandBrake recommends SVT-AV1 RF 22–32
  for 480p/576p DVDs and 25–35 for 1080p, lower for lower resolutions, since a
  DVD is enlarged several times to fill a screen and its flaws with it. At 30
  a DVD's fine detail smeared and its quality pumped in playback; 24 holds it,
  and below that the encode mostly reproduces MPEG-2's own blocks. A Blu-ray
  gains less from a lower CRF and costs less for it. The preset carries the
  Blu-ray value and `HB_ARGS_DVD` overrides it with `--quality 24`, which
  HandBrakeCLI applies over the preset, so one preset serves both.
- **Tune and psycho-visual options are HandBrake's own.** HandBrake 1.11.2's
  built-in SVT-AV1 presets (*HQ 2160p60 4K AV1 Surround*, *Matroska/AV1 MKV
  2160p60 4K* and the rest) set tune `psnr` with these options, added by
  HandBrake PR #7286 once SVT-AV1 3.2 fixed the artefacts quantisation
  matrices caused. They are the SVT-AV1 features meant for perceived quality
  (each from `Docs/Parameters.md` unless named):
  - `enable-variance-boost=1` raises the quality of low-variance blocks, which
    otherwise blur in *"clouds, skin, and delicate textures"* and in *"night,
    foggy, and overexposed shots"* (`Docs/Appendix-Variance-Boost.md`);
  - `enable-qm=1` weights quantisation across frequencies, as other modern
    encoders do;
  - `ac-bias=1` biases decisions towards keeping high-frequency detail, which
    *"helps with texture preservation and film grain retention"*;
  - `tf-strength=1`, down from 3, weakens the temporal filter that smooths
    detail on reference frames;
  - `qp-scale-compress-strength=1` evens quality between neighbouring frames;
  - `sharpness=1` biases slightly towards sharper output;
  - `keyint=10s`, see *Keyframes*.

  On SVT-AV1's defaults instead (tune `vq`, none of the options), a DVD at CRF
  30 played visibly worse: *Field of Dreams*' fine detail smeared and its
  quality pumped from frame to frame, which a still frame doesn't show. The
  tuning steadied that at the same size, and is larger than the defaults on
  dark and grainy sources, where it keeps what they lose (*Testing a change to
  the preset* has the figures).
- **No film grain synthesis.** SVT-AV1 can remove grain before encoding and
  re-create it at playback from a small model, which its maintainers say
  *"can greatly improve efficiency while retaining visual quality and
  character"*: about `film-grain=8` for live action with normal grain, 10–15 for
  noisy sources, 4 for hand-drawn animation (`Docs/CommonQuestions.md`). Here
  it buys nothing worth having. A DVD's grain is mostly gone in its MPEG-2
  already, so `film-grain` with SVT-AV1 4.1's default of no denoising changed
  no test source's size by more than 2%; with `film-grain-denoise=1` the
  grainy DVD shrank 2% and the animated Blu-ray 11%, at 3.9 times the
  encoding time, and on or off looked the same. One preset also serves
  animation and live action, which want different strengths.
- **`lp=6`** is SVT-AV1's *level of parallelism* (0–6, 0 choosing from the
  core count), at its highest. It sets how many threads and pictures in
  flight the encoder uses, and so its memory; it *"does not indicate the
  number of threads targeted, nor does it constrain the encoder to run on a
  certain number of logical processors"* (`Docs/Parameters.md`). Against
  level 3, on CPUs 1–5, it encodes a 1080p episode 17% faster and a DVD 23%
  faster, using 4.85 of the five CPUs against 4.07; the files come out the
  same to the byte, as it changes only the scheduling. A 1080p encode then
  holds 5.7 GiB.
  A 2160p title is encoded at **level 2** instead, by the same edit to ARM
  that names its audio: at level 3 a 4K film holds 18.6 GiB, over ARM's
  memory limit, and at level 2 15.6 GiB, about 15 hours for the film. Level 1
  holds 6.1 GiB and takes about 37 hours, which is too slow while discs are
  waiting to be ripped. The edit passes the preset's own options with `lp`
  alone changed, as `--encopts` replaces them whole.
- **Keyframes** fall every 10 s (`keyint=10s`, as HandBrake's own presets
  have it, against SVT-AV1's default of about 5 s), plus one at each chapter
  start, which HandBrake forces in CRF mode (`force_key_frames` in
  `libhb/encsvtav1.c`). Either is fine for seeking.
- **Left at SVT-AV1's defaults, after measuring** three options the AV1
  community recommends beyond HandBrake's tuning (the JET encoding guide; the
  Codec Wiki's SVT-AV1 parameter study):
  - `luminance-qp-bias`, more bits for dark frames: at 25 its gain was what a
    lower CRF gives at the same size, dark frames included.
  - `qm-min` 4, against the default 8, lets the quantisation matrices tilt
    further against fine detail: files 0.4–7.1% smaller at the same VMAF, no
    change in encoding or decoding speed, and a possible cost in fine texture
    that VMAF doesn't see, which nobody has yet looked for by eye.
  - `tile-columns=1` splits each frame for parallel software decoding: 22%
    faster on four decoding threads, no faster on one or two, for 0.2–1.2%
    larger files. No client here decodes AV1 in software but Plex's server,
    when it re-encodes, where decoding is a small part of the work.

## Frame rate and interlacing

How the source's frames become the output's: whether to keep its timing, and
what to do about interlaced or telecined DVD video.

| setting | value | what it does |
|---|---|---|
| `VideoFramerate` | `auto` | the source's frame rate |
| `VideoFramerateMode` | `vfr` | each frame keeps the source's timing, so mixed-rate sources stay mixed |
| `PictureDetelecine` | `off` | no inverse telecine |
| `PictureCombDetectPreset` | `default` | finds frames that show combing |
| `PictureDeinterlaceFilter` | `decomb` | deinterlaces the frames comb detection marks, and only those |
| `PictureDeinterlacePreset` | `default` | decomb's balanced mode |
| `PictureCombDetectCustom`, `PictureDeinterlaceCustom`, `PictureDetelecineCustom` | empty | read only when their filter's preset is `custom` |

**Good practice:** *Same as source* with variable frame rate makes the output
*"an exact copy of your Source frame rate. No frame rate conversion is
performed"* (`technical/frame-rates`). HandBrake's built-in presets use peak
frame rate instead, to cap high-frame-rate phone video for devices. That
matters for a 120 fps phone clip, not a disc. Decomb with comb detection is the
built-ins' choice too: it leaves progressive frames alone and repairs only
combed ones.

**Hard telecine is left as it is.** A film on an NTSC DVD is usually 23.976 fps
pictures turned into 29.97 fps video by 3:2 pulldown, either signalled by flags
(*soft* telecine) or baked into the video (*hard* telecine). HandBrake's decoder
undoes soft telecine by itself, which is why Pale Rider's, Field of Dreams' and
Shrek the Third's transcodes come out at 23.976. Hard telecine needs
`PictureDetelecine`. Without it, decomb deinterlaces the mixed frames, and the
output stays at 29.97, a fifth of its frames duplicates. Detelecine stays off,
as in all of HandBrake's built-in presets:

- On job 34 (*Monte Carlo or Bust!*), whose pulldown isn't clean, it removed
  the duplicate fifth of the frames but left seven times as many combed ones.
- On truly interlaced video, a concert DVD, it dropped one frame in five,
  which judders.
- One preset can't know which a disc holds, and in playback the difference on
  job 34 wasn't visible.

## Dimensions

How the picture is cropped and whether it is scaled.

| setting | value | what it does |
|---|---|---|
| `PictureCropMode` | `0` | automatic crop: black borders detected and removed |
| `PictureAutoCrop` | `true` | older key for the same |
| `PictureTopCrop`, `PictureBottomCrop`, `PictureLeftCrop`, `PictureRightCrop` | 0 | ignored: read only in crop mode 3, custom |
| `PicturePAR` | `auto` | keeps the source's pixel aspect ratio: anamorphic DVDs stay 720 wide with their shape in the stream's aspect flag |
| `PicturePARWidth`, `PicturePARHeight` | 1, 1 | read only with `PicturePAR` `custom` |
| `PictureItuPAR` | `false` | the generic 720-wide DVD aspect, not the ITU 704-wide one |
| `PictureKeepRatio` | `true` | dimensions keep the display aspect |
| `PictureUseMaximumSize`, `PictureWidth`, `PictureHeight` | `true`, 7680, 4320 | the largest output allowed; no source reaches it |
| `PictureAllowUpscaling` | `false` | never enlarges |
| `PictureForceWidth`, `PictureForceHeight`, `PictureDARWidth` | 0, 0, 1920 | used only by custom anamorphic, which this isn't |
| `PictureModulus` | `2` | dimensions divisible by 2, which 4:2:0 needs |
| `VideoScaler` | `swscale` | the scaler, idle since nothing is scaled |
| `PicturePadMode` and the `PicturePad*` keys | `none` | no padding |
| `PictureRotate` | `angle=0:hflip=0` | no rotation |

**Good practice:** keep the source's resolution and pixel aspect, never
upscale, and crop only black. This preset does all of that, as HandBrake's
built-ins do (76 of its 106 use automatic crop). Automatic crop has one known
weakness: a film that opens on a long dark scene can be over-cropped, and
crop mode 1, *loose*, crops more conservatively. The odd sizes it yields,
such as Shrek the Third's 720×478, are harmless to AV1, which has no
block-size requirement beyond the modulus.

## Clean-up filters

Filters that change the picture's content.

| setting | value |
|---|---|
| `PictureDenoiseFilter` (with `PictureDenoisePreset`, `PictureDenoiseTune`, `PictureDenoiseCustom`) | `off` |
| `PictureDeblockPreset` (with `PictureDeblockTune`, `PictureDeblockCustom`) | `off`; the tune and custom strings are unused |
| `PictureChromaSmoothPreset` (and its tune and custom) | `off` |
| `PictureSharpenFilter` (and its preset, tune and custom) | `off` |
| `PictureColorspacePreset` (and custom) | `off`: colours kept as the source has them |
| `VideoGrayScale` | `false` |

**Good practice:** off, as in every one of HandBrake's built-in presets. Each
trades detail for something else, and is for a source with a specific fault:
deblock for blocky MPEG-2, denoise for VHS or heavy noise. Grain in film is
better kept by the encoder's own options (`ac-bias`, a weaker temporal
filter; *Video encoder*) than denoised away. Colorspace conversion is for
tone-mapping HDR to SDR, which nothing here wants.

## Audio

Every audio track on the disc is kept, each as one Opus track in its own
layout, up to 7.1. Which tracks and at what bitrate are not the preset's alone:
an edit to ARM names each title's tracks to HandBrake (*Audio tracks named per
title*, below), and the preset is what a title falls back to when that can't
be worked out.

| setting | value | what it does |
|---|---|---|
| `AudioTrackSelectionBehavior` | `all` | every track whose language matches the list |
| `AudioLanguageList` | `["any"]` | every language |
| `AudioList` | one entry | each track becomes one Opus track |
| `AudioSecondaryEncoderMode` | `true` | tracks after the first get only the first entry; with one entry, a no-op |
| `AudioCopyMask`, `AudioEncoderFallback` | `copy:truehd` and `copy:dtshd`, `opus` | read only for a passthrough entry, and there is none |
| entry: `AudioMixdown` | `7point1` | the most channels kept; HandBrake never upmixes, so each track keeps its own layout, a Dolby Surround stereo track its matrix |
| entry: `AudioBitrate` | `-1` | HandBrake's default for the layout: 64 kb/s mono, 96 stereo, 320 for 5.1, 384 for 7.1 |
| entry: `AudioTrackGainSlider` | 0 dB | nothing is downmixed, so there's nothing to keep from clipping |
| entry: `AudioNormalizeMixLevel`, `AudioTrackDRCSlider` | `false`, `0` | no downmix scaling, no dynamic range compression |
| entry: `AudioSamplerate`, `AudioDitherMethod`, `AudioCompressionLevel`, `AudioTrackQuality`, `AudioTrackQualityEnable` | `auto`, `auto`, −1, 3, `false` | Opus always runs at 48 kHz; dither and compression level don't apply to it; bitrate, not quality, sets its size |

**Good practice:** Opus is the most efficient lossy codec for this, and Xiph
puts it at *"pretty much transparent"* at 128 kb/s for stereo, with 128–256 for
5.1 and 256–450 for 7.1 (Opus Recommended Settings, wiki.xiph.org).
Re-encoding lossless TrueHD and DTS-HD MA is a deliberate trade here: the raw
copy keeps the originals, and a lossless track alone can be larger than the
whole transcode.

**Where this preset departs:**

- **No stereo downmix beside the surround track**, though HandBrake's surround
  presets carry one. Every client here downmixes for itself, Plex's server
  downmixes for any that can't play Opus, and a downmix made at encode time is
  fixed forever and only as good as its source. A disc's own stereo mix is a
  track of its own, and is kept.
- **Bitrates above the layout's default.** The family listens on good speaker
  systems, so stereo, which HandBrake gives 96 kb/s, gets 192. A preset gives
  one automatic bitrate for every track, so the bitrates come from the edit to
  ARM; on a title it leaves to the preset, stereo is 96 and mono 64.

### Audio tracks named per title

With every track selected, HandBrake keeps a Blu-ray lossless track's
embedded lossy core as a track of its own, ahead of it: *Dredd*'s DTS-HD MA
7.1 arrives as a 1.5 Mb/s DTS 5.1 track and then the full track, *A New Era*'s
TrueHD and Atmos 7.1 as an AC3 5.1 track and then the full track, from one
stream on the disc. The preset alone would make the film's first, default track
from the lossy core. Selecting the first matching track instead swaps the core
for its lossless track, but keeps one track a language and so loses
commentaries and second mixes; *all* has never done the swap
(HandBrake `3215c7ee9`, 1.8.0 onwards).

So ARM's command for each title names its tracks (`--audio`), the cores left
out, each with a bitrate by its layout (`--ab`) and a name (`--aname`): 96 kb/s
mono, 192 stereo, 320 for 5.1, 384 for 7.1. Every stereo track gets 192, and
mono stereo's rate a channel: nothing on a disc tells a commentary from a
film's original-language mix. A track's name is its layout, *Mono*, *Stereo*,
*Surround 5.1* or *Surround 7.1*, where the preset's own naming would give a
disc's track name or plain *Surround*. The first track named is the default,
so a Blu-ray's lossless track, listed before its dubs, plays first.

A core is the track directly before a lossless one (DTS-HD or TrueHD), in its
language, from the same disc stream: HandBrake gives the core an id whose low
16 bits are the stream's. Its JSON scan has no ids, so they come from its log of
the same scan, one line a track in the JSON's order. A title whose log and JSON
disagree, or whose scan can't be read, is left to the preset, with a warning in
the job log.

## Subtitles

| setting | value | what it does |
|---|---|---|
| `SubtitleTrackSelectionBehavior` | `all` | every track whose language matches |
| `SubtitleLanguageList` | `["eng", "any"]` | every language, English first |
| `SubtitleAddForeignAudioSearch` | `true` | scans picture subtitles for a track of forced lines, such as foreign dialogue, and adds it as a forced-only track |
| `SubtitleAddForeignAudioSubtitle` | `false` | no subtitle added when the audio itself is foreign |
| `SubtitleBurnBehavior`, `SubtitleBurnDVDSub`, `SubtitleBurnBDSub` | `none`, `false`, `false` | nothing burned into the picture |
| `SubtitleAddCC` | `false` | no separate closed-caption step; a DVD's captions still come through, as text, because selection is `all` |

**Good practice:** soft subtitles, all kept, in MKV, which carries both
DVD and Blu-ray picture subtitles and text. A player shows picture subtitles by
drawing them onto the video, which some Plex clients can't do without the
server re-encoding the picture; that is a reason to add text versions, not to
burn them in. The output tracks' default and forced flags are set by an
argument beside the preset (*Arguments beside the preset*).

## Container and metadata

| setting | value | what it does |
|---|---|---|
| `FileFormat` | `av_mkv` | Matroska |
| `ChapterMarkers` | `true` | the disc's chapters kept |
| `MetadataPassthru` | `true` | the source's global tags copied |
| `AudioTrackNamePassthru`, `SubtitleTrackNamePassthru` | `true` | each output track takes its source track's name, where it has one; ARM's edit names the audio tracks itself (*Audio*) |
| `AudioAutomaticNamingBehavior` | `unnamed` | an audio track with no source name is named by its layout, *Stereo* or *Surround* |
| `AlignAVStart` | `false` | no padding to align audio and video starts; an MP4-player workaround |
| `Optimize`, `Mp4iPodCompatible`, `InlineParameterSets` | `false` | MP4 and streaming options, unused in MKV |

**Good practice:** MKV, chapters and metadata, as here. Matroska is the one
container that holds everything a disc has: any number of audio tracks, picture
subtitles, chapters and tags.

## Arguments beside the preset

`HB_ARGS_DVD` and `HB_ARGS_BD` pass HandBrakeCLI options of their own, and
`HB_ARGS_DVD` one more, `--quality 24` (*Video encoder*):

- `--preset-import-file /etc/arm/config/vulcanus-handbrake-preset.json`, which
  loads the preset; ARM adds `--preset vulcanus-handbrake-preset` from
  `HB_PRESET_DVD` and `HB_PRESET_BD`.
- `--subtitle-default=none`, which clears the default flag from every subtitle
  track the preset selects. HandBrake up to 1.11 flags every default subtitle
  track forced as well, and keeps the default MakeMKV puts on the first track,
  so without it a full English track would play over the whole film with
  subtitles turned off. The foreign-audio search's track isn't among those it
  clears, and stays default and forced, as a track of only forced lines
  should. Once ARM's image has a HandBrake release with its PR #8187, which
  stops forcing default tracks, the option can go. reelbarrow's design has the
  whole account (*Subtitle flags*).

## Bookkeeping

`PresetName`, `PresetDescription`, `PresetDisabled`, `Type` (1, custom), `Default`,
`Folder`, `FolderOpen` and `ChildrenArray` describe the preset to HandBrake's
preset list; `PresetDescription` is a summary for people, which HandBrake
doesn't act on, so keep it true when a setting changes. `UsesPictureFilters` is `true`. `x264Option` and
`x264UseAdvancedOptions` belong to the x264 encoder and are unused.
`ReviewedWithHandBrake` is this repository's own, which HandBrake ignores: the
HandBrake version the preset was last reviewed against (*When ARM's image
brings a new HandBrake*).
