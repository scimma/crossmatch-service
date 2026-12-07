---
title: "LSDB 0.12 Upgrade - Plan"
type: chore
date: 2026-12-07
topic: lsdb-0-12-upgrade
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# LSDB 0.12 Upgrade - Plan

## Goal Capsule

- **Objective:** DEV and PROD run on the current LSDB release line (0.12), with crossmatch results unchanged. Later LSDB fixes and catalog-format changes then stay a small step rather than a multi-release jump.
- **Means:** retarget the unmerged lsdb 0.11.2 PR, scimma/crossmatch-service#134, to 0.12. It is rebased onto main and ships as its own release (KTD1, KTD2).
- **Product authority:** the maintainer. They merge, tag the release, and approve the PROD promotion. Claude prepares the branch and PR, runs the live check, opens the gitops MRs and runs the DEV replay. If this plan disagrees with the project's `CLAUDE.md` or the user's global instructions, those win.
- **Execution profile:** one app PR (#134) carrying U1-U3. Then a release PR (U4) and gitops MRs (U5, U6) follow the project's existing release flow, not a split of this change.
- **Stop conditions:** stop and report if the lock compile cannot resolve without upgrading a package beyond lsdb, hats, nested-pandas and pyarrow (KTD3). Stop and report if any catalog fails the live check twice (KTD5), or if the replay shows a difference that cannot be explained (R7).
- **Who finishes:** Claude builds U1-U3, opens the release PR and gitops MRs, and runs the replays. The maintainer merges every PR and MR, pushes the release and PROD tags, and applies the PROD Applications.
- **Open blockers:** none. The force-push of the rebased branch to `bot` waits for the user's OK at that step (Open Questions).

---

## Product Contract

### Summary

Move the service from lsdb 0.11.0 to lsdb 0.12.0, hats 0.12.0 and nested-pandas 0.7.4. pyarrow moves to 26 as a transitive dependency. Do it by reworking #134 instead of opening a new PR. Ship it alone as release 0.20.0, and promote it to PROD only after a DEV replay against a 0.19.1 baseline shows no unexplained differences.

### Problem Frame

PROD runs lsdb 0.11.0, which is two patch releases and one minor release behind. #134 was opened on 2026-11-13 to take the stack to 0.11.2. It was held until 0.19.0 reached PROD, which happened on 2026-12-04. It now conflicts with main, and its body describes a SkyMapper outage that #136 and #137 have since fixed.

On 2026-11-30 the LSDB team released lsdb and hats 0.12.0 and nested-pandas 0.7.4 (issue #133). The minor bump marks the end of hats support for the legacy `properties` file. Upstream fixes, including hats's fix for reading pixel directories over HTTP, now land on 0.12. Shipping 0.11.2 first would mean two replays and two PROD rollouts for an intermediate version nobody needs.

### Key Decisions

- **Rework #134 rather than replace it or ship 0.11.2 first.** One PR, one release and one replay. Governs R5. (session-settled: user-directed — chosen over closing #134 for a fresh PR, and over shipping 0.11.2 then 0.12 as two releases: the 0.11.2 to 0.12.0 delta is small for the calls this service makes, and the replay is the costly step)
- **A version bump only.** New LSDB features such as `CrossMatchStream`, top-level `lsdb.crossmatch` and `how='outer'` are not adopted. Governs R3. (session-settled: user-approved — chosen over measuring or adopting new LSDB features during the 0.11.2 planning: those change behavior and deserve their own decision)
- **Its own release.** No feature work rides along. Governs R6. (session-settled: user-approved — chosen over bundling with other changes: a replay difference then has one cause)
- **The DEV replay gates PROD.** Governs R7. (session-settled: user-approved — chosen over a test-suite-only check: version skew and remote-read changes do not show up in unit tests, and the replay is how 0.11.0 and the SkyMapper fix were gated)
- **Exact pins, and a newer patch restarts the gate.** The stack is pinned to exact versions, as every pin site already is. Governs R8.
- **The startup skew check is not widened.** It compares lsdb, hats, numpy, pandas and the Dask serialization packages, but not pyarrow or nested-pandas. App and Dask stay aligned by running the same image tag, as #134 already accepted. Governs R2.

### Requirements

**Versions**

- R1. Every pin site carries lsdb 0.12.0, hats 0.12.0 and nested-pandas 0.7.4: the base requirements, the lock, and the local Dask services' extra packages. The lock resolves pyarrow to a 26.x release. These are the starting pins, and a newer patch adopted under R8 replaces the matching pin at every site.
- R2. The app and the Dask cluster run the same versions of the whole stack, and DEV logs `Dask cluster verified` after rollout.

**Behavior**

- R3. Crossmatch behavior is unchanged: the same catalogs, payload columns, radius, match modes and inner-join semantics.
- R4. Every configured catalog opens with all of its payload columns through the app's own loader on the new stack: Gaia DR3, DES Y6 Gold, DELVE DR3 Gold, SkyMapper DR4, and Euclid DR1 MER Deep and Wide. SkyMapper's open, which skips the point map, must stay well within the 4 GiB DEV worker memory limit. It measured 345 MiB on 0.11.0.

**PR and release**

- R5. #134 is rebased onto main and retitled for 0.12. Its body and plan describe the 0.12 upgrade, and the stale SkyMapper-outage section is removed.
- R6. The upgrade ships alone as release 0.20.0, with its `CHANGELOG.md` entry under `[Unreleased]` until the release is cut.

**Rollout gate**

- R7. Before PROD, a DEV replay of a PROD alert sample on 0.20.0 is compared with a baseline replay of the same sample on 0.19.1, per `docs/runbooks/crossmatch-replay.md`. Every difference is explained in the gitops PROD promotion MR.
- R8. If a newer lsdb, hats or nested-pandas patch in the same lines ships before the release is tagged, the stack is re-pinned and R4 and R7 are redone. After the tag, a newer patch is a separate patch release.

### Acceptance Examples

- AE1. **Covers R7.** **Given** a replay difference whose catalog shows a transient read flag, **when** the replay is re-run, **then** the difference counts only if it persists. Re-runs of transient flags were already the practice for 0.11.0.
- AE2. **Covers R4, R7.** **Given** a SkyMapper match that differs only because the source sits in a different partition margin, **when** it is explained in the promotion MR, **then** it does not block promotion. That was the accepted margin outcome of the SkyMapper gate.

### Success Criteria

- The in-container test suite passes, run with `BABAMUL_ENABLED=false`, and `makemigrations --check` is clean.
- The `lock-drift` and `pytest` checks are green on the PR.
- The DEV replay shows no unexplained differences, and SkyMapper produces matches rather than being skipped.
- On the first Rubin night after PROD promotion, batches complete with no FAILED alerts. Every enabled catalog whose footprint that night's batches overlap records matches. A catalog skipped with "Catalogs do not overlap" is normal and does not count against this check. The slowest batch stays well under the 480 s soft limit (115 s on 0.19.1).

### Scope Boundaries

- Adopting any new LSDB capability (`CrossMatchStream`, `how='outer'`, `load_extension`).
- Widening the startup skew check to pyarrow or nested-pandas.
- DELVE DR3 Gold opening with no margin catalog. This predates the change.
- The six summary and llms.txt tests that fail when Babamul is enabled locally. This predates the change.
- Running the replay or the live catalog check in CI.
- Removing the SkyMapper loader's dependence on lsdb's private `_read_dataset`.

### Dependencies / Assumptions

- Every catalog root, primary catalog and default margin the service reads publishes `hats.properties`. Checked on 2026-12-07 against the configured S3 and data.lsdb.io URLs. hats 0.12.0 no longer reads the legacy `properties` file, so a provider that removes `hats.properties` would break that catalog.
- lsdb 0.12.0 keeps the private `_read_dataset` used for SkyMapper, unchanged from 0.11.x, and `hats.read_hats` keeps `read_moc`. Checked against the upstream 0.12.0 sources on 2026-12-07.
- The PROD rollout happens between Rubin nights, as earlier upgrades did. No special maintenance window is planned.
- The Dask cluster's Python stays 3.12, which the 0.12 packages support (they require 3.11 or later).

### Sources / Research

- scimma/crossmatch-service#134: the existing branch `chore/lsdb-0-11-2-upgrade` in worktree `../crossmatch-service-wt-lsdb0112`. It touches only pins, the lock, compose, comments, `CHANGELOG.md`, the pin convention doc and its plan, with no Python change.
- scimma/crossmatch-service#133: the comment from 2026-12-01 announcing 0.12.0 and the end of `properties` support.
- Upstream release notes: lsdb v0.12.0 (only empty-margin validation changed in the loader), hats v0.12.0 (#784 removes `properties` support, #794 fixes reading pixel directories over HTTP), and nested-pandas v0.7.4 (tensor setitem, and reading only the requested struct fields).
- `docs/plans/2026-11-13-1345-chore-lsdb-0-11-2-upgrade-plan.md` on the #134 branch, and `docs/plans/2026-09-24-1207-chore-lsdb-0-11-upgrade-plan.md`: the prior upgrade plans.
- `docs/solutions/conventions/dependency-pin-upgrade-pattern-2026-05-12.md`: the pin-site and Dask-alignment convention.
- `docs/runbooks/crossmatch-replay.md`: the baseline-versus-candidate replay used for R7.
- `crossmatch/core/dask.py`: the startup skew check (`_VERSION_CHECK_PACKAGES`, `_OFF_BOUNDARY_PACKAGES`).
- `crossmatch/matching/catalog.py`: the `skip_point_map` open through `_read_dataset` (lines 11 and 168-170).

---

## Planning Contract

**Product Contract preservation:** Product Contract unchanged. Its three Deferred-to-Planning questions are answered by KTD3, KTD4 and KTD6, and that subsection is removed.

### Key Technical Decisions

- KTD1. **Rebase #134 onto main in its worktree, then force-push the branch to `bot`.** The rebase keeps #134's two commits on top of main's history. Merging main into the branch would leave a merge commit in the PR. The force-push needs the user's OK at that moment under the global git rules. Implements the rework Key Decision (governs R5).
- KTD2. **This plan replaces the 0.11.2 plan on the branch.** The branch removes `docs/plans/2026-11-13-1345-chore-lsdb-0-11-2-upgrade-plan.md` and adds this plan, so one PR carries one plan and no tracked plan describes a 0.11.2 release that never shipped. The main checkout's untracked copies of both plans must be moved aside before the user's `git pull` after merge.
- KTD3. **Plain recompile, with no `--upgrade`.** Only the three LSDB pins change in the base requirements. pip-compile then moves pyarrow 24.0.0 to 26.0.1 on its own. fsspec stays at 2026.4.0, held by s3fs 2026.4.0, which already satisfies nested-pandas 0.7.4's `fsspec>=2026.2.0`. A resolution blocker outside those four packages stops the work under the Goal Capsule's stop condition and goes to the user. If the user approves, the fix is `--upgrade-package` for that one package only, as the 0.11.0 upgrade did for db-dtypes, never a blanket upgrade. The compile runs under `python:3.12.12` with `pip<26.2` and pip-tools, matching `.github/workflows/lock-drift.yml`, because the host Python environments are broken.
- KTD4. **Only `CHANGELOG.md` conflicts in the rebase.** Keep main's `[0.19.1]` block and compare links, and rewrite the branch's entry under `[Unreleased]` for 0.12. `docker/docker-compose.yaml` and the pin convention doc merge cleanly. The convention doc's example section is retitled from 0.11.2 to 0.12.
- KTD5. **The live catalog check runs locally from the rebuilt branch image, never inside DEV or PROD pods.** It reuses #134's throwaway method: open each catalog through the app's own loader, check every payload column, build the coverage map, and crossmatch probe alerts placed 0.1 arcsec from real catalog sources. It runs under `docker run --memory=4g` so SkyMapper's open is measured against the DEV worker limit. A catalog that fails is retried once. A second failure blocks the release, because production would only log and skip that catalog. Results go in the PR body, not the repo. Governs the check for R4.
- KTD6. **pyarrow 26.0.1 and fsspec 2026.4.0 are the expected resolution.** The lock diff against main should be exactly hats, lsdb, nested-pandas and pyarrow. Any other moved line is investigated before commit.
- KTD7. **The replay follows `docs/runbooks/crossmatch-replay.md` unchanged.** `replay_compare` already flags a catalog skipped after read failures, in either snapshot, in its Comparability section. A skip flag that survives one re-run is a difference to explain under R7.
- KTD8. **Rollback is a tag revert.** No migration ships, so rolling back means pointing the image tags back to 0.19.1: on DEV in one gitops commit, and on PROD by re-pointing the four Applications to the previous PROD tag, with Dask applied first. Matches already stored or published to Hopskotch under 0.20.0 are not withdrawn; R3 says they match 0.19.1's anyway.

### Assumptions

- data.lsdb.io and the S3 buckets keep publishing `hats.properties` through the rollout (checked 2026-12-07).
- The 0.19.1 baseline replay can run on DEV at any time before the DEV image bump merges.

### Risks & Dependencies

- **SkyMapper's private-API path.** `matching/catalog.py` imports lsdb's private `_read_dataset` at module level. If that import broke, every worker would fail to import the module, not just lose SkyMapper. `crossmatch/tests/test_catalog_validation.py` checks its signature against the real installed lsdb in CI, and it is unchanged in 0.12.0.
- **hats's HTTP pixel-directory change** touches only SkyMapper's read path. The live check (KTD5) and the replay (KTD7) cover it.
- **Unguarded packages.** pyarrow and nested-pandas are outside the startup skew check (governed by the skew Key Decision). Same-tag lockstep on DEV, with Dask first, is the protection.
- **nested-pandas 0.7.4 caps pandas below 3.2.** This doesn't affect this upgrade, but it blocks a future pandas move until nested-pandas lifts the cap.

---

## Implementation Units

### U1. Rebase #134 onto main and re-pin to 0.12

- **Goal:** the branch sits on current main and pins the 0.12 stack at every pin site.
- **Requirements:** R1, R5, R6.
- **Dependencies:** none.
- **Files:**
  - `crossmatch/requirements.base.txt`
  - `crossmatch/requirements.lock`
  - `docker/docker-compose.yaml`
  - `CHANGELOG.md`
  - `docs/solutions/conventions/dependency-pin-upgrade-pattern-2026-05-12.md`
  - `docs/plans/2026-11-13-1345-chore-lsdb-0-11-2-upgrade-plan.md` (removed)
  - `docs/plans/2026-12-07-0936-chore-lsdb-0-12-upgrade-plan.md` (added)
- **Approach:**
  1. Rebase `chore/lsdb-0-11-2-upgrade` onto main in `../crossmatch-service-wt-lsdb0112`, resolving `CHANGELOG.md` per KTD4.
  2. Set lsdb 0.12.0, hats 0.12.0 and nested-pandas 0.7.4 in the base requirements, and rewrite the comment block above them for the 0.12 constraints.
  3. Recompile the lock per KTD3 and check its diff per KTD6.
  4. Update both `EXTRA_PIP_PACKAGES` strings in the compose file to the same three versions.
  5. Rewrite the `[Unreleased]` entry and retitle the convention doc's example for 0.12.
  6. Swap the plan docs per KTD2.
- **Patterns to follow:** commit 87e1853 on the branch (the 0.11.2 pin change), and `docs/solutions/conventions/dependency-pin-upgrade-pattern-2026-05-12.md`.
- **Test expectation:** none -- pins and docs only; U2 runs the suite against them.
- **Verification:** a second compile reproduces the lock byte for byte, and the lock diff against main is the four expected packages.

### U2. Rebuild the image and run the suite

- **Goal:** the rebuilt image carries the 0.12 stack, and the existing tests pass against it.
- **Requirements:** R1, R3.
- **Dependencies:** U1.
- **Files:** no edits. The tests that exercise the real libraries are:
  - `crossmatch/tests/test_catalog_validation.py`: the `_read_dataset` signature guard. It catches a renamed private loader, but not a hats keyword change, which U3 covers.
  - `crossmatch/tests/test_dask_version_check.py`: the skew check, run against the installed lsdb and hats.
  - `crossmatch/tests/test_payload.py`: JSON-native output from pyarrow-backed columns. This is the pyarrow 26 tripwire.
- **Approach:** rebuild the dev image from the branch and confirm the installed versions inside the container before reading test results. Run the full suite in the container with `BABAMUL_ENABLED=false`, then `makemigrations --check`.
- **Execution note:** smoke-first. Confirm that the container reports lsdb 0.12.0, hats 0.12.0, nested-pandas 0.7.4 and pyarrow 26.0.1 before trusting a green run.
- **Test scenarios:** existing suite only. No new tests (scope non-goal below).
- **Verification:** the suite passes, and `makemigrations --check` reports no changes.

### U3. Live catalog check and PR update

- **Goal:** every configured catalog is shown working on the new stack, and #134 describes the 0.12 upgrade.
- **Requirements:** R4, R5.
- **Dependencies:** U2.
- **Files:** none in the repo. The check script lives in the session scratchpad (KTD5).
- **Approach:**
  1. Run the live check per KTD5 for Gaia DR3, DES Y6 Gold, DELVE DR3 Gold, SkyMapper DR4, and Euclid DR1 MER Deep and Wide.
  2. Record per catalog: whether it opens with all payload columns, the coverage area, probe matches, and SkyMapper's peak memory.
  3. With the user's OK, force-push the rebased branch to `bot` (KTD1).
  4. Retitle #134 for 0.12, and rewrite its body with the 0.12 change summary, the results table and the rollout steps. Drop the SkyMapper-outage section. The body stays ASCII-only.
- **Test scenarios:**
  - Each catalog opens with every payload column, and every probe alert gets its expected source.
  - Euclid Deep and Wide cover about 114 and 2468 deg² and can return more than one match per alert, as on 0.11.2.
  - SkyMapper opens without reading its point map, and stays far under 4 GiB (345 MiB on 0.11.0).
- **Verification:** all six catalogs pass, the force-push happened only after the user's OK, and #134's `lock-drift` and `pytest` checks are green. A PR showing no checks is not green.

### U4. Release 0.20.0

- **Goal:** the maintainer can tag v0.20.0 so the image is built.
- **Requirements:** R6, R8.
- **Dependencies:** #134 merged.
- **Files:** `CHANGELOG.md`.
- **Approach:**
  1. On a `release/0.20.0` branch, rename `[Unreleased]` to `[0.20.0]` with the release date, and add a fresh empty `[Unreleased]` and the compare links, as commit c197591 did for 0.19.1.
  2. If a newer patch in the same lines has shipped by now, re-pin first and redo U2 and U3 (R8).
  3. The maintainer merges, then tags and pushes `v0.20.0`, which builds the image.
- **Test expectation:** none -- changelog only.
- **Verification:** the `0.20.0` image exists in the registry.

### U5. DEV rollout behind the replay gate

- **Goal:** DEV runs 0.20.0, and the replay shows no unexplained difference from 0.19.1.
- **Requirements:** R2, R7, AE1, AE2.
- **Dependencies:** a PROD sample exported, a baseline replay on DEV at 0.19.1, and U4's image.
- **Files (gitops repo):** `apps/dask/values-dev.yaml` and `apps/crossmatch-service/values-dev.yaml`.
- **Approach:**
  1. Export a PROD sample (seed `lsdb-0-12`), per runbook section 1.
  2. Take the baseline replay on DEV at 0.19.1, per runbook section 2. This must happen before step 3's MR merges.
  3. Open one gitops MR that bumps both DEV image tags to 0.20.0. Dask rolls first, and the app follows after `Dask cluster verified`.
  4. Take the candidate replay and compare it (KTD7).
  5. Explain every difference, re-running transient flags once (AE1).
- **Test scenarios:**
  - Covers AE1. A difference whose catalog shows a transient flag is re-run once, and it counts only if it persists.
  - Covers AE2. A SkyMapper difference caused only by a different partition margin is explained, not blocking.
  - The compare report's Comparability section shows no catalog skipped after a read failure in either snapshot, or the skip was re-run once and explained.
- **Verification:** workers log `Dask cluster verified` on 0.20.0, and the compare report has every difference explained.

### U6. PROD promotion and first-night check

- **Goal:** PROD runs 0.20.0 and passes its first Rubin night.
- **Requirements:** R2, R7, and the first-night success criterion.
- **Dependencies:** U5 passed.
- **Files (gitops repo):** `apps/dask/values-prod.yaml` and `apps/crossmatch-service/values-prod.yaml`, plus the PROD Applications' `targetRevision` per `docs/prod-promotion-runbook.md`.
- **Approach:**
  1. Open a promotion MR with the U5 compare explanations.
  2. The maintainer merges it, tags it, and applies the Applications, Dask first. Claude gives the exact `kubectl apply` commands.
  3. After the first Rubin night, check FAILED alerts, matches per enabled catalog against the night's footprint, and the slowest batch.
  4. If a rollback trigger fires, propose the KTD8 revert to the user.
- **Rollback triggers:** any FAILED alert, or an enabled catalog with no matches while the night's alerts overlap its footprint.
- **Test expectation:** none -- deployment. The first-night success criterion is the check.
- **Verification:** the first-night success criterion holds, and the result is commented on #133.

---

## Verification Contract

| Gate | How | Unit |
|---|---|---|
| Lock reproducible | Recompile per KTD3 twice; the outputs are identical, and the diff against main moves only hats, lsdb, nested-pandas and pyarrow | U1 |
| Installed versions | Print lsdb, hats, nested_pandas and pyarrow versions inside the rebuilt image | U2 |
| Test suite | `docker compose --env-file docker/.env -f docker/docker-compose.yaml run --rm --no-deps -e BABAMUL_ENABLED=false celery-worker sh -c 'pip install -q -r requirements.dev.txt && python -m pytest'` | U2 |
| Migrations | `python manage.py makemigrations --check` in the same container reports no changes | U2 |
| Live catalogs | All six catalogs pass KTD5, and SkyMapper stays far under 4 GiB | U3 |
| CI | `lock-drift` and `pytest` green on #134 | U3 |
| Replay | `replay_compare` report with every difference and every Comparability flag explained | U5 |
| First night | The first-night success criterion | U6 |

No formatter applies: the change touches no Python files.

---

## Definition of Done

- #134 is rebased, carries the 0.12 pins and this plan, has green CI, and is merged by the maintainer.
- v0.20.0 is tagged, and its image is built.
- DEV runs 0.20.0 for app and Dask, and the replay compare is fully explained.
- PROD runs 0.20.0, and its first Rubin night meets the success criteria, or the KTD8 rollback has been proposed with the trigger stated.
- The live-check script and replay files stay in the session scratchpad and are not committed. No leftover experimental edits are in the diff.

---

## Open Questions

- **Gate on U3:** the force-push of the rebased branch to `bot` needs the user's OK at that moment.
- **Gate on U4 to U6:** each merge, tag and PROD apply is the maintainer's.

### Scope non-goals considered and not built

- **A test that `hats.read_hats` still takes `read_moc`.** The live check proves it for this upgrade, and hats 0.12.0 keeps the keyword. Revisit it if a future bump skips the live check.
- **Pinning pyarrow directly.** The lock already fixes it, and nested-pandas's floor keeps it at 26 or later. Revisit it if pyarrow and nested-pandas need to move separately.
