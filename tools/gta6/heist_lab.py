"""Cops & Robbers loop through the real palm6_robbery, palm6_mdt and palm6_evidence server code.
Run from the repo root instead of city.py, with a new output path and fresh lab6 fixtures
(fixture.sql then upgrade-courier.sql). Boot twice on the same database.
Boot 1 requires LAB_HEIST_PASS. Boot 2 requires LAB_HEIST_RESTART_PASS and LAB_HEIST_RECONCILE_PASS.

Loop: robbery start -> durable incident + evidence case + dispatch to on-duty officers ->
pursuit (officers on duty, the hold running) -> escape (payout claimed) OR arrest (an MDT booking
claims the incident first) -> evidence (dispatch, suspect link, arrest) -> payout and reconciliation.

Real code: palm6_robbery (config + server), palm6_mdt (embedded by city.py, /book), palm6_evidence
(config + server, frozen exports). Tables come from the real migrations 0012/0018 (evidence) and
0049 (robbery incidents); MDT tables come from the lab fixture. MariaDB + oxmysql + VI:MP threads.
Fixture / stand-in: sessions and duty (source -> citizenid table, an on-duty set), positions,
weapons, the cash store (lab_items rows), the dispatch blip (a recorded recipient list), the
ATM list (lab sites 4-15 added), hold_seconds 1 instead of 6. No client, no pursuit physics.
  H1 escape: full loop, dispatch reaches on-duty officers only, payout claimed once
  H2 two robbers claim one ATM while the framework yields -> one incident, one payout
  H3 an officer books the robber during the hold -> no payout, arrest + suspect in the case
  H4 two officers book the same robber at once -> one arrest credit (bookings: see gaps)
  H5 payout and arrest race -> exactly one outcome, cash consistent with it
  H6 duty revoked mid-pursuit: before booking (gate) and during booking (recheck) -> nothing filed,
     later dispatches skip revoked officers, the robber can still escape
  H7 robber disconnects mid-robbery -> no payout (old or new source), spot stays cooled, police can
     still arrest
  H8 robber disconnects during the booking -> arrest still lands, no payout
  H9 cash credit fails (false) / throws -> payout_failed / payout_unknown, reward recorded for staff
  Restart: in-flight robbery expires unpaid and can still be arrested; cooldown survives; evidence
     cases, suspects and entries survive; a new robbery after restart pays; every robber's cash
     equals the sum of their paid incidents.
"""
from pathlib import Path
import re
import runpy
import sys

runpy.run_path(str(Path(__file__).with_name('city.py')), run_name='__main__')
R = Path('resources/[custom]')
def mod(name):
    return (R / name / 'shared/config.lua').read_text() + '\n' + (R / name / 'server/main.lua').read_text()
def stmts(*files):
    return [s.strip() for f in files for s in re.sub(r'--[^\n]*', '', Path(f).read_text()).split(';') if s.strip()]
