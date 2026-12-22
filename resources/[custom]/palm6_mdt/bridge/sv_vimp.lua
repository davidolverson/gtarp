-- ============================================================================
-- palm6_mdt/bridge/sv_vimp.lua
--
-- VI:MP adapter (server). The ONLY file in this resource that calls platform
-- natives or other resources for identity/duty/items. server/main.lua is
-- unchanged from the FiveM version and calls Bridge.* only. Needs oxmysql;
-- player replies need VI:MP's stock `chat` resource. No ox_lib, no Qbox.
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

-- Display name for BOLO/report attribution.
function Bridge.GetPlayerName(src)
    local name = str(core('GetCharacterName', src))
    if name then return name end
    return GetPlayerName(src) or ('player %d'):format(src)
end

-- Is this source an on-duty police officer right now? (palm6_evidence's
-- exact gate.)
function Bridge.IsOnDutyPolice(src)
    local job = core('GetJob', src)
    return type(job) == 'table' and job.name == 'police' and job.onduty == true
end

-- Is the source carrying at least one of `item`?
function Bridge.HasItem(src, item)
    return core('HasItem', src, item) == true
end

-- Notify a player (one chat line; VI:MP has no toast UI of its own).
function Bridge.Notify(src, title, msg, t)
    TriggerClientEvent('chat:addMessage', src, { args = { title or 'MDT', tostring(msg) } })
end

-- Notify every on-duty officer (BOLO broadcast).
function Bridge.NotifyPolice(title, msg, t)
    for _, src in ipairs(GetPlayers()) do
        src = tonumber(src)
        if Bridge.IsOnDutyPolice(src) then
            Bridge.Notify(src, title, msg, t)
        end
    end
end

-- Reply to a command invoker: console gets prints, players get chat lines.
function Bridge.Reply(src, lines)
    for _, line in ipairs(lines) do
        if src == 0 then
            print('[palm6_mdt] ' .. line)
        else
            TriggerClientEvent('chat:addMessage', src,
                { color = { 116, 178, 255 }, args = { 'MDT', line } })
        end
    end
end

-- Resolve a citizenid to a display name, online or offline, or nil when no
-- such citizen exists. Character records belong to the core.
function Bridge.GetCitizenName(citizenid)
    return str(core('GetCitizenName', citizenid))
end

-- Server source for an online character, or nil.
function Bridge.GetSourceByCitizenId(citizenid)
    for _, src in ipairs(GetPlayers()) do
        src = tonumber(src)
        if Bridge.GetCitizenId(src) == citizenid then
            return src
        end
    end
    return nil
end

-- The MDT contract published by the FiveM police resource does not exist on
-- VI:MP: server/main.lua falls back to Config.MDTDefaults, as it always did
-- when that resource was not running.
function Bridge.GetMDTContract()
    return nil
end

-- Subscribe to the central police-alert event. handler(text, src|nil,
-- coords|nil). Unchanged rule: a real client's `source` is trusted first; the
-- payload's playerSource only when a server resource raised it (source 0).
function Bridge.OnPoliceAlert(handler)
    RegisterNetEvent('police:server:policeAlert', function(text, _camId, playerSource)
        local src
        if source and source ~= 0 then
            src = source
        else
            src = tonumber(playerSource)
            if src == 0 then src = nil end
        end
        local coords
        if src and online(src) then
            local ped = GetPlayerPed(src)
            if ped and ped ~= 0 then
                local c = GetEntityCoords(ped)
                coords = { x = c.x, y = c.y, z = c.z }
            end
        end
        handler(tostring(text or ''), src, coords)
    end)
end

function Bridge.ResourceStarted(name)
    return GetResourceState(name) == 'started'
end

-- Unrestricted chat command (all gating — job, tablet item, cooldowns —
-- happens server-side in the handler).
function Bridge.RegisterCommand(name, handler)
    RegisterCommand(name, handler, false)
end
