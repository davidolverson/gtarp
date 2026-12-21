-- ============================================================================
-- palm6_market/server/main.lua
--
-- Pure logic. Calls Bridge.* (bridge/sv_framework.lua) for all framework /
-- native access; oxmysql (MySQL.*) for our own palm6_market_* tables. No
-- direct framework / native calls here (Section 6 gate).
--
-- The Palm6 Commodity Exchange. A server-authoritative supply/demand market
-- for raw goods (palm6_grind outputs). Price is a PURE FUNCTION of the last
-- persisted {price, timestamp} and the current time — it recovers toward a
-- rested `base` over wall-clock time and drops as goods are sold. Nothing is a
-- client tick; nothing is trusted from the client (amounts, items and prices
-- are all server-decided). Money is consume-before-grant and the market only
-- moves on a real, completed sale.
-- ============================================================================

local commodity = {}    -- [item] = Config commodity entry
local State     = {}     -- [item] = { price = <float>, ts = <epoch seconds> }
local Stats     = { unitsSold = 0, totalPaid = 0 }  -- since boot (GetSummary)

local lastSell   = {}    -- [src] = ts  (atomic sell cooldown)
local lastBoard  = {}    -- [src] = ts  (/market spam guard)
local lastRefine = {}    -- [src] = ts  (atomic refine cooldown)

-- Soft gate: the refinery only serves once every refined item def exists in the
-- inventory registry (checked via Bridge.HasItemDef). checkRefine() flips this
-- false + prints a LOUD error naming the missing item(s) (mirrors palm6_drugs).
-- The :refine handler returns early when false, so a missing def never mints
-- refined goods.
local refineEnabled = false

local function now() return os.time() end

local function dbg(msg)
    if Config.Debug then print('[palm6_market] ' .. msg) end
end

local function floorPrice(c) return c.base * c.floorPct end

-- Recovery-applied current price (float). Pure: reads persisted State, never
-- mutates it, so it is identical before and after a restart.
local function currentPrice(item)
    local c = commodity[item]
    if not c then return 0 end
    local st = State[item]
    if not st then return c.base end
    local elapsedMin = math.max(0, now() - st.ts) / 60
    local recovered = st.price + c.base * (Config.RecoverPctPerMin / 100) * elapsedMin
    if recovered > c.base then recovered = c.base end
    return recovered
end

-- Persist a commodity's new price + timestamp. Memory is authoritative during
-- uptime; the DB write is best-effort (a failed write just means the price is
-- re-read from the last good row on restart — favourable to players, never a
-- SCRIPT ERROR if the table is absent).
local function persist(item, st)
    local ok = pcall(function()
        MySQL.update.await(
            'INSERT INTO palm6_market_state (commodity, price, last_ts) VALUES (?, ?, ?) '
            .. 'ON DUPLICATE KEY UPDATE price = VALUES(price), last_ts = VALUES(last_ts)',
            { item, st.price, st.ts })
    end)
    if not ok then dbg('persist failed for ' .. tostring(item)) end
end

-- Best-effort trade ledger. Never blocks or undoes a completed sale.
local function logTrade(cid, item, qty, total)
    local ok = pcall(function()
        MySQL.insert.await(
            'INSERT INTO palm6_market_trades (citizenid, commodity, qty, total, ts) VALUES (?, ?, ?, ?, ?)',
            { cid, item, qty, total, now() })
    end)
    if not ok then dbg('trade ledger insert failed for ' .. tostring(item)) end
end

-- A refund that cannot be delivered (no free slot, over weight) is never silent: it is printed and
-- written as a staff review row (palm6_market_refund_review, sql/0048) for a re-grant.
local function recordRefundFailure(cid, item, qty, reason)
    print(('^1[palm6_market] refund not delivered: %dx %s for %s (%s); staff review row recorded^0')
        :format(qty, item, tostring(cid), reason))
    local ok = pcall(function()
        MySQL.insert.await(
            'INSERT INTO palm6_market_refund_review (citizenid, item, qty, reason, ts) VALUES (?, ?, ?, ?, ?)',
            { cid, item, qty, reason, now() })
    end)
    if not ok then
        print(('^1[palm6_market] refund review row NOT written: %dx %s for %s^0'):format(qty, item, tostring(cid)))
    end
end

