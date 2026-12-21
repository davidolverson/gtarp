fx_version 'cerulean'
-- VI:MP resources declare 'common' (as VI:MP's own default resources do).
game 'common'
lua54 'yes'

author 'ModernGrindTech'
version '0.2.0'
description 'Palm6 store (VI:MP) — game-side delivery of web store purchases (account entitlements, exactly once, refund/revoke)'

shared_script 'shared/config.lua'

server_scripts {
    '@oxmysql/lib/MySQL.lua',
    'bridge/sv_vimp.lua',  -- platform adapter — before server logic
    'server/main.lua',
}

-- Only oxmysql. Player messages also need VI:MP's stock `chat` resource
-- (`ensure chat`, on by default); without it the store still delivers but
-- players see no lines, and the console says so once.
dependencies {
    'oxmysql',
}
