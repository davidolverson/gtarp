fx_version 'cerulean'
-- VI:MP resources declare 'common' (as VI:MP's own default resources do).
game 'common'
lua54 'yes'

author 'EvThatGuy'
version '0.2.0'
description 'palm6 evidence — police evidence log + locker + case files & suspect linkage'

shared_scripts {
    'shared/config.lua',
}

client_scripts {
    'bridge/cl_vimp.lua',   -- VI:MP game adapter — must load before client logic
    'client/main.lua',
}

server_scripts {
    '@oxmysql/lib/MySQL.lua',
    'bridge/sv_vimp.lua',  -- VI:MP platform adapter — before server logic
    'server/main.lua',
}

-- Only oxmysql. Identity, duty and cash come from the palm6 core resource
-- (convar palm6_core, docs/GTA6-CORE-CONTRACT.md) when one runs; without it
-- the server logic fails closed. Player messages need VI:MP's stock `chat`.
dependencies {
    'oxmysql',
}
