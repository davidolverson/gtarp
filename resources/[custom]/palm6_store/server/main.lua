-- ============================================================================
-- palm6_store/server/main.lua
--
-- Game-side delivery for Palm6's own store. The web store queues one row per
-- purchased SKU in palm6_store_deliveries (platform 'vimp'); this resource
-- turns each into an account-level entitlement exactly once, and revokes it
-- on refund. Contract: palm6-web migrations/0007_store.sql +
-- docs/STORE-DESIGN.md ("Game server contract"); entitlements: sql/0050.
--
-- Exactly once:
--   1. claim: pending -> delivering with a fresh token, only while
--      refund_requested = 0 (one conditional UPDATE).
--   2. one transaction: insert the entitlement (UNIQUE purchase_id, only
--      while our claim holds) and mark the row delivered.
--   Both writes land or neither does, so a row left in 'delivering' by a crash
--   has no entitlement and goes back to 'pending' on restart (one that has
--   an entitlement anyway goes to 'review', never re-granted). A replay
--   can never double-grant: the entitlement is keyed by purchase_id.
-- Refunds: one transaction sets the row 'revoked' (this purchase had been
--   granted) or 'cancelled' (it had not) and revokes this purchase's
--   entitlement. The account keeps the SKU while another non-revoked purchase
--   of it exists (contract rule 6). The game never writes refund_requested.
-- Columns written on palm6_store_deliveries: status, attempts, claim_token,
--   delivered_to, last_error, delivered_at, revoked_at, updated_at only
--   (the web's column grants).
-- Pure logic — framework access via Bridge.*.
-- ============================================================================

local function dbg(msg)
    if Config.Debug then print('[palm6_store] ' .. msg) end
end

-- A deadlock is InnoDB choosing a victim between concurrent writers (two
-- sweeps, two servers). The victim statement is rolled back whole, so it is a
-- lost claim, retried on the next sweep, not a failure.
local deadlocks = 0
local function db(fn)
    local ok, r = pcall(fn)
    if ok then return r end
    if tostring(r):find('Deadlock found', 1, true) then
        deadlocks = deadlocks + 1
        dbg('lock conflict (deadlock victim); retried next sweep')
        return nil
    end
    print('[palm6_store] db error: ' .. tostring(r))
    return nil
end

local seq = 0
local function token()
    seq = seq + 1
    return ('%d-%d-%d'):format(os.time(), math.random(1, 2147483647), seq)
end

-- Conditional status change; true only for the one caller whose UPDATE matched.
-- updated_at is ours to write (UTC).
local function move(id, whereSql, whereArgs, setSql, setArgs)
    local args = {}
    for _, v in ipairs(setArgs or {}) do args[#args + 1] = v end
    args[#args + 1] = id
    for _, v in ipairs(whereArgs or {}) do args[#args + 1] = v end
    local n = db(function()
        return MySQL.update.await(
            ('UPDATE palm6_store_deliveries SET %s, updated_at = UTC_TIMESTAMP() WHERE id = ? AND %s')
                :format(setSql, whereSql), args)
    end)
    return tonumber(n) == 1
end

local function queue(whereSql)
    return db(function()
        return MySQL.query.await(
            ('SELECT * FROM palm6_store_deliveries WHERE platform = ? AND %s ORDER BY id'):format(whereSql),
            { Config.Platform })
    end) or {}
end

local function entitlementExists(purchaseId, activeOnly)
    return (tonumber(db(function()
        return MySQL.scalar.await(
            'SELECT COUNT(*) FROM palm6_store_entitlements WHERE purchase_id = ?' ..
                (activeOnly and ' AND revoked_at IS NULL' or ''), { purchaseId })
    end)) or 0) > 0
end

-- last_error may be shown to staff: fixed strings only, no secrets/IPs.
local function reject(row)
    if tonumber(row.qty) ~= 1 then return 'qty must be 1 in v1' end
    if row.account_type ~= 'discord' then return 'unsupported account type' end
    if row.citizenid ~= nil then return 'character-targeted rows are not supported in v1' end
    if not Config.Catalog[row.sku] then return 'unknown sku' end
    return nil
end

-- ---------------------------------------------------------------------------
-- Delivery
-- ---------------------------------------------------------------------------
local function deliverRow(row)
    local tok = token()
    if not move(row.id, "platform = ? AND status = 'pending' AND refund_requested = 0", { Config.Platform },
                'status = ?, claim_token = ?, attempts = attempts + 1', { 'delivering', tok }) then
        return false -- another pass has it, or a refund landed first
    end
    local why = reject(row)
    if why then
        move(row.id, "status = 'delivering' AND claim_token = ?", { tok }, 'status = ?, last_error = ?', { 'failed', why })
        print(('^1[palm6_store] purchase %s failed: %s^0'):format(row.purchase_id, why))
        return false
    end
    local src = Bridge.SourceForAccount(row.account_type, row.account_id)
    local ok = db(function()
        -- Status first: it only matches while this worker still holds the claim
        -- (a requeue or a second claim changes the token), and it locks the row
        -- until commit. The entitlement is then copied only from a row that is
        -- 'delivered' under OUR token, so a claim lost meanwhile grants nothing.
        return MySQL.transaction.await({
            { query = [[UPDATE palm6_store_deliveries SET status = 'delivered', delivered_at = UTC_TIMESTAMP(),
                        delivered_to = ?, last_error = NULL, updated_at = UTC_TIMESTAMP()
                        WHERE id = ? AND claim_token = ? AND status = 'delivering']],
              values = { row.account_type .. ':' .. row.account_id, row.id, tok } },
            { query = [[INSERT IGNORE INTO palm6_store_entitlements (purchase_id, account_type, account_id, sku, granted_at)
                        SELECT purchase_id, account_type, account_id, sku, UTC_TIMESTAMP() FROM palm6_store_deliveries
                        WHERE id = ? AND claim_token = ? AND status = 'delivered']], values = { row.id, tok } },
        })
    end)
    if not ok then
        -- The transaction rolled back: nothing granted. Back in the queue.
        move(row.id, "status = 'delivering' AND claim_token = ?", { tok }, 'status = ?, claim_token = NULL, last_error = ?',
             { 'pending', 'delivery write failed; will retry' })
        return false
    end
    -- A transaction that commits can still have matched 0 rows (our claim was
    -- taken over meanwhile: staff, or a stuck-row requeue). Only a row that is
    -- 'delivered' under OUR token was delivered by this pass.
    local mine = tonumber(db(function()
        return MySQL.scalar.await(
            "SELECT COUNT(*) FROM palm6_store_deliveries WHERE id = ? AND claim_token = ? AND status = 'delivered'",
            { row.id, tok })
    end)) or 0
    if mine ~= 1 then
        dbg(('claim on %s was taken over before the grant; nothing done by this pass'):format(row.purchase_id))
        return false
    end
    if src then
        Bridge.Notify(src, 'Store', ('Unlocked: %s'):format(Config.Catalog[row.sku].label), 'success')
    end
    dbg(('delivered %s (%s) to %s:%s'):format(row.purchase_id, row.sku, row.account_type, row.account_id))
    return true
end

-- ---------------------------------------------------------------------------
-- Refunds / chargebacks (refund_requested only ever goes 0 -> 1, web-side)
-- ---------------------------------------------------------------------------
local function refundRow(row)
    if row.status == 'failed' or row.status == 'review' then
        -- Leave for staff unless it is provable that nothing was granted.
        if not entitlementExists(row.purchase_id, false) then
            move(row.id, "status = ? AND refund_requested = 1", { row.status }, 'status = ?', { 'cancelled' })
        end
        return
    end
    -- One transaction: the row's final status is decided by whether this
    -- purchase was ever granted (revoked) or not (cancelled), then this
    -- purchase's entitlement is revoked. Other purchases of the same SKU keep
    -- the account's unlock (contract rule 6). A row that moved meanwhile
    -- (claimed for delivery) matches nothing; the next sweep handles it.
    local ok = db(function()
        return MySQL.transaction.await({
            { query = [[UPDATE palm6_store_deliveries SET
                          status = IF(EXISTS(SELECT 1 FROM palm6_store_entitlements WHERE purchase_id = ?), 'revoked', 'cancelled'),
                          revoked_at = IF(EXISTS(SELECT 1 FROM palm6_store_entitlements WHERE purchase_id = ?), UTC_TIMESTAMP(), NULL),
                          claim_token = NULL, updated_at = UTC_TIMESTAMP()
                        WHERE id = ? AND platform = ? AND status IN ('pending','delivered') AND refund_requested = 1]],
              values = { row.purchase_id, row.purchase_id, row.id, Config.Platform } },
            { query = [[UPDATE palm6_store_entitlements e JOIN palm6_store_deliveries d ON d.purchase_id = e.purchase_id
                        SET e.revoked_at = UTC_TIMESTAMP()
                        WHERE e.purchase_id = ? AND e.revoked_at IS NULL AND d.id = ? AND d.status = 'revoked']],
              values = { row.purchase_id, row.id } },
        })
    end)
    if ok then dbg(('refund %s processed'):format(row.purchase_id)) end
end

-- ---------------------------------------------------------------------------
-- One sweep: refunds first (a refunded pending row is cancelled, never
-- delivered), then deliveries. Safe to run concurrently: every step is a
-- conditional UPDATE.
-- ---------------------------------------------------------------------------
local function enabled()
    -- Explicit opt-in: this queue must never be consumed on FiveM (Cfx.re
    -- permits only Tebex there). Only a server that sets
    --   set palm6_store_platform vimp
    -- runs it; anywhere else every entry point is inert.
    return GetConvar('palm6_store_platform', '') == Config.Platform
end

-- Rows left in 'delivering' (a crash, or a sweep that died part way). The
-- grant and its status write are one transaction, so one without an
-- entitlement provably was not granted: back to pending. One with an
-- entitlement goes to review, never re-granted. `minutes` = how long a claim
-- must have been idle; nil at restart (every claim belonged to the old process).
local function recoverStuck(minutes)
    local age, args = '', { Config.Platform }
    if minutes then age = ' AND d.updated_at < UTC_TIMESTAMP() - INTERVAL ? MINUTE' args[2] = minutes end
    local rv = db(function()
        return MySQL.update.await(
            "UPDATE palm6_store_deliveries d SET d.status = 'review', d.last_error = 'interrupted after grant; staff check', d.updated_at = UTC_TIMESTAMP() WHERE d.platform = ? AND d.status = 'delivering'" .. age .. " AND EXISTS (SELECT 1 FROM palm6_store_entitlements e WHERE e.purchase_id = d.purchase_id)",
            args)
    end)
    local n = db(function()
        return MySQL.update.await(
            "UPDATE palm6_store_deliveries d SET d.status = 'pending', d.claim_token = NULL, d.last_error = 'interrupted; requeued', d.updated_at = UTC_TIMESTAMP() WHERE d.platform = ? AND d.status = 'delivering'" .. age .. " AND NOT EXISTS (SELECT 1 FROM palm6_store_entitlements e WHERE e.purchase_id = d.purchase_id)",
            args)
    end)
    return tonumber(n) or 0, tonumber(rv) or 0
end

local function sweep()
    if not enabled() then return end
    recoverStuck(tonumber(Config.StuckMinutes) or 10)
    for _, row in ipairs(queue("refund_requested = 1 AND status IN ('pending','delivered','failed','review')")) do
        refundRow(row)
    end
    for _, row in ipairs(queue("status = 'pending' AND refund_requested = 0")) do
        deliverRow(row)
    end
end

exports('Sweep', sweep)
exports('Deadlocks', function() return deadlocks end)

-- Login and the poll share one in-process lock so a single server never
-- contends with itself; the queue stays safe across servers regardless.
local sweeping = false
local function sweepLocked()
    if sweeping then return end
    sweeping = true
    local ok, err = pcall(sweep)
    sweeping = false
    if not ok then print('[palm6_store] sweep error: ' .. tostring(err)) end
end

-- HasEntitlement(src, sku) -> boolean: does this player's account own the SKU?
exports('HasEntitlement', function(src, sku)
    for _, a in ipairs(Bridge.GetAccounts(src)) do
        local n = db(function()
            return MySQL.scalar.await(
                'SELECT COUNT(*) FROM palm6_store_entitlements WHERE account_type = ? AND account_id = ? AND sku = ? AND revoked_at IS NULL',
                { a.type, a.id, sku })
        end)
        if (tonumber(n) or 0) > 0 then return true end
    end
    return false
end)

-- ===========================================================================
-- Staff tooling: list rows that need a human, resolve one with an audit
-- record, and reconcile entitlements against owed purchases.
-- Staff only (console, or Bridge.IsStaff). Every resolution:
--   1. claims the row with a fresh staff token, only from an allowed status
--      and only when its precondition holds (one conditional UPDATE);
--   2. in one transaction: sets the new status (still under that token),
--      applies the entitlement change, writes the audit row (copied from the
--      row only if the status change landed), and releases the token.
-- A sweep that has the row in flight uses its own token, so its write
-- matches nothing once staff have claimed the row.
-- ===========================================================================
local STUCK = function() return tonumber(Config.StuckMinutes) or 10 end

local GRANTED = '(SELECT COUNT(*) FROM palm6_store_entitlements e WHERE e.purchase_id = d.purchase_id)'
local ACTIVE  = '(SELECT COUNT(*) FROM palm6_store_entitlements e WHERE e.purchase_id = d.purchase_id AND e.revoked_at IS NULL)'

local function listReview(limit)
    return db(function()
        return MySQL.query.await(([[
            SELECT d.id, d.purchase_id, d.order_id, d.account_type, d.account_id, d.sku, d.status,
                   d.refund_requested, d.attempts, d.last_error, %s AS granted, %s AS active
              FROM palm6_store_deliveries d
             WHERE d.platform = ? AND (
                   d.status IN ('review','failed')
                OR (d.status = 'delivering' AND d.updated_at < UTC_TIMESTAMP() - INTERVAL ? MINUTE)
                OR (d.status IN ('pending','delivered') AND d.refund_requested = 1
                    AND COALESCE(d.refund_requested_at, d.updated_at) < UTC_TIMESTAMP() - INTERVAL ? MINUTE))
             ORDER BY d.id LIMIT ?]]):format(GRANTED, ACTIVE),
            { Config.Platform, STUCK(), STUCK(), limit or 50 })
    end) or {}
end

-- action -> allowed from-statuses, precondition (SQL on d), new status
local ACTIONS = {
    -- the purchase did land (its entitlement is active) and was not refunded
    confirm = { from = "d.status = 'review'",
                pre = ACTIVE .. ' > 0 AND d.refund_requested = 0', to = 'delivered' },
    -- take back a refunded purchase that was granted
    revoke  = { from = "d.status IN ('review','delivered')",
                pre = GRANTED .. ' > 0 AND d.refund_requested = 1', to = 'revoked' },
    -- close a purchase that provably was never granted
    cancel  = { from = "(d.status IN ('review','failed') OR (d.status = 'delivering' AND d.updated_at < UTC_TIMESTAMP() - INTERVAL %d MINUTE))",
                pre = GRANTED .. ' = 0', to = 'cancelled' },
    -- retry a purchase that provably was never granted and is not refunded
    requeue = { from = "(d.status IN ('review','failed') OR (d.status = 'delivering' AND d.updated_at < UTC_TIMESTAMP() - INTERVAL %d MINUTE))",
                pre = GRANTED .. ' = 0 AND d.refund_requested = 0', to = 'pending' },
}

local function clean(s, n)
    s = tostring(s or ''):gsub('[%c]', ' '):gsub('^%s+', ''):gsub('%s+$', '')
    return s:sub(1, n)
end

-- Resolve(staff, purchaseId, action, note) -> ok:boolean, message:string
local function resolve(staff, purchaseId, action, note)
    local a = ACTIONS[action]
    if not a then return false, 'unknown action (confirm, revoke, cancel, requeue)' end
    purchaseId, staff, note = clean(purchaseId, 64), clean(staff, 80), clean(note, 255)
    if purchaseId == '' or staff == '' then return false, 'purchase id and staff required' end
    local row = db(function()
        return MySQL.single.await('SELECT id, status FROM palm6_store_deliveries WHERE purchase_id = ? AND platform = ?',
            { purchaseId, Config.Platform })
    end)
    if not row then return false, 'no such purchase' end
    local from = row.status
    local tok = 'staff-' .. token()
    local claimed = db(function()
        return MySQL.update.await(([[UPDATE palm6_store_deliveries d SET d.claim_token = ?, d.updated_at = UTC_TIMESTAMP()
            WHERE d.id = ? AND d.status = ? AND %s AND %s]]):format(a.from:format(STUCK()), a.pre),
            { tok, row.id, from })
    end)
    if tonumber(claimed) ~= 1 then
        return false, ('%s is not allowed for this purchase (status %s)'):format(action, from)
    end
    local stmts = {
        { query = [[UPDATE palm6_store_deliveries SET status = ?, updated_at = UTC_TIMESTAMP(),
                      delivered_at = IF(? = 'delivered', COALESCE(delivered_at, UTC_TIMESTAMP()), delivered_at),
                      revoked_at = IF(? = 'revoked', UTC_TIMESTAMP(), revoked_at),
                      last_error = IF(? = 'pending', 'requeued by staff', last_error)
                    WHERE id = ? AND claim_token = ? AND status = ?]],
          values = { a.to, a.to, a.to, a.to, row.id, tok, from } },
    }
    if a.to == 'revoked' then
        stmts[#stmts + 1] = { query = [[UPDATE palm6_store_entitlements e JOIN palm6_store_deliveries d ON d.purchase_id = e.purchase_id
                      SET e.revoked_at = UTC_TIMESTAMP()
                    WHERE e.revoked_at IS NULL AND d.id = ? AND d.claim_token = ? AND d.status = 'revoked']],
          values = { row.id, tok } }
    end
    stmts[#stmts + 1] = { query = [[INSERT INTO palm6_store_audit (purchase_id, action, from_status, to_status, staff, note, token, at)
                  SELECT purchase_id, ?, ?, status, ?, ?, claim_token, UTC_TIMESTAMP() FROM palm6_store_deliveries
                   WHERE id = ? AND claim_token = ? AND status = ?]],
      values = { action, from, staff, note ~= '' and note or nil, row.id, tok, a.to } }
    stmts[#stmts + 1] = { query = 'UPDATE palm6_store_deliveries SET claim_token = NULL WHERE id = ? AND claim_token = ?',
      values = { row.id, tok } }
    local ok = db(function() return MySQL.transaction.await(stmts) end)
    local audited = tonumber(db(function()
        return MySQL.scalar.await('SELECT COUNT(*) FROM palm6_store_audit WHERE token = ?', { tok })
    end)) or 0
    if not ok or audited ~= 1 then
        db(function() return MySQL.update.await('UPDATE palm6_store_deliveries SET claim_token = NULL WHERE id = ? AND claim_token = ?', { row.id, tok }) end)
        return false, 'the purchase changed meanwhile; nothing was done'
    end
    print(('[palm6_store] staff %s: %s %s (%s -> %s)'):format(staff, action, purchaseId, from, a.to))
    return true, ('%s: %s -> %s'):format(purchaseId, from, a.to)
