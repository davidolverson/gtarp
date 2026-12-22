# FiveM cut: preparation plan (nothing cut yet)

Status 2026-12-21: **plan only.** No file has been deleted, moved or disabled. Every phase below needs David's explicit go, because the first real change alters how the live FiveM server is updated. Written by the PALM6 VI:MP seat on the non-deploying branch `research/gta6-courier-win-20261221`. The inventory it builds on is `docs/GTA6-FIVEM-CUT-INVENTORY.md`.

David, 22:11Z: "we not doing fivem we doing gta 6".

## PARKED 2026-12-21 23:41Z

**NEVER MERGE INTO FIVEM (Judge, 2026-12-21 00:09Z, GO on 07bf0f6 for the lab only):** this branch deletes the FiveM (Qbox) bridges of palm6_store, palm6_evidence, palm6_robbery and palm6_mdt. It must never be merged into `BlacklineDevs/palm6-server` main while FiveM runs there, even while the deploy is frozen: a manual deploy would break live C&R and the store. The VI:MP versions stay separate resources or go to a separate repo.

David: payments don't matter now, and Palm6 won't host any time soon. Phase 0 (tag) and phase 1 (freeze, merged on `BlacklineDevs/palm6-server` main at b923f4e by GK; 0 runs) stay as they are. Phases 2-7 are parked; phase 2 is on the research branch (23fdb3c), unmerged. D2 (archive) is blocked: the DB credential on file is refused. The live FiveM server's status is unconfirmed: TCP is open, but HTTP resets at the July address.

## Status 2026-12-21 23:45Z

**The live deploy repo is `BlacklineDevs/palm6-server`, not this repo.**
- `davidolverson/gtarp` is a fork of `BlacklineDevs/palm6-server`. It has no deploy secrets, so its workflow cannot reach the box.
- The live FiveM deploys run from `BlacklineDevs/palm6-server` `main`, last at `b33ddf6` on 2026-08-04.
- The line numbers below refer to this fork's copy of the same files.

**Rulings** (Judge's decisions under David's 22:14Z "you do it all"):
- D1: FREEZE.
- D2: ARCHIVE (one dated, hashed, read-only dump).
- D3: KEEP all keys and secrets until an actual shutdown.

Progress:
- **Phase 0 done:** annotated tag `fivem-final-2026-12-21` on `BlacklineDevs/palm6-server@b33ddf6`. The same tag also sits on the fork at `9d596bb`; it is harmless.
- **Phase 1 pushed for review:** branch `chore/freeze-fivem-deploy` at `b923f4e` (parent `b33ddf6`) on `BlacklineDevs/palm6-server`.
  - It is one file: the deploy trigger becomes `workflow_dispatch` only.
  - All 7 workflows there are dispatch-only at that head.
  - The branch and tag pushes started 0 runs.
  - GK merges after Judge's GO. Phase 2 must not merge before it.
  - The fork's `b696472` freezes nothing live and stays unmerged.
- **D2 blocked:** the only production DB credential on file is refused (ERROR 1045), so it is dead, or the DB moved with the panel. No dump was made. The current host and credentials are needed.

## 0. Why the order matters (read first)

These facts were checked in the repo for this plan:

1. **`main` auto-deploys to the live FiveM server.**
   - `.github/workflows/deploy-custom-layer.yml` runs on every push to `main` that touches `resources/**` or `custom.cfg`.
   - It mirrors `resources/[custom]/` over SFTP and uploads `custom.cfg` (`UPLOAD_CUSTOM_CFG`, default `true`).
   - It patches the live `ox_inventory` items and `qbx_core` vehicle prices, then restarts FXServer through Pterodactyl.
   - Any cut merged to `main` therefore lands on the live server within minutes.
2. **Deleting a resource does not delete it on the server.**
   - The mirror runs without `--delete` (`MIRROR_DELETE` defaults to `false`), so a resource removed from the repo keeps running on the server with its old code.
   - `custom.cfg` is uploaded, though. Removing an `ensure` line therefore stops the resource on the next restart, while its files stay on the box.
3. **Hidden dependencies.**
   - `palm6_courier/fxmanifest.lua:29` depends on `qbx_economy_overrides`. So do the police, ambulance, civilian_jobs and ox_inventory overrides.
   - Cutting `qbx_economy_overrides` first would stop `palm6_courier` from starting on FiveM.
