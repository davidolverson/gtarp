-- ============================================================================
-- palm6_robbery/bridge/sv_vimp.lua
--
-- VI:MP adapter (server). The ONLY file in this resource that calls platform
-- natives or other resources for identity/duty/cash. server/main.lua is
-- unchanged from the FiveM version and calls Bridge.* only. Needs oxmysql;
-- player messages need VI:MP's stock `chat` resource. No ox_lib, no Qbox.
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

-- Notify a player (one chat line; VI:MP has no toast UI of its own).
function Bridge.Notify(src, title, msg, t)
    TriggerClientEvent('chat:addMessage', src, { args = { title or 'Robbery', tostring(msg) } })
end

-- Pay the player `amount` in cash. True only if the core says it applied
-- (exactly true): anything else is not a payment.
function Bridge.AddCash(src, amount, reason)
    return core('AddCash', src, amount, reason) == true
end

-- Current coords of a player's ped as {x,y,z}, or nil. Anti-abuse proximity.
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

-- Is this player's ped holding a weapon? Advisory, as it was on FiveM (fails
-- open there too). GTA VI identifies weapons by 64-bit keys and the unarmed
-- key is not known yet (no client to read it from), so on VI:MP this always
-- answers armed for an online player: Config.RequireWeapon is not enforced
-- server-side. The client check still runs.
function Bridge.IsArmed(src)
    return online(src)
end

-- List of server ids of on-duty police.
local function onDutyPolice()
    local out = {}
    for _, sid in ipairs(GetPlayers()) do
        sid = tonumber(sid)
        local job = core('GetJob', sid)
        if type(job) == 'table' and job.name == 'police' and job.onduty == true then
            out[#out + 1] = sid
        end
    end
    return out
end

-- How many police are on duty right now.
function Bridge.CountOnDutyPolice()
    return #onDutyPolice()
end

-- Send a dispatch alert to every on-duty officer. `coords` is {x,y,z}. The
-- client renders it via our own palm6_robbery:dispatch event.
function Bridge.AlertPolice(coords, label, durationSeconds, sprite, colour, scale)
    for _, sid in ipairs(onDutyPolice()) do
        TriggerClientEvent('palm6_robbery:dispatch', sid, {
            coords = coords, label = label, duration = durationSeconds,
            sprite = sprite, colour = colour, scale = scale,
        })
    end
end

function Bridge.ResourceStarted(name)
    return GetResourceState(name) == 'started'
end
