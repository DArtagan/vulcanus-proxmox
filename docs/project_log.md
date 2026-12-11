# Completed projects

An index of finished work: the slug it used, when it landed, and where its
review happened. Newest first.

This is not a description of what changed — git carries that. What lives here is
what git does not: a registry of spent slugs, so a name is never reused, and the
address of the review discussion.

Deleted specs are recoverable: `git log --diff-filter=D -- todos/<slug>.md
todos/<slug>.evidence.md`

Each entry is `slug (date): summary`, with the review link last. Where there was
a spec to retire, the commit that retired it follows the date. A project phased
across several review cycles under one slug lists every pull request it used,
oldest first — closing and reopening a review at a phase boundary is not a new
project, so it gets no entry of its own. Entries with no review link predate the
workflow. Sub-bullets carry whatever does not fit the one-line shape.

- arm-title-selection (2026-12-11): Chose which of a disc's titles ARM transcodes by TheDiscDB's labels where it knows the disc: a featurette play-all is skipped for its labelled parts, looked for among the titles it labels first, a playlist playing one clip whole takes the clip's label, and MINLENGTH falls to a minute with a known disc's short unlabelled titles left out and recorded as `short_and_unlabelled`. A disc TheDiscDB names is looked up in OMDb for its year range and poster, a re-encode fills in a missing content hash, and a corrected title takes a completed folder of its own, a refused move failing its job. Job 79 (*Downton Abbey*, 2019) was re-encoded under it, its play-all now two featurettes and six more extras beside them. See [automatic-ripping-machine.md](automatic-ripping-machine.md), *Titles that repeat other titles*. [PR #55](https://github.com/DArtagan/vulcanus-proxmox/pull/55)
  - The clips first taken for black padding in job 79's play-all are title cards fading in and out of black, which `blackdetect` counted as black; a fix built for padding was taken out once they were measured, and the two title cards only the play-all plays are left untranscoded.
  - Accepted without a live case (Will, 2026-12-11): a new rip's short unlabelled title left out, seen only in job 79's re-encode, and a job corrected to a name already taken, held by tests against ARM's source.

- arm-title-identification (2026-12-09): Replaced ARM's naming of a video disc from OMDb's first search result with TheDiscDB by content hash, then ARM's CRC64 database, then OMDb's series search for a disc marked as a season or volume, then an OMDb result only when it is the disc's own words and predates it; a disc nothing names stays unnamed. The "Found disc" notification states the type, and a re-rip is identified afresh rather than copying an earlier job's identity. Over 225 known discs, wrong names fell from 73 to 7. See [automatic-ripping-machine.md](automatic-ripping-machine.md), *Title identification gate*. [PR #49](https://github.com/DArtagan/vulcanus-proxmox/pull/49), [PR #52](https://github.com/DArtagan/vulcanus-proxmox/pull/52)
  - Left for Will: an unnamed disc keeps ARM's type `unknown`, handled as a movie, so 20 of the corpus's 59 series came out unnamed and need their type set by hand. Typing an unnamed disc `series` when it has a series marker or is episodic cut that to 4, and typed 4 films as series (*The Animatrix*, a Johnny Carson disc, Pixar's shorts).

- handbrake-preset (2026-11-30): Reviewed ARM's HandBrake preset setting by setting and rebuilt it: HandBrake's own SVT-AV1 tuning, CRF 24 for DVDs and 26 for Blu-rays, and every audio track once as Opus in its own layout, a Blu-ray's from its lossless track, set per title by an edit to ARM. A tripwire says when ARM's image brings a HandBrake the preset wasn't reviewed against. See [handbrake-preset.md](handbrake-preset.md). [PR #44](https://github.com/DArtagan/vulcanus-proxmox/pull/44)
  - The audio edit works around a HandBrake regression nobody had reported: with every track selected, a lossless track's core is kept ahead of it. The issue and a tested fix are drafted in the repository root's `captures/handbrake-upstream/`, unposted; `todos/README.md` watches for it, under *Watching upstream*.
  - Ten raw copies were found missing stream files, carried forward to reelbarrow's `superseded-sources`, whose scan of the backlog is where they surface. The first Blu-ray with lossless audio and the first AV1 play on a client that can't decode it came after the close, and are carried forward as `transcode-first-checks`.

- transcode-cpu-contention (2026-11-09): Stopped ARM's transcodes from starving worker-1's other tenants, by running each job off CPU 0 instead of under a CPU quota, holding SVT-AV1's parallelism at 3, and giving worker-1 six vCPUs at half the default host CPU weight. See [automatic-ripping-machine.md](automatic-ripping-machine.md). [PR #36](https://github.com/DArtagan/vulcanus-proxmox/pull/36)
  - What raised the plugin's CPU wait by about a quarter from 2026-11-01 was never found; the change removes the mechanism it acted through.
- dump-stream-truncation (2026-11-08): Stopped about one streamed database dump in forty reaching the restic repository short with no error, by sleeping 60 s after every backup command's last write to outlast kubernetes#142376, and taught the restore steps to check a dump is whole before loading it. See [backups.md](backups.md). [PR #33](https://github.com/DArtagan/vulcanus-proxmox/pull/33)
  - The sleep comes out when upstream's fix ships with a Talos release; `todos/README.md` watches for it, under *Watching upstream*.
- bookdrop (2026-11-07): Deployed bookdrop, a web drop that takes a purchased ebook, a Kobo Adobe-DRM `.acsm` included, from phone or desktop into the Stump library with confirmed metadata. See [bookdrop.md](bookdrop.md). [PR #28](https://github.com/DArtagan/vulcanus-proxmox/pull/28)
  - The application, its design and its own specs are in [DArtagan/bookdrop](https://github.com/DArtagan/bookdrop); this slug was the deployment half.
- generic-device-plugin-memory (2026-11-05): Ended generic-device-plugin's degradation by raising its memory limit from 20Mi, which was smaller than its own code plus heap, to 64Mi, and alerted on it running short of memory. See [automatic-ripping-machine.md](automatic-ripping-machine.md). [PR #18](https://github.com/DArtagan/vulcanus-proxmox/pull/18)
  - It overturned generic-device-plugin-hang's GOMAXPROCS pin as the fix; the pin worked by freeing memory. Whether it is still needed is carried forward as `generic-device-plugin-gomaxprocs`, and the CPU contention found on worker-1 as `transcode-cpu-contention`.
- generic-device-plugin-hang (2026-10-03): Stopped generic-device-plugin degrading and being reaped every few hours, by pinning its Go runtime's parallelism instead of capping its CPU, and alerting on its GC pause. See [automatic-ripping-machine.md](automatic-ripping-machine.md). [PR #10](https://github.com/DArtagan/vulcanus-proxmox/pull/10)
  - The upstream report it produced is carried forward as `generic-device-plugin-upstream`.
- soft-serve (2026-09-27): Soft Serve as a private git server on the LAN and tailnet, mirroring every GitHub repository that is not a fork, archived or not, with an hourly job that is also the watch. See [git.md](git.md). [PR #14](https://github.com/DArtagan/vulcanus-proxmox/pull/14)
- filtering-dns (2026-09-14): Ad-blocking, privacy and security DNS for the LAN, the cluster, the tailnet and family devices, through Cloudflare Zero Trust Gateway. See [dns-filtering.md](dns-filtering.md). [PR #6](https://github.com/DArtagan/vulcanus-proxmox/pull/6)
  - The image's sortable tag, non-root support and argument-honouring entrypoint went upstream as [mrrfv/cloudflare-gateway-pihole-scripts#263](https://github.com/mrrfv/cloudflare-gateway-pihole-scripts/pull/263).
- worktree-direnv-hook (2026-09-14): Gave each worktree its own hooks directory, then taught `deploy` to work from any worktree and `review-close` to remove the worktree and its base branch. See [CLAUDE.md](../CLAUDE.md). [PR #9](https://github.com/DArtagan/vulcanus-proxmox/pull/9)
  - The slug carries two reviews: [PR #7](https://github.com/DArtagan/vulcanus-proxmox/pull/7) landed the hooks directory, and the branch was then reused rather than retired. Slugs are meant to be spent once; this one was not.
- mumble-over-tailnet (2026-09-13): Granted Mumble on the tailnet, so it and the VPN stop being mutually exclusive. See [tailnet.md](tailnet.md). [PR #8](https://github.com/DArtagan/vulcanus-proxmox/pull/8)
- dnsomatic-replacement (2026-09-10): Replaced DNS-O-Matic with `cloudflare-ddns` talking to the Cloudflare API directly, on a token scoped to the one zone. See [network.md](network.md). [PR #5](https://github.com/DArtagan/vulcanus-proxmox/pull/5)
- treefmt (2026-09-01): Put every formatter behind one `treefmt` command, and named encrypted files `*.sops.yaml` so it can skip them. See [CLAUDE.md](../CLAUDE.md). [PR #4](https://github.com/DArtagan/vulcanus-proxmox/pull/4)
- review-workflow (2026-08-29): Branch-per-project reviews, on a pull request against a base frozen at the fork point. See [CLAUDE.md](../CLAUDE.md). [PR #1](https://github.com/DArtagan/vulcanus-proxmox/pull/1)
- disc-ripping-reliability (2026-08-25, `f85c527`): Gated the ripper on udev media properties rather than drive status.
- proxmox-cpu-type (2026-08-18, `8d5c017`): Gave the VMs the host CPU instead of a 2008-era model. See [talos.md](talos.md).
- control-plane-memory (2026-08-17, `52a5b7f`): Resized the control plane and documented how it is sized. See [talos.md](talos.md).
- beets-flask-upstream-bugs (2026-08-15, `3452836`): Nine bugs found running beets-flask v2.0.0-rc5, collected for upstream.
  - Relocated rather than completed here — they are tracked as contribution specs in the `beets-flask` fork. The slug is spent regardless.
- promtail-to-alloy-prompt (2026-08-10, `372c0ea`): Replaced promtail and Loki with Alloy shipping OTLP to VictoriaLogs. See [logging.md](logging.md).
