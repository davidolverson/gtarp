-- ============================================================================
-- palm6_robbery/server/main.lua
--
-- ATM robberies. Two phases: `start` validates (police gate, cooldown,
-- proximity), reserves the target, records a durable incident, opens its
-- evidence case and fires dispatch; `complete` pays out after the
-- client-side hold, unless the incident was resolved first (arrest).
-- Pure logic — all framework/native access via Bridge.*.
--
-- Durable incidents (sql/0049_robbery_incidents.sql): every state change is a
-- conditional UPDATE from an allowed status, so a payout and an arrest racing
-- for the same incident cannot both win, and two officers cannot both be
-- credited with the same arrest.
-- ============================================================================

local cd      = {}  -- [index] = unix expiry
local pending = {}  -- [src] = { index, startedAt, holdUntil, cid, incident }

local OPEN = "('active','abandoned','expired')"  -- statuses an arrest may still claim

local function db(fn)
    local ok, r = pcall(fn)
    if ok then return r end
    print('[palm6_robbery] db error: ' .. tostring(r))
    return nil
end

local function nearby(src, coords)
    local c = Bridge.GetCoords(src)
    if not c or not coords then return true end
    return Bridge.Distance(c, coords) <= (Config.InteractRadius + 2.5)
end

-- Move an incident from one of `from` (SQL list) to `to`. True only for the
-- single caller whose UPDATE matched.
local function transition(id, from, to, extraSet, extraArgs)
    local args = { to }
    for _, v in ipairs(extraArgs or {}) do args[#args + 1] = v end
    args[#args + 1] = id
    local n = db(function()
        return MySQL.update.await(
            ('UPDATE palm6_robbery_incidents SET status = ?%s WHERE id = ? AND status IN %s')
                :format(extraSet or '', from), args)
    end)
    return tonumber(n) == 1
end

local function evidence(fn)
    if not Bridge.ResourceStarted('palm6_evidence') then return nil end
    local ok, r = pcall(fn, exports.palm6_evidence)
    if ok then return r end
    print('[palm6_robbery] evidence error: ' .. tostring(r))
    return nil
end

RegisterNetEvent('palm6_robbery:start', function(index)
    local src = source
    local loc = Config.ATMs.locations[index]
    if not loc then return end
    local cid = Bridge.GetCitizenId(src)
    if not cid then return end

    if Bridge.CountOnDutyPolice() < (Config.MinPolice or 0) then
        Bridge.Notify(src, 'Robbery', 'It is too quiet — not enough police around.', 'error')
        return
    end

    if Config.RequireWeapon and not Bridge.IsArmed(src) then
        Bridge.Notify(src, 'Robbery', 'You need a weapon out for this.', 'error')
        return
    end

    if not nearby(src, loc.coords) then return end

    -- Check and reserve with no yield in between: everything above may wait on
    -- the framework, so two robbers at one ATM must be decided here, in one step.
    local now = os.time()
    if (cd[index] or 0) > now then
        Bridge.Notify(src, 'Robbery', 'This spot was hit recently. Come back later.', 'error')
        return
    end
    if pending[src] then return end
    local prevCd = cd[index]
    cd[index] = now + Config.ATMs.cooldown_secs
    local pend = { index = index, startedAt = now, cid = cid,
                   holdUntil = now + Config.ATMs.hold_seconds + 5 }
    pending[src] = pend

    -- Durable record. Without it there is no way to stop a payout after an
    -- arrest or to reconcile payouts, so a robbery that cannot be recorded
    -- does not start.
    pend.incident = db(function()
        return MySQL.insert.await(
            'INSERT INTO palm6_robbery_incidents (site, citizenid, status, started_at, hold_until) VALUES (?, ?, ?, ?, ?)',
            { index, cid, 'active', now, pend.holdUntil })
    end)
    if not pend.incident then
        if pending[src] == pend then pending[src] = nil end
        cd[index] = prevCd
        Bridge.Notify(src, 'Robbery', 'Something is off here. Not now.', 'error')
        return
    end

    -- Evidence case for the incident: dispatch facts only. The robber's
    -- identity is linked on arrest, not here (police do not know it yet).
    local caseId = evidence(function(ev)
        return ev:EnsureCase('robbery:' .. pend.incident,
            ('%s — %s'):format(Config.Dispatch.label, loc.label), 'palm6_robbery')
    end)
    if caseId then
        evidence(function(ev)
            return ev:AppendEntry(caseId, 'dispatch',
                { incident = pend.incident, site = index, label = loc.label,
                  coords = { x = loc.coords.x, y = loc.coords.y, z = loc.coords.z },
                  at = now }, 'palm6_robbery')
        end)
        db(function()
            return MySQL.update.await('UPDATE palm6_robbery_incidents SET case_id = ? WHERE id = ?',
                { caseId, pend.incident })
        end)
    end

    Bridge.AlertPolice(loc.coords,
        ('%s — %s'):format(Config.Dispatch.label, loc.label),
        Config.Dispatch.durationSeconds,
        Config.Dispatch.blipSprite, Config.Dispatch.blipColour, Config.Dispatch.blipScale)

    -- Server-only signal for shadow listeners (palm6_witnesses): fired ONLY
    -- after every gate above passed, so rejected/forged starts never leak.
    -- TriggerEvent (local), never a net event — clients cannot fake this.
    TriggerEvent('palm6_robbery:started', src)

    TriggerClientEvent('palm6_robbery:begin', src, { index = index, hold = Config.ATMs.hold_seconds })
end)

RegisterNetEvent('palm6_robbery:complete', function(index)
    local src = source
    local pend = pending[src]
    if not pend or pend.index ~= index then return end
    pending[src] = nil
    local elapsed = os.time() - pend.startedAt
    if os.time() > pend.holdUntil or elapsed < Config.ATMs.hold_seconds then
        -- too late / skipped the hold client-side: the job is off, no payout
        transition(pend.incident, "('active')", 'cancelled')
        return
    end

    local loc = Config.ATMs.locations[index]
    if not loc or not nearby(src, loc.coords) then
        transition(pend.incident, "('active')", 'cancelled')
        Bridge.Notify(src, 'Robbery', 'You left the ATM.', 'error')
        return
    end

    -- Claim the payout. If an officer booked the robber first, the incident is
    -- 'arrested' and this matches nothing: no cash.
    local reward = math.random(Config.ATMs.reward_min, Config.ATMs.reward_max)
    if not transition(pend.incident, "('active')", 'paid', ', reward = ?, resolved_at = ?',
                      { reward, os.time() }) then
        Bridge.Notify(src, 'Robbery', 'The job went bad.', 'error')
        return
    end

    local ok, credited = pcall(Bridge.AddCash, src, reward, 'robbery')
    if not ok or credited == false then
        local to = ok and 'payout_failed' or 'payout_unknown'
        transition(pend.incident, "('paid')", to)
        print(('^1[palm6_robbery] payout not confirmed: incident %d %s $%d (%s) — staff review^0')
            :format(pend.incident, pend.cid, reward, to))
        Bridge.Notify(src, 'Robbery', 'The cash did not make it. Staff have been told.', 'error')
        return
    end

    Bridge.Notify(src, 'Robbery', ('You got away with $%d.'):format(reward), 'success')
end)

RegisterNetEvent('palm6_robbery:cancel', function()
    local src = source
    local pend = pending[src]
    if not pend then return end
    pending[src] = nil
    transition(pend.incident, "('active')", 'cancelled')
    -- Soft penalty on cancel so start/cancel can't spam dispatch, but a genuine
    -- interruption isn't a full 30-minute lockout.
    cd[pend.index] = os.time() + 60
end)

AddEventHandler('playerDropped', function()
    local pend = pending[source]
    pending[source] = nil
    -- Disconnecting forfeits the payout; police can still arrest (status stays open).
    if pend then transition(pend.incident, "('active')", 'abandoned') end
end)

-- ADDITIVE export for palm6_mdt bookings.
-- ClaimArrest(citizenid, officerCid, bookingId) -> number of open incidents this
-- booking resolved (0 when there were none, or another booking/payout won).
exports('ClaimArrest', function(citizenid, officerCid, bookingId)
    local rows = db(function()
        return MySQL.query.await(
            'SELECT id, case_id FROM palm6_robbery_incidents WHERE citizenid = ? AND status IN ' .. OPEN,
            { citizenid })
    end) or {}
    local won = 0
    for _, r in ipairs(rows) do
        if transition(r.id, OPEN, 'arrested', ', resolved_by = ?, booking_id = ?, resolved_at = ?',
                      { officerCid, bookingId, os.time() }) then
            won = won + 1
            if r.case_id then
                evidence(function(ev) return ev:LinkSuspect(r.case_id, citizenid) end)
                evidence(function(ev)
                    return ev:AppendEntry(r.case_id, 'arrest',
                        { incident = r.id, booking_id = bookingId, officer = officerCid }, 'palm6_robbery')
                end)
            end
        end
    end
    return won
end)

-- Restart: no robbery survives a restart (holds live in memory), so open
-- 'active' incidents expire unpaid. Per-site cooldowns are rebuilt from the
-- incident log, so a restart cannot be used to re-hit a spot early.
AddEventHandler('onResourceStart', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    db(function()
        return MySQL.update.await(
            "UPDATE palm6_robbery_incidents SET status = 'expired', resolved_at = ? WHERE status = 'active'",
            { os.time() })
    end)
    local rows = db(function()
        return MySQL.query.await(
            "SELECT site, MAX(started_at) AS t FROM palm6_robbery_incidents WHERE status <> 'cancelled' GROUP BY site")
    end) or {}
    for _, r in ipairs(rows) do
        local site, t = tonumber(r.site), tonumber(r.t)
        if site and t then cd[site] = math.max(cd[site] or 0, t + Config.ATMs.cooldown_secs) end
    end
end)
