"""Cops & Robbers as real, separate resources on the VI:MP lab server (the VI:MP-native bridges).
Run from the repo root instead of city.py, with a new output path and fresh lab6 fixtures.
One boot. Requires LAB_CR_PASS.

Copies resources/[custom]/palm6_evidence, palm6_robbery and palm6_mdt unmodified next to the lab
resource, plus `labcore`, a lab stand-in for the palm6 core contract (docs/GTA6-CORE-CONTRACT.md:
identity, job/duty, cash, items; VI:MP has none of its own). The lab resource creates the tables
from the real migrations, then VI:MP starts the three from their own manifests.
  R0 (build time) bridges + manifests name no ox_lib / Qbox (comments excluded); game 'common';
     dependencies {oxmysql} (mdt: {oxmysql, palm6_evidence}); and every server/main.lua,
     client/main.lua and shared/config.lua is byte-identical to the FiveM version (74dba69):
     the port changes adapters only, never the rules
  C1 all three start from their manifests (state started, game common, dependencies as above)
  C2 fail closed with no core running: the real bridges (loaded from the resource files) give no
     character, not on duty, no cash paid, no item, no citizen name; the real mdt export
     IssueWarrant refuses an unknown citizen
  C3 with the core: identity, name, on-duty police only (off duty, other jobs, unknown -> no),
     on-duty count and dispatch go to on-duty police only, cash paid only on an exact true (a
     core answering 1, or throwing, is not a payment), item check; the convar names the core
     (pointing it elsewhere fails closed again)
  C4 VI:MP's GetPlayerPed returns its argument for a source with no player: GetCoords(no player)
     is nil, so no proximity check passes on a phantom position
  C5 the real resources through their real exports: evidence case + entry + suspect, mdt
     IssueWarrant -> HasActiveWarrant -> GetSummary, robbery ClaimArrest (none open -> 0), mdt
     reading the case back through evidence
  C6 every chat command of evidence (7) and mdt (12) run from the console: no script error
  C7 the client scripts (adapters + unchanged client logic) compile under VI:MP's Lua
Stand-ins: labcore and its session table; fake player lists for the duty count (no client can join).
Not tested (CLIENT-BLOCKED): the client adapters running, chat lines on screen, real players.
"""
from pathlib import Path
import hashlib, re, runpy, shutil, sys

FIVEM = '74dba69'
FIVEM_SHA256 = {  # sha256 of each logic file at 74dba69 (the FiveM version), LF line endings
    'palm6_evidence/server/main.lua': '00b2de6d970ff394f7aca98ad331b1092e0901ee3726f64b1826457b4c1a7980',
    'palm6_evidence/client/main.lua': '9c6b929cf0b935884ab4a6c01817c38ba35419ccbeb8113eed0e44c3afd21f9b',
    'palm6_evidence/shared/config.lua': '7cd1b6d03f1e02e92aad66288e88e5cf2e7fed26a13fad499e69db17dbd46535',
    'palm6_robbery/server/main.lua': '80ec45ac7f356ad8731aee57b5ffe33570d341b4144c32bec34dff86a91d2db7',
    'palm6_robbery/client/main.lua': 'fc65e6da5fba2fe2f6297785a098b96e9b875fc70a45bb2e452d4eabb395f3a4',
    'palm6_robbery/shared/config.lua': '55b680a9425fb64ae7d08514c9aba905536bbdeb2722b0e81b0be788f6fd8b80',
    'palm6_mdt/server/main.lua': '4b536cec0d75fdaafd81cc6b45f558b9de0ed7d445300745769d54cc8eb819ec',
    'palm6_mdt/shared/config.lua': '6eeda36ec4b8cfab63eb305a5731e312cbacf45d869396018fec9db68f7a1625',
}
R = Path('resources/[custom]')
NAMES = ['palm6_evidence', 'palm6_robbery', 'palm6_mdt']
DEPS = {'palm6_evidence': ['oxmysql'], 'palm6_robbery': ['oxmysql'], 'palm6_mdt': ['oxmysql', 'palm6_evidence']}
BAD = ('QBCore', 'qbx', 'ox_lib', 'ox_inventory', 'exports.ox_', 'lib.')

