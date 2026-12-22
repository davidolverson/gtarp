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

## Test verdicts and exit codes (srvwrap.py, labrun.sh)

Review of b5955c8 found that a failing (mutant) run ended with the same exit code as a passing one. `srvwrap.py --expect M1,M2,... [--auto-stop]` now returns a real test verdict:
- A failure line (`] error: `, `SCRIPT ERROR`, `P6_ACTION_ERROR`, `*_FAIL`) stops the server at once.
- So does a timeout before `P6_OPERATOR_READY`.
- The exit code is 0 only if every expected marker and `P6_OPERATOR_READY` appeared and no failure line did. Otherwise it is 1.
- The verdict is written to the log and to `verdict.txt`.

Because explorer.exe drops the exit code, `labrun.sh boot` makes the launcher `.cmd` write `wrapper_rc=%ERRORLEVEL%` to `wrapper-rc-TAG.txt`. That file is the wrapper's real process exit code, not a copy of the verdict.

`labrun.sh` handles four steps: `fresh` (new lab6 plus build plus generate), `boot` (unelevated, test mode), `stop`, and `evidence`.

Shown in `wrapper-rc/`:
- the passing identity run gives `VERDICT PASS ... wrapper_rc=0`;
- mutant m1 gives `VERDICT FAIL rc=1 missing=[LAB_IDENTITY_MIDPAYOUT_PASS, ...] failures=1 ... wrapper_rc=1`.

## Bank rejection, ambiguous credit and reconciliation (bank_lab.py)

The bank stand-in applies a credit to `lab_items` and writes `lab_bank_ledger(owner, amount, reason)` with the courier's reason `courier-payout:ID`. It asserts every call carries the expected character. Staff reconciliation follows the README rules:
- mark complete only with a ledger row;
- release only when it is proven no credit occurred;
- leave uncertain claims locked.

Each case runs on its own posting, courier lab3, fresh lab6.

| Case | Bank behaviour | Asserted | Result |
|---|---|---|---|
| F declined | returns false | Claim released (`payout_pending` 0, still `taken`), no money. Courier told "Bank declined ... /courierretry ID". Two retries plus a complete pay exactly once, one ledger row | LAB_BANK_DECLINE_PASS |
| G thrown | raises before applying | Claim locked (`payout_pending` 1), "pending review" notice. Completes and retries make no bank call. The abandonment sweep query (window widened to now) skips it | LAB_BANK_THROW_PASS |
| H non-boolean | returns 1 | Treated as unknown: locked, never pays, skipped by the sweep | LAB_BANK_NONBOOL_PASS |
| I applied, unrecorded | applies, then the posting changes so the final UPDATE matches 0 rows | Paid once (ledger row), claim locked, no second payment on retry or complete | LAB_BANK_UNRECORDED_PASS |
| Reconcile (boot 1) | | Only I (ledger row present) is marked complete. G and H stay locked | LAB_BANK_PASS |
| Restart (boot 2) | same DB | G and H are still locked. Complete plus retry on every bank posting makes no bank call, and the sweep skips them. G has no ledger row, so staff release it; two retries pay once. H stays locked. Ledger count 3, ledger sum = balance 150 | LAB_BANK_RESTART_PASS |

Both boots ended with `wrapper_rc=0` (`bank/wrapper-rc.txt`). DB readback (`bank/evidence-boot2.txt`):
- F, G and I complete; H taken with `payout_pending=1`;
- ledger rows for postings 2, 5 and 3 (that order: F, I, then G);
- lab3 bank 150.

The first boot 2 attempt (`bank/attempt1-boot2-test-bug.txt`) failed with rc 1 on the test's own ledger check. MariaDB returns `SUM()` as DECIMAL and oxmysql hands it to Lua as a string, so `"150"==150` was false; the DB values already matched. Fixed with `tonumber`, then re-run from a fresh lab6.

Mutation controls (`bank-mutants/`, fresh lab6, boot 1, each `wrapper_rc=1`):
- m3 accepts any non-false bank return as success. Caught at `non-boolean locks claim`: H would be marked paid with no credit.
- m4 drops `AND payout_pending=0` from the claim. Caught at `locked claim never pays`: a locked, ambiguous payout would pay again on retry, a double credit.

Gaps for this flow:
- The bank is a stand-in. Qbox `AddMoney` return values, a real bank ledger, and a crash between `AddMoney` and the final UPDATE in a real process (not a simulated row change) are unproven here.
- The lifetime sweep thread is a no-op in citylab. Its SELECT was tested; the loop itself was not.

## Identity flow gaps

Gaps for the identity flow: these are synthetic sessions. A real Qbox `GetPlayer(src)` during logout and multicharacter switching, and the timing of `playerDropped` against an in-flight payout, need real clients. That part is PENDING the live test.

## Inventory persistence and concurrent transfers (market_lab.py)

The test embeds the unmodified `palm6_market` shared config and server code, the same way citylab embeds its other modules. Its tables come from the real migration `sql/0046_market.sql`.

The inventory stand-in keeps the ox_inventory contract the market bridge depends on:
- `CountItem` reads the count.
- `RemoveItem` returns false when the character holds fewer than asked, through a conditional `UPDATE ... qty>=n` (atomic on MariaDB).
- `AddItem` fails when no slot is free for a new item kind; a stack already held can still grow.

Items and cash are persistent `lab_items` rows. Several sources can map to one character (two sessions, as with a stale source while reconnecting). Concurrent events run on real VI:MP threads with MariaDB waits between them.

| Case | What runs | Asserted | Result |
|---|---|---|---|
| M1 sell spam | 16 concurrent sells from one source, 10 ore | One sale, one ledger row of 10, ore 0, cash = ledger total ($860) | LAB_MARKET_SPAM_PASS |
| M2 two sessions selling | lab5 on sources 5 and 6, 8 concurrent sells each, 10 ore | Items sold once: one ledger row of 10, cash = ledger ($670) | LAB_MARKET_DUAL_SELL_PASS |
| M3 sell vs refine | lab6 sells on source 7 while its other session refines on source 8, 9 ore | Ore conserved (`9 = held + sold + 3 x (metal held + metal sold)`), cash = ledger. In this run the refine landed first, and the sell then sold the 3 metal ($1176) | LAB_MARKET_SELL_REFINE_PASS |
| M4 refine refund | no free slot for the refined item, 10 ore | 9 ore consumed and refunded to the stack, nothing minted. Then with a slot free: 9 of 10 ore become 3 metal | LAB_MARKET_REFINE_REFUND_PASS |
| Restart | boot 2, same DB | Every inventory row for owners 3-6 equals the boot 1 snapshot. Ledger count and sum equal the snapshot. The depressed raw_ore price persisted. Empty-handed sells log nothing. lab4's 1 ore + 3 metal sell once (2 ledger rows, $1170); the immediate second sell is cooled down | LAB_MARKET_RESTART_PASS |

