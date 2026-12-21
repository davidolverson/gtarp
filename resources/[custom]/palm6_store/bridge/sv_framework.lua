-- ============================================================================
-- palm6_store/bridge/sv_framework.lua
--
-- Framework adapter (server). The ONLY file here that calls framework exports
-- or natives; server/main.lua calls Bridge.* only.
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

function Bridge.OnPlayerLoaded(handler)
    RegisterNetEvent('QBCore:Server:OnPlayerLoaded', function()
        handler(source)
    end)
end

function Bridge.Notify(src, title, msg, t)
    TriggerClientEvent('ox_lib:notify', src, { title = title, description = msg, type = t or 'inform' })
end
