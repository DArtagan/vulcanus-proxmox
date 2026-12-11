# Outstanding work

Transient work specs. Each is self-contained: enough verified context to start a
session cold, plus a prompt to open with.

These are **not** documentation of the running system — see [`docs/`](../docs/)
for that. When a piece of work lands, whatever it leaves behind that is
permanently true gets written into `docs/`, and the spec here is deleted. A file
sitting in this directory means the work has not been done.

## Infrastructure, in the order worth tackling

**1. [backups.md](backups.md) — build a 3-2-1-0 backup architecture**
Replication, retention and scrubs work again, and every Kubernetes volume and
database is backed up to an append-only restic repository with a verified
offsite replica. What remains is taking the OpenEBS disks out of vzdump, PBS
offsite, the offline disk and the restore runbook. Until
PBS has its offsite twin, losing `rpool` loses every guest image together with
its backups. First because it is the only item where the failure mode is losing
data.

Unlike the other specs here this one is **maintained through implementation** — it
spans sessions and carries a status table. Slug `backups`, branch `backups`.

**2. [talosconfig-renewal.md](talosconfig-renewal.md) — keep `talosctl`'s certificate from lapsing unnoticed**
The client certificate in `.talosconfig` expires 2026-11-07, and the provider
renews it only on an apply from 2026-10-07, with nothing to announce it. A lapse
costs one apply; it is second for its date, and because `talosctl` is the tool
needed when the cluster is what is broken. Also carries the one command never to
run: `-replace` on the machine secrets.

**3. [mariadb-datadir-rebuild.md](mariadb-datadir-rebuild.md) — rebuild two downgraded MariaDB data directories**
PhotoPrism's and salamander's MariaDB run 10.11 on data directories that 11.0 and
12.2 last upgraded, after salamander's image went untagged for years and was then
pinned back. MariaDB does not support downgrades, and both log a change-buffer error
at every start. The data reads correctly today, and each dump has been loaded into a
fresh 10.11, so the fix is proven; which version to settle on is the open decision.

**4. [cert-manager-dns01.md](cert-manager-dns01.md) — stop renewing certificates through the public IP**
All 24 certificates validate over HTTP-01, so every renewal needs the public A
record, port 80 and `ingress-nginx-external`. Fourteen internal-only hostnames
are included, because the solver names the external ingress class and is used
whatever class the certificate's own ingress has. Above the ingress migration
because that migration has to rework this solver anyway; doing it first deletes
the question rather than answering it mid-migration.

**5. [ingress-nginx-migration-prompt.md](ingress-nginx-migration-prompt.md) — move to Gateway API**
ingress-nginx is retired upstream: no releases, no bugfixes and **no security
patches** since March 2026. It is the internet-facing entry point, and it had an
unauthenticated RCE as recently as CVE-2025-1974. Its announced successor,
InGate, is archived. Traefik is ruled out on prior experience; the doc records
why so it does not get proposed again.

**6. [version-notification-prompt.md](version-notification-prompt.md) — notice when a version stops tracking**
22 of 33 ImagePolicies will silently stop advancing when a new major appears
outside their range, and two are already stuck. This is the work that makes the
other items visible rather than needing to be rediscovered by audit. It also
closes the separate gap where no metric can express a Flux object being unready.

**7. [talos-terraform-migration-prompt.md](talos-terraform-migration-prompt.md) — Talos versions under Terraform**
kube-proxy ran eight minor versions behind the control plane for roughly three
years, because Talos refreshes bootstrap manifests only via `upgrade-k8s`, which
the documented upgrade path here never ran. Fixed by hand on 2026-08-07; this is
about making it not recur. Newer provider versions also make the factory image
schematic declarative.

