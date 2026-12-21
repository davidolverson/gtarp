fx_version 'cerulean'
game 'gta5'
lua54 'yes'

author 'ModernGrindTech'
version '0.1.0'
description 'Palm6 store — game-side delivery of web store purchases (account entitlements, exactly once, refund/revoke)'

shared_scripts {
    '@ox_lib/init.lua',
    'shared/config.lua',
}

server_scripts {
    '@oxmysql/lib/MySQL.lua',
    'bridge/sv_framework.lua',  -- framework adapter — before server logic
    'server/main.lua',
}

dependencies {
    'ox_lib',
    'oxmysql',
    'qbx_core',
}