ddl = stmts('sql/0012_evidence.sql', 'sql/0018_evidence_v2.sql', 'sql/0049_robbery_incidents.sql')
# The citylab fixture has one-column stubs for the MDT warrant and booking tables; /book needs
# the real ones (sql/0023_warrants.sql + the sealed_at column from sql/0026_legal.sql).
mdt_ddl = stmts('sql/0023_warrants.sql') + [s for s in stmts('sql/0026_legal.sql') if 'palm6_mdt_bookings' in s]
path = Path(sys.argv[1]) / 'server.lua'
code = path.read_text()
marker = " print('P6_OPERATOR_READY')\n"
assert code.count(marker) == 1, 'expected one operator marker'
block = r"""
 do
   local vector3=vector3 or function(x,y,z) return {x=x,y=y,z=z} end
   local DDL={__DDL__}
   for _,s in ipairs(DDL) do q(s) end
   for _,t in ipairs({'palm6_mdt_warrants','palm6_mdt_bookings'}) do
     if tonumber(scalar("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='lab6' AND table_name=? AND column_name='citizenid'",{t}))==0 then
       q('DROP TABLE '..t)   -- fixture stub, replaced by the real migration below
     end
   end
   for _,s in ipairs({__MDTDDL__}) do q(s) end
   local dropped={}
   local function AddEventHandler(k,f) if k=='onResourceStart' then hooks[mod]=f elseif k=='playerDropped' then dropped[mod]=f end end
   local function GetResourceState() return 'missing' end
   local function TriggerEvent() end
   local robbers={21,22,23,24,25,26,27,28,29,30,31,32,33}
   local officers={41,42,43,44,45,46,47,48}
   local sess={} for _,i in ipairs(robbers) do sess[i]='lab'..i end for _,i in ipairs(officers) do sess[i]='lab'..i end
   local duty={} for _,i in ipairs(officers) do duty[i]=true end
   local where,alerts,cashFail={}, {}, {}
   local slowCoords,onName=false,nil
   local function owner(i) local c=sess[i] return c and tonumber(c:sub(4)) end
   local function qty(o,item) return tonumber(scalar('SELECT qty FROM lab_items WHERE owner=? AND item=?',{o,item})) or 0 end
   Bridge.GetCitizenId=function(i) return sess[i] end
   Bridge.IsOnDutyPolice=function(i) return duty[i]==true end
   Bridge.CountOnDutyPolice=function() local n=0 for _,on in pairs(duty) do if on then n=n+1 end end return n end
   Bridge.IsArmed=function() return true end
   -- slowCoords: the coordinate read waits, as a framework call on another engine may
   Bridge.GetCoords=function(i) if slowCoords then Wait(40) end return where[i] end
   Bridge.Distance=function(a,b) return math.sqrt((a.x-b.x)^2+(a.y-b.y)^2+(a.z-b.z)^2) end
   Bridge.AlertPolice=function(_,label)
     local to={} for s,on in pairs(duty) do if on then to[#to+1]=s end end table.sort(to)
     alerts[#alerts+1]={label=label,to=to}
   end
   Bridge.AddCash=function(i,n)
     local o=owner(i)
     if cashFail[o]=='throw' then error('cash store unavailable') end
     if cashFail[o]==false then return false end
     return change(o,'cash',n)
   end
   -- onName: something happens while MDT looks the citizen up (a DB wait on a real server)
   Bridge.GetCitizenName=function(cid) Wait(20) if onName then local f=onName onName=nil f() end return 'Citizen '..cid end
   Bridge.GetSourceByCitizenId=function(cid) for s,c in pairs(sess) do if c==cid then return s end end end
   Bridge.ResourceStarted=function(n) return n=='palm6_robbery' or n=='palm6_evidence' end
   Bridge.RegisterStash=function() end
   Bridge.NowMs=function() return os.time()*1000 end
   for _,o in ipairs(robbers) do q("INSERT IGNORE INTO lab_items VALUES (?,'cash',0)",{o}) end
   for _,o in ipairs(officers) do q("INSERT IGNORE INTO lab_items VALUES (?,'mdt_tablet',1)",{o}) end
   mod='evidence'
   do local Config
-- embed evidence
   mod='evidence'
   hooks.evidence('evidence')
   end
   mod='robbery'
   do local Config
-- embed robbery
   Config.ATMs.hold_seconds=1   -- lab: 1 s hold instead of 6
   for k=4,15 do Config.ATMs.locations[k]={label='LAB ATM '..k,coords=vector3(1000*k,0,0)} end
   mod='robbery'
   hooks.robbery('robbery')
   end
   local SITE=function(k) return {x=1000*k,y=0,z=0} end
   local function inc(cid) return q('SELECT * FROM palm6_robbery_incidents WHERE citizenid=? ORDER BY id',{cid}) end
   local function one(cid) local r=inc(cid) assert(#r==1,cid..' incidents '..#r) return r[1] end
   local function bookings(cid) return tonumber(scalar('SELECT COUNT(*) FROM palm6_mdt_bookings WHERE citizenid=?',{cid})) end
   local function entries(caseId,kind) return tonumber(scalar('SELECT COUNT(*) FROM palm6_evidence WHERE case_id=? AND kind=?',{caseId,kind})) end
   local function linked(caseId,cid) return tonumber(scalar('SELECT COUNT(*) FROM palm6_evidence_suspects WHERE case_id=? AND citizenid=?',{caseId,cid})) end
   local function start(i,k) where[i]=SITE(k) fire(i,'robbery:start',k) end
   local function complete(i,k) fire(i,'robbery:complete',k) end
   local function book(off,cid) cmds.book(off,{cid,'0','armed','robbery','at','ATM'}) end
   local function drop(i) local s=source source=i dropped.robbery() dropped.evidence() source=s sess[i]=nil end
   local function race(fns)
     local n,ready,done,err=#fns,0,0,nil
     for _,f in ipairs(fns) do
       startWorker(function()
         ready=ready+1
         while ready<n do Wait(5) end
         local ok,e=pcall(f) if not ok then err=e end
         done=done+1
       end)
     end
     for _=1,400 do if done==n then break end Wait(25) end
     assert(done==n,'workers timed out') assert(not err,tostring(err))
   end
   local function hold() Wait(1150) end
   if not resumed then
     -- H1 full loop, escape
     duty[48]=false
     start(21,4)
     local h=one('lab21')
     assert(h.status=='active' and h.case_id,'H1 incident active with a case')
     assert(#alerts==1 and #alerts[1].to==7 and not table.concat(alerts[1].to,','):find('48'),'H1 dispatch to on-duty only')
     assert(entries(h.case_id,'dispatch')==1 and linked(h.case_id,'lab21')==0,'H1 dispatch entry, robber not yet identified')
     hold() complete(21,4)
     h=one('lab21')
     assert(h.status=='paid' and h.reward>0 and qty(21,'cash')==h.reward,'H1 paid once')
     complete(21,4) assert(qty(21,'cash')==h.reward,'H1 replayed complete pays nothing')
     duty[48]=true
     print(('LAB_HEIST_ESCAPE_PASS start -> case #%d + dispatch to %d on-duty (off-duty skipped) -> hold -> escape $%d, replay pays 0'):format(h.case_id,#alerts[1].to,h.reward))
     -- H2 two robbers, one ATM, framework yields during the proximity read
     slowCoords=true
     race({function() start(22,5) end,function() start(23,5) end})
     slowCoords=false
     local n5=tonumber(scalar('SELECT COUNT(*) FROM palm6_robbery_incidents WHERE site=5'))
     assert(n5==1,'H2 one incident at the ATM, got '..n5)
     hold() complete(22,5) complete(23,5)
     local paid5=q("SELECT citizenid,reward FROM palm6_robbery_incidents WHERE site=5 AND status='paid'")
     assert(#paid5==1 and qty(22,'cash')+qty(23,'cash')==paid5[1].reward,'H2 one payout')
     print('LAB_HEIST_DUAL_CLAIM_PASS 2 robbers raced one ATM: 1 incident, 1 payout ($'..paid5[1].reward..' to '..paid5[1].citizenid..')')
     -- H3 an officer books the robber during the hold
     start(24,6)
     book(41,'lab24')
     hold() complete(24,6)
     h=one('lab24')
     local bk=tonumber(scalar("SELECT id FROM palm6_mdt_bookings WHERE citizenid='lab24'"))
     assert(h.status=='arrested' and h.resolved_by=='lab41' and tonumber(h.booking_id)==bk and qty(24,'cash')==0,'H3 arrested, no payout')
     assert(linked(h.case_id,'lab24')==1 and entries(h.case_id,'arrest')==1 and entries(h.case_id,'dispatch')==1,'H3 evidence')
     print(('LAB_HEIST_ARREST_PASS booked during the hold: incident arrested by lab41 (booking #%d), payout refused, case #%d has dispatch + arrest + suspect'):format(bk,h.case_id))
     -- H4 two officers book the same robber at once
     start(25,7)
     race({function() book(42,'lab25') end,function() book(43,'lab25') end})
     hold() complete(25,7)
     h=one('lab25')
     assert(h.status=='arrested' and (h.resolved_by=='lab42' or h.resolved_by=='lab43') and qty(25,'cash')==0,'H4 one arrest')
     assert(entries(h.case_id,'arrest')==1 and linked(h.case_id,'lab25')==1,'H4 one arrest credit in evidence')
     local b25=bookings('lab25')
     print(('LAB_HEIST_DUAL_ARREST_PASS 2 officers booked lab25 at once: 1 arrest credit (%s), 1 evidence arrest entry; booking rows %d'):format(h.resolved_by,b25))
     -- H5 payout and arrest race for the same incident
     start(26,8) hold()
     race({function() complete(26,8) end,function() book(44,'lab26') end})
     h=one('lab26')
     if h.status=='paid' then
       assert(qty(26,'cash')==h.reward and entries(h.case_id,'arrest')==0,'H5 paid: cash, no arrest credit')
     else
       assert(h.status=='arrested' and qty(26,'cash')==0 and entries(h.case_id,'arrest')==1,'H5 arrested: no cash')
     end
     print('LAB_HEIST_PAYOUT_ARREST_RACE_PASS payout vs booking raced: exactly one outcome ('..h.status..'), cash $'..qty(26,'cash'))
     -- H6 duty revoked mid-pursuit
     start(27,9)
     assert(table.concat(alerts[#alerts].to,','):find('45') and table.concat(alerts[#alerts].to,','):find('46'),'H6 45/46 dispatched')
     duty[45]=false
     book(45,'lab27')
     assert(bookings('lab27')==0 and one('lab27').status=='active','H6 revoked officer refused at the gate')
     onName=function() duty[46]=false end
     book(46,'lab27')
     assert(bookings('lab27')==0 and one('lab27').status=='active','H6 revoked during the booking: nothing filed')
     hold() complete(27,9)
     h=one('lab27')
     assert(h.status=='paid' and qty(27,'cash')==h.reward,'H6 robber escaped')
     start(28,10)
     local to=table.concat(alerts[#alerts].to,',')
     assert(not to:find('45') and not to:find('46'),'H6 later dispatch skips revoked officers')
     print('LAB_HEIST_REVOKE_PASS duty revoked before (gate) and during (recheck) a booking: nothing filed, robber escaped $'..h.reward..', next dispatch to '..to)
     -- H7 disconnect mid-robbery (lab28 started at site 10 above)
     drop(28)
     assert(one('lab28').status=='abandoned','H7 abandoned')
     sess[38]='lab28' where[38]=SITE(10)
     hold() complete(38,10) complete(28,10)
     assert(qty(28,'cash')==0,'H7 no payout after disconnect')
     fire(38,'robbery:start',10)
     assert(#inc('lab28')==1,'H7 spot stays cooled after rejoin')
     book(47,'lab28')
     h=one('lab28')
     assert(h.status=='arrested' and linked(h.case_id,'lab28')==1,'H7 police can still arrest')
     print('LAB_HEIST_DISCONNECT_PASS robber dropped mid-hold: abandoned, no payout on old or new source, ATM stays cooled, later booking arrests')
     -- H8 robber disconnects while the booking is in progress
     start(29,11)
     onName=function() drop(29) end
     book(48,'lab29')
     h=one('lab29')
     assert(h.status=='arrested' and h.resolved_by=='lab48' and bookings('lab29')==1 and qty(29,'cash')==0,'H8 arrest lands after a drop')
     print('LAB_HEIST_DROP_ARREST_PASS robber dropped during the booking: arrest still lands, no payout')
     -- H9 cash credit fails / throws
     cashFail[30]=false start(30,12)
     cashFail[31]='throw' start(31,13)
     hold() complete(30,12) complete(31,13)
     local a,b=one('lab30'),one('lab31')
     assert(a.status=='payout_failed' and a.reward>0 and qty(30,'cash')==0,'H9 payout_failed')
     assert(b.status=='payout_unknown' and b.reward>0 and qty(31,'cash')==0,'H9 payout_unknown')
     print(('LAB_HEIST_PAYOUT_FAIL_PASS credit false -> payout_failed $%d, credit throws -> payout_unknown $%d, both kept for staff'):format(a.reward,b.reward))
     -- in flight at restart
     start(32,14)
     assert(one('lab32').status=='active','in flight')
     local c1=one('lab21').case_id
     q('CREATE TABLE lab_heist_snapshot AS SELECT case_id,kind,COUNT(*) n FROM palm6_evidence WHERE case_id IS NOT NULL GROUP BY case_id,kind')
     q('CREATE TABLE lab_heist_suspects AS SELECT case_id,citizenid FROM palm6_evidence_suspects')
     print('LAB_HEIST_PASS 9 cases; incidents '..scalar('SELECT COUNT(*) FROM palm6_robbery_incidents')..', cases '..scalar('SELECT COUNT(*) FROM palm6_evidence_cases')..', 1 in flight')
   else
     local h=one('lab32')
     assert(h.status=='expired' and qty(32,'cash')==0,'restart: in-flight robbery expired unpaid')
     hold() where[32]=SITE(14) complete(32,14)
     assert(qty(32,'cash')==0,'restart: no payout for the expired robbery')
     start(21,4)
     assert(#inc('lab21')==1,'restart: ATM 4 still cooled')
     book(41,'lab32')
     h=one('lab32')
     assert(h.status=='arrested' and linked(h.case_id,'lab32')==1,'restart: expired incident can be arrested')
     local diff=tonumber(scalar([[SELECT COUNT(*) FROM lab_heist_snapshot s LEFT JOIN
       (SELECT case_id,kind,COUNT(*) n FROM palm6_evidence WHERE case_id IS NOT NULL GROUP BY case_id,kind) e
       ON e.case_id=s.case_id AND e.kind=s.kind WHERE e.n IS NULL OR e.n<>s.n]]))
     assert(diff==0,'restart: evidence entries changed '..diff)
     local miss=tonumber(scalar([[SELECT COUNT(*) FROM lab_heist_suspects s LEFT JOIN palm6_evidence_suspects e
       ON e.case_id=s.case_id AND e.citizenid<=>s.citizenid WHERE e.id IS NULL]]))
     assert(miss==0,'restart: suspects lost '..miss)
     start(33,15) hold() complete(33,15)
     h=one('lab33')
     assert(h.status=='paid' and qty(33,'cash')==h.reward,'restart: new robbery pays')
     print('LAB_HEIST_RESTART_PASS in-flight robbery expired unpaid then arrested, ATM cooldown survived, evidence entries + suspects intact, new robbery paid $'..h.reward)
     local bad=0
     for _,o in ipairs({21,22,23,24,25,26,27,28,29,30,31,32,33}) do
       local paid=tonumber(scalar("SELECT COALESCE(SUM(reward),0) FROM palm6_robbery_incidents WHERE citizenid=? AND status='paid'",{'lab'..o}))
       if qty(o,'cash')~=paid then bad=bad+1 print('reconcile mismatch lab'..o..' cash '..qty(o,'cash')..' paid '..paid) end
     end
     assert(bad==0,'reconcile')
     local rv=q("SELECT citizenid,status,reward FROM palm6_robbery_incidents WHERE status IN ('payout_failed','payout_unknown') ORDER BY id")
     assert(#rv==2,'review rows')
     local paidSum=scalar("SELECT SUM(reward) FROM palm6_robbery_incidents WHERE status='paid'")
     print(('LAB_HEIST_RECONCILE_PASS 13 robbers: cash = paid incidents ($%s total); staff review: %s %s $%d, %s %s $%d'):format(
       tostring(paidSum),rv[1].citizenid,rv[1].status,rv[1].reward,rv[2].citizenid,rv[2].status,rv[2].reward))
   end
 end
"""
block = block.replace('__DDL__', ','.join('[[' + s + ']]' for s in ddl))
block = block.replace('__MDTDDL__', ','.join('[[' + s + ']]' for s in mdt_ddl))
block = block.replace('-- embed evidence\n', mod('palm6_evidence') + '\n')
block = block.replace('-- embed robbery\n', mod('palm6_robbery') + '\n')
path.write_text("local startWorker=CreateThread\n" + code.replace(marker, block + marker))
