# Video library ingest: deploying reelbarrow, and ARM's half of the handoff

## Opening prompt

> Ripped discs stop in `media/video/import/automatic-ripping-machine/` and never
> reach the library Plex reads. The service that files them is **reelbarrow**,
> in its own repository (<https://github.com/DArtagan/reelbarrow>, checked out
> at `~/repositories/reelbarrow`). Its `docs/design.md` is the design, and its
> `todos/` holds the application work, one spec per step. This spec is the
> vulcanus-proxmox half: ARM's manifest exporter, reelbarrow's deployment, its
> secrets and its alerts. Read `todos/video-library-ingest.md`, then
> reelbarrow's `todos/README.md`, whose first spec is the next step.

The design was verified 2026-10-03 to 10-08 and moved to reelbarrow on
2026-10-18. The evidence behind every decision, including the experiments table,
is there now.

---

## The steps

reelbarrow's `todos/README.md` orders the work, and a spec still in its
`todos/` is not done. Most steps are application work there alone. These also
need work here:

- **arm-manifest-export**: the exporter's sidecar in ARM's pod, under *ARM's
  manifest exporter*.
- **first-filing**: the switch, under *The switch to live filing*.
- **going-live**: reelbarrow as a daily CronJob, the exporter's liveness
  check, and the switch, under *reelbarrow's deployment* and *Alerting*. It
  replaced plan-inbox, automatic-filing, metrics, and review-ui.
- **extras**, done: ARM records each disc's TheDiscDB content hash, under
  *The disc's content hash*.
- **Each step that calls an outside service** adds its key to reelbarrow's
  secret; *Secrets, as each step needs them* says which.

---

## Decisions already made

The application's decisions are recorded verbatim in reelbarrow's design,
under *Decisions already made*. These bind this half:

