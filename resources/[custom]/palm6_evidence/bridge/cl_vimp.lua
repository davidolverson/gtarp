-- ============================================================================
-- palm6_evidence/bridge/cl_vimp.lua
--
-- VI:MP adapter (client). The ONLY file in this resource that calls game
-- natives or UI. client/main.lua is unchanged and calls Game.* only.
-- Uses only what VI:MP's own client resources use (PlayerPedId,
-- GetEntityCoords, RegisterCommand, chat:addMessage). CLIENT-BLOCKED: never
-- run on a real client (no authorized GTA VI client).
-- ============================================================================

local INTERACT_COMMAND = 'evidencelocker'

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

-- VI:MP has no inventory system, so there is no stash to open.
function Game.OpenStash(id)
    say('Evidence', 'The evidence locker storage is not available on this server.')
end

-- The evidence log, as chat lines.
function Game.ShowLogDialog(title, content)
    say(title, '')
    for line in tostring(content):gmatch('[^\n]+') do say(title, line) end
end
