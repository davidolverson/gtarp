"""Two-boot disposable lab6 test. Run instead of city.py with a fresh output path."""
from pathlib import Path
import runpy
import sys

runpy.run_path(str(Path(__file__).with_name('payout_race.py')),run_name='__main__')
path=Path(sys.argv[1])/'server.lua'
code=path.read_text()
marker=" print('P6_OPERATOR_READY')"
assert code.count(marker)==1
race=""" if resumed then
   local ready,finished,err=0,0,nil
   local n=12
   local function cash() return scalar("SELECT qty FROM lab_items WHERE owner=1 AND item='cash'") end
   assert(vault()==500 and cash()==500)
   for i=1,n do
     startWorker(function()
       ready=ready+1
       while ready<n do Wait(10) end
       local ok,reason=pcall(fire,1,'gangs:withdraw',100)
       if not ok then err=reason end
       finished=finished+1
     end)
   end
   for i=1,400 do
     if finished==n then break end
     Wait(25)
   end
   assert(finished==n,'vault workers timed out')
   assert(not err,tostring(err))
   assert(vault()==0 and cash()==1000,'wallet/vault mismatch')
   assert(scalar("SELECT COUNT(*) FROM palm6_gang_vault_log WHERE action='withdraw' AND amount=100")==5,'withdraw count')
   assert(tonumber(scalar("SELECT SUM(IF(action='deposit',amount,-amount)) FROM palm6_gang_vault_log"))==0,'ledger mismatch')
   local logs=q("SELECT balance_after FROM palm6_gang_vault_log WHERE action='withdraw' AND amount=100 ORDER BY balance_after")
   for i=1,5 do assert(tonumber(logs[i].balance_after)==(i-1)*100,'wrong post-debit balance') end
   print('LAB_VAULT_PASS 12 attempts, 5 withdrawals, wallet 1000, vault 0')
   fire(1,'gangs:deposit',500)
   assert(vault()==500 and cash()==500)
 end
"""
path.write_text(code.replace(marker,race+marker))
