fx_version 'cerulean'
-- VI:MP resources declare 'common' (as VI:MP's own default resources do).
game 'common'
lua54 'yes'

author 'EvThatGuy'
version '0.3.0'
description 'palm6 mdt — police mobile data terminal (BOLOs, warrants, bookings, case files, reports, 911 log)'

-- Server-only on purpose: every command reads server state and replies in
-- chat. There is nothing for a client script to do and therefore nothing
-- for a modified client to abuse (palm6_discord precedent).
server_scripts {
    '@oxmysql/lib/MySQL.lua',
    'shared/config.lua',
    'bridge/sv_vimp.lua',  -- VI:MP platform adapter — before server logic
    'server/main.lua',
}

-- oxmysql, plus our own palm6_evidence (start order for the case system; every
-- call to it is also guarded at run time). Identity, duty and items come from
-- the palm6 core resource (convar palm6_core, docs/GTA6-CORE-CONTRACT.md).
dependencies {
    'oxmysql',
    'palm6_evidence',
}