4. **The VI:MP lab still uses FiveM-shaped pieces.**
   - `tools/gta6/city.py:14` reads `[config_overrides]/ox_inventory_overrides/data/items.lua`.
   - Every lab manifest uses `game 'gta5'` and oxmysql.
   - Cutting those breaks the GTA VI test harness, not only FiveM.
5. **A workflow-only change does not trigger a deploy.**
   - The trigger's `paths` filter covers only `resources/**` and `custom.cfg`.
   - A commit that edits only `.github/workflows/` does not run the deploy. That makes phase 1 safe to land on its own.

## Decisions only David can make (before phase 1)

| # | Decision | Why it blocks |
|---|---|---|
| D1 | What happens to the live FiveM server: keep it running frozen on its current code, or shut it down? (Players, staff, and any FiveM-side Tebex listing.) | Decides whether phase 1 is "freeze" or "shut down", and whether anyone must be told first |
| D2 | FiveM production database: keep it as an archive, migrate characters/economy to GTA VI, or start fresh? | Decides whether `palm6_dbmigrate`, the `citizenid` keys and `tools/rename-tables-to-palm6.sql` matter at all |
| D3 | The Cfx.re/txAdmin license key and the Pterodactyl panel: keep or retire? | Secrets in GitHub (`SFTP_PASSWORD`, `SFTP_SSH_KEY`, `PTERO_API_KEY`) should be revoked once nothing deploys |

## Phases

Each phase is one reviewable commit on a branch, reviewed by another seat, and merged only with David's go.
- **Verify** names the checks that must pass.
- **Rollback** is always `git revert <sha>`, plus the pre-cut tag below.

### Phase 0: snapshot (no behaviour change)
- Tag the last FiveM state: `git tag fivem-final-<date> origin/main` and push the tag. Every cut file stays recoverable from it.
- Verify: `git ls-remote --tags origin fivem-final-*`.

### Phase 1: stop `main` from reaching the live server (needs D1)
- **Freeze path.** Change the workflow trigger to `workflow_dispatch` only, so it never runs on push. Keep the file for an emergency manual deploy.
- **Shut-down path.** Same trigger change, and stop the server from the Pterodactyl panel. This is a manual owner action, not a seat action, and needs a board line first.
- Files: `.github/workflows/deploy-custom-layer.yml` (the `on:` block only).
- Verify:
  - The commit touches only `.github/`, so it cannot deploy (fact 5).
  - After merge, the Actions tab shows no run for that push.
  - The next push that touches `resources/**` also shows no run.
- **Until phase 1 is merged, no later phase may merge to `main`.**

### Phase 2: move what the GTA VI lab still needs out of FiveM folders

**Done on the research branch (lab only, non-deploying), awaiting review.**
- `catalog/items.lua` is now the catalog's neutral home, outside `resources/`, so the FiveM deploy never uploads it. `city.py` reads it.
- The FiveM copy stays in place for the live server and `tools/patch-ox-items.sh` until phase 4.
- `tools/gta6/check_lab_sources.py` runs at the top of every `labrun.sh fresh`, before the DB is touched. It refuses to build if any lab source mentions `[config_overrides]`/`ox_inventory_overrides`, or if the two catalog copies differ.
- Evidence (`tools/gta6/captures/win-20261221/phase2/`):
  - The 9 generators produce byte-identical output before and after: 53 files, `generated-sha256.txt`.
  - The store lab boots through the guard with `wrapper_rc=0`.
  - `panels.py` replays that boot log 8/8. Its inventory panel shows "MDT Tablet" from the moved catalog. It was run with the installed Chrome through `run_panels_chrome.py.txt`, because Playwright has no bundled browser on this PC.
- Mutants:
  - m40 (`city.py` pointed back at the FiveM path): `fresh` refuses.
  - m41 (the FiveM copy drifts): `fresh` refuses.

Original plan:
- Move `ox_inventory_overrides/data/items.lua` (the item catalog) to a neutral home such as `resources/[custom]/palm6_items/` or `tools/gta6/`. Point `tools/gta6/city.py:14` at it.
- Verify: every lab generator still passes with `wrapper_rc=0`:
  - `city.py` and `panels.py` (via the other labs)
  - `courier_lab.py`
  - `bank_lab.py`
  - `identity_lab.py`
  - `market_lab.py`
  - `heist_lab.py`
  - `store_lab.py`
  - `payout_race.py`
  - `vault_race.py`