end

-- Reconcile() -> { drift = n, kinds = {...}, items = {...}, awaiting = n, review = n }
-- Drift (must be zero):
--   owed_not_entitled       delivered, not refunded, no active entitlement
--   refunded_still_entitled revoked/cancelled with an active entitlement
--   entitled_wrong_status   active entitlement while pending/failed
--   orphan_entitlement      entitlement with no delivery row
--   cancelled_but_granted   cancelled although an entitlement was ever granted
-- Not drift, listed: refunds the sweep has not settled yet (awaiting), review rows.
-- "Owed" = a vimp row with refund_requested = 0: the perk is still owed. It does
-- not mean the money is settled (the web reviews partial refunds and disputes).
-- Rows are inserted by the web only once an order is paid in full; the
-- game cannot read the web's order tables).
local DRIFT = {
    { 'owed_not_entitled', [[SELECT d.purchase_id FROM palm6_store_deliveries d WHERE d.platform = ? AND d.status = 'delivered' AND d.refund_requested = 0 AND ]] .. ACTIVE .. [[ = 0]] },
    { 'refunded_still_entitled', [[SELECT d.purchase_id FROM palm6_store_deliveries d WHERE d.platform = ? AND d.status IN ('revoked','cancelled') AND ]] .. ACTIVE .. [[ > 0]] },
    { 'entitled_wrong_status', [[SELECT d.purchase_id FROM palm6_store_deliveries d WHERE d.platform = ? AND d.status IN ('pending','failed') AND ]] .. ACTIVE .. [[ > 0]] },
    { 'orphan_entitlement', [[SELECT e.purchase_id FROM palm6_store_entitlements e LEFT JOIN palm6_store_deliveries d ON d.purchase_id = e.purchase_id AND d.platform = ? WHERE d.id IS NULL]] },
    { 'cancelled_but_granted', [[SELECT d.purchase_id FROM palm6_store_deliveries d WHERE d.platform = ? AND d.status = 'cancelled' AND ]] .. GRANTED .. [[ > 0]] },
}

