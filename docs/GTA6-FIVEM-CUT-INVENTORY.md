# FiveM-only inventory for the GTA VI-only cut (read-only, 2026-12-21)

David, 22:11Z: "we not doing fivem we doing gta 6". Kai asked for an inventory, not a cut: **nothing here has been deleted or moved.** Built on branch `research/gta6-courier-win-20261221` by the PALM6 VI:MP seat. A search agent swept the repo; the seat spot-checked the counts (67/67 `game 'gta5'`, `resources/` holds only `[custom]/`, the props ensure lines, cityfeed's txAdmin hook, chopshop's `player_vehicles` SQL). Lines marked INFERENCE were concluded, not read.

## Before cutting: what the VI:MP lab still depends on

- **No third-party resources are in this repo.** qbx_core, ox_lib, oxmysql, ox_inventory, ox_target and the cfx defaults live only on the FiveM host (txAdmin `qbox-lean` recipe: `server.cfg.example:4`, `README.md:8`, `docs/SETUP.md:10`).
- **The VI:MP lab reuses FiveM-shaped pieces.** It writes `game 'gta5'` and `@oxmysql/lib/MySQL.lua` into its manifests (`tools/gta6/city.py:12`, `tools/gta6/courier_lab.py:103-104`) and ensures oxmysql (`tools/gta6/windows/labrun.sh`). It reads `[config_overrides]/ox_inventory_overrides/data/items.lua` (`city.py:14`). Do not cut these until a VI:MP decision replaces them.
- **`palm6_store` is the one VI:MP-only resource.** It is not in `custom.cfg` and is inert unless `set palm6_store_platform vimp`.

## 1. Streamed GTA V assets (cannot load in GTA VI)

| Item | Where | Size |
|---|---|---|
| .ydr/.ytyp props, `DLC_ITYP_REQUEST` | `mystudio_props/stream/` (2 files), `palm6_props/stream/` (6 files) | 73K, 199K |

Not found anywhere: .ymap, .yft, .ytd, .ybn, .rpf, vehicle .meta, bob74_ipl, `RequestIpl`.

## 2. Custom resources (63: 56 palm6_*, 7 overrides)

All 67 manifests say `fx_version 'cerulean'` and `game 'gta5'`. Logic files use CFX runtime primitives (RegisterNetEvent 184x, TriggerServerEvent 114x, TriggerClientEvent 79x) and 45 server files use oxmysql. VI:MP runs FiveM-style Lua and the lab uses all of these (INFERENCE that it covers every call), so they are not counted as FiveM-only.

### (a) Bridge pattern, logic portable (about 45)

**(a1) Rewrite only the bridge files:** allowlist, blotter, citystats, discord, economy, ems, eventguard, ganginfo, gangs, help, lottery, mdt, perf, rapsheet, season, staff, wanted, whitelist_jobs, courier, mechanic, store (VI:MP-gated, keep), server_identity (FiveM `loadscreen` at `fxmanifest.lua:19-21`; GTA V spawn at `config.lua:18`). Small GTA V data: onboarding (`'blista'`, `motelgarage`, `shared/config.lua:55-62`), replay (`mp_m_freemode_01`, `:130`), witnesses (blip sprites, `:173-174`), citations (one desk coordinate, `:20`).

**(a2) Portable logic, GTA V coordinates/models are core config (Tier 3 retune, 24):**

| Resource | Evidence (`shared/config.lua`) |
|---|---|
| bounty | `:23` Mission Row PD |
| clout | `:89-94` six stream spots; `:141-142` pawnshop + ped |
| counterfeit | 12 `vector3`; 11 prop/ped models (`:95-99`, `:175`) |
| drugs | 11 `vector3` (`:386-387`); peds (`:474`, `:499`) |
| evidence | `:18` locker coords |
| fightclub | `:19` |
| flashdrop | 9 `vector3`; `:225` `prop_table_04` |
| grind | 12 `vector3` (`:41`, `:44`) |
| gunrunning | `:13`; `:21-23` GTA V weapon names |
| insurance | `:17` |
| laundering | `:45` |
| legal | `:20` |
| loanshark | `:30` |
| market | `:23`, `:57`; ped `:59` |
| numbers | `:38` |
| protection | 6 `vector3` (`:32-34`) |
| pumpcoin | `:20-21` |
| ransom | `:34` |
| robbery | `:50-52` ATMs |
| smuggling | 7 `vector3` (`:35`, `:43`) |
| tips | 8 coordinate entries |
| turf | 6 `vector3` (`:20-21`) |
| yard | `:31-32` |
| chopshop | `:13`; `:17` GTA V vehicle classes 0-22 (also in b) |

INFERENCE: tips, turf, protection, smuggling, robbery and grind configs are mostly coordinates.

### (b) Logic files that call FiveM/Qbox directly (fix, don't cut)

| Resource | Evidence |
|---|---|
| palm6_ui | `client/main.lua:48,49,84,92,99,107` `SetNuiFocus`/`SendNUIMessage`; `:70` `lib.notify`; `:97` `RegisterNUICallback`. No bridge. Lab uses it |
| palm6_pumpcoin | `client/main.lua:91-123` six `RegisterNUICallback` |
| palm6_chopshop | `server/main.lua:66,132` raw SQL on Qbox `player_vehicles` |
| palm6_insurance | `server/main.lua:52` raw SQL on Qbox `player_vehicles` |
| palm6_cityfeed | `server/main.lua:162` `txAdmin:events:serverShuttingDown` |
| palm6_devtest | `server/main.lua:502` `exports.ox_inventory:Items()` |
| server_base | `server/main.lua:29` `playerConnecting` deferrals; `:26` `ExecuteCommand('add_ace ...')` |
| palm6_dbmigrate | applies DDL to the FiveM prod DB; marked removable at `custom.cfg:198-201` |

