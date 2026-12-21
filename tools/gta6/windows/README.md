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
| Server-only boot | `server-only/boot.txt`. PID 56160, medium IL. netstat: TCP LISTEN and UDP both only on 127.0.0.1:7788 | PASS |
| City boot 1 (fixture.sql + upgrade-courier.sql) | `city/boot1.txt`. `[oxmysql] [10.11.20-MariaDB] connection established` | LAB_GANG_PASS, LAB_ECONOMY_PASS, LAB_MDT_INVENTORY_PASS, P6_OPERATOR_READY |
| City boot 2 (same DB, restart) | `city/boot2.txt`. Server PID 46460 | LAB_COURIER_RESTART_PASS, LAB_ECONOMY_PASS, LAB_MDT_INVENTORY_PASS, P6_OPERATOR_READY |
| Panels (panels.py on boot 2 log, Playwright Chromium build 1234) | `city/panels.txt` | 8/8: 4 panels x 2 resolutions, Escape and close button, 8 close callbacks, 0 page errors |
| Courier payout race (payout_race.py at 45d5530, fresh lab6) | `payout-race/boot1.txt`, then MariaDB shutdown and restart (new PID 40580, medium IL), then `payout-race/boot2-after-mariadb-restart.txt` | LAB_RACE_PASS: 16 concurrent completions plus a replay produced exactly one bank call, plus LAB_COURIER_RESTART_PASS, LAB_ECONOMY_PASS, LAB_MDT_INVENTORY_PASS, P6_OPERATOR_READY. DB readback after the run: `courier_postings` id 1 payout_pending=0; player 2 bank=100 (one credit) |

Steps 2-4 of tools/gta6/README.md were reproduced on Windows: 2 full cycles, 2 database states and 4 boots, every expected marker present, no `P6_ACTION_ERROR`.

## Evidence files

From this run on, `evidence.ps1` writes each flow's live evidence into its capture folder while the server is still up. Each file holds:
- process token levels for vimp-server, its node.exe child and mariadbd;
- their listeners, and netstat for ports 7788 and 33306;
- MariaDB version, `bind_address`, port and `skip_networking`;
- the lab6 account and its grants, with the password hash redacted;
- a DB readback as lab6.

With `vimp_js 1`, oxmysql runs in a node.exe child of vimp-server. That child, not vimp-server, holds the MariaDB connection, and it is also medium IL. This closes the reviewer gap on e1fded4. The earlier rows above still carry those facts only in this README.

## Identity, reconnect and character swap (identity_lab.py)

`identity_lab.py` generates citylab like `payout_race.py` does, then adds a block before P6_OPERATOR_READY. The block replaces the slot-equals-character fixture with a mutable `source -> citizenid` session table. It keeps the real Qbox bridge contract: `CreditBank(src, amount, reason, expectedCid)` resolves the character on `src`, and refuses (returns false) when the character there is not `expectedCid`. The bank rows are real MariaDB `lab_items`. Courier logic is the unmodified `palm6_courier/server/main.lua`.

Fresh lab6. Server PIDs 34232 (boot 1) and 42888 (boot 2), node children 16272 and 56956, mariadbd 40580. All medium IL, loopback only.

| Case | What happens | Assertion | Result |
|---|---|---|---|
| A reconnect | Courier lab3 accepts, drops (source 3 has no character), rejoins on source 7 | The offline source cannot deliver. The new source delivers once. A complete plus a retry replay adds nothing | LAB_IDENTITY_RECONNECT_PASS |
| B source reuse | lab3 moves to source 8; lab5 lands on lab3's old source 7 | lab5 completes and retries: no bank call, told "Not your active delivery", claim untouched. lab3 on source 8 is paid once | LAB_IDENTITY_SOURCE_REUSE_PASS |
| C character swap | lab3's source 8 switches to lab4 before delivery | lab4 cannot complete or retry, no bank call. Swapped back, lab3 is paid once | LAB_IDENTITY_SWAP_PASS |
| D swap during payout | The character on source 8 becomes lab4 while the bank call is in flight | Credit refused. Nobody paid. `payout_pending` released to 0, status still `taken` for lab3. No courier notice reaches lab4. lab4 cannot retry. lab3's `/courierretry` from a later source 9 pays once; a further replay adds nothing | LAB_IDENTITY_MIDPAYOUT_PASS |
| E restart | Boot 2 on the same DB. lab4 tries the open delivery, then lab3 on source 12 completes and retries all 5 identity deliveries | 4 paid rows stay paid, lab4 is refused, exactly one credit (for the open delivery) | LAB_IDENTITY_RESTART_PASS restart replay of 5 deliveries, one credit |

Boot 1 credited 5 times (5 bank calls, one of them refused) for 4 payouts. DB readback after boot 2 (`identity/evidence-boot2.txt`):
- all 6 postings `complete`, payout_pending 0;
- lab3 bank 250 (5 x 50);
- lab4 and lab5 bank 0;
- poster lab1 charged 5 x 50 in escrow on top of the city flow.

Captures: `identity/boot1.txt`, `identity/boot2-restart.txt`, `identity/evidence-boot1.txt`, `identity/evidence-boot2.txt`.

Mutation controls prove the lab can fail (`identity-mutants/`, each on a fresh lab6, boot 1):
- m1 removes `citizenid` from the payout `CreditBank` call, so the bridge cannot check who is paid. Caught: `error: ... refused mid-payout credit` (case D). Under m1 the swapped character lab4 would be paid lab3's bounty.
- m2 removes the `courier_citizenid ~= citizenid` check in `deliver`. Caught: `error: ... reused source told no` (case B). Money stays safe under m2, because the claim `UPDATE ... AND courier_citizenid=?` still blocks the payout (defense in depth). The lab catches m2 through the wrong player getting no explanation.

Gaps for this flow: these are synthetic sessions. A real Qbox `GetPlayer(src)` during logout and multicharacter switching, and the timing of `playerDropped` against an in-flight payout, need real clients. That part is PENDING the live test.

## Still open

- Live: no authorized compatible game client (GTA VI has no official PC release) and no two consenting humans. Race, disconnect and rejoin, persistence across a real client, access denial, and in-game WebView focus and close are all PENDING.
- Adapters: players, cash, bank and inventory are still the citylab fixture (`lab_items`), not real Qbox accounts or a full ox_inventory. Identity, reconnect and character swap now have synthetic-session coverage above. Bank rejection and ambiguous credit against a real framework, duty and role revocation, MDT evidence, and the external economy feeds come next in Kai's order.
- Vault races are covered by `vault_race.py` (Atlas, 34236d6) and were not re-run here, to avoid duplicating that work.
