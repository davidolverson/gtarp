"""palm6_store as a real, separate resource on the VI:MP lab server (the VI:MP-native bridge).
Run from the repo root instead of city.py, with a new output path and fresh lab6 fixtures.
One boot. Requires LAB_STORE_RES_PASS.

Unlike store_lab.py (which embeds the store's code in the lab resource), this copies
resources/[custom]/palm6_store unmodified next to the lab resource and lets VI:MP start it
from its own fxmanifest, with VI:MP's stock `chat` resource. The lab resource only creates the
tables, starts the store, and drives it through its real cross-resource exports.
  R0 (at build time) the store's Lua and manifest name no ox_lib / Qbox, and depend only on oxmysql
  R1 VI:MP starts palm6_store from its manifest: state started, game 'common', one dependency (oxmysql)
  R2 a pending purchase for an offline account -> exports.palm6_store:Sweep() -> delivered, one
     entitlement; HasEntitlement for a non-player source -> false, no error
  R3 the join hook: TriggerEvent('playerJoining') -> the store sweeps at once (well before its
     30 s poll): a new pending row is delivered
  R4 the staff exports from another resource: Reconcile drift 0; Resolve(0,...) audited 'console';
     a string source refused
  R5 chat: with chat started, a message to a non-player source does not error; with chat stopped,
     the store keeps delivering. (Its one-time "chat not started" console warning fires only when
     it messages an online buyer, so that path is client-blocked.)
  R6 the inert guard: convar off -> Sweep delivers nothing
Stand-ins: no client, so no real player joins (R3 fires the event itself) and no chat line is seen.
"""
from pathlib import Path
import re, runpy, shutil, sys

R = Path('resources/[custom]/palm6_store')
lua = {p.as_posix(): re.sub(r'--[^\n]*', '', p.read_text()) for p in R.rglob('*.lua')}  # code only, comments stripped
bad = [f'{f}: {w}' for f, t in lua.items() for w in ('QBCore', 'qbx', 'ox_lib', 'exports.ox_', "lib.") if w in t]
assert not bad, 'R0 palm6_store still names a FiveM framework: ' + '; '.join(bad)
manifest = (R / 'fxmanifest.lua').read_text()
deps = re.findall(r"'([^']+)'", re.search(r'dependencies\s*\{([^}]*)\}', manifest).group(1))
assert deps == ['oxmysql'], f'R0 dependencies must be only oxmysql, got {deps}'
assert re.search(r"^game 'common'", manifest, re.M), "R0 game must be 'common'"
print('R0 palm6_store: no ox_lib/Qbox names, dependencies', deps)

runpy.run_path(str(Path(__file__).with_name('city.py')), run_name='__main__')
out = Path(sys.argv[1])
shutil.copytree(R, out.parent / 'palm6_store')
cfg = out.parent.parent / 'server.cfg'
cfg.write_text(cfg.read_text() + 'ensure chat\nadd_ace resource.citylab command.start allow\nadd_ace resource.citylab command.stop allow\n')

def stmts(f):
    return [s.strip() for s in re.sub(r'--[^\n]*', '', Path(f).read_text()).split(';') if s.strip()]
web = [s for s in stmts('tools/gta6/vendor/palm6-web-0007_store.sql') if '`palm6_store_deliveries`' in s]
ddl = web + stmts('sql/0050_store_entitlements.sql')
assert len(ddl) == 3, ddl

