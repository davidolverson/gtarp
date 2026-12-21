Config = {}

Config.Debug = false

-- The queue is swept server-wide on this interval (and when a player loads).
-- Delivery does not need the buyer online: it unlocks on the account.
Config.PollSeconds = 30

-- A claim idle in 'delivering' longer than this is recovered by the next
-- sweep: requeued if nothing was granted, sent to review if it was.
Config.StuckMinutes = 10

-- Only rows for this platform are ever read. The web store writes 'vimp'.
-- A FiveM server must never consume this queue (Cfx.re allows only Tebex as a
-- payment provider for FiveM).
Config.Platform = 'vimp'

-- v1 SKUs (agreed with PALM6 WEB). Account-level unlocks only: no cash or
-- currency, no random/chance items, no Rockstar-created items. Bundles are
-- expanded by the web into one row per component, so no bundle SKUs here.
-- Game features ask exports.palm6_store:HasEntitlement(src, sku).
Config.Catalog = {
    ['founder-supporter']       = { label = 'Founder Supporter' },
    ['business-starter-pack']   = { label = 'Business Starter Pack' },
    ['vehicle-cosmetic-pass']   = { label = 'Vehicle Cosmetic Pass' },
}