**8. [config-change-rollouts.md](config-change-rollouts.md) — make a ConfigMap change reach the running process**
Flux applies an updated ConfigMap without restarting the workload that reads it,
so the cluster can run configuration that no longer matches the repo with
nothing to indicate it — `flux get kustomizations` reports healthy, correctly,
because the desired state *was* applied. It caused two silent misbehaviours in
the beets stack on 2026-08-13 and seven Deployments are exposed. Here because
the failure mode is invisible rather than loud, which is the same reason the
alerting work sits where it does.

**9. [openebs-4x-migration-prompt.md](openebs-4x-migration-prompt.md) — OpenEBS 3.10 to 4.x**
The chart repository in use was abandoned in December 2023, so the unpinned
version silently meant "3.10.0 forever". 4.x is an architectural change touching
every PVC in the cluster. Last not because it matters least but because it
carries the most risk and needs a verified restore path first — which is item 1.

**10. [tailnet-multi-user.md](tailnet-multi-user.md) — family on the tailnet**
Every policy rule is `src: will@`, so a second Headscale user currently gets no
access at all — their devices would register and then reach nothing, which
presents as a broken tunnel rather than an intentional deny. Needs a tag scheme,
rules for them, and a less manual way to issue keys. Low in the ordering
because nothing is broken until someone is actually added — it and the item
below are the two here driven by a new want rather than an existing defect.

**11. [pod-security-namespace-level.md](pod-security-namespace-level.md) — put pod security at the namespace**
`apps` carries no Pod Security Admission labels at all, so workloads that want
the restricted profile restate it individually and the rest are simply
unexamined. Last because nothing is broken today: the
cluster-level fallback admits these pods, and the work is auditing what each
workload actually needs rather than setting a label.

**12. [nfs-cluster-volumes.md](nfs-cluster-volumes.md) — cluster media volumes over NFS**
Each node's SMB traffic funnels through one single-threaded smbd, and NFS
from the host measured 3–15x faster for directory walks and small-file opens.
Phase 1 moved books to NFS at a new library permission tier and replaced the
cluster's plaintext SMB login (`docs/shared-storage.md`). The next phases wait
on [smb-charset-utf8.md](smb-charset-utf8.md), because NFS shows the Latin-1
filenames Samba translates, then move Plex and the other writers one claim at
a time.

**13. [mini-nas-access.md](mini-nas-access.md) — narrow what mini-nas can do on vulcanus**
syncoid's key gives mini-nas a login shell with TCP forwarding, so it can reach
all of `192.168.0.0/24` around the Headscale policy. It also has `hold,send` on
all of `rpool`, a second, unused key sits beside it, and as a `will@` node it gets
every `will@` grant. syncoid needs SSH and four trees. Placed here only because
it is new; it is small, and mini-nas is about to start running AI agents.

## Waiting on evidence

**[transcode-first-checks.md](transcode-first-checks.md) — confirm the new preset on what hasn't happened yet**
The first Blu-ray with TrueHD or DTS-HD audio ripped under the new preset,
whose first track should come from the lossless track with no core beside it;
and the first AV1 play on a client that can't decode it, the Capsule II or a
browser, which Plex re-encodes on worker-0's CPU. Each is a read-only check of
the job's logs or Plex's, once it happens.

**[generic-device-plugin-gomaxprocs.md](generic-device-plugin-gomaxprocs.md) — does the plugin still need its GOMAXPROCS pin?**
The plugin's degradation was its memory limit, and the pin's demonstrated effect
is lowering resident memory. With 64Mi of headroom it may be unnecessary.
Remove it, change nothing else, and read the spec's measures for two weeks.

**[ingress-error-alerting.md](ingress-error-alerting.md) — alert on failed requests at the ingress**
No ingress metric had ever reached Prometheus. Both controllers are scraped
from 2026-10-22, and alerts are to be designed against a week of that data,
from 2026-10-29. 30 days of logs show what complicates it: crawler 501s, a
daily trickle of podbook 500s, and nginx retries that record stalled backends
as 200. Keep it small, since the ingress-nginx migration will rewrite it.

