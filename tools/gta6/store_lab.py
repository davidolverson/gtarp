"""Palm6 store delivery contract through the real palm6_store server code.
Run from the repo root instead of city.py, with a new output path and fresh lab6 fixtures
(fixture.sql then upgrade-courier.sql). Boot twice on the same database.
Boot 1 requires LAB_STORE_PASS. Boot 2 requires LAB_STORE_RESTART_PASS and LAB_STORE_RECONCILE_PASS.

Real: palm6_store config + server (unmodified); the web's palm6_store_deliveries DDL verbatim
(tools/gta6/vendor/palm6-web-0007_store.sql, palm6-web @28a7fbe) and sql/0050_store_entitlements.sql;
MariaDB + oxmysql transactions, VI:MP threads.
Fixture / stand-in: the web side (rows inserted here the way the web store will: INSERT IGNORE,
then only refund_requested/refund_reason/refund_requested_at), player sessions and their Discord ids.
No client, no real Discord identifier, no payment provider (checkout stays off).
  S1 delivery to an offline account, unlock visible when the player is online; replayed sweep = no-op
  S2 webhook replay: the same purchase_id inserted twice -> one row, one entitlement
  S3 8 concurrent sweeps over 10 pending rows -> 10 entitlements, each row claimed once
  S4 rejected rows: qty 2, unknown sku, non-discord account -> failed with a staff-safe error, nothing
     granted; a refund of a failed row with nothing granted -> cancelled
  S5 platform 'fivem' row -> never read
  S6 refund before delivery -> cancelled, never entitled
  S7 refund lands after the sweep read the row but before its claim -> cancelled, never entitled
  S8 refund lands right after delivery -> next sweep revokes
  S9 two purchases of one SKU, refund one -> account keeps the SKU; refund both -> it does not
  S10 dispute won -> new purchase_id -> entitled again; the revoked row is never un-revoked
  S11 an ordinary sweep (no restart) recovers rows idle in 'delivering' past StuckMinutes: no
      entitlement -> requeued and delivered once; entitlement -> review; a fresh claim is left alone
  S13 slow worker (PALM6 WEB condition): worker 1 claims, its row is requeued, worker 2 claims and
      delivers, then worker 1 finishes -> 1 entitlement, 1 toast, worker 2's write kept; variant:
      requeued then refunded and cancelled before worker 1 finishes -> never granted
  S12 the claim is taken over between claim and grant: the grant transaction commits but matches
      nothing -> no entitlement, no "Unlocked" toast; later recovered and delivered once, with a toast
  Restart: a delivery left mid-claim (status 'delivering', no entitlement: the state a crash
     between claim and transaction leaves) is requeued and delivered once; a 'delivering' row
     that already has an entitlement goes to review and is never granted again; every status
     and entitlement persisted; reconciliation of rows vs entitlements.
"""
from pathlib import Path
import re
import runpy
import sys

runpy.run_path(str(Path(__file__).with_name('city.py')), run_name='__main__')
R = Path('resources/[custom]/palm6_store')
store = (R / 'shared/config.lua').read_text() + '\n' + (R / 'server/main.lua').read_text()
def stmts(f):
    return [s.strip() for s in re.sub(r'--[^\n]*', '', Path(f).read_text()).split(';') if s.strip()]
