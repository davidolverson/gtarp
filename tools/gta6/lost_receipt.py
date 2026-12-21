"""Generate a fresh disposable lab6 resource. Boot twice on the same database."""
from pathlib import Path
import runpy
import sys

runpy.run_path(str(Path(__file__).with_name("vault_race.py")), run_name="__main__")
path = Path(sys.argv[1]) / "server.lua"
code = path.read_text()
marker = " print('P6_OPERATOR_READY')"
assert code.count(marker) == 1
test = """ do
   local credit, attempts = Bridge.CreditBank, 0
   Bridge.CreditBank = function(...)
     attempts=attempts+1
     assert(credit(...))
     error('simulated loss of receipt after committed bank credit')
   end
   if not resumed then
     q("INSERT INTO lab_items VALUES (3,'bank',0)")
     fire(1,'courier:post',{bounty=125,pickup={x=1,y=0,z=0},dropoff={x=0,y=0,z=0}})
     fire(3,'courier:accept',2)
     fire(3,'courier:complete',2)
   end
   fire(3,'courier:complete',2)
   cmds.courierretry(3,{'2'})
   Bridge.CreditBank=credit
   assert(attempts==(resumed and 0 or 1),'duplicate credit attempted')
   assert(scalar("SELECT qty FROM lab_items WHERE owner=3 AND item='bank'")==125)
   assert(scalar("SELECT COUNT(*) FROM courier_postings WHERE id=2 AND payout_pending=1 AND status='taken'")==1)
   print(resumed and 'LAB_LOST_RECEIPT_RESTART_PASS' or 'LAB_LOST_RECEIPT_PASS')
 end
"""
path.write_text(code.replace(marker, test + marker))
