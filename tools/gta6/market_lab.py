"""Inventory persistence and concurrent transfers through the real palm6_market sell/refine code.
Run from the repo root instead of city.py, with a new output path and fresh lab6 fixtures
(fixture.sql then upgrade-courier.sql). Boot twice on the same database.
First boot requires LAB_MARKET_PASS. Second boot requires LAB_MARKET_RESTART_PASS.

palm6_market (shared/config.lua + server/main.lua, unmodified) is embedded like the other
modules, its tables come from the real migration sql/0046_market.sql, and the inventory
stand-in keeps the ox_inventory contract the market bridge relies on: Search count, RemoveItem
that fails (false) when the character holds fewer than asked, AddItem that can fail (full).
Items and cash are lab_items rows changed with conditional UPDATEs on MariaDB, so a removal is
atomic and persists.
  M1 sell spam: 16 concurrent sells from one source -> one sale (cooldown), items and cash conserved
  M2 two sessions, one character, both at the counter, 8 concurrent sells each -> the items sell once
  M3 two sessions, one character, one sells at the exchange while the other refines -> every ore
     unit is either still held, sold, or refined (3:1), and cash equals the trade ledger
  M4 refine with no free slot for the refined item -> raws refunded to their stack, nothing minted;
     then a refine that fits
  Restart: every quantity and cash balance equals the boot 1 snapshot, the depressed raw_ore price
     and the trade ledger persisted, empty-handed sells do nothing, a refined sale after restart
     (lab4: 1 ore + 3 metal) is paid and logged once.
Synthetic players. No ox_inventory UI, weights or slots; no client.
"""
from pathlib import Path
import re
import runpy
import sys