Both boots ended with `wrapper_rc=0` (`inventory/wrapper-rc.txt`). In the DB readback (`inventory/evidence-boot2.txt`), each character's cash equals its ledger total:
- lab3: 860;
- lab4: 1170 (57 + 1113);
- lab5: 670;
- lab6: 1176.

All items were sold except as listed. Market prices: raw_ore 55.89, refined_metal 355.

Three earlier attempts failed with rc 1 on my own test, not on the product. Each log is kept:
- attempt 1: my "full inventory" refused every AddItem, including the refund into an existing stack. Fixed to slot semantics.
- attempt 2: boot 2 assumed 4 ledger rows where boot 1 legitimately made 3. Fixed by snapshotting the ledger in boot 1.
- attempt 3: the restart sale ignored lab4's leftover ore. Fixed by asserting ore and metal together.

Mutation controls at 1e29a2c (`inventory-mutants/`, fresh lab6, boot 1):
- m5 pays even when `RemoveItem` fails. Caught at M2 with `wrapper_rc=1`: 2 sales, 20 units and $1340 for 10 ore held (a double payment).
- m6 drops the refine refund line. Caught at M4 with `wrapper_rc=1`: the consumed ore is destroyed.
- m7 sets the sell cooldown after the first wait. It survived (`wrapper_rc=0`) because no case held more than one capped sale. Review of 1e29a2c showed that this hid a price-walk exploit. Fixed below; m7 now fails.

### Review fixes: over-cap price walk and failed refunds