INFERENCE: NUI/CEF support on VI:MP is unverified (the lab loads `palm6_ui/web` as `ui_page`).

### (c) Purely FiveM / GTA V

| Resource | Reason |
|---|---|
| mystudio_props, palm6_props | streamed .ydr/.ytyp |
| prop_spawn | raw natives (`client.lua:10-24`); dev-only |
| palm6_dealership | GTA V spawn-name catalog; exists to patch live `qbx_core/shared/vehicles.lua` (`server/main.lua:5-9`) |
| qbx_core/economy/police/ambulance/civilian_jobs_overrides | qbx convars and configs (GTA V models and coordinates) |
| qbx_density_overrides | `exports[qbx_density]:SetDensity` (`client/overrides.lua:53`) |
| ox_inventory_overrides | `data/shops.lua` 17 shop coordinates, 4 models; **`data/items.lua` is used by the lab, move it before cutting** |

Bridges also call host-only resources: Renewed-Banking (`palm6_citations`, `palm6_ems` bridges), xt-prison (`palm6_yard` bridge), qbx_vehicles (`palm6_onboarding` bridge), spawnmanager (`server_identity/bridge/cl_game.lua:68`), ox_target (13 calls, bridges only).

## 3. FiveM-only config and infra

- **`custom.cfg`**: `:26-45` `qbx:*` convars; `:63-67` FiveM security convars; `:78-84` override ensures; `:180-186` props/prop_spawn ensures; `:224-236` qbx recipe ACEs; `:6` txAdmin secret store note.
- **`server.cfg.example`**: the txAdmin qbox-lean reference (`sv_enforceGameBuild 3258`, onesync, `sv_licenseKey`/`steam_webApiKey` placeholders only, ox/qbx ensures).
- **`.github/workflows/deploy-custom-layer.yml`**: SFTP upload + FXServer restart through Pterodactyl; patches `[ox]/ox_inventory/data/items.lua` and `[qbx]/qbx_core/shared/vehicles.lua`. Uses the secrets `SFTP_PASSWORD`, `SFTP_SSH_KEY`, `PTERO_API_KEY` (names only).
- **Tools**: `tools/patch-ox-items.sh`, `tools/patch-vehicle-prices.sh`, `tools/rename-tables-to-palm6.sql` (one-time prod rename). `tools/new-resource.sh` scaffolds `game 'gta5'` and a qbx bridge (INFERENCE).
- **Docs, FiveM only**: `DEPLOY.md`, `docs/SETUP.md`, `docs/PROD-DEPLOY-RUNBOOK-2026-07-08.md`, `docs/BUILD-ROADMAP.md`, `docs/DEVELOPMENT.md`, `docs/BETA-TEST.md`, `docs/PERFORMANCE.md`, `docs/STAFF.md`, `docs/SECURITY.md`, `docs/notes/ox_inventory_shops_research.md`. Mixed: `README.md`, `docs/TESTING.md`. Keep: `docs/GTA6-READINESS.md`, `docs/GTA6-TIER3-RETUNE.md`, `docs/gta6-tier3-retune.csv`, `docs/RULES.md`.

## 4. Tebex references

Only guard comments: `palm6_insurance/README.md:54`, `palm6_store/shared/config.lua:14`, `palm6_store/server/main.lua` (FiveM guard comment), `sql/0050_store_entitlements.sql:24`, `tools/gta6/windows/README.md` ("no Tebex"). No Tebex keys or config.

## 5. SQL migrations

- Qbox framework data: `0002_economy_seed.sql` (`management_funds`), `0003_emergency_jobs.sql` (`jobs`, `job_grades`).
- GTA V-bound resources: `0021_insurance.sql`, `0032_chopshop.sql` (both rely on `player_vehicles`), `0047_yard.sql` (xt-prison).
- The rest (0006-0050) create palm6-owned tables and are portable; many key on Qbox `citizenid` (INFERENCE: the identity key may need a VI:MP mapping).

## Suggested cut order (a suggestion, not a decision)

1. Streamed props and their tools: `prop_spawn`, `mystudio_props`, `palm6_props`, `palm6_dealership`, `tools/patch-vehicle-prices.sh`, their ensure lines.
2. qbx overrides and their convars/ensures. Move `ox_inventory_overrides/data/items.lua` where the lab can reach it first.
3. FiveM infra: deploy workflow, `DEPLOY.md`, `server.cfg.example`, FiveM convars and ACEs, `tools/patch-ox-items.sh`, `tools/rename-tables-to-palm6.sql`; archive the FiveM-only docs.
4. Fix, don't cut: put the (b) direct calls behind bridges, rewrite every bridge for VI:MP, retune the 24 Tier-3 configs.
5. Last, after a VI:MP lab decision: `game 'gta5'` and the oxmysql dependency.

Cutting step 3 stops the FiveM deploy, and the live FiveM server is production: that needs David's explicit go, not this inventory.
