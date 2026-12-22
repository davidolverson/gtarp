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