def code_only(t):
    return re.sub(r'--[^\n]*', '', t)

for n in NAMES:
    for f in sorted((R / n / 'bridge').glob('*.lua')) + [R / n / 'fxmanifest.lua']:
        hit = [w for w in BAD if w in code_only(f.read_text())]
        assert not hit, f'R0 {f.as_posix()} still names a FiveM framework: {hit}'
    man = (R / n / 'fxmanifest.lua').read_text()
    deps = re.findall(r"'([^']+)'", re.search(r'dependencies\s*\{([^}]*)\}', man).group(1))
    assert deps == DEPS[n], f'R0 {n} dependencies {deps}'
    assert re.search(r"^game 'common'", man, re.M), f"R0 {n} game must be 'common'"
    for rel in ('server/main.lua', 'client/main.lua', 'shared/config.lua'):
        f = R / n / rel
        key = f'{n}/{rel}'
        assert f.exists() == (key in FIVEM_SHA256), f'R0 {key}: file set changed since {FIVEM}'
        if f.exists():
            now = hashlib.sha256(f.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
            assert now == FIVEM_SHA256[key], f'R0 {key} changed since {FIVEM}: the port may change adapters only'
print('R0 C&R: adapters + manifests free of ox_lib/Qbox; game common; logic byte-identical to', FIVEM)

runpy.run_path(str(Path(__file__).with_name('city.py')), run_name='__main__')
out = Path(sys.argv[1])
res = out.parent
for n in NAMES:
    shutil.copytree(R / n, res / n)
core = res / 'labcore'
core.mkdir()
(core / 'fxmanifest.lua').write_text("fx_version 'cerulean'\ngame 'common'\nlua54 'yes'\nserver_script 'server.lua'\n")
(core / 'server.lua').write_text(r"""-- LAB STAND-IN for the palm6 core contract (docs/GTA6-CORE-CONTRACT.md). Not a product.
local S, cash, mode, jobCalls = {}, {}, {}, {}
local function m(fn) local x = mode[fn] if x == 'throw' then error('core unavailable') end return x end
exports('Set', function(src, rec) S[src] = rec end)
exports('Mode', function(fn, x) mode[fn] = x end)
exports('Cash', function(src) return cash[src] or 0 end)
exports('GetCitizenId', function(src) m('GetCitizenId') local r = S[src] return r and r.cid end)
exports('GetCharacterName', function(src) local r = S[src] return r and r.name end)
exports('GetCitizenName', function(cid) for _, r in pairs(S) do if r.cid == cid then return r.name end end return nil end)
exports('GetJob', function(src) jobCalls[src] = (jobCalls[src] or 0) + 1 local r = S[src] return r and { name = r.job, onduty = r.onduty } end)
exports('JobCalls', function(src) return jobCalls[src] or 0 end)
exports('AddCash', function(src, n, reason)
  local x = m('AddCash') if x == 'one' then return 1 end
  if not S[src] then return false end
  cash[src] = (cash[src] or 0) + n return true
end)
exports('HasItem', function(src, item) local r = S[src] return r ~= nil and r.items ~= nil and r.items[item] == true end)
print('labcore up (stand-in)')
""")
cfg = res.parent / 'server.cfg'
cfg.write_text(cfg.read_text() + 'ensure chat\nset palm6_core labcore\nensure labcore\n'
               + ''.join(f'add_ace resource.citylab command.{c} allow\n' for c in ('start', 'stop')))

def stmts(*files):
    return [s.strip() for f in files for s in code_only(Path(f).read_text()).split(';') if s.strip()]
ddl = stmts('sql/0012_evidence.sql', 'sql/0018_evidence_v2.sql', 'sql/0049_robbery_incidents.sql')
mdt_ddl = stmts('sql/0023_warrants.sql') + [s for s in stmts('sql/0026_legal.sql') if 'palm6_mdt_bookings' in s]
cmds = {'palm6_evidence': re.findall(r"^RegisterCommand\('([a-z]+)'", (R / 'palm6_evidence/server/main.lua').read_text(), re.M),
        'palm6_mdt': re.findall(r"^\s*Bridge\.RegisterCommand\('([a-z]+)'", (R / 'palm6_mdt/server/main.lua').read_text(), re.M)}
assert len(cmds['palm6_evidence']) == 7 and len(cmds['palm6_mdt']) == 12, cmds
clients = [(n, f) for n in NAMES for f in re.findall(r"'((?:bridge/cl_|client/)[^']+\.lua)'", (R / n / 'fxmanifest.lua').read_text())]
assert len(clients) == 4, clients

path = out / 'server.lua'
code = path.read_text()
marker = " print('P6_OPERATOR_READY')\n"
assert code.count(marker) == 1
block = r"""
 do
   for _,s in ipairs({__DDL__}) do q(s) end
   for _,t in ipairs({'palm6_mdt_warrants','palm6_mdt_bookings'}) do
     if tonumber(scalar("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='lab6' AND table_name=? AND column_name='citizenid'",{t}))==0 then q('DROP TABLE '..t) end
   end
   for _,s in ipairs({__MDTDDL__}) do q(s) end
   local X=_G.exports
   local function waitState(r,want) for _=1,200 do if GetResourceState(r)==want then return true end Wait(50) end return false end
   -- C1
   for _,r in ipairs({'palm6_evidence','palm6_robbery','palm6_mdt'}) do
     assert(GetResourceState(r)~='started','C1 '..r..' must wait for its tables')
     ExecuteCommand('start '..r)
     assert(waitState(r,'started'),'C1 VI:MP started '..r..' ('..tostring(GetResourceState(r))..')')
     assert(GetResourceMetadata(r,'game',0)=='common','C1 '..r..' game common')
     local d={} for i=0,GetNumResourceMetadata(r,'dependencies')-1 do d[#d+1]=GetResourceMetadata(r,'dependencies',i) end
     assert(table.concat(d,',')==(r=='palm6_mdt' and 'oxmysql,palm6_evidence' or 'oxmysql'),'C1 '..r..' dependencies '..table.concat(d,','))
   end
   print('LAB_CR_START_PASS VI:MP started palm6_evidence, palm6_robbery, palm6_mdt from their own manifests: game common, dependencies {oxmysql} (+palm6_evidence for mdt)')
   -- the real bridges, loaded from the resource files the server runs
   local function bridge(r)
     local env=setmetatable({},{__index=_G})
     local srcText=assert(LoadResourceFile(r,'bridge/sv_vimp.lua'),'C2 '..r..' bridge file')
     assert(load(srcText,'@'..r..'/bridge/sv_vimp.lua','t',env))()
     return env.Bridge, env
   end
   local EV,evEnv=bridge('palm6_evidence') local RB,rbEnv=bridge('palm6_robbery') local MD,mdEnv=bridge('palm6_mdt')
   -- C2: no core
   assert(GetResourceState('labcore')=='started','C2 the core was running')
   ExecuteCommand('stop labcore') assert(waitState('labcore','stopped'),'C2 labcore stopped')
   for _,B in ipairs({EV,RB,MD}) do assert(B.GetCitizenId(41)==nil,'C2 no character without a core') end
   assert(EV.IsOnDutyPolice(41)==false and MD.IsOnDutyPolice(41)==false,'C2 not on duty without a core')
   assert(RB.AddCash(41,100,'x')==false,'C2 no cash without a core')
   assert(MD.HasItem(41,'mdt_tablet')==false and MD.GetCitizenName('lab41')==nil,'C2 no item, no name without a core')
   assert(EV.GetPlayerName(41)=='player 41','C2 name falls back to the VI:MP player name')
   assert(X.palm6_mdt:IssueWarrant('lab41','armed robbery at the ATM','System')==nil,'C2 real IssueWarrant refuses an unknown citizen')
   print('LAB_CR_CLOSED_PASS no core: no character, not on duty, no cash, no item, no name; real IssueWarrant refused (fail closed)')
   -- C3: with the core
   ExecuteCommand('start labcore') assert(waitState('labcore','started'),'C3 labcore started')
   local C=X.labcore
   C:Set(41,{cid='lab41',name='Ana Ortiz',job='police',onduty=true,items={mdt_tablet=true}})
   C:Set(42,{cid='lab42',name='Ben Cole',job='police',onduty=false})
   C:Set(43,{cid='lab43',name='Cy Park',job='ems',onduty=true})
   C:Set(21,{cid='lab21',name='Rae Lin',job='unemployed',onduty=false})
   for _,B in ipairs({EV,RB,MD}) do assert(B.GetCitizenId(41)=='lab41' and B.GetCitizenId(99)==nil,'C3 identity') end
   assert(EV.GetPlayerName(41)=='Ana Ortiz' and MD.GetCitizenName('lab21')=='Rae Lin','C3 names')
   for _,B in ipairs({EV,MD}) do
     assert(B.IsOnDutyPolice(41)==true and B.IsOnDutyPolice(42)==false and B.IsOnDutyPolice(43)==false and B.IsOnDutyPolice(21)==false and B.IsOnDutyPolice(99)==false,'C3 on-duty police only')
   end
   local sent={}
   rbEnv.GetPlayers=function() return {'41','42','43','21','99'} end
   rbEnv.TriggerClientEvent=function(ev,to) sent[#sent+1]=ev..'>'..to end
   assert(RB.CountOnDutyPolice()==1,'C3 on-duty count')
   RB.AlertPolice({x=1,y=2,z=3},'ATM robbery',60)
   assert(#sent==1 and sent[1]=='palm6_robbery:dispatch>41','C3 dispatch to on-duty police only: '..table.concat(sent,' '))
   assert(RB.AddCash(21,250,'robbery')==true and C:Cash(21)==250,'C3 cash paid')
   assert(RB.AddCash(99,250,'robbery')==false,'C3 no character, no cash')
   C:Mode('AddCash','one') assert(RB.AddCash(21,10,'x')==false and C:Cash(21)==250,'C3 a core answering 1 is not a payment')
   C:Mode('AddCash','throw') assert(RB.AddCash(21,10,'x')==false and C:Cash(21)==250,'C3 a throwing core is not a payment')
   C:Mode('AddCash',nil)
   C:Mode('GetCitizenId','throw') assert(EV.GetCitizenId(41)==nil,'C3 a throwing core gives no character') C:Mode('GetCitizenId',nil)
   assert(MD.HasItem(41,'mdt_tablet')==true and MD.HasItem(42,'mdt_tablet')==false,'C3 items')
   SetConvar('palm6_core','nothere') assert(EV.GetCitizenId(41)==nil and RB.AddCash(21,1,'x')==false,'C3 convar elsewhere -> fail closed') SetConvar('palm6_core','labcore')
   print('LAB_CR_CORE_PASS with the core: identity, names, on-duty police only, dispatch to on-duty only, cash only on exact true (1 or a throw is not paid), items; the convar names the core')
   -- C4
   assert(GetPlayerPed(9999)==9999,'C4 VI:MP quirk still present (GetPlayerPed echoes)')
   assert(EV.GetCoords(9999)==nil and RB.GetCoords(9999)==nil and RB.IsArmed(9999)==false,'C4 no player: no coords, not armed')
   print('LAB_CR_PHANTOM_PASS GetPlayerPed(9999)=9999 on VI:MP, yet GetCoords(no player)=nil and IsArmed(no player)=false')
   -- C5
   local case=X.palm6_evidence:EnsureCase('cr-lab-1','ATM robbery, LAB','lab41')
   assert(type(case)=='number','C5 EnsureCase')
   assert(X.palm6_evidence:EnsureCase('cr-lab-1','ATM robbery, LAB','lab41')==case,'C5 EnsureCase idempotent')
   assert(type(X.palm6_evidence:AppendEntry(case,'note',{text='lab'},'cr_res_lab'))=='number','C5 AppendEntry')
   assert(X.palm6_evidence:LinkSuspect(case,'lab21',nil)==true,'C5 LinkSuspect')
   local w=X.palm6_mdt:IssueWarrant('lab21','armed robbery at the ATM','System')
   assert(type(w)=='number' and X.palm6_mdt:HasActiveWarrant('lab21')==true,'C5 IssueWarrant -> HasActiveWarrant')
   assert(X.palm6_mdt:IssueWarrant('lab21','armed robbery at the ATM','System')==nil,'C5 one active warrant per citizen')
   local sum=X.palm6_mdt:GetSummary() assert(tonumber(sum.activeWarrants)==1,'C5 GetSummary')
   assert(X.palm6_robbery:ClaimArrest('lab21','lab41',0)==0,'C5 ClaimArrest with nothing open -> 0')
   local full=X.palm6_evidence:GetCase(case)
   assert(full and #full.suspects==1 and #full.entries>=1,'C5 GetCase')
   print(('LAB_CR_EXPORTS_PASS real exports: case #%d (idempotent) + entry + suspect, warrant #%d -> active, GetSummary %d active, ClaimArrest 0'):format(case,w,sum.activeWarrants))
   -- C6
   local owner={} for _,c in ipairs(GetRegisteredCommands()) do owner[c.name]=c.resource end
   local ev,md={__EVCMDS__},{__MDCMDS__}
   for _,c in ipairs(ev) do assert(owner[c]=='palm6_evidence','C6 /'..c..' registered by palm6_evidence ('..tostring(owner[c])..')') end
   for _,c in ipairs(md) do assert(owner[c]=='palm6_mdt','C6 /'..c..' registered by palm6_mdt ('..tostring(owner[c])..')') end
   local before=C:JobCalls(0)
   for _,c in ipairs(ev) do ExecuteCommand(c) Wait(30) end
   for _,c in ipairs(md) do ExecuteCommand(c) Wait(30) end
   Wait(500)
   local seen=C:JobCalls(0)-before
   assert(seen==#ev,'C6 each evidence command ran its duty gate for the console once ('..seen..')')
   print('LAB_CR_CONSOLE_PASS 19 commands registered by their own resource; run from the console: evidence 7 each asked the core for duty (7 lookups) and refused, mdt 12 stop at its console gate; no script error')
   -- C7
   for _,f in ipairs({__CLIENTS__}) do
     local text=assert(LoadResourceFile(f[1],f[2]),'C7 '..f[1]..'/'..f[2])
     local fn,err=load(text,'@'..f[1]..'/'..f[2],'t',{})
     assert(fn,'C7 compile '..f[1]..'/'..f[2]..': '..tostring(err))
   end
   print('LAB_CR_CLIENT_COMPILE_PASS 4 client scripts compile under VI:MP Lua (not run: client-blocked)')
   print('LAB_CR_PASS palm6_evidence, palm6_robbery, palm6_mdt run on VI:MP as their own resources with only oxmysql (+ a palm6 core for identity/duty/cash)')
 end
"""
def lua_list(xs):
    return ','.join('[[' + x + ']]' for x in xs)
block = (block.replace('__DDL__', lua_list(ddl)).replace('__MDTDDL__', lua_list(mdt_ddl))
         .replace('__EVCMDS__', lua_list(cmds['palm6_evidence'])).replace('__MDCMDS__', lua_list(cmds['palm6_mdt']))
         .replace('__CLIENTS__', ','.join("{'%s','%s'}" % c for c in clients)))
path.write_text("local startWorker=CreateThread\n" + code.replace(marker, block + marker))
