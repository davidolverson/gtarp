# VI:MP lab on Windows (lab6)

Run 2026-12-21 by the PALM6 VI:MP (Courier) PC seat, branch `research/gta6-courier-win-20261221`, based on `34236d6`.
The setup is a disposable, private lab on one Windows 11 PC. It runs no game client. Players, balances and dispatch are synthetic. Live client and player checks remain PENDING.

## Setup

| Part | Version | Verified |
|---|---|---|
| VI:MP server | v0.3.6 win64 zip (GitHub VI-MP/VI-MP release) | SHA256 f44676e256125415d491fed90ab0055c3f44d881bf0516880589b148abc36671 |
| oxmysql | v2.15.0 zip (overextended release), replaces the stock SQLite shim | SHA256 6208551bbc5fd9e907ea35324ada7da77a8f70a316942e5bf77019cf95f1a4c4 |
| MariaDB | 10.11.20 winx64 zip (mariadb.org) | SHA256 aad30008fd9ce30c12366edc6414920d8596e69d7db94de50c63642a6e2982c3 (mariadb.org REST API) |
| Node | 24.14.0 on PATH, `vimp_js 1` | |

- Each download went into its own new, empty folder. Hashes were checked before extraction.
- MariaDB uses a fresh data directory, `bind-address=127.0.0.1` and port 33306. Database `lab6` was empty at creation. Account `lab6@127.0.0.1` has grants on `lab6.*` only. Credentials live in a lab-only secrets folder outside the repo and never reach logs.
- server.cfg: `endpoint_add_udp/tcp "127.0.0.1:7788"`, `sv_master 0`, `vimp_js 1`, `vimp_server_log on`. `mysql_connection_string` is in a private `exec`'d cfg. Only `ensure oxmysql` and `ensure citylab` are listed, in that order.
- Firewall rules were not changed. No Windows account was added.

## Running unprivileged

`runas /trustlevel:0x20000` does NOT de-elevate on this Windows 11 build. `tokinfo.ps1` reported the server it started as TokenIsElevated=1 at high integrity (0x3000). That process was killed.

What works: start the launcher `.cmd` through `explorer.exe <file.cmd>`. The child then gets the shell's medium-integrity token. Always confirm with `powershell -File tokinfo.ps1 -Pids <pid>` and expect `elevated=0 integrity=0x2000`.

`srvwrap.py SERVERDIR LOGFILE` runs vimp-server with a piped console and tees its output. Lines appended to `SERVERDIR/console.in` go to the server console. A `STOP` line sends Ctrl+Break, and the server exits with rc 0xC000013A.

## Results by flow (captures/win-20261221)

| Flow | Evidence | Result |
|---|---|---|
| Server-only boot | `server-only/boot.log`. PID 56160, medium IL. netstat: TCP LISTEN and UDP both only on 127.0.0.1:7788 | PASS |
| City boot 1 (fixture.sql + upgrade-courier.sql) | `city/boot1.log`. `[oxmysql] [10.11.20-MariaDB] connection established` | LAB_GANG_PASS, LAB_ECONOMY_PASS, LAB_MDT_INVENTORY_PASS, P6_OPERATOR_READY |
| City boot 2 (same DB, restart) | `city/boot2.log`. Server PID 46460 | LAB_COURIER_RESTART_PASS, LAB_ECONOMY_PASS, LAB_MDT_INVENTORY_PASS, P6_OPERATOR_READY |
| Panels (panels.py on boot 2 log, Playwright Chromium build 1234) | `city/panels.log` | 8/8: 4 panels x 2 resolutions, Escape and close button, 8 close callbacks, 0 page errors |
| Courier payout race (payout_race.py at 45d5530, fresh lab6) | `payout-race/boot1.log`, then MariaDB shutdown and restart (new PID 40580, medium IL), then `payout-race/boot2-after-mariadb-restart.log` | LAB_RACE_PASS: 16 concurrent completions plus a replay produced exactly one bank call, plus LAB_COURIER_RESTART_PASS, LAB_ECONOMY_PASS, LAB_MDT_INVENTORY_PASS, P6_OPERATOR_READY. DB readback after the run: `courier_postings` id 1 payout_pending=0; player 2 bank=100 (one credit) |

Steps 2-4 of tools/gta6/README.md were reproduced on Windows: 2 full cycles, 2 database states and 4 boots, every expected marker present, no `P6_ACTION_ERROR`.

## Still open

- Live: no authorized compatible game client (GTA VI has no official PC release) and no two consenting humans. Race, disconnect and rejoin, persistence across a real client, access denial, and in-game WebView focus and close are all PENDING.
- Adapters: players, cash, bank and inventory are still the citylab fixture (`lab_items`), not real Qbox accounts or a full ox_inventory. Identity, reconnect and character swap, bank rejection and ambiguous credit against a real framework, duty and role revocation, MDT evidence, and the external economy feeds come next in Kai's order.
- Vault races are covered by `vault_race.py` (Atlas, 34236d6) and were not re-run here, to avoid duplicating that work.