runpy.run_path(str(Path(__file__).with_name('city.py')), run_name='__main__')
root = Path('resources/[custom]/palm6_market')
market = (root / 'shared/config.lua').read_text() + '\n' + (root / 'server/main.lua').read_text()
ddl = [s.strip() for s in re.sub(r'--[^\n]*', '', Path('sql/0046_market.sql').read_text()).split(';') if s.strip()]
assert len(ddl) == 2, ddl
path = Path(sys.argv[1]) / 'server.lua'
code = path.read_text()
marker = " print('P6_OPERATOR_READY')\n"
assert code.count(marker) == 1, 'expected one operator marker'
block = r"""
 do
   local vector3=vector3 or function(x,y,z) return {x=x,y=y,z=z} end
   local DDL={__DDL__}
   for _,s in ipairs(DDL) do q(s) end
   local sessions={[5]='lab5',[6]='lab5',[7]='lab6',[8]='lab6',[9]='lab4'}
   local full={}
   local where={}
   local saved={}
   for k,v in pairs(Bridge) do saved[k]=v end
   local function owner(i) local c=sessions[i] or ('lab'..i) return tonumber(c:sub(4)) end
   local function qty(o,item) return scalar('SELECT qty FROM lab_items WHERE owner=? AND item=?',{o,item}) or 0 end
   Bridge.GetCitizenId=function(i) return sessions[i] or ('lab'..i) end
   Bridge.CountItem=function(i,item) return qty(owner(i),item) end
   Bridge.RemoveItem=function(i,item,n) return change(owner(i),item,-(n or 1)) end
   -- full[o]: no free slot. Like ox_inventory, a new item kind needs a slot; a held stack still grows.
   Bridge.AddItem=function(i,item,n) if full[owner(i)] and qty(owner(i),item)==0 then return false end return change(owner(i),item,n or 1) end
   Bridge.AddCash=function(i,n) return change(owner(i),'cash',n) end
   Bridge.HasItemDef=function(item) return ExtraItems[item]~=nil end
   Bridge.GetCoords=function(i) return where[i] end
   Bridge.Distance=function(a,b) return math.sqrt((a.x-b.x)^2+(a.y-b.y)^2+(a.z-b.z)^2) end
   mod='market'
   do local Config
-- embed market
   mod='market'
   hooks.market('market')
   local items={'raw_ore','raw_fish','raw_meat','animal_pelt','refined_metal','cured_leather','fillet','cured_meat','cash'}
   for o=3,6 do for _,it in ipairs(items) do q("INSERT IGNORE INTO lab_items VALUES (?,?,0)",{o,it}) end end
   local EX,RF=Config.Exchange.coords,Config.RefineStation.coords
   local function trades(cid) local r=MySQL.single.await('SELECT COUNT(*) n,COALESCE(SUM(qty),0) q,COALESCE(SUM(total),0) t FROM palm6_market_trades WHERE citizenid=?',{cid})
     return tonumber(r.n),tonumber(r.q),tonumber(r.t) end
   local function sold(cid,item) return tonumber(scalar('SELECT COALESCE(SUM(qty),0) FROM palm6_market_trades WHERE citizenid=? AND commodity=?',{cid,item})) end
   local function race(jobs)
     local n,ready,done,err=#jobs,0,0,nil
     for _,job in ipairs(jobs) do
       startWorker(function()
         ready=ready+1
         while ready<n do Wait(5) end
         local ok,e=pcall(fire,job[1],job[2])
         if not ok then err=e end
         done=done+1
       end)
     end
     for _=1,800 do if done==n then break end Wait(25) end
     assert(done==n,'workers timed out') assert(not err,tostring(err))
   end
   if not resumed then
     -- M1 one source spams sell
     q("UPDATE lab_items SET qty=10 WHERE owner=3 AND item='raw_ore'")
     where[3]=EX
     local jobs={} for k=1,16 do jobs[k]={3,'market:sell'} end
     race(jobs)
     local n,qn,t=trades('lab3')
     assert(n==1 and qn==10 and qty(3,'raw_ore')==0 and qty(3,'cash')==t and t>0,'M1 one sale '..n..' '..qn..' '..t)
     print('LAB_MARKET_SPAM_PASS 16 sells, 1 sale of 10 ore for $'..t)
     -- M2 two sessions of lab5 at the counter
     q("UPDATE lab_items SET qty=10 WHERE owner=5 AND item='raw_ore'")
     where[5]=EX where[6]=EX
     jobs={} for k=1,16 do jobs[k]={k%2==0 and 5 or 6,'market:sell'} end
     race(jobs)
     n,qn,t=trades('lab5')
     assert(qn==10 and qty(5,'raw_ore')==0 and qty(5,'cash')==t and n==1,'M2 sold once '..n..' '..qn..' '..t)
     print('LAB_MARKET_DUAL_SELL_PASS 2 sessions x 8 sells, items sold once for $'..t)
     -- M3 lab6 sells at the exchange while its other session refines
     q("UPDATE lab_items SET qty=9 WHERE owner=6 AND item='raw_ore'")
     where[7]=EX where[8]=RF
     race({{7,'market:sell'},{8,'market:refine'}})
     local ore,metal=qty(6,'raw_ore'),qty(6,'refined_metal')
     local so,sm=sold('lab6','raw_ore'),sold('lab6','refined_metal')
     n,qn,t=trades('lab6')
     assert(9==ore+so+3*(metal+sm),'M3 ore conserved '..ore..' '..so..' '..metal..' '..sm)
     assert(qty(6,'cash')==t and ore>=0 and metal>=0,'M3 cash = ledger')
     print(('LAB_MARKET_SELL_REFINE_PASS ore %d sold %d refined %d metal held %d sold %d cash $%d'):format(ore,so,(metal+sm)*3,metal,sm,t))
     -- M4 refine into a full inventory, then one that fits
     q("UPDATE lab_items SET qty=10 WHERE owner=4 AND item='raw_ore'")
     where[4]=RF where[9]=RF full[4]=true
     fire(4,'market:refine')
     assert(qty(4,'raw_ore')==10 and qty(4,'refined_metal')==0 and qty(4,'cash')==0,'M4 refund')
     full[4]=nil
     fire(9,'market:refine')
     assert(qty(4,'raw_ore')==1 and qty(4,'refined_metal')==3,'M4 refine')
     print('LAB_MARKET_REFINE_REFUND_PASS no free slot: 9 ore refunded, then 9 of 10 ore -> 3 metal')
     local ore_price=tonumber(scalar("SELECT price FROM palm6_market_state WHERE commodity='raw_ore'"))
     assert(ore_price and ore_price<95,'depressed price persisted')
     q('CREATE TABLE lab_inv_snapshot AS SELECT owner,item,qty FROM lab_items WHERE owner BETWEEN 3 AND 6')
     q('CREATE TABLE lab_trade_snapshot AS SELECT COUNT(*) n,SUM(total) t FROM palm6_market_trades')
     print('LAB_MARKET_PASS spam, dual-session sell, sell vs refine, refine refund; trades='..tonumber(scalar('SELECT COUNT(*) FROM palm6_market_trades')))
   else
     local diff=tonumber(scalar([[SELECT COUNT(*) FROM lab_inv_snapshot s LEFT JOIN lab_items i
       ON i.owner=s.owner AND i.item=s.item WHERE i.qty IS NULL OR i.qty<>s.qty]]))
     assert(diff==0,'inventory changed across restart: '..diff)
     local before=tonumber(scalar('SELECT COUNT(*) FROM palm6_market_trades'))
     assert(before>0 and before==tonumber(scalar('SELECT n FROM lab_trade_snapshot')),'trade ledger persisted')
     assert(tonumber(scalar('SELECT SUM(total) FROM palm6_market_trades'))==tonumber(scalar('SELECT t FROM lab_trade_snapshot')),'trade totals persisted')
     assert(tonumber(scalar("SELECT price FROM palm6_market_state WHERE commodity='raw_ore'"))<95,'price persisted')
     where[3]=EX where[5]=EX
     fire(3,'market:sell') fire(5,'market:sell')
     assert(tonumber(scalar('SELECT COUNT(*) FROM palm6_market_trades'))==before,'empty sells logged nothing')
     where[4]=EX
     local cash=qty(4,'cash')
     fire(4,'market:sell') fire(4,'market:sell')
     local n,qn,t=trades('lab4')
     -- lab4 holds 1 raw_ore + 3 refined_metal from M4: one sell takes both (2 ledger rows), the second is cooled down
     assert(n==2 and qn==4 and qty(4,'raw_ore')==0 and qty(4,'refined_metal')==0 and qty(4,'cash')==cash+t and t>0,'sale after restart')
     print('LAB_MARKET_RESTART_PASS inventory = snapshot, price + ledger persisted, 1 ore + 3 metal sold once for $'..t)
   end
   end
   for k in pairs(Bridge) do Bridge[k]=saved[k] end
 end
"""
block = block.replace('__DDL__', ','.join('[[' + s + ']]' for s in ddl))
block = block.replace('-- embed market\n', market + '\n')
path.write_text('local startWorker=CreateThread\n' + code.replace(marker, block + marker))