- **Our own tool, in a new repository** (Will, 2026-10-04), named
  `reelbarrow` (2026-10-05). First a service with a small web UI, it
  became a command on a schedule (2026-12-14, reelbarrow's going-live):
  *"We could probably suffice with a kubernetes cron job for `reelbarrow`
  for now."*
- **The design lives in reelbarrow** (2026-10-18). Will chose to move it there,
  beside the code, over keeping it here, so this spec carries only the
  deployment half.
- **Public repository, MIT licence, semver releases** (2026-10-18).
  release-please cuts releases. The image is
  `ghcr.io/dartagan/reelbarrow:X.Y.Z`, built from the release tag, and the
  `ImagePolicy` here takes `>=0.1.0 <1.0.0`. A merge in reelbarrow deploys
  nothing until its release pull request is merged. This was chosen over the
  timestamp-per-push scheme trello-randomizer uses, because this tool moves and
  deletes media.
- **Dry run first** (2026-10-18): *"Initially we won't want to make actual
  changes, just do dry-runs and collect data - might be worth an flag."*
  `REELBARROW_DRY_RUN` defaults to true in the code. The deployment sets it
  explicitly and also mounts the share read-only, so a bug in the flag's handling
  meets `EROFS` rather than the library.

---

## reelbarrow's deployment

`kubernetes/apps/reelbarrow/`, in the `apps` namespace beside filebot and Plex:

- **The video share** through its own claim, `video-reelbarrow-pvc`, at
  `/video`, **read-only** while dry run is on. One mount covers both `import/`
  and the libraries, which filing needs, because filing is a `rename()`
  within one filesystem. Its PV, `video-reelbarrow-pv`, mounts `media/video`
  reporting uid and gid 1000, as `audio-rw-beets-pv` does for beets: through
  `video-pv`, which reports `root:root` 0755, the image's uid 1000 was
  refused a `mkdir` (2026-11-30). Through a test PV with the same options it
  made folders in `import/` and `movies/` and renamed a file from one to the
  other, arriving on the fileserver as `nobody`, 664 and 775, as ARM's
  output does. Will chose it on 2026-11-30 over running reelbarrow as root
  or moving it to NFS early; `todos/nfs-cluster-volumes.md` retires it.
- **A 5 Gi `openebs-hostpath` claim** at `/data`, for the case folder. It
  gets K8up's default volume backup. The library's history isn't on it:
  each filing's case is written into the library, in the film's folder, on
  the snapshotted and replicated share, and reelbarrow keeps no ledger
  (Will, 2026-11-11, in reelbarrow's design), so it needs no dump.
- **`REELBARROW_CASE_DIR` is `/data/cases`**, for reelbarrow's `replay`: a
  case for every plan made, dry run included, which `reelbarrow replay`
  plans again. Set before the switch to live filing, so the corpus starts
  sooner; in dry run it changes nothing on the share. A failed job's
  deletion writes nothing into the library, so its case's only copy is
  here. restic holds the claim: K8up's snapshots of `/data/reelbarrow-pvc`
  run nightly, the newest read on 2026-12-14 being `f5c6aeed`, from
  2026-12-13 01:02 UTC.
- **A CronJob, `reelbarrow`**, running `reelbarrow file`: daily at 03:00
  America/Denver (`timeZone`), after ARM's evening rips and after K8up's
  01:00 UTC backup of `apps` (Will, 2026-12-15: *"Sounds fine."*). Daily,
  since until reelbarrow's plan-cache a run reads every byte of every
  transcode (Will, 2026-12-14: *"let's have it only run daily. And the
  later spec can increase the cadence to hourly"*). `concurrencyPolicy:
  Forbid`, `backoffLimit: 0`, and three finished Jobs of each outcome kept,
  whose logs are the runs' reports. It replaced the Deployment, its
  Service, and its Ingress at `reelbarrow.immortalkeep.com` on 2026-12-16,
  with 0.11.0, which has no web UI. Both claims stayed: neither belonged
  to the Deployment, `reelbarrow-pvc`'s volume (reclaim `Delete`) is the
  CronJob's `/data`, and `video-reelbarrow-pv` is `Retain`. A run's pod
  lands on `piraeus-worker-0`, which the data volume's node affinity pins.
- **The case folder was set aside, 2026-12-16.** 0.11.0 reads only schema
  2 cases, and the folder held 123 schema 1 cases from 0.10, so they moved
  to `/data/cases-0.10`, kept as history, and the first night's run starts
  the new corpus.
- **A branch's code runs in a one-off pod** from the CronJob's template,
  as reelbarrow's `docs/usage.md` (*Running a branch's code in the
  cluster*) says, since there is no Deployment to exec into.

### Secrets, as each step needs them

One SOPS secret, `kubernetes/apps/reelbarrow/secrets.sops.yaml`, grown step by
step. The CronJob takes it whole with `envFrom`, so each key is named as
reelbarrow reads it.

| key | first needed by |
|---|---|
| `REELBARROW_TMDB_TOKEN`, TMDB's API Read Access Token (free personal account) | `single-manifest-plan` |
| `REELBARROW_FANART_KEY`, fanart.tv's personal API key (free account). `reelbarrow file` refuses to run without it, dry run included | `executor` |
| `REELBARROW_PLEX_TOKEN`, with `REELBARROW_PLEX_URL` and `REELBARROW_PLEX_PATHS` set in the Deployment. Only a live run reads them; they were added with the fanart.tv key (Will, 2026-11-11, on reelbarrow's PR #22: *"let's add these plex keys to the deployment repo too"*) | `executor` |
| Anthropic API key, pay as you go, with a spend cap set in the Console | `episode-matching` |

### The switch to live filing

Done 2026-12-16, on 0.11.0, in reelbarrow's going-live's three steps,
with Will's go-ahead after the first dry-run pass (*"Let's proceed to
switch this to live."*). The alerts weren't made to fire first; Will set
that aside.

1. **A dry run**, the CronJob's own template run by hand: 25 automatic
   plans, each with its check before filing done and every change
   refused, 85 for review, and 15 nothing left, gone.
2. **One unit by hand.** The media dataset was held first, at
   `@reelbarrow-before-live-2026-12-16` (*Held snapshots*, in
   `docs/backups.md`). One commit set `REELBARROW_DRY_RUN` to `"false"`
   and dropped `readOnly` from the video mount, with the CronJob
   suspended. *Pale Rider*, job 55, was filed from its template.
3. **The CronJob**, resumed and run by hand at once rather than at 03:00:
   24 filed, 85 for review, and nothing left, 1 filed and 15 gone. No
   step failed.

Measured on the share and in Plex, not read from the report: each of
the 10 films is in Plex at full length, with its extras, without a
manual scan; its case is the same bytes in its folder and in the case
folder; its raw disc folder holds `disc.json`; and nothing of its job is
left in `import/`. The 15 failed jobs' empty folders are gone. Write
permission, the precondition that belonged here, was settled by
reelbarrow's own PV, above.

---

## ARM's manifest exporter

The one interface between ARM and reelbarrow. **What writes the manifests
ships in reelbarrow** (decided 2026-10-19), so every user runs the same one:
`reelbarrow arm-export-manifests`, which reads `arm.db` read-only every 30 s and
writes one manifest per job, plus `exporter.json` for liveness. reelbarrow's
`docs/exporter.md` is its use, *The manifest* in its design the contract, and
its `todos/arm-manifest-export.md` the checks that need it running. It
replaced a `BASH_SCRIPT` hook (2026-11-08) because ARM sets a job's final
status after its last notification, so no hook ever sees `success` or `fail`.
`BASH_SCRIPT` stays `arm-audio-handoff.sh`.

A manifest carries the job's raw copy whole, so the patches record it in ARM's
database rather than as `arm-job.json` in the raw folder (Will, 2026-11-08,
in reelbarrow's arm-manifest-export: the stamp and the manifest condensed into
one). Done, each with Will's go-ahead:

- **The patch** (`arm-raw-copy.py` and the changed whole-disc and
  duplicate-titles code) deployed 2026-11-09 08:21 UTC with the previous
  review: ARM's pod logged `applied raw-copy-code` with the other ten edits,
  and the patched modules compile under its Python 3.10.
- **The migration** (`tools/arm-stamps/raw_copies.py --write`) ran 2026-11-09
  with ARM idle: 32 rows, jobs 7, 8, 23, 25, 27 and 76–103, matching its dry
  run byte for byte. `PRAGMA integrity_check` read `ok` after, journal mode
  still `delete`, and a second dry run found nothing to write.
- **reelbarrow 0.3.0**, the first release with `arm-export-manifests`,
  released 2026-11-09.

- **The sidecar**, `manifest-exporter` in ARM's pod, deployed 2026-11-09
  (review #37) and described in `docs/automatic-ripping-machine.md`
  (*Manifests for reelbarrow*). The kubelet created the manifests folder. Its
  first deploy crash-looped, as reelbarrow's image has CMD and no ENTRYPOINT,
  so `args` alone replaced the command; it has `command: [reelbarrow]`. The
  image automation moved it and reelbarrow's service to 0.3.1 in one commit,
  as the shared `apps:reelbarrow` marker meant it to.

On this branch, the sidecar's second `--arm-path`, for
`/root/media`, where ARM mounted its folder of the share until 2026-04-20:
its first pass skipped jobs 1–3, 5 and 6, whose paths are recorded there.
reelbarrow 0.3.1 takes the option more than once; 0.3.0 kept only the last.
Merging it rolls ARM's pod: merge while ARM is idle.

What is left is checking it on the cluster and a real disc, in reelbarrow's
`todos/arm-manifest-export.md` (*Done when*).

---

## ARM's subtitle flags

Done for reelbarrow's `subtitle-flags`, retired 2026-11-30: `--subtitle-default=none`
in `HB_ARGS_DVD` and `HB_ARGS_BD` stops HandBrake forcing a full subtitle track.
Shrek the Third, ripped again as job 105, came out with no full track forced and
the foreign-audio search's track default and forced (reelbarrow's E45). The
argument, and when it can go, are in `docs/handbrake-preset.md` (*Arguments
beside the preset*). Reviewed in PR #43.

---

## The disc's content hash

For reelbarrow's `extras`, which makes TheDiscDB's content hash the disc's
identity (Will, 2026-12-03: *"options 2 & 3 together"*, the hash computed at
rip time, and reelbarrow computing it from the raw copy where a job has
none). The patches read it while ARM's identify step has the disc mounted,
the one point every rip method passes with the disc's files readable, and
write it into the raw copy's record as it is made. The exporter, from
reelbarrow 0.8, carries it into the manifest's `disc`.

Done, and reelbarrow's `extras` retired with it (its PR #53). The patch is
`content-hash-identify` in `arm-source-patches.py` and the hash in
`arm-raw-copy.py`, reviewed in #50. ARM's log read `source-patches: applied
content-hash-identify` from 2026-12-04 18:46 UTC. Four Blu-rays (jobs
110–113, one of them a partial backup) and a DVD image (job 120) recorded
the hash at insert, each equal to what reelbarrow computes from the raw copy
(reelbarrow's E60). The exporter carries it into the manifest from
reelbarrow 0.8.

One thing it turned up, for the title hook: job 119's raw folder is named
`Field of Dreams ` with a trailing space, and its image reads over the share
as an I/O error, Windows' naming rules forbidding the space. Job 120, the
same disc, got `Field-of-Dreams`.

---

## Alerting

No rule of reelbarrow's own: two CronJobs, each failing where something is
wrong, and the existing `CronJobNotSucceeding` and `CronJobHasNeverSucceeded`
for both (Will, 2026-12-14, replacing the metrics step).

- **`reelbarrow`** fails where a manifest is left unplanned (a provider
  down, a planner bug) or a filing doesn't succeed. A daily schedule falls
  in the rules' 26-hour catch-all, so one failed night alerts the next
  morning (Will, 2026-12-15: *"26 hours is fine."*). A plan for review
  isn't a failure.
- **`manifest-exporter-liveness`**, in ARM's namespace, every 15 minutes,
  on reelbarrow's image and policy, fails where `exporter.json`'s
  `passed_at` is more than two minutes old or can't be read, so the rules'
  90-minute budget alerts on an exporter stopped or failing (Will,
  2026-12-15: *"That exporter liveness check sounds fine."*). A run of
  reelbarrow can't tell a dead exporter from no new discs. A probe on the
  sidecar was turned down: readiness failing would drop ARM's web UI from
  its Service.

Both rules skip a suspended CronJob, so suspending one can't make its
alert fire. Each is to be shown firing once by a run made to fail, then
clearing; stopping the exporter rolls ARM's pod, so only while ARM is
idle.

---

## Closing

This half spans most of reelbarrow's steps, so expect several review cycles
under this slug, closed at phase boundaries. See "A phased project spans several
reviews" in `CLAUDE.md`. The spec retires once the case photo works. What stays
true then goes into a `docs/reelbarrow.md`: how it is deployed, how it is turned
on and off, and where manifests are written. The exporter's sidecar goes into
`docs/automatic-ripping-machine.md`.

---

## Related

- [disc-ripping.md](disc-ripping.md): produces what reelbarrow consumes. It
  owns DVD-to-ISO, and the drift in `docs/automatic-ripping-machine.md` about
  `backup_dvd`.
- [smb-charset-utf8.md](smb-charset-utf8.md): the share rejects filenames above
  U+00FF with `EIO`, and TMDB names contain them. reelbarrow folds library
  names to ASCII, as ARM's title hook does.
- [backups.md](backups.md): `media/video` is snapshotted and replicated, which
  is what makes deleting leftovers acceptable.
- **ARM's 2024 history**, which the running ARM's database lacks. That database
  begins at job 1 on 2026-04-17, so the exporter cannot see any earlier rip. The
  older `arm.db` survives as restic snapshot `7aced9c4` (host
  `automatic-ripping-machine`, tags `decommissioned` and `arm-2024-history`),
  recovered 2026-11-16 from a January snapshot of worker-0's OpenEBS disk:
  - It holds 109 jobs from 2024-01-15 to 2024-04-18: 80 succeeded and 29 failed;
    55 were Blu-ray, 50 DVD, and 4 music or unknown.
  - Their output paths are under `/home/root/media/completed/`.
  - Its schema is alembic `469d88477c13`; the running ARM's is `edf2272c0a9d`.
  - The job logs sit beside it in
    `/arm-2024-history/pvc-7ca1e9a9-79c4-4c39-8e59-e5c8b0135a6f/`.
  - A `README.txt` in the snapshot says what the other three directories are.

  It lives in the repository host, LXC 108. Run restic there as `restic`, never
  root: the repository is `restic`'s, and a lock root leaves behind is one
  `restic` cannot clear.

  ```bash
  ssh root@vulcanus.forge.local
  pct enter 108
  runuser -u restic -- env RESTIC_PASSWORD_FILE=/run/secrets/restic/password \
    restic -r /mnt/backups/restic restore 7aced9c4 --target /var/tmp/arm-2024
  ```

  `restic dump 7aced9c4 <path>` streams a single file instead.
