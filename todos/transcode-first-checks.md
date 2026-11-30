# Transcode first checks: confirm the preset on what hasn't happened yet

## Opening prompt

> Two things the `handbrake-preset` project couldn't observe before it closed
> need confirming on the running system. Read this spec, then
> `docs/handbrake-preset.md` (*Audio tracks named per title*, and *AV1 and
> Opus, for open standards* under *Video encoder and rate control*). Check
> whichever has happened since; each check is read-only.

## Why

`handbrake-preset` (PR #44, closed 2026-11-30) changed how ARM transcodes, and
confirmed it on a DVD, job 105, *Shrek the Third*. Two things it depends on
can only be seen when they next happen, and nothing else tracks them. Will,
2026-11-30: *"let's ensure each of those three are at least getting tracked
somewhere in the repos."*

## 1. The first Blu-ray with lossless audio

The edit to ARM (`arm-audio-tracks.py`) drops a TrueHD or DTS-HD track's
embedded lossy core, which HandBrake 1.11 otherwise keeps ahead of it. It was
tested end to end on raw copies, but no Blu-ray has been ripped under it.

On the first Blu-ray job whose main feature has TrueHD or DTS-HD MA, in ARM's
pod:

- the job log says `audio track N is track M's core, and is left out` for each
  lossless track, and no `left to the preset` warning;
- the feature's `json job:` in the job log names the tracks ARM chose, the
  lossless one first, at 384 kb/s for 7.1 or 320 for 5.1, and stereo at 192;
- `ffprobe` on the transcode in `completed/`: the first audio stream is that
  track's 8 or 6 channels and the default, no 5.1 copy of the same language
  beside it, and every stereo stream 192 kb/s (from packet sizes);
- `HandBrakeCLI --scan` of the raw copy's main title, to see which tracks were
  cores.

If the edit left the title to the preset, the warning says why; the HandBrake
log of its scan is in the job log.

## 2. The first AV1 play on a client that can't decode AV1

The Nebula Capsule II projector and web browsers play neither AV1 nor Opus,
so Plex re-encodes for them on worker-0's CPU. Measured off the cluster at about
one core per 1080p stream; never seen on Plex itself.

When one happens:

- Plex's log (`Plex Media Server.log` in its config volume) has a `Reached
  Decision` line for the item with `decision=transcode` for video, after an
  `adapting profile` line listing no `av1`;
- Prometheus: `rate(container_cpu_usage_seconds_total{namespace="apps",container="plex"}[5m])`
  over the play, against worker-0's eight cores;
- whether it played smoothly, from whoever watched.

Plex keeps about a week of logs, so check within days of a play.

## Done when

Both have been seen. What they show goes into `docs/handbrake-preset.md`: the
Blu-ray result as confirmation, or a fix if the edit misbehaved; the Plex cost
in place of the measured estimate in *AV1 and Opus, for open standards*. Then
this spec is deleted and logged.
