# Palm6 VI:MP integration lab

Tested on Linux with VI:MP 0.3.6, Node 24.24.0, oxmysql 2.15.0 and MariaDB 10.11.18. This is a disposable server test. Never load the fixture into a real city. Keep the server private and bound to loopback. No test requires production credentials.

## Courier rollout

Before starting the changed courier resource, apply upgrade-courier.sql to its database. Do not roll back to the old handler while a pending payout exists. A conditional claim prevents duplicate credits and blocks abandonment refunds during payment. A confirmed rejection releases the claim. The original courier can run /courierretry ID at the destination before expiry. The character and distance checks run again. Success requires an explicit true from AddMoney. A lost response or crash leaves the claim locked.

For pending rows, compare the bank ledger reason courier-payout:ID with the character, amount and time. Stop the worker during reconciliation. Mark complete only with proof of payment. Release a claim only after proving the credit never occurred. Leave uncertain outcomes locked. Historical unpaid completions are not automatically replayed. The lab cannot prove Qbox bank durability. Escrow creation and refunds are separate operations outside this fix.

## Repeat the city test

1. From the repository root run python3 tools/gta6/city.py /path/to/new/server/resources/citylab using a fresh output directory. The generator embeds Palm6 sources at build time. Regenerate after changes.
2. Use an empty isolated MariaDB database named lab6 and an account limited to it. Load fixture.sql followed by upgrade-courier.sql. Use the upstream oxmysql release in place of the stock SQLite shim. Set vimp_js to 1, set mysql_connection_string privately, then ensure oxmysql and citylab in that order. Keep public listing off.
3. Boot twice on the same database. Wait for P6_OPERATOR_READY before shutdown each time. Save both logs. Use a fresh fixture for another test cycle. Execute console actions only after the scripted cycle or on a separate fixture.
4. With Python Playwright and chromium on PATH, run python3 tools/gta6/panels.py SECOND_BOOT_LOG from the repo root. The browser replays server output with a simulated NUI callback. It checks visible content and close requests for four panels at two resolutions.
5. Optional console commands are p6lab deposit 100, p6lab withdraw 100, p6lab economy, p6lab gang, p6lab take, p6lab bolos, p6lab give, p6lab inventory, p6lab bolo TEXT and p6lab boloclear ID. Restricted client command /p6preview followed by gangs, inventory, economy or mdt displays the last available synthetic snapshot. It does not grant any player account access.

## Observed results

- The separate courier_lab.py suite ran the same 12 baseline checks on VI:MP, FasterMP p11.202 and ReVIvedMP 0.1.169. Restart tests passed on all three with SQLite, a declined credit and an ambiguous credit.
- MariaDB first boot passed LAB_GANG_PASS, LAB_ECONOMY_PASS and LAB_MDT_INVENTORY_PASS. The gang client flow created Harbor Test, deposited 700, rejected a nonmember withdrawal and withdrew 200. The economy panel reflected 500. Insufficient cash was rejected.
- The second boot passed LAB_COURIER_RESTART_PASS, LAB_ECONOMY_PASS and LAB_MDT_INVENTORY_PASS. The rejected credit retried exactly once after restart despite two completion requests. The MDT read and resolved a persisted BOLO. Off-duty and missing-tablet attempts failed. Quantity underflow and duplicate nonstackable tablets were rejected.
- Separate console run increased the vault to 600 and reproduced the missing tablet denial after taking the tablet. Chromium passed eight panel checks. An optional oxmysql version lookup failed DNS resolution. Database queries succeeded.

## Unverified boundaries

Synthetic player slots, gang dialog input, event dispatch, cash and inventory use fixtures. The adapter reads Palm6 item definitions and exercises the tablet. Full ox_inventory, actual Qbox accounts, external crime feeds, evidence, police duty integrations, multi-client synchronization and game WebView focus are outside this test. No real clients joined. For a game test use an authorized compatible client on an isolated machine, verify the four previews and close/focus, then connect two independent authenticated characters to real framework adapters before testing balances, reconnects, races and role changes.