## Waiting on a decision

**[preset-reencode.md](preset-reencode.md) — re-encode jobs 76–104 under the current preset**
Twenty-one discs, six DVDs and fifteen Blu-rays, were ripped with complete raw
copies but transcoded under the old preset: no lossless audio on the
Blu-rays, and SVT-AV1's default tuning at CRF 30. Seven Downton series discs
also ran as a movie, keeping play-alls instead of episodes. The set, the order
and the checks are settled; how to drive the encodes, through ARM or beside it,
is Will's call.

**[generic-device-plugin-upstream.md](generic-device-plugin-upstream.md) — file the issue upstream**
A finished draft for `squat/generic-device-plugin`: its shipped 20Mi memory
limit is smaller than the plugin's own code plus heap, and its 50m CPU limit
makes the resulting degradation unrecoverable. Fixed locally; waiting on Will
to file it.

**[etcd-disk-latency.md](etcd-disk-latency.md) — get etcd off spinning disks**
etcd's p99 WAL fsync is 0.25s at rest against a target of 0.010s, because `rpool`
is two raidz2 vdevs of spinning disks with no SLOG and the host holds no SSD at
all. The nightly Proxmox backup drives it past 8s, and apiserver p99 for mutating
verbs reaches 8.77s against a 1s SLO for as long as the backup runs — 22 minutes
usually, 2h22m on 2026-08-19, because a guest restart discards QEMU's dirty
bitmap and forces a full 1.1TiB read. Six containers restart in that window;
widening leader-election on `kube-scheduler` and `kube-controller-manager`
reduced their restarts but did not stop them, and the other four — OpenEBS and
SMB CSI provisioning, kube-state-metrics — are still exposed on 15s leases. Third
because it is a live degradation of the component everything else depends on.
The device is chosen and the procedure written, and the whole thing is **parked
on the NAND shortage**: a Kingston DC2000B is ~$310 against a normal sub-$100.
Nothing to do here but re-check the price. The alert is silenced until
2026-09-17.

**[vzdump-job-in-terraform.md](vzdump-job-in-terraform.md) — the backup job into IaC**
The nightly Proxmox backup exists only in `/etc/pve/jobs.cfg`, including two
settings applied by hand on 2026-08-23 that decide how hard it hits `rpool`. It
is also the only thing protecting the OpenEBS PVC data, which makes item 1 above
its neighbour. `telmate/proxmox` has no backup-job resource at all;
`bpg/proxmox` has one but no *released* version implements `exclude`, and the
alternative it does offer inverts the safety property so a new guest would be
silently unbacked-up. Everything else about the approach was proven to work.
Waiting on a bpg release, and nothing to do until one appears.

## Waiting on a release

**[headscale-0-30.md](headscale-0-30.md) — OAuth clients, node TLS, the operator and the Talos extension**
Headscale 0.30 adds OAuth clients, `tailscale cert` through a DNS-01 provider,
and enough of the v2 API for the Tailscale Kubernetes operator. `docs/tailnet.md`
rules out the operator and `siderolabs/tailscale` for reasons that this release
partly removes. Unreleased as of 2026-10-22, and the ImagePolicy will take it
unattended. Node TLS needs the MagicDNS domain moved off `forge.local`, and it
publishes node names in CT logs.

## Watching upstream

Upstream issues that something here works around, each with what to undo once
it is fixed. An entry outlives the spec that added it: the workaround is in
the running system, and this is where the reminder to remove it lives. Check
each when its project's releases move, and delete the entry once the
workaround is gone.

