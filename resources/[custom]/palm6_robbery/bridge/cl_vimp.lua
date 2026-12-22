-- ============================================================================
-- palm6_robbery/bridge/cl_vimp.lua
--
-- VI:MP adapter (client). The ONLY file in this resource that calls game
-- natives or UI. client/main.lua is unchanged and calls Game.* only.
-- Uses only what VI:MP's own client resources use (PlayerPedId,
-- GetEntityCoords, IsEntityDead, RegisterCommand, chat:addMessage).
-- CLIENT-BLOCKED: never run on a real client (no authorized GTA VI client).
-- ============================================================================

local INTERACT_COMMAND = 'robatm'

Game = {}

-- One chat line on this player's screen (VI:MP's stock chat resource).
local function say(title, text)
    TriggerEvent('chat:addMessage', { args = { title, tostring(text) } })
end

-- Local player position as {x,y,z}.
function Game.GetPlayerCoords()
    local p = GetEntityCoords(PlayerPedId())
    return { x = p.x, y = p.y, z = p.z }
end

-- Distance in metres between two coord tables (accepts vector3 too).
function Game.DistanceBetween(a, b)
    local dx, dy, dz = a.x - b.x, a.y - b.y, a.z - b.z
    return math.sqrt(dx * dx + dy * dy + dz * dz)
end

-- The prompt. client/main.lua calls this every frame while the player is in
-- range; VI:MP has no help-text natives known here, so the prompt is one chat
-- line on entering range (re-armed after leaving it for a second).
local shownAt, shownText = 0, nil
function Game.ShowHelpThisFrame(text)
    local now = GetGameTimer()
    if shownText ~= text or now - shownAt > 1000 then
        say('Hint', (text:gsub('~INPUT_PICKUP~', '/' .. INTERACT_COMMAND)))
    end
    shownAt, shownText = now, text
end

-- The interact key. VI:MP's key natives are not known here, so the action is a
-- chat command (/INTERACT_COMMAND); it counts only while the prompt is up.
local pressed = false
RegisterCommand(INTERACT_COMMAND, function()
    if GetGameTimer() - shownAt < 1500 then pressed = true end
end, false)
function Game.InteractPressed()
    if pressed then pressed = false return true end
    return false
end

-- Notify the local player.
function Game.Notify(opts)
    say(opts.title or 'Notice', opts.description or '')
end

-- Is the local player holding a weapon? GTA VI's weapon natives/keys are not
-- known yet, so this answers yes (advisory, like the server check).
function Game.IsArmed()
    return true
end

-- The hold-up timer. No progress-bar UI on VI:MP: a chat line, then `ms` of
-- waiting. Moving more than 2 m from where it started, or dying, cancels it
-- (the hold-up is broken), as the FiveM bar's disable-move did.
function Game.ProgressBar(label, ms)
    say('Robbery', label)
    local ped = PlayerPedId()
    local start = Game.GetPlayerCoords()
    local untilMs = GetGameTimer() + ms
    while GetGameTimer() < untilMs do
        if IsEntityDead(ped) or Game.DistanceBetween(start, Game.GetPlayerCoords()) > 2.0 then
            say('Robbery', 'Hold-up broken.')
            return false
        end
        Wait(100)
    end
    return true
end

-- The dispatch marker. No blip natives known on VI:MP: the alert is a chat
-- line with the location instead of a map route.
function Game.TempBlip(coords, sprite, colour, scale, label, durationMs)
    say('911 Dispatch', ('%s at %.0f, %.0f'):format(label or 'Dispatch', coords.x, coords.y))
end