web = [s for s in stmts('tools/gta6/vendor/palm6-web-0007_store.sql') if '`palm6_store_deliveries`' in s]
ddl = web + stmts('sql/0050_store_entitlements.sql')
assert len(ddl) == 2, ddl
path = Path(sys.argv[1]) / 'server.lua'
code = path.read_text()
marker = " print('P6_OPERATOR_READY')\n"
assert code.count(marker) == 1, 'expected one operator marker'
block = r"""
 do
   for _,s in ipairs({__DDL__}) do q(s) end
   local acct={[61]='100000000000000061',[62]='100000000000000062',[63]='100000000000000063'}
   local notes,onNotify,onLookup={},nil,nil
   Bridge.GetAccounts=function(i) return acct[i] and {{type='discord',id=acct[i]}} or {} end
   -- onLookup: runs when delivery looks the buyer up, i.e. after the claim and before the grant
   Bridge.SourceForAccount=function(t,id)
     if onLookup then local f=onLookup onLookup=nil f() end
     for s,a in pairs(acct) do if t=='discord' and a==id then return s end end
   end
   Bridge.OnPlayerLoaded=function() end
   Bridge.Notify=function(i,_,msg) notes[#notes+1]={i,msg} if onNotify then local f=onNotify onNotify=nil f() end end
   mod='store'
   do local Config
-- embed store
   mod='store'
   hooks.store('store')
   end
   local sweep=api.storeSweep
   local has=api.storeHasEntitlement
   local A,B,C='100000000000000061','100000000000000062','100000000000000063'
   local function ins(pid,account,sku,o)
     o=o or {}
     -- as the web store writes it: every NOT NULL column, times UTC
     return update([[INSERT IGNORE INTO palm6_store_deliveries (purchase_id,order_id,platform,account_type,account_id,sku,qty,created_at,updated_at)
       VALUES (?,?,?,?,?,?,?,UTC_TIMESTAMP(),UTC_TIMESTAMP())]],{pid,pid:match('^[^:]+'),o.platform or 'vimp',o.atype or 'discord',account,sku,o.qty or 1})
   end
   local function refund(pid) update("UPDATE palm6_store_deliveries SET refund_requested=1,refund_reason='lab',refund_requested_at=UTC_TIMESTAMP() WHERE purchase_id=?",{pid}) end
   local function row(pid) return MySQL.single.await('SELECT * FROM palm6_store_deliveries WHERE purchase_id=?',{pid}) end
   local function ent(pid,active) return tonumber(scalar('SELECT COUNT(*) FROM palm6_store_entitlements WHERE purchase_id=?'..(active and ' AND revoked_at IS NULL' or ''),{pid})) end
   local function race(n)
     local ready,done,err=0,0,nil
     for _=1,n do startWorker(function()
       ready=ready+1 while ready<n do Wait(5) end
       local ok,e=pcall(sweep) if not ok then err=e end done=done+1 end) end
     for _=1,400 do if done==n then break end Wait(25) end
     assert(done==n,'sweeps timed out') assert(not err,tostring(err))
   end
   if not resumed then
     -- S1 offline account, then online
     local saved=acct[61] acct[61]=nil
     ins('o1:founder-supporter',A,'founder-supporter')
     sweep()
     local r=row('o1:founder-supporter')
     assert(r.status=='delivered' and r.attempts==1 and r.delivered_to=='discord:'..A and r.delivered_at and ent('o1:founder-supporter',true)==1,'S1 delivered offline')
     acct[61]=saved
     assert(has(61,'founder-supporter') and not has(61,'vehicle-cosmetic-pass') and not has(62,'founder-supporter'),'S1 unlock is account-level')
     sweep() assert(row('o1:founder-supporter').attempts==1 and ent('o1:founder-supporter')==1,'S1 replayed sweep is a no-op')
     print('LAB_STORE_DELIVER_PASS offline account delivered once (attempts 1), unlock visible online on that account only, replay no-op')
     -- S2 webhook replay
     local a=ins('o2:business-starter-pack',B,'business-starter-pack') local b=ins('o2:business-starter-pack',B,'business-starter-pack')
     sweep()
     assert(a==1 and b==0 and tonumber(scalar("SELECT COUNT(*) FROM palm6_store_deliveries WHERE purchase_id='o2:business-starter-pack'"))==1 and ent('o2:business-starter-pack')==1,'S2 one row one entitlement')
     print('LAB_STORE_REPLAY_PASS same purchase_id inserted twice: 1 row, 1 entitlement')
     -- S3 concurrent sweeps
     for k=1,10 do ins(('o3-%d:vehicle-cosmetic-pass'):format(k),C,'vehicle-cosmetic-pass') end
     race(8)
     local n3=tonumber(scalar("SELECT COUNT(*) FROM palm6_store_entitlements WHERE purchase_id LIKE 'o3-%'"))
     local d3=tonumber(scalar("SELECT COUNT(*) FROM palm6_store_deliveries WHERE purchase_id LIKE 'o3-%' AND status='delivered' AND attempts=1"))
     assert(n3==10 and d3==10,'S3 '..n3..' entitlements, '..d3..' delivered once')
     print('LAB_STORE_CONCURRENT_PASS 8 concurrent sweeps x 10 rows: 10 entitlements, every row claimed once; InnoDB deadlock victims (lost claims, retried): '..api.storeDeadlocks())
     -- S4 rejected rows
     ins('o4:founder-supporter',A,'founder-supporter',{qty=2})
     ins('o4:gold-coins',A,'gold-coins')
     ins('o4b:founder-supporter','license:abc','founder-supporter',{atype='license'})
     sweep()
     for pid,why in pairs({['o4:founder-supporter']='qty must be 1 in v1',['o4:gold-coins']='unknown sku',['o4b:founder-supporter']='unsupported account type'}) do
       local x=row(pid) assert(x.status=='failed' and x.last_error==why and ent(pid)==0,'S4 '..pid..' '..tostring(x.status)..' '..tostring(x.last_error))
     end
     refund('o4:gold-coins') sweep()
     assert(row('o4:gold-coins').status=='cancelled','S4 refund of a failed row with nothing granted is cancelled')
     print('LAB_STORE_REJECT_PASS qty 2 / unknown sku / license account -> failed (staff-safe errors), nothing granted; refunded failed row -> cancelled')
     -- S5 other platform
     ins('o5:founder-supporter',B,'founder-supporter',{platform='fivem'})
     sweep()
     r=row('o5:founder-supporter')
     assert(r.status=='pending' and r.attempts==0 and ent('o5:founder-supporter')==0,'S5 fivem row untouched')
     print('LAB_STORE_PLATFORM_PASS fivem row never read (pending, 0 attempts)')
     -- S6 refund before delivery
     ins('o6:vehicle-cosmetic-pass',B,'vehicle-cosmetic-pass') refund('o6:vehicle-cosmetic-pass')
     sweep()
     r=row('o6:vehicle-cosmetic-pass')
     assert(r.status=='cancelled' and r.revoked_at==nil and ent('o6:vehicle-cosmetic-pass')==0,'S6 cancelled, never entitled')
     print('LAB_STORE_REFUND_BEFORE_PASS refunded before delivery: cancelled, never entitled')
     -- S7 refund lands after the sweep read the row, before its claim
     ins('o7a:founder-supporter',C,'founder-supporter') ins('o7b:business-starter-pack',C,'business-starter-pack')
     acct[63]=C
     onNotify=function() refund('o7b:business-starter-pack') end
     sweep()
     r=row('o7b:business-starter-pack')
     assert(row('o7a:founder-supporter').status=='delivered' and r.status=='pending' and r.attempts==0 and ent('o7b:business-starter-pack')==0,'S7 claim refused after refund')
     sweep()
     r=row('o7b:business-starter-pack')
     assert(r.status=='cancelled' and ent('o7b:business-starter-pack')==0,'S7 cancelled')
     print('LAB_STORE_REFUND_RACE_PASS refund landed between read and claim: claim refused, then cancelled, never entitled')
     -- S8 refund right after delivery
     ins('o8:business-starter-pack',A,'business-starter-pack')
     onNotify=function() refund('o8:business-starter-pack') end
     sweep()
     assert(row('o8:business-starter-pack').status=='delivered' and has(61,'business-starter-pack'),'S8 delivered first')
     sweep()
     r=row('o8:business-starter-pack')
     assert(r.status=='revoked' and r.revoked_at and ent('o8:business-starter-pack',true)==0 and not has(61,'business-starter-pack'),'S8 revoked')
     sweep() assert(row('o8:business-starter-pack').status=='revoked','S8 revoke idempotent')
     print('LAB_STORE_REFUND_AFTER_PASS refund right after delivery: revoked on the next sweep, unlock gone, repeat sweep no-op')
     -- S9 two purchases of one SKU
     ins('o9a:vehicle-cosmetic-pass',A,'vehicle-cosmetic-pass') ins('o9b:vehicle-cosmetic-pass',A,'vehicle-cosmetic-pass')
     sweep() refund('o9a:vehicle-cosmetic-pass') sweep()
     assert(row('o9a:vehicle-cosmetic-pass').status=='revoked' and has(61,'vehicle-cosmetic-pass'),'S9 keeps the SKU while another purchase covers it')
     refund('o9b:vehicle-cosmetic-pass') sweep()
     assert(row('o9b:vehicle-cosmetic-pass').status=='revoked' and not has(61,'vehicle-cosmetic-pass'),'S9 both refunded')
     print('LAB_STORE_SHARED_SKU_PASS 2 purchases of one SKU: refund 1 keeps the unlock, refund both removes it')
     -- S10 dispute won: a new purchase_id; the old row stays revoked
     ins('o10:business-starter-pack',A,'business-starter-pack')
     sweep()
     assert(row('o10:business-starter-pack').status=='delivered' and has(61,'business-starter-pack') and row('o8:business-starter-pack').status=='revoked' and ent('o8:business-starter-pack',true)==0,'S10')
     print('LAB_STORE_REDELIVER_PASS dispute won: new purchase_id delivered, old row still revoked')
     -- S11 recovery inside an ordinary sweep
     ins('o14:founder-supporter',B,'founder-supporter') ins('o15:vehicle-cosmetic-pass',B,'vehicle-cosmetic-pass') ins('o16:business-starter-pack',B,'business-starter-pack')
     update("UPDATE palm6_store_deliveries SET status='delivering',claim_token='dead',attempts=1,updated_at=UTC_TIMESTAMP()-INTERVAL 30 MINUTE WHERE purchase_id IN ('o14:founder-supporter','o15:vehicle-cosmetic-pass')")
     update("INSERT INTO palm6_store_entitlements (purchase_id,account_type,account_id,sku,granted_at) VALUES ('o15:vehicle-cosmetic-pass','discord',?,'vehicle-cosmetic-pass',UTC_TIMESTAMP())",{B})
     update("UPDATE palm6_store_deliveries SET status='delivering',claim_token='live',attempts=1,updated_at=UTC_TIMESTAMP() WHERE purchase_id='o16:business-starter-pack'")
     sweep()
     local a14,a15,a16=row('o14:founder-supporter'),row('o15:vehicle-cosmetic-pass'),row('o16:business-starter-pack')
     assert(a14.status=='delivered' and a14.attempts==2 and ent('o14:founder-supporter')==1,'S11 stale ungranted claim requeued and delivered once')
     assert(a15.status=='review' and ent('o15:vehicle-cosmetic-pass')==1 and a15.attempts==1,'S11 stale granted claim -> review, not re-granted')
     assert(a16.status=='delivering' and a16.claim_token=='live' and ent('o16:business-starter-pack')==0,'S11 fresh claim left alone')
     print('LAB_STORE_STUCK_SWEEP_PASS ordinary sweep: stale ungranted claim requeued + delivered once (attempts 2), stale granted claim -> review, fresh claim untouched')
     update("UPDATE palm6_store_deliveries SET status='pending',claim_token=NULL WHERE purchase_id='o16:business-starter-pack'") sweep()
     assert(row('o16:business-starter-pack').status=='delivered','o16 delivered')
     -- S12 claim taken over between claim and grant
     ins('o13:vehicle-cosmetic-pass',A,'vehicle-cosmetic-pass')
     local before=#notes
     onLookup=function() update("UPDATE palm6_store_deliveries SET claim_token='taken' WHERE purchase_id='o13:vehicle-cosmetic-pass' AND status='delivering'") end
     sweep()
     local x=row('o13:vehicle-cosmetic-pass')
     local toasts=0 for k=before+1,#notes do if notes[k][2]:find('Vehicle Cosmetic Pass',1,true) then toasts=toasts+1 end end
     assert(x.status=='delivering' and x.claim_token=='taken' and ent('o13:vehicle-cosmetic-pass')==0 and toasts==0,'S12 no grant, no toast ('..toasts..' toasts)')
     update("UPDATE palm6_store_deliveries SET updated_at=UTC_TIMESTAMP()-INTERVAL 30 MINUTE WHERE purchase_id='o13:vehicle-cosmetic-pass'")
     before=#notes sweep()
     x=row('o13:vehicle-cosmetic-pass') toasts=0 for k=before+1,#notes do if notes[k][2]:find('Vehicle Cosmetic Pass',1,true) then toasts=toasts+1 end end
     assert(x.status=='delivered' and x.attempts==2 and ent('o13:vehicle-cosmetic-pass')==1 and toasts==1,'S12 recovered, delivered once, one toast')
     print('LAB_STORE_NO_FALSE_TOAST_PASS claim taken over before the grant: transaction matched nothing, no entitlement, no toast; recovered later: delivered once, 1 toast')
     -- S13 slow worker: requeue + second claim while worker 1 is between claim and grant
     ins('o17:founder-supporter',C,'founder-supporter')
     local snap
     before=#notes
     onLookup=function()
       update("UPDATE palm6_store_deliveries SET status='pending',claim_token=NULL,last_error='interrupted; requeued' WHERE purchase_id='o17:founder-supporter' AND status='delivering'")
       sweep() -- worker 2
       snap=row('o17:founder-supporter')
     end
     sweep() -- worker 1
     local y=row('o17:founder-supporter') toasts=0 for k=before+1,#notes do if notes[k][2]:find('Founder',1,true) then toasts=toasts+1 end end
     assert(snap and snap.status=='delivered' and snap.attempts==2,'S13 worker 2 delivered')
     assert(y.status=='delivered' and y.claim_token==snap.claim_token and y.attempts==2 and ent('o17:founder-supporter')==1 and toasts==1,'S13 slow worker granted nothing and showed nothing ('..toasts..' toasts)')
     -- variant: requeued, refunded and cancelled before worker 1 finishes
     ins('o18:founder-supporter',C,'founder-supporter')
     onLookup=function()
       update("UPDATE palm6_store_deliveries SET status='pending',claim_token=NULL WHERE purchase_id='o18:founder-supporter' AND status='delivering'")
       refund('o18:founder-supporter') sweep()
     end
     sweep()
     local z=row('o18:founder-supporter')
     assert(z.status=='cancelled' and ent('o18:founder-supporter')==0,'S13 refunded-meanwhile row never granted by the slow worker')
     print('LAB_STORE_SLOW_WORKER_PASS claim, requeue, second claim delivers, slow first worker finishes: 1 entitlement, 1 toast; requeued+refunded meanwhile: cancelled, never granted')
     -- state a crash leaves: claimed, no entitlement; and an interrupted revoke
     ins('o11:founder-supporter',B,'founder-supporter')
     update("UPDATE palm6_store_deliveries SET status='delivering',claim_token='crashed',attempts=1 WHERE purchase_id='o11:founder-supporter'")
     -- a 'delivering' row that has an entitlement (cannot arise from the atomic delivery; staged
     -- here to prove the restart never re-grants it)
     ins('o12:founder-supporter',C,'founder-supporter')
     update("UPDATE palm6_store_deliveries SET status='delivering',claim_token='crashed',attempts=1 WHERE purchase_id='o12:founder-supporter'")
     update("INSERT INTO palm6_store_entitlements (purchase_id,account_type,account_id,sku,granted_at) VALUES ('o12:founder-supporter','discord',?,'founder-supporter',UTC_TIMESTAMP())",{C})
     q('CREATE TABLE lab_store_snapshot AS SELECT purchase_id,status,attempts FROM palm6_store_deliveries')
     q('CREATE TABLE lab_store_ent_snapshot AS SELECT purchase_id,revoked_at IS NULL AS active FROM palm6_store_entitlements')
     print('LAB_STORE_PASS rows '..scalar('SELECT COUNT(*) FROM palm6_store_deliveries')..', entitlements '..scalar('SELECT COUNT(*) FROM palm6_store_entitlements')..'; 2 interrupted deliveries left for restart (1 ungranted, 1 granted)')
   else
     local r=row('o11:founder-supporter')
     assert(r.status=='pending' and r.last_error=='interrupted; requeued' and ent('o11:founder-supporter')==0,'restart: crashed delivery requeued')
     sweep()
     r=row('o11:founder-supporter')
     assert(r.status=='delivered' and r.attempts==2 and ent('o11:founder-supporter')==1,'restart: delivered once')
     r=row('o12:founder-supporter')
     assert(r.status=='review' and r.attempts==1 and r.last_error=='interrupted after grant; staff check' and ent('o12:founder-supporter')==1,'restart: granted interrupted delivery -> review, not re-granted')
     local changed=tonumber(scalar([[SELECT COUNT(*) FROM lab_store_snapshot s JOIN palm6_store_deliveries d ON d.purchase_id=s.purchase_id
       WHERE s.purchase_id NOT IN ('o11:founder-supporter','o12:founder-supporter') AND (d.status<>s.status OR d.attempts<>s.attempts)]]))
     assert(changed==0,'restart: '..changed..' settled rows changed')
     local entd=tonumber(scalar([[SELECT COUNT(*) FROM lab_store_ent_snapshot s JOIN palm6_store_entitlements e ON e.purchase_id=s.purchase_id
       WHERE s.purchase_id<>'o12:founder-supporter' AND s.active<>(e.revoked_at IS NULL)]]))
     assert(entd==0,'restart: entitlements changed '..entd)
     -- A: founder (o1), starter pack (o10), vehicle pass (o13 via S12; o9a/o9b revoked). B: vehicle pass from o15, which is in review with its entitlement active (it did land)
     assert(has(61,'founder-supporter') and has(61,'business-starter-pack') and has(61,'vehicle-cosmetic-pass') and has(62,'vehicle-cosmetic-pass'),'restart: unlocks')
     print('LAB_STORE_RESTART_PASS ungranted interrupted delivery requeued + delivered once (attempts 2), granted one -> review (attempts 1, not re-granted), settled rows and entitlements unchanged, unlocks intact')
     -- every delivered row has exactly one active entitlement; revoked/cancelled/failed/pending rows have none
     local bad=tonumber(scalar([[SELECT COUNT(*) FROM palm6_store_deliveries d
       LEFT JOIN palm6_store_entitlements e ON e.purchase_id=d.purchase_id AND e.revoked_at IS NULL
       WHERE d.status<>'review' AND (d.status='delivered')<>(e.id IS NOT NULL)]]))
     local orphan=tonumber(scalar([[SELECT COUNT(*) FROM palm6_store_entitlements e
       LEFT JOIN palm6_store_deliveries d ON d.purchase_id=e.purchase_id WHERE d.id IS NULL OR d.status NOT IN ('delivered','revoked','review')]]))
     local cancelled_granted=tonumber(scalar([[SELECT COUNT(*) FROM palm6_store_deliveries d JOIN palm6_store_entitlements e ON e.purchase_id=d.purchase_id WHERE d.status='cancelled']]))
     assert(bad==0 and orphan==0 and cancelled_granted==0,('reconcile bad %d orphan %d cancelled-with-grant %d'):format(bad,orphan,cancelled_granted))
     local counts={} for _,x in ipairs(q('SELECT status,COUNT(*) n FROM palm6_store_deliveries GROUP BY status ORDER BY status')) do counts[#counts+1]=x.status..' '..x.n end
     print('LAB_STORE_RECONCILE_PASS delivered <-> active entitlement 1:1, no orphan entitlements, no cancelled row ever granted; '..table.concat(counts,', '))
   end
 end
"""
block = block.replace('__DDL__', ','.join('[[' + s + ']]' for s in ddl))
block = block.replace('-- embed store\n', store + '\n')
path.write_text("local startWorker=CreateThread\n" + code.replace(marker, block + marker))
