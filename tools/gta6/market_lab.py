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
ddl = [s.strip() for f in ('sql/0046_market.sql', 'sql/0048_market_refund_review.sql')
       for s in re.sub(r'--[^\n]*', '', Path(f).read_text()).split(';') if s.strip()]
assert len(ddl) == 3, ddl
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
   local slots,cap,onRemove,delay,preRemove={},{},{},{},{}
   local W={} for k,v in pairs(ExtraItems) do W[k]=v.weight or 0 end
   local where={}
   local saved={}
   for k,v in pairs(Bridge) do saved[k]=v end
   local function owner(i) local c=sessions[i] or ('lab'..i) return tonumber(c:sub(4)) end
   local function qty(o,item) return scalar('SELECT qty FROM lab_items WHERE owner=? AND item=?',{o,item}) or 0 end
   Bridge.GetCitizenId=function(i) return sessions[i] or ('lab'..i) end
   Bridge.CountItem=function(i,item) return qty(owner(i),item) end
   local function kinds(o) return tonumber(scalar("SELECT COUNT(*) FROM lab_items WHERE owner=? AND qty>0 AND item NOT IN ('cash','bank')",{o})) end
   local function weight(o) local t=0 for _,r in ipairs(q("SELECT item,qty FROM lab_items WHERE owner=? AND qty>0",{o})) do t=t+(W[r.item] or 0)*r.qty end return t end
   -- onRemove[o]: something lands in o's inventory right after a removal (a concurrent pickup)
   Bridge.RemoveItem=function(i,item,n)
     local o=owner(i)
     if delay[o] then Wait(delay[o]) end   -- a slow removal (delay[o] ms)
     if preRemove[o] then local f=preRemove[o] preRemove[o]=nil f() end   -- the stack changes first
     local ok=change(o,item,-(n or 1))
     if ok and onRemove[o] then local f=onRemove[o] onRemove[o]=nil f() end
     return ok
   end
   -- slots[o]: item kinds o can hold (a new kind needs a free slot; a held stack still grows, as in
   -- ox_inventory AddItem). cap[o]: grams o can carry (ox_inventory checks weight in CanCarryItem,
   -- not in AddItem; modelled here as an AddItem failure to exercise that path too).
   Bridge.AddItem=function(i,item,n)
     local o=owner(i) n=n or 1
     if slots[o] and qty(o,item)==0 and kinds(o)>=slots[o] then return false end
     if cap[o] and weight(o)+(W[item] or 0)*n>cap[o] then return false end
     return change(o,item,n)
   end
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
   for _,o in ipairs({3,4,5,6,11,12,13,15,16,17,18,19,20,21}) do for _,it in ipairs(items) do q("INSERT IGNORE INTO lab_items VALUES (?,?,0)",{o,it}) end end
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
     where[4]=RF where[9]=RF slots[4]=1
     fire(4,'market:refine')
     assert(qty(4,'raw_ore')==10 and qty(4,'refined_metal')==0 and qty(4,'cash')==0,'M4 refund')
     slots[4]=nil
     fire(9,'market:refine')
     assert(qty(4,'raw_ore')==1 and qty(4,'refined_metal')==3,'M4 refine')
     print('LAB_MARKET_REFINE_REFUND_PASS no free slot: 9 ore refunded, then 9 of 10 ore -> 3 metal')
     local function reviews(cid) return tonumber(scalar('SELECT COUNT(*) FROM palm6_market_refund_review WHERE citizenid=?',{cid})) end
     assert(reviews('lab4')==0,'a delivered refund needs no review')
     -- Over-cap sales and the price walk. Oracle: the same walk the exchange documents, applied
     -- sale after sale (sequential). Concurrent sales must not both take the undepressed walk.
     local CAP=Config.MaxUnitsPerSale
     local function cfg(item) for _,c in ipairs(Config.Commodities) do if c.item==item then return c end end end
     local function walk(c,p,n) local fl,imp,t=c.base*c.floorPct,c.base*Config.ImpactPct,0
       for _=1,n do t=t+math.floor(p) p=p-imp if p<fl then p=fl end end return t,p end
     local function rows(cid,item) return q('SELECT qty,total FROM palm6_market_trades WHERE citizenid=? AND commodity=? ORDER BY id',{cid,item}) end
     local function pair(ra,rb,item,n,label)
       local c=cfg(item) local e1,p1=walk(c,c.base,n) local e2=walk(c,p1,n)
       -- up to a few units of recovery (2.5%/min) between the two sales may round up by 1
       assert(ra.total==e1 and rb.total>=e2 and rb.total<=e2+3,
         ('%s concurrent %d+%d vs sequential %d+%d'):format(label,ra.total,rb.total,e1,e2))
       return e1,e2
     end
     -- O1 one source spams sell holding two capped sales' worth
     q("UPDATE lab_items SET qty=? WHERE owner=11 AND item='raw_fish'",{2*CAP})
     where[11]=EX
     jobs={} for k=1,16 do jobs[k]={11,'market:sell'} end
     race(jobs)
     local r=rows('lab11','raw_fish')
     assert(#r==1 and r[1].qty==CAP and qty(11,'raw_fish')==CAP and qty(11,'cash')==r[1].total,'O1 one capped sale, got '..#r)
     print(('LAB_MARKET_OVERCAP_SPAM_PASS 16 sells of %d fish (cap %d): 1 sale of %d for $%d'):format(2*CAP,CAP,CAP,r[1].total))
     -- O2 two sessions of lab12 each sell a capped stack at once
     sessions[14]='lab12'
     q("UPDATE lab_items SET qty=? WHERE owner=12 AND item='raw_meat'",{2*CAP})
     where[12]=EX where[14]=EX
     race({{12,'market:sell'},{14,'market:sell'}})
     r=rows('lab12','raw_meat')
     assert(#r==2 and r[1].qty==CAP and r[2].qty==CAP and qty(12,'raw_meat')==0,'O2 two capped sales')
     local e1,e2=pair(r[1],r[2],'raw_meat',CAP,'O2')
     assert(qty(12,'cash')==r[1].total+r[2].total,'O2 cash = ledger')
     print(('LAB_MARKET_OVERCAP_DUAL_PASS 2 sessions x %d meat: $%d + $%d (sequential oracle $%d + $%d)'):format(CAP,r[1].total,r[2].total,e1,e2))
     -- O3 two characters sell the same commodity at once
     q("UPDATE lab_items SET qty=100 WHERE owner IN (13,15) AND item='animal_pelt'")
     where[13]=EX where[15]=EX
     race({{13,'market:sell'},{15,'market:sell'}})
     local all=q("SELECT citizenid,qty,total FROM palm6_market_trades WHERE commodity='animal_pelt' ORDER BY id")
     assert(#all==2 and all[1].qty==100 and all[2].qty==100,'O3 two sales')
     e1,e2=pair(all[1],all[2],'animal_pelt',100,'O3')
     print(('LAB_MARKET_ALTS_PASS 2 characters x 100 pelt: $%d + $%d (sequential oracle $%d + $%d)'):format(all[1].total,all[2].total,e1,e2))
     -- O4 out-of-order completion: A reserves first, B prices from A and walks deeper, B's removal
     -- returns first. The market must keep B's (deeper) level, in memory and in the DB.
     q("UPDATE lab_items SET qty=5 WHERE owner IN (16,17) AND item='cured_leather'")
     q("UPDATE lab_items SET qty=1 WHERE owner=18 AND item='cured_leather'")
     where[16]=EX where[17]=EX where[18]=EX
     delay[16]=600
     local doneA=false
     startWorker(function() fire(16,'market:sell') doneA=true end)
     Wait(150)
     fire(17,'market:sell')
     assert(not doneA,'O4 setup: B must finish before A')
     for _=1,100 do if doneA then break end Wait(25) end
     assert(doneA,'O4 A finished') delay[16]=nil
     local lc=cfg('cured_leather') local tA,pA=walk(lc,lc.base,5) local tB,pB=walk(lc,pA,5)
     local ra,rb=rows('lab16','cured_leather')[1],rows('lab17','cured_leather')[1]
     assert(ra.total==tA and rb.total>=tB and rb.total<=tB+3,('O4 sales %d+%d vs %d+%d'):format(ra.total,rb.total,tA,tB))
     local dbp=tonumber(scalar("SELECT price FROM palm6_market_state WHERE commodity='cured_leather'"))
     assert(math.abs(dbp-pB)<0.5,   -- B priced from A's level plus <1 s of recovery
       ('O4 stored price %.2f, want B level %.2f (A level %.2f)'):format(dbp,pB,pA))
     fire(18,'market:sell')
     local rp=rows('lab18','cured_leather')[1]
     assert(rp and rp.total>=math.floor(pB) and rp.total<=math.floor(pB)+1,('O4 next sale $%s, want ~%d (A level %d)'):format(rp and rp.total,math.floor(pB),math.floor(pA)))
     print(('LAB_MARKET_OUT_OF_ORDER_PASS B finished first: stored %.2f = B level (A level %.2f), next unit $%d'):format(dbp,pA,rp.total))
     -- O5 restore path: A reserves, B prices from A and reserves deeper, A finishes (and skips its
     -- write because B's reservation is newer), then B sells nothing (its stack was taken by another
     -- session) and restores A's level. Only B's restore write puts A's level in the DB.
     q("UPDATE lab_items SET qty=5 WHERE owner IN (19,20) AND item='fillet'")
     where[19]=EX where[20]=EX
     delay[19]=300 delay[20]=900
     preRemove[20]=function() q("UPDATE lab_items SET qty=0 WHERE owner=20 AND item='fillet'") end
     local fa,fb=false,false
     startWorker(function() fire(19,'market:sell') fa=true end)
     Wait(100)
     startWorker(function() fire(20,'market:sell') fb=true end)
     for _=1,200 do if fa and fb then break end Wait(25) end
     assert(fa and fb,'O5 both finished') delay[19]=nil delay[20]=nil
     local fc=cfg('fillet') local tA5,pA5=walk(fc,fc.base,5)
     local r5=rows('lab19','fillet')
     assert(#r5==1 and r5[1].total==tA5 and #rows('lab20','fillet')==0,'O5 A sold, B sold nothing')
     local dbf=tonumber(scalar("SELECT price FROM palm6_market_state WHERE commodity='fillet'"))
     assert(dbf and math.abs(dbf-pA5)<0.5,('O5 stored price %s, want restored A level %.2f'):format(tostring(dbf),pA5))
     q('CREATE TABLE lab_fillet_snapshot AS SELECT price FROM palm6_market_state WHERE commodity=?',{'fillet'})
     print(('LAB_MARKET_RESTORE_WRITE_PASS B sold nothing and restored A level: stored %.2f (base %d)'):format(dbf,fc.base))
     -- R refund that cannot be delivered is recorded for staff, never silent
     q("UPDATE lab_items SET qty=9 WHERE owner=13 AND item='raw_ore'")
     where[13]=RF slots[13]=1
     onRemove[13]=function() change(13,'raw_fish',1) end   -- something takes the freed slot
     fire(13,'market:refine')
     assert(qty(13,'raw_ore')==0 and qty(13,'refined_metal')==0 and qty(13,'raw_fish')==1,'R slot state')
     local rv=MySQL.single.await("SELECT item,qty FROM palm6_market_refund_review WHERE citizenid='lab13'")
     assert(reviews('lab13')==1 and rv.item=='raw_ore' and rv.qty==9,'R slot review row')
     print('LAB_MARKET_REFUND_SLOT_PASS grant and refund both found no slot: 9 ore recorded for staff review')
     q("UPDATE lab_items SET qty=9 WHERE owner=15 AND item='raw_ore'")
     where[15]=RF cap[15]=2700
     onRemove[15]=function() change(15,'cured_leather',5) end   -- 1750 g lands after the removal
     fire(15,'market:refine')
     assert(qty(15,'raw_ore')==0 and qty(15,'refined_metal')==0 and qty(15,'cured_leather')==5,'R weight state')
     rv=MySQL.single.await("SELECT item,qty FROM palm6_market_refund_review WHERE citizenid='lab15'")
     assert(reviews('lab15')==1 and rv.item=='raw_ore' and rv.qty==9,'R weight review row')
     print('LAB_MARKET_REFUND_WEIGHT_PASS grant and refund both over weight: 9 ore recorded for staff review')
     local ore_price=tonumber(scalar("SELECT price FROM palm6_market_state WHERE commodity='raw_ore'"))
     assert(ore_price and ore_price<95,'depressed price persisted')
     q('CREATE TABLE lab_inv_snapshot AS SELECT owner,item,qty FROM lab_items WHERE owner>=3')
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
     assert(tonumber(scalar('SELECT COUNT(*) FROM palm6_market_refund_review'))==2,'refund review rows persisted')
     where[3]=EX where[5]=EX
     fire(3,'market:sell') fire(5,'market:sell')
     assert(tonumber(scalar('SELECT COUNT(*) FROM palm6_market_trades'))==before,'empty sells logged nothing')
     where[4]=EX
     local cash=qty(4,'cash')
     fire(4,'market:sell') fire(4,'market:sell')
     local n,qn,t=trades('lab4')
     -- lab4 holds 1 raw_ore + 3 refined_metal from M4: one sell takes both (2 ledger rows), the second is cooled down
     assert(n==2 and qn==4 and qty(4,'raw_ore')==0 and qty(4,'refined_metal')==0 and qty(4,'cash')==cash+t and t>0,'sale after restart')
     -- O5 after restart: the restored level is what the market reads back
     local fsnap=tonumber(scalar('SELECT price FROM lab_fillet_snapshot'))
     assert(math.abs(tonumber(scalar("SELECT price FROM palm6_market_state WHERE commodity='fillet'"))-fsnap)<0.001,'O5 restored level persisted')
     q("UPDATE lab_items SET qty=1 WHERE owner=21 AND item='fillet'")
     where[21]=EX fire(21,'market:sell')
     local fr=q("SELECT total FROM palm6_market_trades WHERE citizenid='lab21' AND commodity='fillet'")
     -- recovery is 2.5% of base a minute; a restart takes well under 2 minutes
     assert(#fr==1 and fr[1].total>=math.floor(fsnap) and fr[1].total<=math.floor(fsnap)+9,
       ('O5 first sale after restart $%s, want restored level ~%d (base 170)'):format(fr[1] and fr[1].total,math.floor(fsnap)))
     print(('LAB_MARKET_RESTORE_RESTART_PASS stored %.2f read back after restart, first unit $%d'):format(fsnap,fr[1].total))
     print('LAB_MARKET_RESTART_PASS inventory = snapshot, price + ledger persisted, 1 ore + 3 metal sold once for $'..t)
   end
   end
   for k in pairs(Bridge) do Bridge[k]=saved[k] end
 end
"""
block = block.replace('__DDL__', ','.join('[[' + s + ']]' for s in ddl))
block = block.replace('-- embed market\n', market + '\n')
path.write_text('local startWorker=CreateThread\n' + code.replace(marker, block + marker))
