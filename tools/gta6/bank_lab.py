"""Bank rejection, ambiguous credit and reconciliation test for the courier payout path.
Run from the repo root instead of city.py, with a new output path and fresh lab6 fixtures
(fixture.sql then upgrade-courier.sql). Boot twice on the same database.
First boot requires LAB_BANK_PASS. Second boot requires LAB_BANK_RESTART_PASS.

The bank stand-in writes every applied credit to lab_bank_ledger with the reason the courier
passes (courier-payout:ID), the way staff reconcile against the real bank ledger (README).
Cases, each on its own posting, courier lab3 on source 3:
  F declined: the bank returns false. Claim released, status stays taken, the courier is
    told to retry; /courierretry pays exactly once.
  G thrown: the bank call raises before applying. Claim stays locked (payout_pending=1);
    completes and retries never pay; the abandonment sweep query skips it.
  H non-boolean: the bank returns 1 (not true). Treated as unknown, claim stays locked.
  I applied but unrecorded: the credit lands, then the posting changes under the handler so
    the final UPDATE matches no row. Paid once, claim stays locked; no second payment.
  Reconcile (boot 1): I has a ledger row, so staff mark it complete.
  Restart (boot 2): G and H are still locked and still never pay. G has no ledger row, so
    staff release the claim and the courier's retry pays once. H also has no ledger row but
    stays locked (the README rule: release only with proof, here left as the uncertain case).
Synthetic players. Real courier server code and real MariaDB rows.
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
   local origCredit,origNotify=Bridge.CreditBank,Bridge.Notify
   local notes,calls,mode={},0,'ok'
   Bridge.Notify=function(i,_,msg) notes[#notes+1]={src=i,msg=msg} last=msg end
   q('CREATE TABLE IF NOT EXISTS lab_bank_ledger(id INT AUTO_INCREMENT PRIMARY KEY,owner INT,amount INT,reason VARCHAR(60))')
   q("INSERT IGNORE INTO lab_items VALUES (3,'bank',0)")
   local function bank() return scalar("SELECT qty FROM lab_items WHERE owner=3 AND item='bank'") end
   local function ledger(id) return scalar('SELECT COUNT(*) FROM lab_bank_ledger WHERE reason=?',{'courier-payout:'..id}) end
   local function row(id) return MySQL.single.await('SELECT status,payout_pending,courier_citizenid FROM courier_postings WHERE id=?',{id}) end
   local function apply(i,n,reason)
     assert(change(i,'bank',n))
     q('INSERT INTO lab_bank_ledger(owner,amount,reason) VALUES (?,?,?)',{i,n,reason})
   end
   local hook
   Bridge.CreditBank=function(i,n,reason,expected)
     calls=calls+1
     assert(expected=='lab'..i,'credit without the expected character')
     if mode=='decline' then return false end
     if mode=='throw' then error('bank timeout') end
     if mode=='one' then return 1 end
     apply(i,n,reason)
     if hook then hook() end
     return true
   end
   local function retry(id) cmds.courierretry(3,{tostring(id)}) end
   local function post(label)
     fire(1,'courier:post',{bounty=50,pickup={x=1,y=0,z=0},dropoff={x=0,y=0,z=0},label=label})
     local id=scalar('SELECT MAX(id) FROM courier_postings')
     fire(3,'courier:accept',id)
     assert(row(id).courier_citizenid=='lab3',label..' accepted')
     return id
   end
   local sweep="SELECT id FROM courier_postings WHERE status='taken' AND payout_pending=0 AND accepted_at < (NOW() + INTERVAL 1 MINUTE)"
   local function swept(id)
     for _,r in ipairs(q(sweep)) do if r.id==id then return true end end
     return false
   end
   if not resumed then
     -- F declined
     local f=post('bank-F')
     mode='decline' fire(3,'courier:complete',f)
     local r=row(f)
     assert(calls==1 and r.status=='taken' and r.payout_pending==0 and bank()==0,'declined releases claim')
     assert(notes[#notes].msg:find('Bank declined') and notes[#notes].msg:find('/courierretry '..f),'retry hint')
     mode='ok' retry(f) retry(f) fire(3,'courier:complete',f)
     assert(calls==2 and bank()==50 and row(f).status=='complete' and ledger(f)==1,'retry pays once')
     print('LAB_BANK_DECLINE_PASS')
     -- G thrown
     local g=post('bank-G')
     mode='throw' fire(3,'courier:complete',g)
     r=row(g)
     assert(calls==3 and r.status=='taken' and r.payout_pending==1 and bank()==50,'thrown call locks claim')
     assert(notes[#notes].msg:find('pending review'),'review notice')
     mode='ok' fire(3,'courier:complete',g) retry(g)
     assert(calls==3 and bank()==50 and ledger(g)==0,'locked claim never pays')
     assert(not swept(g),'sweep must skip a locked claim')
     print('LAB_BANK_THROW_PASS')
     -- H non-boolean
     local h=post('bank-H')
     mode='one' fire(3,'courier:complete',h)
     r=row(h)
     assert(calls==4 and r.payout_pending==1 and r.status=='taken' and bank()==50,'non-boolean locks claim')
     mode='ok' retry(h) fire(3,'courier:complete',h)
     assert(calls==4 and ledger(h)==0 and not swept(h),'non-boolean never pays')
     print('LAB_BANK_NONBOOL_PASS')
     -- I applied, then the final UPDATE misses
     local i=post('bank-I')
     hook=function() q("UPDATE courier_postings SET courier_citizenid='lab9' WHERE id=?",{i}) hook=nil end
     fire(3,'courier:complete',i)
     q("UPDATE courier_postings SET courier_citizenid='lab3' WHERE id=?",{i})
     r=row(i)
     assert(calls==5 and bank()==100 and ledger(i)==1 and r.payout_pending==1 and r.status=='taken','paid once, locked')
     retry(i) fire(3,'courier:complete',i)
     assert(calls==5 and bank()==100,'no second payment')
     print('LAB_BANK_UNRECORDED_PASS')
     -- staff reconcile: proof of payment for I only
     for _,id in ipairs({g,h,i}) do
       if ledger(id)==1 then
         assert(update("UPDATE courier_postings SET status='complete',completed_at=NOW(),payout_pending=0 WHERE id=? AND payout_pending=1",{id})==1)
       end
     end
     assert(row(i).status=='complete' and row(g).payout_pending==1 and row(h).payout_pending==1,'reconcile marks only proven')
     print('LAB_BANK_PASS decline, throw, non-boolean, unrecorded; credits='..(calls-3)..' bank='..bank())
   else
     local g=scalar("SELECT id FROM courier_postings WHERE label='bank-G'")
     local h=scalar("SELECT id FROM courier_postings WHERE label='bank-H'")
     assert(row(g).payout_pending==1 and row(h).payout_pending==1 and bank()==100,'locks survive restart')
     for id=g-1,h+1 do fire(3,'courier:complete',id) retry(id) end
     assert(calls==0 and bank()==100,'nothing pays after restart')
     assert(not swept(g) and not swept(h),'sweep skips locked after restart')
     -- staff: G has no ledger row (credit never occurred) -> release; H stays locked
     assert(ledger(g)==0)
     assert(update('UPDATE courier_postings SET payout_pending=0 WHERE id=? AND payout_pending=1',{g})==1)
     retry(g) retry(g)
     assert(calls==1 and bank()==150 and ledger(g)==1 and row(g).status=='complete','released claim pays once')
     assert(row(h).payout_pending==1 and ledger(h)==0,'uncertain stays locked')
     assert(scalar('SELECT COUNT(*) FROM lab_bank_ledger')==3 and tonumber(scalar('SELECT SUM(amount) FROM lab_bank_ledger'))==bank(),'ledger matches balance')
     print('LAB_BANK_RESTART_PASS locked claims held, one released and paid once, ledger=balance')
   end
   Bridge.CreditBank,Bridge.Notify=origCredit,origNotify
 end
"""
path.write_text(code.replace(marker, block + marker))