Review of 1e29a2c (#1747 7926484663, Atlas 7926507525) asked for three things.

**1. Over-cap overlapping sales.** New cases, each compared with a sequential oracle: the exchange's documented walk, applied one sale after another.

| Case | What runs | Asserted |
|---|---|---|
| O1 | 16 concurrent sells from one source holding 2 x `MaxUnitsPerSale` (4000 fish) | Exactly one capped sale (2000), 2000 fish left, cash = ledger |
| O2 | Two sessions of lab12 each sell a capped stack (2 x 2000 meat) at once | First sale = the sequential walk from base. Second sale = the sequential walk from the depressed price (+3 tolerance for recovery between the two) |
| O3 | Two different characters each sell 100 pelt at once | Same oracle as O2 |

Before the fix, on the unmodified code (`inventory-review/prefix-boot1.txt`, `wrapper_rc=1`):
`O2 concurrent 56680+56680 vs sequential 56680+56000`. Both sessions took the undepressed walk, overpaying $680. The window exists because `currentPrice` was read before `RemoveItem`/`AddCash`, and the depressed price was stored only after them.

Real FiveM: upstream ox_inventory 770e5b1 `RemoveItem`/`AddItem`, and qbx_core 5e43f63 online `AddMoney`, contain no `Wait` or await. So on a real Qbox stack the loop likely does not yield there, and this window is closed by accident of the bridge. That is an inference from source reading, not a test. The lab stand-in yields (MySQL), and so could a VI:MP inventory.

Fix (`palm6_market/server/main.lua`, smallest): store the walked-down price in `State[item]` before anything that can yield, keeping the previous value. If the removal fails and no other sale has priced from it since, restore the previous value. This covers sessions and different characters alike. The source-keyed cooldown is unchanged.

Duplicate login: qbx_core 5e43f63 drops a second connection with the same license (`checkDuplicateLicense = true` by default, `config/server.lua:89`, `events.lua` playerJoining/playerConnecting). Palm6's qbx_core overrides do not change it, and `Login` refuses a source that is already logged in. So two simultaneous sessions of one character are blocked under Qbox. The lab tests them anyway, as stale-source and engine-port cover. Two characters (alts) selling at once are not blocked; O3 covers that case.

**2. Failed refunds recorded durably.** Upstream `AddItem` fails only on `inventory_full` (no slot). Weight is a separate `CanCarryItem` call. The stand-in now models both slots and grams, plus a concurrent pickup right after a removal.

The refine refund now checks `AddItem`'s result. On failure it prints a console line and inserts a `palm6_market_refund_review` row (citizen, item, qty, reason, ts, `resolved_by` NULL). The table comes from the new migration `sql/0048_market_refund_review.sql`, mirrored in `palm6_dbmigrate`.

| Case | What happens | Asserted |
|---|---|---|
| R slot | lab13: 9 of 9 ore consumed. A pickup takes the freed slot, so neither the metal nor the ore finds a slot | One review row: raw_ore x9 |
| R weight | lab15: 2700 g cap. 1750 g lands after the removal, so the metal (1500 g) and the ore refund (2700 g) are both over weight | One review row: raw_ore x9 |
| M4 | The refund is delivered | No review row |

After the fix (`inventory-review/fixed-boot1.txt`, `fixed-boot2-restart.txt`), all 11 boot 1 markers and LAB_MARKET_RESTART_PASS passed, both with `wrapper_rc=0`. The restart also asserts the 2 review rows persisted.

DB readback (`inventory-review/evidence-boot2.txt`):
- lab12 raw_meat sold as 56680 + 56000, matching the oracle 56680 + 56000. lab12 cash 112680.
- Pelt sold as 4709 + 4000, matching the oracle.
- lab11 sold 2000 fish for 48541 and still holds 2000.
- Review rows: lab13 raw_ore 9 and lab15 raw_ore 9, both `resolved_by` NULL.
- Cash equals the ledger total for every character.

Mutants on the fixed code (`inventory-review/mutants/`, each `wrapper_rc=1`):

| Mutant | Change | Caught at |
|---|---|---|
| m5 | pay without removal | `M2 sold once 2 20 1150` |
| m6 | refund line deleted | `M4 refund` |
| m7 | late cooldown | `O1 one capped sale, got 2` (now fails) |
| m8 | refund result unchecked, the pre-fix code | `R slot review row` |
| m9 | price reservation removed | `O2 concurrent 56680+56680 vs sequential 56680+56000` |

**Follow-up from review of 43a705c: out-of-order completion.** At 43a705c, `persist()` on a successful sale still set `State[item]` and the DB unconditionally. If sale B reserved after A (so it priced from A's level and walked deeper) but finished first, A's later persist put A's higher price back.

Fix:
- `persist(item, st)` now only writes the DB.
- A successful sale writes its walk only if `State[item]` is still its own reservation.
- The restore path (nothing sold) also writes the restored level to the DB, since a sale that finished meanwhile may have skipped its write.

O4 test: lab16's removal is slowed to 600 ms. lab16 (A) reserves first, then lab17 (B) prices from A's level, walks deeper and finishes first.
- Asserted: A's sale equals the sequential walk from base, B's equals the walk from A's level, the stored DB price is B's level, and a 1-unit sale by lab18 afterwards is priced at B's level.
- Result: `LAB_MARKET_OUT_OF_ORDER_PASS B finished first: stored 216.00 = B level (A level 243.00), next unit $216`. The ledger shows lab17's row before lab16's.
- Captures: `inventory-review/ooo-boot1.txt` and `ooo-boot2-restart.txt`, both `wrapper_rc=0`, with all 12 boot 1 markers and LAB_MARKET_RESTART_PASS.

Mutants:
- m10 restores the old unconditional persist. It fails: `O4 stored price 243.00, want B level 216.00 (A level 243.00)`, `wrapper_rc=1` (`inventory-review/mutants/m10.*`).
- m9 (no reservation) still fails at O2.

Known residue: when A finishes while a deeper B is still in flight, A skips its DB write. If the server dies before B writes, the restart reads the level from before A. The price is then higher than it should be by A's walk, favourable to players and within the documented best-effort persistence.

**Restore-path DB write (O5, review of c3c7cf9).**
- Setup: lab19 (A) reserves first, with a 300 ms removal. lab20 (B) prices from A's level and reserves deeper, with a 900 ms removal; its stack is emptied just before that removal, so B's `RemoveItem` returns false. A's removal returns first, and A skips its write because B's reservation is newer. B then restores A's level.
- Boot 1: A's sale equals the walk from base; B logs no trade; DB `palm6_market_state.price` for fillet = A's level. `LAB_MARKET_RESTORE_WRITE_PASS B sold nothing and restored A level: stored 153.00 (base 170)`.
- Boot 2: the stored level is unchanged, and the first 1-unit sale after restart (lab21) is priced from it. `LAB_MARKET_RESTORE_RESTART_PASS stored 153.00 read back after restart, first unit $154`.
- Both boots `wrapper_rc=0` (`inventory-review/o5-*`), with all 13 boot 1 markers and LAB_MARKET_RESTART_PASS.
- m11 drops `persist(item, before)` and fails: `O5 stored price nil, want restored A level 153.00`, `wrapper_rc=1`. Nothing else ever wrote fillet's level. The first m11 attempt ran unmutated because the mutation script got a POSIX path and never applied, so it passed. That run is discarded; `mutants/m11.diff` shows the applied change.
- One test bug, logged: my first O5 restart check sold fillet before the "empty sells logged nothing" count, so that count failed with `empty sells logged nothing`, rc 1. Its log was overwritten when I reran in the same run dir; only the console line survives in this note. Fixed by running the O5 restart checks after the ledger checks.

**3. What is fixture and what is real here.**
- Real: the palm6_market server code and config, the market and review migrations, MariaDB, oxmysql, the VI:MP server and its threads.
- Fixture: the inventory and cash (`lab_items` rows changed by conditional UPDATEs), sessions (a `source -> citizenid` table), positions, and the slot and weight model.
- The stand-in persists every change immediately and atomically. Real ox_inventory keeps inventories in memory and saves on an interval or at logout. Real Qbox money is saved with the player on its own cycle.
- So the restart pass shows our tables and the stand-in's rows survive a clean restart. It is NOT crash safety. A crash between `RemoveItem` and the next save, or between `AddCash` and the next save, could lose or duplicate items or money on a real stack. That needs a real ox_inventory/Qbox kill test.

Gaps for this flow:
- No metadata, stashes, drops or player-to-player give.
- No real ox_inventory or Qbox code ran, and its concurrency is untested.
- Crash safety on a real stack is untested (see above).
- Nothing yet lists, alerts on or resolves open `palm6_market_refund_review` rows for staff.

## Cops & Robbers loop (heist_lab.py) — PARKED 2026-12-21 (David: on hold for research and development)

Atlas 7927207621 asked for a private loop: robbery, dispatch, pursuit, escape or arrest, evidence, payout. This is where it stopped, at a clean checkpoint. Everything below passed, and every mutant was caught.

Labels:
- **TESTED** = real Palm6 server code on real MariaDB/oxmysql and VI:MP threads.
- **SIMULATED** = a fixture or stand-in is involved.
- **CLIENT-BLOCKED** = needs authorized game clients and two humans.

Product changes (non-deploying branch, need Reviewer review):
- `palm6_robbery` now records a durable incident (`sql/0049_robbery_incidents.sql`, mirrored in `palm6_dbmigrate`).
  - Every state change is a conditional UPDATE from an allowed status: active, then one of paid, arrested, cancelled, abandoned or expired; paid can become payout_failed or payout_unknown.
  - It opens a `palm6_evidence` case (`robbery:<id>`) with a dispatch entry.
  - The ATM check-and-reserve now happens with no yield in between.
  - A disconnect forfeits the payout, and a restart expires in-flight robberies unpaid. Cooldowns are rebuilt from the incident log.
  - New export `ClaimArrest`.
  - The manifest adds oxmysql.
- `palm6_mdt` `/book` rechecks duty right before filing, then claims open robbery incidents for the booked citizen (linking the suspect and adding an arrest entry to the evidence case).
- Harness: citylab `exports` is now a callable table, so `exports.palm6_x:Fn()` resolves between embedded modules. The fixture's one-column MDT warrant and booking stubs are replaced by the real 0023/0026 DDL. market_lab still passes on the changed harness (`wrapper_rc=0`).

| Flow | Case | Result | Label |
|---|---|---|---|
| Robbery, then dispatch, evidence case, hold, escape and payout | H1 | `LAB_HEIST_ESCAPE_PASS`: case #1, dispatch to the 7 on-duty officers (the off-duty one skipped), paid once; a replayed complete pays 0 | TESTED, with SIMULATED dispatch (the blip is a recorded recipient list) |
| Two robbers claim one ATM | H2 | `LAB_HEIST_DUAL_CLAIM_PASS`: 1 incident, 1 payout | TESTED; the yield inside the proximity read is SIMULATED |
| Arrest during the hold | H3 | `LAB_HEIST_ARREST_PASS`: arrested by lab41, booking #1, payout refused, case has dispatch + arrest + suspect | TESTED |
| Two officers book one robber | H4 | `LAB_HEIST_DUAL_ARREST_PASS`: 1 arrest credit, 1 evidence arrest entry. **2 booking rows** (gap below) | TESTED |
| Payout and arrest race | H5 | `LAB_HEIST_PAYOUT_ARREST_RACE_PASS`: exactly one outcome (this run: paid; the later booking still filed, with no arrest credit) | TESTED |
| Duty revoked mid-pursuit | H6 | `LAB_HEIST_REVOKE_PASS`: refused at the gate, and refused by the recheck when revoked during booking; robber escaped; the next dispatch skips revoked officers | TESTED (duty itself is a SIMULATED on-duty set) |
| Disconnect mid-robbery | H7 | `LAB_HEIST_DISCONNECT_PASS`: abandoned, no payout on the old or new source, ATM stays cooled, a later booking arrests | TESTED (sessions SIMULATED) |
| Disconnect mid-arrest | H8 | `LAB_HEIST_DROP_ARREST_PASS`: the arrest still lands, no payout | TESTED (sessions SIMULATED) |
| Payout credit fails or throws | H9 | `LAB_HEIST_PAYOUT_FAIL_PASS`: payout_failed $323 and payout_unknown $389 kept for staff | TESTED (cash store SIMULATED) |
| Evidence persistence and restart | boot 2 | `LAB_HEIST_RESTART_PASS`: the in-flight robbery expired unpaid and was then arrested; cooldown survived; evidence entries and suspects intact; a new robbery paid | TESTED |
| Payout reconciliation | boot 2 | `LAB_HEIST_RECONCILE_PASS`: for 13 robbers, cash = sum of paid incidents ($1349); 2 staff-review rows | TESTED |
| Pursuit itself (driving, chase, visibility), cuffing, escape by distance | none | not modelled; escape = the hold completes without an arrest | CLIENT-BLOCKED |
| Two humans in a real chase, in-game UI | none | not run | CLIENT-BLOCKED |

Both boots `wrapper_rc=0`. Captures are in `heist/`; the DB readback is in `heist/evidence-boot2.txt`.

Mutants (`heist/mutants/`, each `wrapper_rc=1`):

| Mutant | Change | Caught at |
|---|---|---|
| m12 | old check-then-yield-then-reserve order | `H2 one incident at the ATM, got 2` |
| m13 | MDT does not claim the arrest | `H3 arrested, no payout` |
| m14 | transitions without the status condition | `H3 arrested, no payout` |
| m15 | no duty recheck in `/book` | `H6 revoked during the booking: nothing filed` |
| m16 | no restart expiry (boot 2) | `restart: in-flight robbery expired unpaid` |
| m17 | cooldown not rebuilt (boot 2) | `restart: ATM 4 still cooled` |
| m18 | a false cash credit treated as paid | `H9 payout_failed` |

Gaps when it resumes:
- MDT files a second booking row when two officers book the same citizen at once. The arrest is credited once, but nothing de-duplicates booking rows.
- A booking after an escape files normally and does not touch the paid incident (no seizure of the take).
- Robbery dispatch reaches officers' blips only. It is not in the MDT call log; the evidence case is the durable record.
- `palm6_robbery` exists for ATMs only. The marina chase and other modes are open design.
- Staff list/alert for payout_failed and payout_unknown, as for the courier and market reviews.

### Up check and VI:MP port: the real C&R resources on VI:MP (cr_res_lab.py), 2026-12-21

**NEVER MERGE INTO FIVEM (Judge, 2026-12-21 00:09Z, GO on 07bf0f6 for the lab only):** this branch deletes the FiveM (Qbox) bridges of palm6_store, palm6_evidence, palm6_robbery and palm6_mdt. It must never be merged into `BlacklineDevs/palm6-server` main while FiveM runs there, even while the deploy is frozen: a manual deploy would break live C&R and the store. The VI:MP versions stay separate resources or go to a separate repo. The core (option A) is held for David: he said hold off on C&R.

David: "make sure we can get in game and its up". As they were (Qbox), `palm6_evidence`, `palm6_robbery` and `palm6_mdt` did **not** start on VI:MP: "cannot start palm6_evidence: its dependency ox_lib did not start" (run cr-real). They are now ported the way `palm6_store` was.

**What changed:**
- **Adapters only.** The new adapters are `bridge/sv_vimp.lua` (server) and `bridge/cl_vimp.lua` (client).
- **Manifests:** `game 'common'`; dependencies `{oxmysql}`, plus `palm6_evidence` for mdt to keep its start order. That is our own resource, and every mdt call to it is also guarded at run time.
- **Logic unchanged:** every `server/main.lua`, `client/main.lua` and `shared/config.lua` is byte-identical to the FiveM version (74dba69). R0 checks the SHA-256 of each file.

**The gap the port cannot close:** VI:MP has no character, job or money system, and Qbox does not run on it. The adapters ask one resource named by the convar `palm6_core` for identity, duty, cash and items (`docs/GTA6-CORE-CONTRACT.md`).
- No such resource exists yet. Until one runs, everything fails closed: no robbery, no booking, no MDT. What it should be depends on decision D2.
- The lab uses a stand-in, `labcore`.

| Case | Result | Label |
|---|---|---|
| R0 (build time): adapters and manifests contain no ox_lib/Qbox; game common; dependencies as above; logic files identical to 74dba69 | build refuses otherwise | TESTED |
| C1: all three start from their own manifests | `LAB_CR_START_PASS` | TESTED |
| C2: core running, then stopped → the real adapters give no character, no duty, no cash, no item, no name; the real `IssueWarrant` refuses | `LAB_CR_CLOSED_PASS` | TESTED |
| C3: with the core → identity, names, on-duty police only (off duty, EMS, unknown → no), dispatch to on-duty police only, cash only on exact `true` (a core answering 1, or throwing, is not paid), items; the convar names the core | `LAB_CR_CORE_PASS` | TESTED (stand-in core; fake player list for the duty count) |
| C4: VI:MP's `GetPlayerPed(9999)` returns 9999, but `GetCoords` and `IsArmed` for a source with no player are nil/false | `LAB_CR_PHANTOM_PASS` | TESTED |
| C5: real exports across resources: an idempotent evidence case, entry and suspect; mdt warrant → active → summary; robbery `ClaimArrest` → 0; mdt reads the case through evidence | `LAB_CR_EXPORTS_PASS` | TESTED |
| C6: 19 commands, each registered by its own resource, run from the console. Each of evidence's 7 asks the core for duty once (counted) and refuses; mdt's 12 stop at its console gate. No script error | `LAB_CR_CONSOLE_PASS` | TESTED |
| C7: the 4 client scripts compile under VI:MP's Lua | `LAB_CR_CLIENT_COMPILE_PASS` | TESTED (compile only) |
| The client adapters (chat-line prompt, `/robatm` and `/evidencelocker` in place of the E key, chat-line dispatch in place of a map blip, hold-up broken by moving 2 m or dying), chat on screen, real players | | CLIENT-BLOCKED |

Final run crr4: `wrapper_rc=0`. The existing heist lab (C&R logic embedded, unchanged) also passes both boots (cr2): `wrapper_rc=0` twice.

**Not covered by the port:**
- **Evidence locker storage.** VI:MP has no inventory. The request is still gated, and the client says storage is unavailable.
- **The FiveM police MDT contract.** mdt uses its built-in defaults.
- **`Config.RequireWeapon`.** It is not enforced on VI:MP: GTA VI's unarmed weapon key is unknown. It was advisory on FiveM too.
- **ATM and locker coordinates.** They are still Los Santos points (Tier 3).

Mutants (`cr/mutants/`):

| Mutant | Change | Result |
|---|---|---|
| m47 | evidence duty check ignores `onduty` | FAIL rc 1 at `C3 on-duty police only` |
| m48 | robbery counts any non-false cash answer as paid | FAIL rc 1 at `C3 a core answering 1 is not a payment` |
| m49 | `qbx_core` back in the mdt dependencies | build refused (R0) |
| m50 | robbery `GetCoords` without the no-player guard | FAIL rc 1 at `C4 no player` |
| m51 | `@ox_lib/init.lua` back in the evidence manifest | build refused (R0) |
| m52 | evidence core call without `pcall` | FAIL rc 1: a throwing core crashes the caller |
| m53 | one line of `palm6_mdt/server/main.lua` changed | build refused: logic changed since 74dba69 |
| m54 | robbery dispatch ignores `onduty` | FAIL rc 1 at `C3 on-duty count` |

**Joinable: BLOCKED.**
- This PC has GTA V only: no GTA VI, and no VI:MP launcher, which VI:MP requires to join.
- There is no second human.
- Playing C&R also needs a real palm6 core: characters, jobs, cash.

## Palm6 store: game-side delivery contract (store_lab.py)

> **NEVER MERGE INTO FIVEM (Judge, 2026-12-21 00:09Z, GO on 07bf0f6 for the lab only):** this branch deletes the FiveM (Qbox) bridges of palm6_store, palm6_evidence, palm6_robbery and palm6_mdt. It must never be merged into `BlacklineDevs/palm6-server` main while FiveM runs there, even while the deploy is frozen: a manual deploy would break live C&R and the store. The VI:MP versions stay separate resources or go to a separate repo.
>
> **PARKED 2026-12-21 23:41Z** (Kai, relaying David: payments don't matter now, and Palm6 won't host any time soon). Last commit faff694 on `research/gta6-courier-win-20261221`; nothing merged, nothing deployed, checkout stays off.
>
> **Done (TESTED in lab6, real code + MariaDB, the web's 0007 DDL verbatim):**
> - Exactly-once delivery: the contract claim plus one grant transaction; stuck-claim recovery every sweep; no grant and no toast on a lost claim.
> - Refund and revoke per purchase; restart recovery.
> - Staff tooling: list, audited resolve, zero-drift reconcile; staff identity derived from the source.
> - The real VI:MP ACE system on all 3 commands.
> - The VI:MP-native bridge: the store runs as its own resource with only oxmysql plus stock chat.
> - Mutants m19-m46 all fail as intended (m22 survives by design, documented).
> - Reviewer/Judge GO on everything through da154e6. 23fdb3c had a Judge GO for research only. faff694 was **not sent for review** (parked).
>
> **Open:**
> - Review of faff694.
> - What each SKU unlocks in game.
> - A staff screen for the commands.
> - Column grants for the game's DB user (not enforced in the lab).
> - Callers of the exports must pass a real player source (Judge residual).
> - A joint test with the web on a `*_test` DB.
>
> **CLIENT-BLOCKED** (no authorized GTA VI client, no second human): the whole live test plan below (L1-L9). That covers:
> - reading a real player's Discord id;
> - real staff and non-staff players and their real identifiers in the audit;
> - chat lines and the reply UI on a client, including the no-chat warning;
> - a real `playerJoining`.
>
> Also gated: opening the lab beyond loopback (Kai: NO for now).
>
> **On resume (PALM6 WEB, final web state a52cad3):**
> - The deliveries table also holds `platform` 'discord' and 'site' rows, which the website delivers. Every game query here filters `platform='vimp'` (checked at 1c6ceea); keep it that way.
> - The web's one-refund-per-package rule reads `delivered_at`. Keep setting it on delivery, and never clear it on revoke (true today).
>
> **Related, also parked:** the FiveM cut. Phase 0 (tag) and phase 1 (deploy frozen, merged on `BlacklineDevs/palm6-server` b923f4e) stay as they are. Phases 2-7 are parked (`docs/GTA6-FIVEM-CUT-PREP.md`). The D2 archive is blocked on current prod DB credentials. Live FiveM status is unconfirmed: HTTP resets at the old address.

David asked for Palm6's own store, with no Tebex. PALM6 WEB owns the web store, the payment side and the queue table: palm6-web `migrations/0007_store.sql` and `docs/STORE-DESIGN.md` "Game server contract", at `preview/gta6-redesign-1221` @28a7fbe.

The lab loads that table's DDL verbatim (`tools/gta6/vendor/palm6-web-0007_store.sql`), so its NOT NULL columns and types are enforced. Checkout is off and there is no payment provider. Rows exist only in lab6.

`palm6_store` (new resource) and `sql/0050_store_entitlements.sql` (new, game-owned):
- **Account-level unlocks.** Each delivered purchase becomes an entitlement row keyed by `purchase_id` (UNIQUE). An account has a SKU while any of its entitlements for that SKU is not revoked. Game features ask `exports.palm6_store:HasEntitlement(src, sku)`.
- **Delivery.** The claim is the contract's query (`platform='vimp' AND status='pending' AND refund_requested=0`, new token, attempts+1). Then one transaction first marks the row delivered `WHERE id AND status='delivering' AND claim_token` (this locks the row) and then copies the entitlement only from a row that is `delivered` under this worker's token. A worker whose claim was requeued, re-claimed or cancelled meanwhile grants nothing (PALM6 WEB's condition; both tables are InnoDB). The "Unlocked" toast shows only when the row reached `delivered` under this worker's token.
- **Refund.** One transaction sets `revoked` (it was granted) or `cancelled` (it was not) and revokes only this purchase's entitlement. Other purchases of the same SKU keep the unlock (contract rule 6). A `failed` or `review` row with a refund becomes `cancelled` only when no entitlement ever existed; otherwise it is left for staff.
- **Stuck claims.** Every sweep (not only restart) recovers rows idle in `delivering` longer than `Config.StuckMinutes` (10): no entitlement → `pending` (provably ungranted), entitlement → `review`, never re-granted. At restart the same recovery runs with no age limit. PALM6 WEB accepted this as contract rule 5 (`docs/STORE-DESIGN.md` @d055abe).
- **Columns written** on the web's table: status, attempts, claim_token, delivered_to, last_error, delivered_at, revoked_at, updated_at only. That matches the web's column grants. The grants themselves were verified by PALM6 WEB; this lab connects as the lab6 owner and does not enforce them.
- **Scope.** v1 SKUs only (founder-supporter, business-starter-pack, vehicle-cosmetic-pass). No cash, currency, random or Rockstar items. Bundles are expanded by the web. qty ≠ 1, an unknown SKU or a non-Discord account become `failed` with a fixed, staff-safe error.
- **FiveM guard.** Every entry point is inert unless the server sets `set palm6_store_platform vimp`. The read filter and the claim both require `platform='vimp'`. The 0050 table is deliberately NOT in `palm6_dbmigrate`, which targets the FiveM production DB. `custom.cfg` does not ensure `palm6_store`.
- **Lock conflicts.** Concurrent sweeps can hit InnoDB deadlocks. The victim statement rolls back whole: a lost claim, retried next sweep. One run logged 6 (`store/attempt1-deadlocks-boot1.txt`, outcome correct); the final run logged 0. Login and poll share an in-process lock, so one server does not contend with itself.

| Case | Result | Label |
|---|---|---|
| S1 delivery to an offline account; unlock visible online on that account only; replayed sweep no-op | `LAB_STORE_DELIVER_PASS` | TESTED |
| S2 webhook replay (same purchase_id twice) | `LAB_STORE_REPLAY_PASS`: 1 row, 1 entitlement | TESTED |
| S3 8 concurrent sweeps x 10 rows | `LAB_STORE_CONCURRENT_PASS`: 10 entitlements, every row attempts=1 | TESTED |
| S4 qty 2, unknown SKU, license account; refund of a failed row | `LAB_STORE_REJECT_PASS`: failed with fixed errors, nothing granted; then cancelled | TESTED |
| S5 platform `fivem` row | `LAB_STORE_PLATFORM_PASS`: never read (attempts 0) | TESTED |
| S6 refund before delivery | `LAB_STORE_REFUND_BEFORE_PASS`: cancelled, never entitled | TESTED |
| S7 refund lands between the sweep's read and its claim | `LAB_STORE_REFUND_RACE_PASS`: claim refused, then cancelled | TESTED (the timing is forced by a Notify hook) |
| S8 refund right after delivery | `LAB_STORE_REFUND_AFTER_PASS`: revoked next sweep, unlock gone, repeat no-op | TESTED |
| S9 two purchases of one SKU, refund one, then both | `LAB_STORE_SHARED_SKU_PASS` | TESTED |
| S10 dispute won: new purchase_id | `LAB_STORE_REDELIVER_PASS`: delivered; the old row stays revoked | TESTED |
| S11 ordinary sweep, rows idle in `delivering` 30 min: one ungranted, one granted, one fresh | `LAB_STORE_STUCK_SWEEP_PASS`: requeued + delivered once (attempts 2); granted → review, not re-granted; fresh claim untouched | TESTED (idle time staged by backdating `updated_at`) |
| S12 claim taken over between claim and grant | `LAB_STORE_NO_FALSE_TOAST_PASS`: grant matched nothing, no entitlement, no toast; recovered later, delivered once with one toast | TESTED (takeover forced by a hook) |
| S13 PALM6 WEB's slow worker: claim, requeue, second claim delivers, first worker finishes; variant requeued + refunded + cancelled first | `LAB_STORE_SLOW_WORKER_PASS`: 1 entitlement, 1 toast, second worker's write kept; refunded variant cancelled, never granted | TESTED (interleaving forced by a hook) |
| Restart | `LAB_STORE_RESTART_PASS`: ungranted interrupted row requeued and delivered once (attempts 2); granted one sent to review (not re-granted); settled rows and entitlements unchanged | TESTED (the interrupted states are staged in the DB as a crash leaves them) |
| Reconciliation | `LAB_STORE_RECONCILE_PASS`: delivered ↔ active entitlement 1:1, no orphan entitlements, no cancelled row ever granted | TESTED |
| Reading a real player's Discord id on VI:MP | the 0.3.6 server binary lists a `discord:` identifier kind and `GetPlayerIdentifierByType`; never read from a client | CLIENT-BLOCKED |
| Web column grants enforced against the game user | verified by PALM6 WEB on MariaDB 10.11; not in this lab | SIMULATED here |

Both boots `wrapper_rc=0` (`store/`, run staff3 on the committed code, which includes the staff tooling). DB readback is in `store/evidence-boot2.txt`. Mutants m25-m27 were built from a working tree that also held an unfinished, not-yet-committed staff tooling block (it only registers commands and exports); m19-m24 are from the previous commit's code.

Mutants (`store/mutants/`):

| Mutant | Change | Result |
|---|---|---|
| m19 | claim without `refund_requested=0` | FAIL rc 1 at `S7 claim refused after refund` |
| m20 | no requeue on restart | FAIL rc 1 at `restart: crashed delivery requeued` |
| m21 | revoke every entitlement of the account+SKU | FAIL rc 1 at `S9 keeps the SKU while another purchase covers it` |
| m22 | read filter without platform | survives (rc 0): the claim also requires `platform='vimp'` (defense in depth) |
| m22b | read filter and claim both without platform | FAIL rc 1 at `S5 fivem row untouched` |
| m23 | no qty check | FAIL rc 1 at `S4 ... delivered` |
| m24 | restart requeues every interrupted row, granted or not | FAIL rc 1 at `restart: granted interrupted delivery -> review, not re-granted` |
| m25 | ordinary sweep does not recover stuck claims | FAIL rc 1 at `S11 stale ungranted claim requeued and delivered once` |
| m26 | toast even when the grant matched nothing | FAIL rc 1 at `S12 no grant, no toast (1 toasts)` |
| m27 | grant ignores whether this worker still holds the claim | FAIL rc 1 at `S12 no grant, no toast (0 toasts)`: the takeover in S12 is the same hole, so it trips before S13 |
| control | `palm6_store_platform` convar unset | inert, nothing delivered, rc 1 at `S1` |

The first m21 attempt survived because the mutation was inert (the join already restricts to the purchase). It was redone on the join. The first run's log was overwritten by the rerun in the same run dir; its result (rc 0) is recorded only here.

### Staff tooling (`/storereview`, `/storeresolve`, `/storerecon`)

Staff only: the server console, or a player with the ACE `palm6.store.staff`, granted in server.cfg (`add_ace identifier.discord:<id> palm6.store.staff allow`, or `add_principal identifier.discord:<id> group.x` plus `add_ace group.x palm6.store.staff allow`). `Bridge.IsStaff` checks the player principal and each of the player's identifier principals. The same functions are exports for a later staff screen: `Resolve(src, purchase_id, action, note)` takes a **source**, never a staff name, and the audited identity is derived from it (`console` or `discord:<id>`). All three exports are inert unless `palm6_store_platform` is `vimp`.
- **List.** `review` and `failed` rows, claims idle in `delivering` past `StuckMinutes`, and refunds not settled after it. Each row shows whether an entitlement was ever granted and whether it is active.
- **Resolve** `<purchase_id> <action> [note]`. Each action is allowed only from certain statuses and only when its precondition holds in the database:

  | Action | From | Precondition | To |
  |---|---|---|---|
  | confirm | review | active entitlement, not refunded | delivered |
  | revoke | review, delivered | granted, refunded | revoked (entitlement revoked) |
  | cancel | review, failed, idle delivering | never granted | cancelled |
  | requeue | review, failed, idle delivering | never granted, not refunded | pending |

  The row is claimed with a staff token in one conditional UPDATE. Then one transaction changes the status under that token, applies the entitlement change, writes the audit row (copied from the row only if the status change landed) and releases the token. `palm6_store_audit` (game-owned, in `sql/0050`) records staff id, action, from/to status, note (control characters stripped, 255 max, staff-only) and UTC time. A refused resolution writes nothing.
- **Reconcile.** Drift must be zero. It counts five kinds: owed but not entitled, refunded but still entitled, entitled while pending/failed, entitlement with no delivery row, cancelled although granted. "Owed" means `refund_requested=0` (agreed with PALM6 WEB: the money may still be under review on the web side). Unsettled refunds and review rows are listed as context, not drift.

| Case | Result | Label |
|---|---|---|
| T1 review list | `LAB_STORE_STAFF_LIST_PASS` | TESTED |
| T2 each action refused when its guard fails (no audit), applied with one audit row when it holds; requeued row delivered once | `LAB_STORE_STAFF_RESOLVE_PASS` | TESTED |
| T3 non-staff player refused (no change, no audit, no list); staff player audited under their id | `LAB_STORE_STAFF_GATE_PASS` | TESTED (ACE check stubbed in the lab bridge) |
| T4 two staff resolve one row at once | `LAB_STORE_STAFF_RACE_PASS`: one applied, one audit | TESTED |
| T5 reconciliation clean, then each of the 5 drift kinds injected alone | `LAB_STORE_STAFF_RECON_PASS`: each detected as exactly 1; unsettled refund = awaiting, not drift | TESTED |
| T6 exports: free-text staff name, string "0", non-staff source refused with no audit; convar switched off at runtime → all 3 exports inert; console audited as `console` | `LAB_STORE_STAFF_EXPORT_PASS` | TESTED |
| T7 **real VI:MP ACE**: server.cfg grants ..63 directly and ..61 through `group.lab6staff`; ..62 has nothing. The real bridge code (`sv_framework.lua` loaded unmodified) decides. ..62 refused on all 3 commands; ..61 runs all 3 and is audited `discord:..61`; ..63 audited `discord:..63` | `LAB_STORE_STAFF_ACE_PASS` (verdicts `61=true 62=false 63=true` from `IsPrincipalAceAllowed`) | TESTED for the ACE system and the bridge; SIMULATED: the players' identifiers (no client connects, so `GetPlayerIdentifiers` is stubbed for 61-63) |
| `IsPlayerAceAllowed` for a real connected player; VI:MP filling in its identifiers; the staff reply/notify UI | | CLIENT-BLOCKED |

Found by T7: `/storereview` crashed on any listed row, because oxmysql returns `TINYINT(1)` as a boolean and the line formatted it with `%d`. Fixed (normalised to 0/1); m39 restores the bug. Probe on the lab server (run probe1, not kept as a generator): a resource's own `ExecuteCommand('add_ace ...')` is refused (`Access denied for command add_ace.`), so grants come only from server.cfg; `IsPlayerAceAllowed(0, ...)` is false, so the console is recognised by source 0 in code.

Mutants (`store/mutants/`, one per guard):

| Mutant | Change | Result |
|---|---|---|
| m28 | staff gate always passes | FAIL rc 1 at `T3 non-staff refused` |
| m29 | confirm without a landed entitlement | FAIL rc 1 at `T2 confirm refused: never granted` |
| m30 | cancel even if granted | FAIL rc 1 at `T2 cancel refused: it was granted` |
| m31 | revoke without a refund | FAIL rc 1 at `T2 revoke refused: not refunded` |
| m32 | requeue a refunded row | FAIL rc 1 at `T2 requeue refused: refunded` |
| m33 | confirm from any status | FAIL rc 1 at `T2 confirm twice refused, one audit` |
| m35 | Resolve export takes the caller's string as staff name | FAIL rc 1 at `T2 audit row content` |
| m36 | Resolve export works on an inert server | FAIL rc 1 at `T6 inert store: every export refuses` |
| m37 | IsStaff ignores identifier principals | FAIL rc 1 at `T7 real ACE verdicts` |
| m38 | audit identity not derived from the source | FAIL rc 1 at `T7 group-granted principal: all 3 commands, audit discord:..61` |
| m39 | boolean refund flag formatted with `%d` (the bug T7 found) | FAIL rc 1: `bad argument #4 to 'format' (number expected, got boolean)` |
| m34 | reconcile's orphan check broken | FAIL rc 1 at `T5 detects orphan_entitlement (0/0)` |

Gaps:
- No staff screen for `review` or `failed` rows yet; the commands and exports are the backend for one.
- Judge residual (GO on da154e6): any server resource can call `Resolve(0, ...)` and be audited as `console`. Exports trust the calling resource; callers must pass the real player source.
- Before live: the CLIENT-BLOCKED test with a real non-staff player and a real staff player, and real identifiers in the audit.

### VI:MP-native bridge: palm6_store as its own resource (store_res_lab.py)

The store no longer needs ox_lib or Qbox. `bridge/sv_framework.lua` (Qbox: `QBCore:Server:OnPlayerLoaded`, `ox_lib:notify`) is replaced by `bridge/sv_vimp.lua`, which uses only what VI:MP 0.3.6 itself provides. Its own default resources use the same calls:
- `playerJoining` triggers a sweep;
- `chat:addMessage` sends player lines, and needs VI:MP's stock `chat` resource, which is on by default;
- identifiers and ACE as before.

The manifest now says `game 'common'`, as VI:MP's own resources do, and depends on `oxmysql` only.

`store_res_lab.py` copies `resources/[custom]/palm6_store` unmodified next to the lab resource. VI:MP starts it from its own manifest, and the lab drives it only through its real cross-resource exports.

| Case | Result | Label |
|---|---|---|
| R0 (build time) no ox_lib/Qbox names in the store's code (comments excluded); dependencies exactly `{oxmysql}`; `game 'common'` | build refuses otherwise | TESTED |
| R1 VI:MP starts the resource from its manifest after the tables exist | `LAB_STORE_RES_START_PASS`: started, game `common`, dependencies `{oxmysql}`, chat started | TESTED |
| R2 `exports.palm6_store:Sweep()` from another resource delivers an offline purchase once; `HasEntitlement(non-player)` is false | `LAB_STORE_RES_DELIVER_PASS` | TESTED |
| R3 `playerJoining` makes the store sweep at once | `LAB_STORE_RES_JOIN_PASS`: delivered in about 0.3 s (the poll is 30 s) | TESTED; the event is fired by the lab, since no client can join |
| R4 cross-resource staff exports | `LAB_STORE_RES_STAFF_PASS`: Reconcile drift 0; `Resolve('<string>')` refused; `Resolve(0)` audited `console` | TESTED |
| R5 chat: a line to a non-player does not error; with chat stopped the store keeps delivering | `LAB_STORE_RES_CHAT_PASS` | TESTED; a line shown on a real client, and the one-time "chat not started" warning (it fires only when messaging an online buyer), are CLIENT-BLOCKED |
| R6 convar off → `Sweep` delivers nothing; back on → delivers | `LAB_STORE_RES_INERT_PASS` | TESTED |

Final run res3: `wrapper_rc=0`. The embedded store lab (both boots, including the real ACE test T7 now loading `sv_vimp.lua`) still passes: staff4, `wrapper_rc=0` twice.

Found: VI:MP stores a manifest block under the key as written (`GetResourceMetadata(r,'dependencies',0)`), where FiveM uses the singular `dependency`. Probe run `res-probe`.

Mutants (`store/mutants/`):

| Mutant | Change | Result |
|---|---|---|
| m42 | join hook on `playerSpawned` instead of `playerJoining` | FAIL rc 1 at `R3 join hook swept at once` |
| m43 | `qbx_core` back in the dependencies | build refused: `R0 ... fxmanifest.lua: qbx` |
| m44 | manifest without `@oxmysql/lib/MySQL.lua` | FAIL rc 1 at `R2 delivered through the real resource` |
| m46 | `game 'gta5'` | build refused: `R0 game must be 'common'` |

### Live test plan: real players, real identifiers, staff reply UI (CLIENT-BLOCKED, not run)

This is the test the Judge requires before live. It cannot run yet: there is no authorized GTA VI PC client and no second human. Everything below is a plan, and nothing in it has been executed.

**People and roles**

| Role | Who | Needs |
|---|---|---|
| N, non-staff player | human 1 | an authorized GTA VI PC client, the VI:MP client, their own Discord account linked |
| S, staff player | human 2, on a separate PC | the same |
| Operator | a seat at the lab server console | lab6 access, the capture tools |

**Prerequisites. All must be true before step 1; none are done:**
1. ~~**The store must run as its own resource on VI:MP.**~~ **Done: see "VI:MP-native bridge" above (store_res_lab.py).** Original note: Today the store is tested by embedding its code in the lab resource. The real `palm6_store` manifest depends on `ox_lib` and `qbx_core`, which the VI:MP lab server does not have. Its bridge also hooks `QBCore:Server:OnPlayerLoaded` and notifies through `ox_lib:notify`.
   - Needed: a VI:MP bridge whose dependencies are only `oxmysql`. It hooks VI:MP's own player-joined event and uses VI:MP's notify/chat output.
   - It gets its own lab test first, like the rest of the store.
2. **Network: the lab server only listens on loopback (`127.0.0.1:7788`).** Two humans on separate PCs cannot reach it.
   - Opening it, for example on the private tailnet address with a server password and `sv_master 0`, changes the brief's "loopback-bound" rule. That needs Kai's or the Judge's explicit go.
   - It must never be publicly listed.
3. **Grants.** The operator adds, only in the lab server's private cfg (not committed):
   - `add_principal identifier.discord:<S> group.lab6staff`
   - `add_ace group.lab6staff palm6.store.staff allow`

   N gets nothing. Real Discord IDs never go into git, the board or messages; use tails (..1234) there.
4. **Database.** Use a fresh `lab6`, or `lab6_test` if the web takes part: the web only allows sandbox payments on a DB ending in `_test`.
   - Load the web's 0007 deliveries DDL and `sql/0050`.
   - Stage three rows on S's and N's accounts: one `review` row that was never granted (to cancel), one `review` row that was granted (to confirm), and one `pending` row for N (delivery).
5. **Identity probe.** A lab-only resource prints, on player join, each identifier kind that player has and the last 4 characters of each value. It is never committed with real values.
6. **Recording.** The VI:MP server and client build numbers, and the gtarp commit, are noted before starting.

**Steps and pass/fail checks**

| # | Step | PASS when | FAIL means |
|---|---|---|---|
| L1 | N, then S, join. Read the identity probe line for each | Both have a `discord:` identifier whose tail matches the Discord account they used | VI:MP does not expose Discord IDs. Stop all store tests; the web's account-link fallback (contract rule 10) is needed |
| L2 | N runs `/storereview`, `/storerecon`, then `/storeresolve <review row> cancel test` (chat or console, whichever VI:MP offers; record which) | N sees "Staff only." each time (3 times); no list or drift text reaches N; DB: row unchanged, `palm6_store_audit` count unchanged | the staff gate leaks, or the refusal is invisible to the player |
| L3 | S runs `/storereview` | S sees one line per row: purchase id, sku, status, refund/granted/active counts; nothing cut off or garbled; the server log shows no error | the reply UI is unusable, or the boolean/format class of bug is back |
| L4 | S runs `/storerecon` | S sees `drift 0 (...)` and the five kind lines | |
| L5 | S runs `/storeresolve <never-granted row> cancel live test` | S sees `OK <id>: review -> cancelled`; DB: row `cancelled`, exactly 1 audit row with `staff` = `discord:<S>` whose tail matches L1's probe, `note` = `live test`, `at` in UTC | the identity is not derived from the real player, or the audit is wrong |
| L6 | S runs `/storeresolve <granted row> confirm` | `OK ... review -> delivered`; 1 more audit row for S | |
| L7 | The operator removes S's grant at the console (`remove_principal identifier.discord:<S> group.lab6staff`); S retries `/storereview` | S now sees "Staff only." | an ACE change needs a restart (record it; not a fail if documented) |
| L8 | The operator runs a sweep with N online and N's `pending` row present | N sees "Unlocked: <label>" once; DB: delivered, 1 entitlement; `delivered_to` = `discord:<N>` | the delivery toast is missing, duplicated or sent to the wrong player |
| L9 | The operator runs `storerecon` at the server console | it prints drift 0 to the console, and the audit identity for console actions is `console` | |

**Captured, redacted:** per step, a screenshot or short clip from N's and S's clients, so the UI is visible. Also the server log for the session, SQL readback after L5, L6 and L8 (deliveries, entitlements, audit), the probe output (tails only), build numbers and the gtarp sha, and a results table with PASS/FAIL per check. Discord IDs appear as tails in everything committed.

**Abort:** stop and report if anything appears on the public server list, if a FiveM resource or the live box is touched, or if any real-money path is reachable. The lab has no payment provider.

**Clean-up:** remove S's grant and the probe resource, drop the lab DB, and close the opened endpoint back to loopback.
- Game features do not consume entitlements yet. What each SKU unlocks in game is not designed.
- Discord-id availability on VI:MP is unproven (above).
- Column grants are not enforced in this lab.

## Rollout gaps (from review of b0dd27f and 1e29a2c; not lab blockers)

- Locked courier claims (H-type: unknown bank result, `payout_pending=1`) need a staff review list or alert. Today they surface only as a console line and a notice to the courier.
- Releasing a G-type claim must be reconciled against the real bank's record (the Qbox/bank transaction log for `courier-payout:ID`), not only our own ledger. The lab's `lab_bank_ledger` stands in for that record.
- Open `palm6_market_refund_review` rows need the same staff list or alert.
- A crash-safety test on a real ox_inventory/Qbox stack (kill the process between removal and save).

## Still open

- Live: no authorized compatible game client (GTA VI has no official PC release) and no two consenting humans. Race, disconnect and rejoin, persistence across a real client, access denial, and in-game WebView focus and close are all PENDING.
- Adapters: players, cash, bank and inventory are still lab stand-ins on MariaDB (`lab_items`), not real Qbox accounts or a full ox_inventory. Covered above with synthetic sessions: identity and reconnect, bank rejection and ambiguous credit, inventory persistence and concurrent transfers. Still to come in Kai's order: duty and role revocation, MDT evidence and BOLO persistence, economy feeds and UI callbacks.
- Vault races are covered by `vault_race.py` (Atlas, 34236d6) and were not re-run here, to avoid duplicating that work.
