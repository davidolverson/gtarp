# palm6 core contract (VI:MP)

Status 2026-12-21: **contract only. No resource implements it yet.** The lab has a stand-in, `labcore`, written by `tools/gta6/cr_res_lab.py`.

## Why it exists

On FiveM, every palm6 resource got four things from Qbox (`qbx_core` plus `ox_inventory`):
- who a player's character is;
- their job and duty;
- their cash;
- their items.

VI:MP has none of these, and Qbox does not run on it. The VI:MP bridges of `palm6_evidence`, `palm6_robbery` and `palm6_mdt` therefore ask **one** resource for them. That resource is named by the convar `palm6_core` (default `palm6_core`).

Which resource it is, and where its characters come from, is not settled. It turns on decision D2 (keep, migrate or start fresh; see `GTA6-FIVEM-CUT-PREP.md`). It is a product decision, not part of the port.

## Rule: fail closed

If the core is not started, a call errors, or the core returns the wrong type, the bridge answers:
- no character;
- not on duty;
- no cash paid;
- no item.

The unchanged server logic then refuses: no robbery, no booking, no MDT. It never guesses an identity. One exception is the robbery bridge's `IsArmed`, which was advisory on FiveM and stays so.

## Exports the core must provide

Each is called as `exports[core]:Fn(...)`.

| Export | Returns | Used by |
|---|---|---|
| `GetCitizenId(src)` | the character id string, or nil | evidence, robbery, mdt |
| `GetCharacterName(src)` | the display name, or nil (the bridge falls back to the VI:MP player name) | evidence, mdt |
| `GetCitizenName(citizenid)` | the display name for an online or offline character, or nil if no such character | mdt |
| `GetJob(src)` | `{ name = 'police', onduty = true }`, or nil | evidence, robbery, mdt (on duty = `name == 'police' and onduty == true`) |
| `AddCash(src, amount, reason)` | exactly `true` only if the cash was applied; anything else counts as not paid | robbery (the unchanged payout_failed / payout_unknown handling then applies) |
| `HasItem(src, item)` | exactly `true` if the player carries at least one | mdt (`mdt_tablet`) |

## Not covered (VI:MP has no equivalent yet)

- **Evidence locker storage.** There is no inventory to put a stash in. The request is still gated server-side, and the client says storage is unavailable.
- **The FiveM police resource's MDT contract.** mdt uses `Config.MDTDefaults`, as it always did when that resource was missing.
- **Map blips, help text, keys, progress bar.** The client adapters use chat lines and chat commands (`/robatm`, `/evidencelocker`). This is CLIENT-BLOCKED: never run on a real client.
- **ATM and locker coordinates.** They are still Los Santos points (Tier 3).

## Options for the core (for David's decision; nothing built)

Written 2026-12-21 at Kai's request. The effort figures are rough seat-days, including a lab test and mutants in the style of the existing labs. Every option is equally CLIENT-BLOCKED for real play: it needs a GTA VI client and a second human.

What any option must provide: the six exports above, plus a way to create a character, a way to put police on and off duty, and a cash balance that cannot double-pay. The lab already has proven patterns for the last part (store exactly-once, `bank_lab.py`).

### A. A small palm6 core, starting fresh (D2 = archive, start fresh)

- A new `palm6_core` resource on oxmysql, with three tables: characters, jobs and cash.
- Characters:
  - one per VI:MP account, keyed by the account identifier, with a generated `citizenid`;
  - a first and last name set once with a chat command.
- Duty: `/duty` for police, allowed by an allow-list table (or ACE, as the store's staff gate uses) and audited.
- Cash: a balance with conditional updates and a ledger, the courier and bank lab rules.
- Items: only what C&R needs (`mdt_tablet` as a flag), not an inventory.
- **Effort:** about 3-4 seat-days.
- **Risk:**
  - Low for the code, since it is a small surface built on patterns the labs already test.
  - Medium for the product: everyone starts from zero, and players lose nothing only because nothing carries over.
  - Open: which identifier is the account. VI:MP lists `license` and `discord`; neither has been read from a real client.

### B. The same core, plus an import of the FiveM characters (D2 = migrate)

- Option A, plus a one-time import of the FiveM `players` rows (citizenid, charinfo, money, job) from the D2 archive dump.
- Existing `citizenid`s then keep their meaning in our tables (evidence suspects, bookings, gangs, courier).
- **Effort:** A plus about 2-3 seat-days (import, mapping, reconciliation report).
- **Risk:** high, and blocked today:
  - The archive dump does not exist yet: the database credential on file is refused.
  - A FiveM `license:` is a Rockstar/FiveM account id. Whether a GTA VI player shows the same id on VI:MP is unknown, so linking a player to their old character may need a claim step (for example via the verified Discord id).
  - Carrying the FiveM economy carries its imbalances.

### C. Adopt an outside VI:MP framework

- Use a community character and economy framework, if one appears, and write a thin adapter like `labcore` that maps its calls to the six exports.
- **Effort:** about 1-2 seat-days for the adapter and tests, once a framework is chosen.
- **Risk:** unknown and high.
  - None was evaluated, and VI:MP's own stock resources include none. VI:MP is at 0.3.6.
  - We would depend on someone else's money and identity code, with a security review owed before any real cash flows through it.

### Recommendation

**A now, built so that B can be added later.** Keep `citizenid` a plain string, and keep the import as a separate one-time tool. A unblocks C&R play as soon as a client exists, and does not wait on the database credential. B stays possible if David chooses to migrate. C only if a maintained framework exists by then.
