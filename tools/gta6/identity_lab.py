"""Identity, reconnect and character-swap test for the courier payout path.
Run from the repo root instead of city.py, with a new output path and fresh lab6 fixtures
(fixture.sql then upgrade-courier.sql). Boot twice on the same database.
First boot requires LAB_IDENTITY_PASS. Second boot requires LAB_IDENTITY_RESTART_PASS
plus the usual city markers.

The real Qbox bridge resolves a player by server source and refuses a credit when the
character on that source is not the expected citizenid. This lab keeps that contract
with a mutable source -> citizenid session table on real MariaDB rows:
  A reconnect: courier drops (source has no character), rejoins on a new source, delivers once
  B source reuse: a different character lands on the courier's old source and cannot deliver
  C character swap: the courier's source switches character before delivery and is refused
  D swap during payout: the character changes while the bank call is in flight; the
    credit is refused, the claim is released, nobody is paid, and the original
    character's /courierretry on a later source pays exactly once
  E replay: repeated completions and retries never pay twice, also after a restart
Synthetic players only. No client, no network events, no real framework.
"""
from pathlib import Path
import runpy
import sys

runpy.run_path(str(Path(__file__).with_name('city.py')), run_name='__main__')
path = Path(sys.argv[1]) / 'server.lua'
code = path.read_text()
marker = " print('P6_OPERATOR_READY')\n"
assert code.count(marker) == 1, 'expected one operator marker'
block = r"""
 do
   mod='courier'
   local sessions={[1]='lab1',[2]='lab2',[3]='lab3'}
   local origCid,origCredit,origNotify=Bridge.GetCitizenId,Bridge.CreditBank,Bridge.Notify
   local notes,calls={},0
   Bridge.GetCitizenId=function(i) return sessions[i] end
   Bridge.Notify=function(i,_,msg) notes[#notes+1]={src=i,cid=sessions[i],msg=msg} last=msg end
   local function owner(cid) return tonumber(cid:sub(4)) end
   local onCall
   Bridge.CreditBank=function(i,n,reason,expected)
     calls=calls+1
     if onCall then onCall(i) end
     local cur=sessions[i]
     if not cur then return false end
     if expected and cur~=expected then return false end
     return change(owner(cur),'bank',n)
   end
   local function bank(cid) return scalar("SELECT qty FROM lab_items WHERE owner=? AND item='bank'",{owner(cid)}) end
   local function row(id) return MySQL.single.await('SELECT status,payout_pending,courier_citizenid FROM courier_postings WHERE id=?',{id}) end
   local function retry(i,id) cmds.courierretry(i,{tostring(id)}) end
   local function post()
     fire(1,'courier:post',{bounty=50,pickup={x=1,y=0,z=0},dropoff={x=0,y=0,z=0},label='identity'})
     return scalar('SELECT MAX(id) FROM courier_postings')
   end
   for _,o in ipairs({3,4,5}) do q("INSERT IGNORE INTO lab_items VALUES (?,'bank',0)",{o}) end
   if not resumed then
     -- A reconnect
     local a=post()
     fire(3,'courier:accept',a)
     assert(row(a).courier_citizenid=='lab3','accept')
     sessions[3]=nil
     fire(3,'courier:complete',a)
     assert(calls==0 and row(a).status=='taken','offline source must not deliver')
     sessions[7]='lab3'
     fire(7,'courier:complete',a)
     assert(row(a).status=='complete' and bank('lab3')==50,'reconnected courier paid once')
     fire(7,'courier:complete',a) retry(7,a)
     assert(bank('lab3')==50 and calls==1,'replay after reconnect')
     print('LAB_IDENTITY_RECONNECT_PASS')
     -- B source reuse
     local b=post()
     fire(7,'courier:accept',b)
     sessions[7]=nil sessions[8]='lab3'
     sessions[7]='lab5'
     local before=#notes
     fire(7,'courier:complete',b) retry(7,b)
     assert(calls==1 and bank('lab5')==0 and row(b).status=='taken' and row(b).payout_pending==0,'reused source')
     assert(notes[#notes].cid=='lab5' and notes[#notes].msg:find('Not your active delivery'),'reused source told no')
     fire(8,'courier:complete',b)
     assert(row(b).status=='complete' and bank('lab3')==100 and calls==2,'courier on new source paid')
     print('LAB_IDENTITY_SOURCE_REUSE_PASS')
     -- C character swap before delivery
     local c=post()
     fire(8,'courier:accept',c)
     sessions[8]='lab4'
     fire(8,'courier:complete',c) retry(8,c)
     assert(calls==2 and bank('lab4')==0 and row(c).status=='taken' and row(c).payout_pending==0,'swapped character')
     sessions[8]='lab3'
     fire(8,'courier:complete',c)
     assert(row(c).status=='complete' and bank('lab3')==150 and calls==3,'swapped back paid once')
     print('LAB_IDENTITY_SWAP_PASS')
     -- D swap while the bank call is in flight
     local d=post()
     fire(8,'courier:accept',d)
     onCall=function(i) sessions[i]='lab4' onCall=nil end
     before=#notes
     fire(8,'courier:complete',d)
     assert(calls==4 and bank('lab3')==150 and bank('lab4')==0,'refused mid-payout credit')
     local r=row(d)
     assert(r.status=='taken' and r.payout_pending==0 and r.courier_citizenid=='lab3','claim released for lab3')
     for k=before+1,#notes do assert(notes[k].cid~='lab4','swapped character got courier notice') end
     fire(8,'courier:complete',d) retry(8,d)
     assert(calls==4,'new character cannot retry')
     sessions[9]='lab3'
     retry(9,d)
     assert(row(d).status=='complete' and bank('lab3')==200 and calls==5,'original character retried once')
     retry(9,d) fire(9,'courier:complete',d)
     assert(calls==5 and bank('lab3')==200,'replay after retry')
     print('LAB_IDENTITY_MIDPAYOUT_PASS')
     -- leave one accepted delivery for the restart check
     local e=post()
     fire(9,'courier:accept',e)
     assert(row(e).status=='taken')
     assert(bank('lab4')==0 and bank('lab5')==0)
     print('LAB_IDENTITY_PASS reconnect, source reuse, swap, mid-payout swap; credits='..calls)
   else
     -- E restart: everything paid stays paid, the open delivery pays once on a new source
     local paid=scalar("SELECT COUNT(*) FROM courier_postings WHERE label='identity' AND status='complete'")
     local e=scalar("SELECT MAX(id) FROM courier_postings WHERE label='identity'")
     assert(paid==4 and row(e).status=='taken' and row(e).courier_citizenid=='lab3','persisted states')
     assert(bank('lab3')==200,'persisted balance')
     sessions[11]='lab4'
     fire(11,'courier:complete',e) retry(11,e)
     assert(calls==0,'other character after restart')
     sessions[12]='lab3'
     for id=e-4,e do fire(12,'courier:complete',id) retry(12,id) end
     assert(calls==1 and bank('lab3')==250 and row(e).status=='complete','only the open delivery pays')
     assert(bank('lab4')==0 and bank('lab5')==0)
     print('LAB_IDENTITY_RESTART_PASS restart replay of 5 deliveries, one credit')
   end
   Bridge.GetCitizenId,Bridge.CreditBank,Bridge.Notify=origCid,origCredit,origNotify
 end
"""
path.write_text(code.replace(marker, block + marker))
