"""Build isolated courier fixtures. Run from the repository root with Python 3.
Usage: python3 tools/gta6/courier_lab.py /tmp/new-lab
Use fresh local-only server directories. Copy each generated p6lab folder into
server/resources (VI:MP, ensure oxmysql then p6lab), resources (FasterMP)
or plugins (ReVIvedMP). Start twice and check the console.
First boot expects PALM6_PASS 12. PALM6_UNPAID_COMPLETE flags a known failed
bank credit after a committed delivery. Second boot expects PALM6_RESTART_PASS.
Never install on a live server. Only SQLite postings persist. Synthetic players,
balances, event dispatch and coordinates. No client, expiry worker or network test.
"""
from pathlib import Path
import sys

ROOT = Path("resources/[custom]/palm6_courier")
HARNESS = r"""-- Isolated Palm6 courier contract. Replace the two markers with repository sources.
local Config,source
local events,rows,bank,pos={},{},{1000,1000,1000},100
local function RegisterNetEvent(k,f) events[k]=f end
local function noop() end
local RegisterCommand,AddEventHandler,CreateThread,exports,TriggerClientEvent=noop,noop,noop,noop,noop
local Bridge={
 GetCitizenId=function(i) return 'p'..i end,
 ChargeBank=function(i,n) if bank[i]<n then return false end bank[i]=bank[i]-n return true end,
 CreditBank=function(i,n) bank[i]=bank[i]+n end,
 CreditBankByCitizenId=function(id,n) local i=tonumber(id:sub(2)) bank[i]=bank[i]+n end,
 Notify=noop, GetCoords=function() return {x=pos} end,
 Distance=function(a,b) return math.abs(a.x-b.x) end
}
local function all() return MySQL.query.await('SELECT * FROM courier_postings ORDER BY id',{}) end
MySQL.query.await([[CREATE TABLE IF NOT EXISTS courier_postings (
id INTEGER PRIMARY KEY, poster_citizenid TEXT, courier_citizenid TEXT,
bounty INTEGER, pickup_x REAL,pickup_y REAL,pickup_z REAL,dropoff_x REAL,dropoff_y REAL,dropoff_z REAL,
label TEXT,status TEXT,created_at TEXT,accepted_at TEXT,completed_at TEXT)]],{})
local prior=all()
if #prior>0 then
 assert(#prior==3 and prior[1].status=='complete' and prior[2].status=='cancelled','unexpected state')
 print('PALM6_RESTART_PASS')
 return
end
-- CONFIG_HERE
-- SERVER_HERE
local function fire(i,k,v) source=i events['palm6_courier:'..k](v) rows=all() end
local function post(n) fire(1,'post',{bounty=n,pickup={x=1,y=0,z=0},dropoff={x=0,y=0,z=0}}) end
local count=0
local function check(ok,name) assert(ok,name) count=count+1 end
post(1) check(#rows==0 and bank[1]==1000,'bounds')
post(1500) check(#rows==0 and bank[1]==1000,'funds')
post(100) check(bank[1]==900 and rows[1].status=='open','escrow')
fire(1,'accept',1) check(rows[1].status=='open','self')
fire(2,'accept',1) check(rows[1].courier_citizenid=='p2','claim')
fire(3,'accept',1) check(rows[1].courier_citizenid=='p2','second claim')
fire(2,'complete',1) check(rows[1].status=='taken' and bank[2]==1000,'distance')
pos=0
fire(3,'complete',1) check(rows[1].status=='taken' and bank[3]==1000,'owner')
fire(2,'complete',1) check(rows[1].status=='complete' and bank[2]==1100,'payout')
fire(2,'complete',1) check(bank[2]==1100,'duplicate payout')
post(150) fire(3,'cancel',2) check(rows[2].status=='open' and bank[1]==750,'foreign cancel')
fire(1,'cancel',2) fire(1,'cancel',2)
check(rows[2].status=='cancelled' and bank[1]==900,'single refund')
print('PALM6_PASS '..count)

Bridge.CreditBank=function() return false end
post(100) fire(2,'accept',3) fire(2,'complete',3) fire(2,'complete',3)
if rows[3].status=='complete' and bank[2]==1100 then print('PALM6_UNPAID_COMPLETE') else print('PALM6_REVIEW_FAULT') end
"""
REV_SQL = r"""local unpackArgs=table.unpack or unpack
local function query(sql,p) return db.query(sql,unpackArgs(p)) end
local function execute(sql,p)
 local statement=sql:gsub('NOW%(%)','CURRENT_TIMESTAMP')
 db.exec(statement,unpackArgs(p))
end
local MySQL={
 query={await=function(sql,p) if sql:match('^CREATE') then execute(sql,p) return {} end return query(sql,p) end},
 single={await=function(sql,p) return query(sql,p)[1] end},
 update={await=function(sql,p) execute(sql,p) return db.query('SELECT changes() AS n')[1].n end},
 insert={await=function(sql,p) execute(sql,p) return db.query('SELECT last_insert_rowid() AS n')[1].n end}
}
"""

def build(out):
    script = HARNESS.replace("-- CONFIG_HERE", (ROOT / "shared/config.lua").read_text())
    script = script.replace("-- SERVER_HERE", (ROOT / "server/main.lua").read_text())
    script = script.replace("courier_postings", "palm6_lab_postings_v3")
    out.mkdir(parents=True, exist_ok=False)
    for engine in ("vimp", "fastermp", "revivedmp"):
        dest = out / engine / "p6lab"
        dest.mkdir(parents=True)
        code = script
        if engine == "revivedmp":
            code = REV_SQL + code
        else:
            (dest / "fxmanifest.lua").write_text("""fx_version 'cerulean'
game 'gta5'
server_script '@oxmysql/lib/MySQL.lua'
server_script 'server.lua'
""")
        if engine == "fastermp":
            code = code.replace("id INTEGER PRIMARY KEY", "id INT AUTO_INCREMENT PRIMARY KEY")
            code = "CreateThread(function()\n" + code + "\nend)\n"
        (dest / "server.lua").write_text(code)

if __name__ == "__main__":
    build(Path(sys.argv[1]))

# Linux test run 2026-12-21 on 9d596bbb23315dca939a60a4d55aca90dcf0e5b7
# vi = VI:MP v0.3.6, fast = FasterMP p11.202, rev = ReVIvedMP 0.1.169
# vi/log:[19:38:06] [p6lab] PALM6_PASS 12
# vi/log:[19:38:06] [p6lab] PALM6_UNPAID_COMPLETE
# fast/log:19:38:06 [p6lab] PALM6_PASS 12
# fast/log:19:38:06 [p6lab] PALM6_UNPAID_COMPLETE
# rev/log:PALM6_PASS 12
# rev/log:PALM6_UNPAID_COMPLETE
# vi/log:[19:38:10] [p6lab] PALM6_RESTART_PASS
# fast/log:19:38:10 [p6lab] PALM6_RESTART_PASS
# rev/log:PALM6_RESTART_PASS