| issue | worked around by | once a fix ships |
|---|---|---|
| HandBrake, not yet filed: with every audio track selected, a Blu-ray lossless track's core is kept as a track of its own, ahead of it (`3215c7ee9`, 1.8.0 onwards). The issue and a tested fix are drafted in the repository root's `captures/handbrake-upstream/` | `arm-audio-tracks.py` names each title's tracks to HandBrake, leaving the cores out ([handbrake-preset.md](../docs/handbrake-preset.md), *Audio tracks named per title*) | when ARM's image carries a HandBrake with the fix, the edit can stop dropping cores and keep only its bitrates; the review in *When ARM's image brings a new HandBrake* is when to check |
| HandBrake, not yet filed: `hb_bd_main_feature` (`libhb/bd.c`, 1.11.2 and master) ranks only titles with `format < 8`, and libbluray's 2160p is 8, so on a UHD disc no 2160p title is ranked and its main feature is any 1080p clip, or none. Its own `ranks` table gives format 8 the highest rank, so the `< 8` looks like a bug | `_arm_move_main_feature` in `arm-duplicate-titles.py` gives the mark to the longest title transcoded whenever no transcoded title holds it, so the film is filed above `extras/` whatever HandBrake picks | ARM's mark comes from HandBrake's, so a fix lets the move stand down for UHD; the move still covers a guess skipped as a repeat or under `MINLENGTH`, so it stays |
| HandBrake [PR #8187](https://github.com/HandBrake/HandBrake/pull/8187), which stops HandBrake forcing every default subtitle track | `--subtitle-default=none` in `HB_ARGS_DVD` and `HB_ARGS_BD` ([handbrake-preset.md](../docs/handbrake-preset.md), *Arguments beside the preset*) | drop the option once ARM's image carries a HandBrake release with it |
| [kubernetes#142376](https://github.com/kubernetes/kubernetes/issues/142376), exec drops the end of stdout when the client reads slowly | every K8up backup command sleeps 60 s after its last write, so its dump is not cut short ([backups.md](../docs/backups.md#writing-a-backup-command)) | the fix spans client-go, the apiserver, the kubelet and containerd's streaming server. When the Talos release running here ships a Kubernetes and a containerd that carry it, remove the sleeps and watch the backup coverage check for a week |

## Waiting on a site visit

**[vulcanus-onsite-checks.md](vulcanus-onsite-checks.md) — cables, power and ports, in person**
The optical drive hangs on one command badly enough to drop off its SATA link,
and a disc-free reproducer now exists to measure it. Its link-down events show
8b/10b decode errors, and `sda`, one port over on the same controller, logged
link-layer failures from June to September. The checks run in order, with the
reproducer after each, and stop at the first change that helps. Since
2026-10-09 the evidence points at the drive's LibreDrive handling rather than
the cable, and rips have been clean since a fix that changed the LibreDrive
definitions in use. So the visit may not be needed. Check the spec's status
note first.


## Applications

Separate track; these do not compete with the infrastructure ordering.

| Spec | What it is |
|---|---|
| [audiobook-importing.md](audiobook-importing.md) | Getting ~440 GiB of audiobooks out of the inbox and into MusicBrainz, and moving path routing off `genres` onto `albumtypes` |
| [audiobook-cover-art.md](audiobook-cover-art.md) | A unified system for sourcing, filing and refreshing cover art. `artpath` is empty on every audiobook while 95% of the inbox carries art `fetchart` cannot see |
| [podcast-archive-context.md](podcast-archive-context.md) | Follow-up context from replacing Podgrab with Pinepods, including the feed snapshot job |
| [smb-charset-utf8.md](smb-charset-utf8.md) | Samba runs `unix charset = ISO-8859-1`, so any filename above U+00FF fails with EIO on every share. Blocks a TV rip today; latent for any title with a curly apostrophe |
| [video-library-ingest.md](video-library-ingest.md) | Ripped films stop in `import/` and never reach the library. The fix is [reelbarrow](https://github.com/DArtagan/reelbarrow), which holds the design and the application work; this spec is the deployment half: ARM's manifest hook, `kubernetes/apps/reelbarrow/`, secrets and alerts |
| [acoustid-identification.md](acoustid-identification.md) | Identifying discs MusicBrainz has no disc ID for, by fingerprinting the audio rather than the table of contents |
| [disc-ripping.md](disc-ripping.md) | Getting ARM to rip audio CD, DVD, Blu-ray and 4K reliably into the `import/` folders. CD, DVD and Blu-ray rip end to end; 4K ripped and transcoded once, through the re-encode tool, and awaits one UHD disc through ARM's own path. The drive's SATA-link drops have not recurred since job 47 |
| [arm-title-identification.md](arm-title-identification.md) | ARM names a disc from OMDb's first search result and takes its movie-or-series type from it, so Downton Abbey's season discs file as specials and promos, and as movies. A designed and measured replacement: TheDiscDB by content hash first, then ARM's CRC64 database, then OMDb results that match the disc's own words and predate it; series markers search as a series, no identity is copied between rips, and a disc with no match stays unnamed. Over 225 discs, wrong names fall from 73 to 7 |
| [arm-non-root.md](arm-non-root.md) | ARM runs as root with its files under `/root`, so upstream's setup script and UI launcher are replaced rather than used. Moving to upstream's `arm` user means device permissions, the SMB volumes' mount options, the local volume's ownership and every `/root` path |

The nine beets-flask v2.0.0-rc5 bugs that used to sit here moved to
`~/repositories/beets-flask/todos/` on 2026-08-14, decomposed one spec per bug.
That fork is set up to contribute back to `pSpitzner/beets-flask`, so the work of
reporting and fixing them belongs next to the code.

## Writing a spec

What makes these useful when opened cold, months later:

- **State what was verified and when.** "Verified 2026-08-07" beats an assertion
  with no provenance. Anything not checked should say so.
- **Record why, not just what.** A future session that knows Traefik was rejected
  on experience will not re-propose it.
- **Include the prompt.** Ending with the literal text to open a session with
  removes the work of reconstructing intent.
- **Every line is read as context.** A session opens a spec by reading all of
  it and carries it to the end, so a line that neither helps the next session
  act nor stops it repeating a mistake costs every session after. What belongs:
  where things stand and what is next, the work still to do, the decisions that
  bind it, the wrong turns it could repeat, and the prompt.
- **Collapse finished work to what still binds.** When a phase or an item
  closes, its working comes out. What stays is what later work depends on, where
  the result is now written down, and the pull request. The commits carry the
  rest, and git keeps the old text.
- **Point at `docs/` rather than restate it.** Once work has written its
  permanent facts into `docs/`, the spec names the doc and the section. Two
  copies drift, and the spec's is the one that rots.
- **Correct in place.** When a finding is overturned, rewrite the passage to say
  what is true rather than appending a correction beneath it, so no reader has to
  reconcile a claim with its refutation. A mistake a later session could
  plausibly make again also goes under the wrong turns.
- **Evidence goes beside the spec, in `<slug>.evidence.md`.** Session journals,
  measurements, traces, timelines and transcripts: what a conclusion rests on,
  rather than the conclusion. The spec states the conclusion and names the
  evidence entry, and a session opens the evidence only to re-examine one. A
  session's log entry goes there; what it changes about where things stand goes
  in the spec. The evidence file is not a spec, has no slug of its own, and is
  deleted with its spec.
- **Note decisions already made, and by whom.** Where the user has expressed a
  preference — accepting unattended major upgrades, say — record it verbatim so
  it is not relitigated.
- **Be honest about wrong turns.** Inheriting bad reasoning is worse than
  inheriting no reasoning. The promtail-to-alloy spec was the worked example
  until it was retired on 2026-08-10: it recorded that its own original
  justification — log-spam blamed on promtail — had turned out to be a Loki bug,
  and the session that acted on it went further still, discarding the spec's
  central assumption that promtail's label set had to be preserved. Neither
  correction would have been possible if the spec had only stated conclusions.