- Also grep that nothing outside the old folder reads the old path.
- No FiveM runtime change yet. The old `items.lua` stays until phase 4.

### Phase 3: cut resources that only exist for GTA V assets
- Remove:
  - `mystudio_props`, `palm6_props` (streamed `.ydr/.ytyp`)
  - `prop_spawn` (dev-only raw natives)
  - `palm6_dealership` (GTA V spawn names; patches live `qbx_core/shared/vehicles.lua`)
- Remove their `ensure` lines (`custom.cfg:122,180-186`), `tools/patch-vehicle-prices.sh`, and the vehicle-price step of the workflow upload job.
- Known reference: `palm6_devtest/server/main.lua:292-300` reads `palm6_dealership` only behind `resourceUp(...)`. It degrades and does not break; tidy it in the same commit.
- Verify:
  - `grep -rn "palm6_dealership\|palm6_props\|mystudio_props\|prop_spawn"` finds only docs or history.
  - The lab suite passes.

### Phase 4: cut the qbx/ox override layer
1. First remove the `qbx_economy_overrides` dependency from `palm6_courier/fxmanifest.lua`. Check it still boots in the courier lab (`courier_lab.py`, both boots).
2. Then remove the 7 resources under `resources/[custom]/[config_overrides]/`, after phase 2 has moved `items.lua` out.
3. Remove:
   - their `ensure` lines (`custom.cfg:78-84`)
   - the `qbx:*` convars (`custom.cfg:26-45`)
   - the qbx recipe ACE lines (`custom.cfg:224-236`)
   - `tools/patch-ox-items.sh` and the ox items step of the workflow
- Note: resource code still reads economy values (starting cash, paychecks). Before this phase, list every consumer of the `qbx:*` convars and decide their GTA VI source. That decision belongs to the economy bridge work, not this cut.
- Verify:
  - `grep -rn "_overrides"` in `resources/` and `tools/` finds nothing live.
  - The lab suite passes.

### Phase 5: FiveM infrastructure and docs (after D3)
- Delete or archive:
  - the workflow itself
  - `DEPLOY.md`
  - `server.cfg.example` (the txAdmin qbox-lean reference)
  - the FiveM security convars (`custom.cfg:63-67`)
  - `tools/rename-tables-to-palm6.sql`
  - `palm6_dbmigrate`, if D2 says the FiveM database is archived
- Move the FiveM-only docs to `docs/archive/fivem/` instead of deleting them. They are listed in the inventory, section 3.
- Revoke the deploy secrets in GitHub and the panel (D3).
- Keep the Tebex guard comments in `palm6_store` and `sql/0050`. They explain why the store refuses to run on FiveM, which stays true for any future fork.

### Phase 6: port, don't cut (normal engineering, no David go needed per item)
- Move the direct FiveM/Qbox calls behind bridges (inventory section 2(b)):
  - `palm6_ui` and `palm6_pumpcoin` NUI calls
  - `palm6_chopshop` and `palm6_insurance` SQL on `player_vehicles`
  - `palm6_cityfeed`'s txAdmin hook
  - `palm6_devtest`'s `ox_inventory` call
  - `server_base`'s deferrals and ACE commands
- Rewrite every bridge against VI:MP. Retune the 24 GTA V coordinate configs once GTA VI map data exists (`docs/GTA6-TIER3-RETUNE.md`).

### Phase 7: last, only after a VI:MP decision
- Evidence from the VI:MP 0.3.6 server: its own default resources declare `game 'common'`, and `palm6_store` now does too (`store_res_lab.py`, R1). VI:MP also accepts `game 'gta5'`, since the lab resources use it.
- VI:MP keys a manifest's `dependencies {}` block as `dependencies`, not FiveM's singular `dependency`. Code that reads `GetResourceMetadata(r,'dependency',i)` gets nothing on VI:MP.
- `game 'gta5'` in 67 manifests, and the oxmysql dependency.
- The lab runs both on VI:MP 0.3.6 today, so change them only when VI:MP requires it.
- Verify: the lab suite passes.

## What is client-blocked throughout
- Any phase's effect on real players: there is no authorized GTA VI client and no second human tester.
- The lab proves server-side behaviour only.
- The store's Discord-id read and the real-player staff ACE test are still open from the store work.