-- ---------------------------------------------------------------------------
-- sell everything sellable, priced live, at the exchange counter
-- ---------------------------------------------------------------------------
RegisterNetEvent('palm6_market:sell', function()
    local src = source

    -- Atomic cooldown set BEFORE any yield: two same-tick fires can't both pass.
    local t = now()
    if (lastSell[src] or 0) + Config.SellCooldown > t then return end
    lastSell[src] = t

    local cid = Bridge.GetCitizenId(src)
    if not cid then return end

    -- Server-side proximity — never trust the client that it is at the counter.
    local coords = Bridge.GetCoords(src)
    if not coords or Bridge.Distance(coords, Config.Exchange.coords) > (Config.InteractRadius + 2.0) then
        Bridge.Notify(src, Config.Exchange.label, 'You are not at the exchange counter.', 'error')
        return
    end

    local soldLines, grandTotal, anySold = {}, 0, false

    for _, c in ipairs(Config.Commodities) do
        local item  = c.item
        local count = Bridge.CountItem(src, item)
        if count and count > 0 then
            if count > Config.MaxUnitsPerSale then count = Config.MaxUnitsPerSale end

            -- Marginal price walk: each successive unit sells a notch lower, so
            -- dumping a big stack crashes the price within the sale itself.
            local price  = currentPrice(item)
            local floorP = floorPrice(c)
            local impact = c.base * Config.ImpactPct
            local total  = 0
            for _ = 1, count do
                total = total + math.floor(price)
                price = price - impact
                if price < floorP then price = floorP end
            end

            if total > 0 then
                -- Take the price walk BEFORE anything below can yield (a bridge's RemoveItem,
                -- AddCash or a DB write may). A concurrent sale of this commodity, from any
                -- character or session, then prices from the depressed level instead of also
                -- taking the undepressed walk.
                local before   = State[item]
                local reserved = { price = price, ts = now() }
                State[item] = reserved
                -- consume BEFORE grant; only move the market on a real sale.
                if Bridge.RemoveItem(src, item, count) then
                    Bridge.AddCash(src, total, 'market-sell')
                    -- Write our walk only if it is still the newest. A sale that reserved after
                    -- us priced from our level and walked deeper; if it already finished, its
                    -- price is the market's and ours must not overwrite it (in memory or DB).
                    if State[item] == reserved then persist(item, reserved) end
                    Stats.unitsSold = Stats.unitsSold + count
                    Stats.totalPaid = Stats.totalPaid + total
                    grandTotal      = grandTotal + total
                    anySold         = true
                    soldLines[#soldLines + 1] = ('%dx %s -> $%d'):format(count, c.label, total)
                    logTrade(cid, item, count, total)
                elseif State[item] == reserved then
                    -- nothing sold: release the walk if no one priced from it, and store the
                    -- restored level (a sale that finished meanwhile may have skipped its write)
                    State[item] = before
                    if before then persist(item, before) end
                end
            end
        end
    end

    if not anySold then
        Bridge.Notify(src, Config.Exchange.label, 'You have no raw goods to sell here.', 'inform')
        return
    end

    Bridge.Notify(src, Config.Exchange.label,
        ('Sold %s  (total $%d).'):format(table.concat(soldLines, ', '), grandTotal), 'success')
    dbg(('%s sold $%d of goods'):format(cid, grandTotal))
end)

-- ---------------------------------------------------------------------------
-- refine — convert raw goods into refined goods at the refinery (instant,
-- lossless-by-ratio, integer batches). The economic brake is the SELL side
-- (the refined commodities crash on the same marginal curve), not this
-- conversion, so it is instant. Money-safety discipline is unchanged from the
-- sell path: atomic cooldown before any yield, server-side proximity,
-- consume-before-grant, and a refund ladder if the grant fails.
-- ---------------------------------------------------------------------------
RegisterNetEvent('palm6_market:refine', function()
    local src = source
    local t = now()

    -- Refinery disabled (a refined item def is missing) — refuse silently; the
    -- LOUD reason was already printed at boot.
    if not refineEnabled then return end

    -- Atomic cooldown set BEFORE any yield: two same-tick fires can't both pass.
    if (lastRefine[src] or 0) + Config.RefineCooldown > t then return end
    lastRefine[src] = t

    local cid = Bridge.GetCitizenId(src)
    if not cid then return end

    -- Server-side proximity — never trust the client that it is at the refinery.
    local coords = Bridge.GetCoords(src)
    if not coords or Bridge.Distance(coords, Config.RefineStation.coords) > (Config.InteractRadius + 2.0) then
        Bridge.Notify(src, Config.RefineStation.label, 'You are not at the refinery.', 'error')
        return
    end

    local lines, any = {}, false
    for _, r in ipairs(Config.Refine) do
        local have    = Bridge.CountItem(src, r.raw) or 0
        local batches = math.floor(have / r.ratio)   -- integer; have>=0, ratio>=2 -> no NaN/neg
        if batches > 0 then
            local consume = batches * r.ratio
            -- consume BEFORE grant; a completed conversion only ever removes
            -- exactly what it grants for.
            if Bridge.RemoveItem(src, r.raw, consume) then
                if Bridge.AddItem(src, r.refined, batches) then
                    any = true
                    lines[#lines + 1] = ('%dx %s -> %dx %s'):format(consume, r.raw, batches, r.refined)
                else
                    -- REFUND ladder: grant failed (e.g. inventory full) — give
                    -- the consumed raws back so nothing is destroyed. If even that
                    -- fails, record it for staff instead of losing it silently.
                    if not Bridge.AddItem(src, r.raw, consume) then
                        recordRefundFailure(cid, r.raw, consume, 'refine grant and refund failed')
                    end
                end
            end
        end
    end

    if not any then
        Bridge.Notify(src, Config.RefineStation.label, 'Nothing to refine (need enough raw goods).', 'inform')
        return
    end

    Bridge.Notify(src, Config.RefineStation.label,
        'Refined ' .. table.concat(lines, ', ') .. '.', 'success')
    dbg(('%s refined %s'):format(cid, table.concat(lines, ', ')))
end)

-- ---------------------------------------------------------------------------
-- /market — the live price board (read-only, rate-limited, branded panel)
-- ---------------------------------------------------------------------------
local function boardLines()
    local L = {}
    L[#L + 1] = '=== Palm6 Commodity Exchange ==='
    L[#L + 1] = 'Live buy prices. Sell at the exchange counter (E). Prices fall as goods flood the market and recover over time.'
    for _, c in ipairs(Config.Commodities) do
        local p   = math.floor(currentPrice(c.item))
        local pct = math.floor((p / c.base) * 100 + 0.5)
        local cmp = c.grindFloor and (' | grind buyer pays $' .. c.grindFloor)
                                  or ' | exchange is the only buyer'
        L[#L + 1] = ('%s: $%d  (%d%% of rested $%d)%s'):format(c.label, p, pct, c.base, cmp)
    end
    return L
end

Bridge.RegisterCommand(Config.Command, function(source)
    local src = source
    if src ~= 0 then
        local t = now()
        if (lastBoard[src] or 0) + 2 > t then return end
        lastBoard[src] = t
    end
    Bridge.Reply(src, boardLines())
end)

-- ---------------------------------------------------------------------------
-- Scoreboard export (palm6_economy aggregates this — CLEAN cash, informational)
-- ---------------------------------------------------------------------------
exports('GetSummary', function()
    return {
        commodities = #Config.Commodities,
        unitsSold   = Stats.unitsSold,
        totalPaid   = Stats.totalPaid,
    }
end)

-- ---------------------------------------------------------------------------
-- boot: build the lookup, seed persisted prices (missing = rested at base)
-- ---------------------------------------------------------------------------
local function seedState()
    for _, c in ipairs(Config.Commodities) do commodity[c.item] = c end

    local rows
    local ok = pcall(function()
        rows = MySQL.query.await('SELECT commodity, price, last_ts FROM palm6_market_state')
    end)
    if ok and rows then
        for _, r in ipairs(rows) do
            local c = commodity[r.commodity]
            if c then
                State[r.commodity] = {
                    price = tonumber(r.price)   or c.base,
                    ts    = tonumber(r.last_ts) or now(),
                }
            end
        end
    end
    for item, c in pairs(commodity) do
        if not State[item] then State[item] = { price = c.base, ts = now() } end
    end
end

-- Refinery soft gate: enable only if every refined item def exists in the
-- inventory registry. Missing item(s) -> LOUD error naming them + stays
-- disabled (mirrors palm6_drugs' meth cook chain). The exchange keeps running
-- either way.
local function checkRefine()
    local missing = {}
    for _, r in ipairs(Config.Refine) do
        if not Bridge.HasItemDef(r.refined) then missing[#missing + 1] = r.refined end
    end
    if #missing == 0 then
        refineEnabled = true
    else
        table.sort(missing)
        print(('^1[palm6_market] REFINERY DISABLED — %d refined item def(s) missing from the item '
            .. 'registry: %s. Register them (see README) to enable the refining tier.^0')
            :format(#missing, table.concat(missing, ', ')))
    end
end

AddEventHandler('onResourceStart', function(res)
    if res ~= GetCurrentResourceName() then return end
    seedState()
    checkRefine()
    print(('[palm6_market] commodity exchange online — %d commodities, /%s for live prices%s'):format(
        #Config.Commodities, Config.Command,
        refineEnabled and (' | refinery online (%d recipes)'):format(#Config.Refine) or ' | refinery OFF'))
end)

AddEventHandler('playerDropped', function()
    local src = source
    lastSell[src]   = nil
    lastBoard[src]  = nil
    lastRefine[src] = nil
end)
