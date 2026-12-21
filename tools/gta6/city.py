"""Generate a disposable VI:MP test resource. Run at repo root with a new output directory."""
from pathlib import Path
import sys
root=Path('resources/[custom]')
out=Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=False)
code=Path(__file__).with_name('city.lua').read_text()
for name in ['gangs','mdt','economy','ui','courier']:
    res=root/('palm6_'+name)
    src=(res/'client/main.lua').read_text() if name=='ui' else (res/'shared/config.lua').read_text()+'\n'+(res/'server/main.lua').read_text()
    code=code.replace('-- embed '+name+'\n',src+'\n')
(out/'fxmanifest.lua').write_text("fx_version 'cerulean'\ngame 'gta5'\nserver_script '@oxmysql/lib/MySQL.lua'\nserver_script 'server.lua'\n")
# Include the existing inventory catalog, gang UI flow and the original panel client.
code=code.replace('-- catalog', (root/'[config_overrides]/ox_inventory_overrides/data/items.lua').read_text())
code=code.replace('-- menu', (root/'palm6_gangs/client/main.lua').read_text())
(out/'server.lua').write_text(code)
from shutil import copytree
copytree(root/'palm6_ui/web', out/'web')
(out/'client.lua').write_text((root/'palm6_ui/client/main.lua').read_text())
with (out/'fxmanifest.lua').open('a') as manifest:
    manifest.write("client_script 'client.lua'\nui_page 'web/index.html'\nfiles {'web/index.html','web/style.css','web/script.js'}\n")
