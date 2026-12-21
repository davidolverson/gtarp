"""Run from repo root instead of city.py with a new output path and fresh lab6 fixtures.
On second boot require LAB_RACE_PASS, LAB_COURIER_RESTART_PASS and LAB_MDT_INVENTORY_PASS.
Uses the real VI:MP scheduler, courier handler and MariaDB with synthetic player 2.
"""
from pathlib import Path
import runpy
import sys

runpy.run_path(str(Path(__file__).with_name('city.py')),run_name='__main__')
path=Path(sys.argv[1])/'server.lua'
code=path.read_text()
marker="   fire(2,'courier:complete',1) fire(2,'courier:complete',1)"
assert code.count(marker)==1, 'expected one retry path'
race="""   local ready,finished,calls,err=0,0,0,nil
   local credit=Bridge.CreditBank
   Bridge.CreditBank=function(...)
     calls=calls+1
     Wait(300)
     return credit(...)
   end
   local n=16
   for i=1,n do
     startWorker(function()
       ready=ready+1
       while ready<n do Wait(10) end
       local ok,reason=pcall(fire,2,'courier:complete',1)
       if not ok then err=reason end
       finished=finished+1
     end)
   end
   for i=1,400 do
     if finished==n then break end
     Wait(25)
   end
   assert(finished==n,'workers timed out')
   assert(not err,tostring(err))
   fire(2,'courier:complete',1)
   assert(calls==1,'expected exactly one bank call')
   assert(scalar('SELECT payout_pending FROM courier_postings WHERE id=1')==0)
   assert(scalar("SELECT qty FROM lab_items WHERE owner=2 AND item='bank'")==100)
   Bridge.CreditBank=credit
   print('LAB_RACE_PASS 16 workers plus replay, one credit')"""
path.write_text('local startWorker=CreateThread\n'+code.replace(marker,race))
