-- ============================================================================
-- palm6_evidence/bridge/sv_vimp.lua
--
-- VI:MP adapter (server). The ONLY file in this resource that calls platform
-- natives or other resources for identity/duty. server/main.lua is unchanged
-- from the FiveM version and calls Bridge.* only. Needs oxmysql; player
-- messages need VI:MP's stock `chat` resource. No ox_lib, no Qbox.
-- ============================================================================

Bridge = {}

-- ---------------------------------------------------------------------------
-- The city core (identity, job, cash, items). VI:MP has no character, job or
-- money system of its own, and Qbox does not run on it. Those four things come
-- from ONE resource that implements the palm6 core contract
-- (docs/GTA6-CORE-CONTRACT.md); its name is the convar palm6_core
-- (default 'palm6_core'). No such resource exists yet: until one runs, every
-- call fails closed (no character, not on duty, no cash paid, no item), so the
-- server logic refuses instead of guessing.
-- ---------------------------------------------------------------------------
local function coreName()
    return GetConvar('palm6_core', 'palm6_core')
end

-- Call contract function `fn` on the core. nil when the core is not running or
-- the call errors.
local function core(fn, ...)
    local name = coreName()
    if GetResourceState(name) ~= 'started' then return nil end
    local args = { ... }
    local ok, v = pcall(function()
        local e = exports[name]
        return e[fn](e, table.unpack(args))
    end)
    if not ok then return nil end
    return v
end

-- VI:MP's GetPlayerPed returns the number it is given even when no such player
-- is connected (lab probe 2026-12-21), so presence is checked by name.
local function online(src)
    return type(src) == 'number' and src > 0 and GetPlayerName(src) ~= nil
end

local function str(v)
    return type(v) == 'string' and v ~= '' and v or nil
end

-- Stable per-character id, or nil.
function Bridge.GetCitizenId(src)
    return str(core('GetCitizenId', src))
end

-- Is this source an on-duty police officer right now?
function Bridge.IsOnDutyPolice(src)
    local job = core('GetJob', src)
    return type(job) == 'table' and job.name == 'police' and job.onduty == true
end

-- Display name for a source, for evidence-log attribution.
function Bridge.GetPlayerName(src)
    local name = str(core('GetCharacterName', src))
    if name then return name end
    return GetPlayerName(src) or ('player %d'):format(src)
end

-- Notify a player (one chat line; VI:MP has no toast UI of its own).
function Bridge.Notify(src, title, msg, t)
    TriggerClientEvent('chat:addMessage', src, { args = { title or 'Evidence', tostring(msg) } })
end

-- Current coords of a player's ped as {x,y,z}, or nil.
function Bridge.GetCoords(src)
    if not online(src) then return nil end
    local ped = GetPlayerPed(src)
    if not ped or ped == 0 then return nil end
    local c = GetEntityCoords(ped)
    return { x = c.x, y = c.y, z = c.z }
end

-- Distance in metres between two coord tables (accepts vector3 too).
function Bridge.Distance(a, b)
    return #(vector3(a.x, a.y, a.z) - vector3(b.x, b.y, b.z))
end

-- Monotonic server clock in milliseconds (for command rate limiting).
function Bridge.NowMs()
    return GetGameTimer()
end

-- The evidence locker's storage. VI:MP has no inventory system, so there is
-- no stash to register: the locker request is still gated server-side (on
-- duty, in range) and the client says storage is unavailable.
function Bridge.RegisterStash(id, label, slots, maxWeight, groups, coords)
end