path = out / 'server.lua'
code = path.read_text()
marker = " print('P6_OPERATOR_READY')\n"
assert code.count(marker) == 1
block = r"""
 do
   for _,s in ipairs({__DDL__}) do q(s) end
   local X=_G.exports
   local function waitState(res,want) for _=1,200 do if GetResourceState(res)==want then return true end Wait(50) end return false end
   local function row(pid) return MySQL.single.await('SELECT * FROM palm6_store_deliveries WHERE purchase_id=?',{pid}) end
   local function ent(pid) return tonumber(scalar('SELECT COUNT(*) FROM palm6_store_entitlements WHERE purchase_id=?',{pid})) end
   local function ins(pid,acc,sku) update([[INSERT INTO palm6_store_deliveries (purchase_id,order_id,platform,account_type,account_id,sku,qty,created_at,updated_at)
     VALUES (?,?,'vimp','discord',?,?,1,UTC_TIMESTAMP(),UTC_TIMESTAMP())]],{pid,pid:match('^[^:]+'),acc,sku}) end
   -- R1
   assert(GetResourceState('palm6_store')~='started','R1 store must not start before its tables exist')
   ExecuteCommand('start palm6_store')
   assert(waitState('palm6_store','started'),'R1 VI:MP started palm6_store ('..tostring(GetResourceState('palm6_store'))..')')
   -- VI:MP keys the block as written ('dependencies'); FiveM uses the singular 'dependency'
   local nd=GetNumResourceMetadata('palm6_store','dependencies')
   assert(nd==1 and GetResourceMetadata('palm6_store','dependencies',0)=='oxmysql','R1 one dependency: oxmysql ('..tostring(nd)..')')
   assert(GetResourceMetadata('palm6_store','game',0)=='common','R1 game common')
   print('LAB_STORE_RES_START_PASS VI:MP started palm6_store from its own manifest: game common, dependencies {oxmysql}, chat '..GetResourceState('chat'))
   -- R2
   ins('r1:founder-supporter','100000000000000071','founder-supporter')
   X.palm6_store:Sweep()
   local r1=row('r1:founder-supporter')
   assert(r1.status=='delivered' and ent('r1:founder-supporter')==1 and r1.delivered_to=='discord:100000000000000071','R2 delivered through the real resource')
   assert(X.palm6_store:HasEntitlement(9999,'founder-supporter')==false,'R2 HasEntitlement for a non-player source is false')
   print('LAB_STORE_RES_DELIVER_PASS exports.palm6_store:Sweep() delivered an offline purchase once (entitlement 1); HasEntitlement(non-player) false')
   -- R3
   ins('r2:business-starter-pack','100000000000000072','business-starter-pack')
   local t0=GetGameTimer()
   TriggerEvent('playerJoining')
   local ok3=false for _=1,100 do if row('r2:business-starter-pack').status=='delivered' then ok3=true break end Wait(50) end
   local dt=GetGameTimer()-t0
   assert(ok3 and dt<10000 and ent('r2:business-starter-pack')==1,'R3 join hook swept at once ('..dt..' ms)')
   print(('LAB_STORE_RES_JOIN_PASS playerJoining -> store swept and delivered in %d ms (poll is 30 s)'):format(dt))
   -- R4
   local rc=X.palm6_store:Reconcile()
   assert(rc and rc.drift==0,'R4 reconcile drift 0')
   ins('r3:vehicle-cosmetic-pass','100000000000000073','vehicle-cosmetic-pass')
   update("UPDATE palm6_store_deliveries SET status='review',attempts=1 WHERE purchase_id='r3:vehicle-cosmetic-pass'")
   local okS=X.palm6_store:Resolve('discord:100000000000000073','r3:vehicle-cosmetic-pass','cancel','x')
   assert(not okS,'R4 string source refused')
   local okC,msgC=X.palm6_store:Resolve(0,'r3:vehicle-cosmetic-pass','cancel','console check')
   local a=MySQL.single.await("SELECT staff,action,to_status FROM palm6_store_audit WHERE purchase_id='r3:vehicle-cosmetic-pass'")
   assert(okC and a and a.staff=='console' and a.to_status=='cancelled','R4 console resolve audited: '..tostring(msgC))
   print('LAB_STORE_RES_STAFF_PASS cross-resource Reconcile drift 0; Resolve(string) refused; Resolve(0) audited console')
   -- R5
   local okN=pcall(function() TriggerClientEvent('chat:addMessage',9999,{args={'Store','x'}}) end)
   assert(okN,'R5 chat line to a non-player does not error')
   ExecuteCommand('stop chat') assert(waitState('chat','stopped'),'R5 chat stopped')
   ins('r4:founder-supporter','100000000000000071','founder-supporter') -- 71 owns another founder purchase
   X.palm6_store:Sweep()
   assert(row('r4:founder-supporter').status=='delivered','R5 delivery continues without chat')
   ExecuteCommand('start chat') waitState('chat','started')
   print('LAB_STORE_RES_CHAT_PASS chat line to a non-player: no error; chat stopped: store kept delivering (the no-chat warning needs an online buyer: client-blocked)')
   -- R6
   SetConvar('palm6_store_platform','off')
   ins('r5:founder-supporter','100000000000000072','founder-supporter')
   X.palm6_store:Sweep()
   local r5=row('r5:founder-supporter')
   SetConvar('palm6_store_platform','vimp')
   assert(r5.status=='pending' and ent('r5:founder-supporter')==0,'R6 inert store delivered nothing')
   X.palm6_store:Sweep() assert(row('r5:founder-supporter').status=='delivered','R6 delivered once enabled again')
   print('LAB_STORE_RES_INERT_PASS convar off: Sweep delivered nothing; back on: delivered')
   print('LAB_STORE_RES_PASS palm6_store runs on VI:MP as its own resource with only oxmysql (+ stock chat)')
 end
"""
block = block.replace('__DDL__', ','.join('[[' + s + ']]' for s in ddl))
path.write_text("local startWorker=CreateThread\n" + code.replace(marker, block + marker))