local function reconcile()
    local out = { drift = 0, kinds = {}, items = {} }
    for _, k in ipairs(DRIFT) do
        local rows = db(function() return MySQL.query.await(k[2], { Config.Platform }) end) or {}
        out.kinds[k[1]] = #rows
        out.drift = out.drift + #rows
        for _, r in ipairs(rows) do out.items[#out.items + 1] = { kind = k[1], purchase_id = r.purchase_id } end
    end
    out.awaiting = tonumber(db(function() return MySQL.scalar.await(
        "SELECT COUNT(*) FROM palm6_store_deliveries WHERE platform = ? AND refund_requested = 1 AND status IN ('pending','delivered')",
        { Config.Platform }) end)) or 0
    out.review = tonumber(db(function() return MySQL.scalar.await(
        "SELECT COUNT(*) FROM palm6_store_deliveries WHERE platform = ? AND status = 'review'", { Config.Platform }) end)) or 0
    return out
end

local function staffName(src)
    if src == 0 then return 'console' end
    return Bridge.StaffId(src)
end

local function say(src, lines)
    if src == 0 then for _, l in ipairs(lines) do print('[palm6_store] ' .. l) end
    else Bridge.Reply(src, lines) end
end

-- src 0 = server console. A player (numeric source) needs Bridge.IsStaff.
-- Anything else (a string, nil) is never staff.
local function isStaff(src)
    if type(src) ~= 'number' then return false end
    return src == 0 or Bridge.IsStaff(src) == true
end

local function staffOnly(src)
    if isStaff(src) then return true end
    Bridge.Notify(src, 'Store', 'Staff only.', 'error')
    return false
end

-- Resolve on behalf of a source. The audited staff identity is always derived
-- from that source, never taken from the caller.
local function resolveAs(src, purchaseId, action, note)
    if not enabled() then return false, 'the store is inert on this server' end
    if not isStaff(src) then return false, 'staff only' end
    return resolve(staffName(src), purchaseId, action, note)
end

-- Exports for a later staff screen. All are inert unless the store is enabled.
exports('ListReview', function(limit) if not enabled() then return nil end return listReview(limit) end)
exports('Resolve', function(src, purchaseId, action, note) return resolveAs(src, purchaseId, action, note) end)
exports('Reconcile', function() if not enabled() then return nil end return reconcile() end)

Bridge.RegisterCommand('storereview', function(src)
    if not enabled() or not staffOnly(src) then return end
    local lines = {}
    for _, r in ipairs(listReview(50)) do
        -- oxmysql returns TINYINT(1) as a boolean: normalise every flag/count
        local refund = (r.refund_requested == true or tonumber(r.refund_requested) == 1) and 1 or 0
        lines[#lines + 1] = ('%s %s %s refund=%d granted=%d active=%d attempts=%d %s'):format(
            r.purchase_id, r.sku, r.status, refund, tonumber(r.granted) or 0, tonumber(r.active) or 0,
            tonumber(r.attempts) or 0, r.last_error or '')
    end
    if #lines == 0 then lines[1] = 'nothing needs review' end
    say(src, lines)
end)

Bridge.RegisterCommand('storeresolve', function(src, args)
    if not enabled() or not staffOnly(src) then return end
    local ok, msg = resolveAs(src, args[1], args[2], table.concat(args, ' ', 3))
    say(src, { (ok and 'OK ' or 'REFUSED ') .. msg })
end)

Bridge.RegisterCommand('storerecon', function(src)
    if not enabled() or not staffOnly(src) then return end
    local r = reconcile()
    local lines = { ('drift %d (awaiting refunds %d, review %d)'):format(r.drift, r.awaiting, r.review) }
    for _, k in ipairs(DRIFT) do lines[#lines + 1] = ('  %s: %d'):format(k[1], r.kinds[k[1]]) end
    for i, it in ipairs(r.items) do if i > 20 then break end lines[#lines + 1] = ('  %s %s'):format(it.kind, it.purchase_id) end
    say(src, lines)
end)

-- Restart: a delivery interrupted part way. The grant and the 'delivered'
-- write are one transaction, so a row still 'delivering' normally has no
-- entitlement: provably nothing was granted, and it goes back to pending.
-- If an entitlement does exist for it, it goes to review (never granted
-- again automatically, contract rule 5).
AddEventHandler('onResourceStart', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    if not enabled() then
        print(('[palm6_store] inert: convar palm6_store_platform is not %q'):format(Config.Platform))
        return
    end
    local n, rv = recoverStuck(nil)
    print(('[palm6_store] delivery queue online (platform %s); %d interrupted delivery(ies) requeued, %d sent to review')
        :format(Config.Platform, n, rv))
    Bridge.OnPlayerLoaded(function() sweepLocked() end)
    CreateThread(function()
        while true do
            sweepLocked()
            Wait((Config.PollSeconds or 30) * 1000)
        end
    end)
end)
