-- ============================================================================
-- palm6_store/bridge/sv_vimp.lua
--
-- VI:MP adapter (server). The ONLY file here that calls platform natives or
-- events; server/main.lua calls Bridge.* only. Needs nothing but oxmysql and,
-- for player messages, VI:MP's stock `chat` resource. No ox_lib, no Qbox.
--
-- What it uses, all from VI:MP 0.3.6 itself (its own default resources use the
-- same calls: chat/server.lua, admin/server.lua):
--   playerJoining         a player entered: the store sweeps so their unlocks land
--   chat:addMessage       the only way to put a line on a player's screen; it
--                         exists only while the server runs the `chat` resource
--   GetPlayerIdentifierByType / GetPlayerIdentifiers / GetPlayers
--   IsPlayerAceAllowed / IsPrincipalAceAllowed   (ACE from server.cfg)
--   RegisterCommand       typed in chat as /name, or in the F8 console
--
-- Store identity is the Discord account (the one identity the web store
-- verifies). The web writes the bare snowflake; the server identifier is
-- 'discord:<snowflake>'. VI:MP 0.3.6's server binary lists a discord
-- identifier kind; reading it from a real connected client is UNTESTED (no
-- authorized client). A player without a Discord identifier owns nothing here.
-- ============================================================================

Bridge = {}

local function discordOf(src)
    local id = GetPlayerIdentifierByType(src, 'discord')
    if not id then return nil end
    id = tostring(id):gsub('^discord:', '')
    if not id:match('^%d+$') then return nil end
    return id
end

-- { {type='discord', id='<snowflake>'} } or {}.
function Bridge.GetAccounts(src)
    local id = discordOf(src)
    if not id then return {} end
    return { { type = 'discord', id = id } }
end

-- An online source for this account, or nil.
function Bridge.SourceForAccount(accountType, accountId)
    if accountType ~= 'discord' then return nil end
    for _, s in ipairs(GetPlayers()) do
        local src = tonumber(s)
        if discordOf(src) == accountId then return src end
    end
    return nil
end

-- handler() runs when a player joins (VI:MP: playerJoining). The store only
-- needs "someone arrived, sweep now"; delivery is account-level, not per source.
function Bridge.OnPlayerLoaded(handler)
    AddEventHandler('playerJoining', function()
        handler(source)
    end)
end

local warnedNoChat = false

-- One chat line to one player. Without the `chat` resource VI:MP has no chat at
-- all, so the line is lost: say so once on the console instead of failing.
function Bridge.Notify(src, title, msg)
    if GetResourceState('chat') ~= 'started' then
        if not warnedNoChat then
            warnedNoChat = true
            print('^3[palm6_store] the chat resource is not started: player messages are not shown (ensure chat)^0')
        end
        return false
    end
    TriggerClientEvent('chat:addMessage', src, { args = { title or 'Store', tostring(msg) } })
    return true
end

-- Staff gate for the store tooling: ACE permission palm6.store.staff, granted
-- in server.cfg (a resource cannot grant itself ACEs on VI:MP):
--   add_ace identifier.discord:<id> palm6.store.staff allow
--   add_principal identifier.discord:<id> group.x  +  add_ace group.x palm6.store.staff allow
-- Checks the player's own principal and, explicitly, each identifier principal.
function Bridge.IsStaff(src)
    if IsPlayerAceAllowed(src, 'palm6.store.staff') == true then return true end
    for _, id in ipairs(GetPlayerIdentifiers(src) or {}) do
        if IsPrincipalAceAllowed('identifier.' .. tostring(id), 'palm6.store.staff') == true then return true end
    end
    return false
end

-- Who did it, for the audit record: the staff member's Discord or licence id.
function Bridge.StaffId(src)
    local d = discordOf(src)
    if d then return 'discord:' .. d end
    return GetPlayerIdentifierByType(src, 'license') or ('src:' .. tostring(src))
end

function Bridge.Reply(src, lines)
    for _, l in ipairs(lines) do Bridge.Notify(src, 'Store', l) end
end

-- Unrestricted on purpose: the store checks palm6.store.staff itself, so one
-- ACE covers all three commands and the console (source 0) always works.
function Bridge.RegisterCommand(name, handler)
    RegisterCommand(name, handler, false)
end
