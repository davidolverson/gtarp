-- Standalone lab only. No network events are exposed. Real oxmysql, synthetic sessions.
local snapshots={}
local operator
RegisterCommand('p6lab',function(id,args)
 if id==0 and operator then CreateThread(function() operator(args) end) end
end,true)
RegisterCommand('p6preview',function(id,args)
 local data=snapshots[args[1]]
 if id>0 and data then TriggerClientEvent('palm6_ui:show',id,data) end
end,true)
CreateThread(function()
 Wait(1100)
 local q,scalar,update=MySQL.query.await,MySQL.scalar.await,MySQL.update.await
 assert(scalar('SELECT DATABASE()')=='lab6','requires disposable lab6')
 local function noop() end
 local source, handlers, cmds, hooks, api, mod, panel, menu, last = 1,{},{},{},{},'ui'
 local function RegisterNetEvent(k,f) handlers[k]=f end
 local function RegisterCommand(k,f) cmds[k]=f end
 local function AddEventHandler(k,f) if k=='onResourceStart' then hooks[mod]=f end end
 local function GetCurrentResourceName() return mod end
 -- exports('Name',fn) registers for the current module; exports.palm6_x:Name(...) calls it,
 -- like cross-resource exports on a real server.
 local exports=setmetatable({},{__call=function(_,k,f) api[mod..k]=f end,
   __index=function(_,res) local m=(res:gsub('^palm6_',''))
     return setmetatable({},{__index=function(_,fn) return function(_,...)
       return assert(api[m..fn],'no export '..res..':'..fn)(...) end end}) end})
 local function TriggerClientEvent(k,i,p) if k=='palm6_gangs:openMenu' then menu=p end end
 local function SendNUIMessage(p) panel=p print('LABUI '..json.encode(p)) end
 local CreateThread,RegisterNUICallback,SetNuiFocus=noop,noop,noop
 local Bridge={RegisterCommand=RegisterCommand,MirrorQbxGang=noop,GetMDTContract=noop,
   OnPoliceAlert=noop,ResourceStarted=noop,NotifyPolice=noop,GetSourceByCitizenId=noop,
   GetCitizenId=function(i) return 'lab'..i end, GetPlayerName=function(i) return 'Tester '..i end,
   GetCoords=function() return {x=0,y=0,z=0} end,Distance=function(a,b) return math.abs(a.x-b.x) end,
   IsOnDutyPolice=function(i) return i==2 or i==3 end,
   Notify=function(_,_,msg) last=msg end,
   Reply=function(_,lines) snapshots[mod]={tag=mod,lines=lines} handlers['palm6_ui:show']({tag=mod,lines=lines}) end,
   Summary=function(k) if k=='palm6_gangs' then return api.gangsGetSummary() end end}
 local ExtraItems
-- catalog
 assert(ExtraItems.mdt_tablet.stack==false and ExtraItems.mdt_tablet.weight==700)
 local function change(i,item,n)
   assert(n%1==0 and n~=0)
   if item~='cash' and item~='bank' then
     local spec=assert(ExtraItems[item])
     if not spec.stack and n>0 then
       return n==1 and update('UPDATE lab_items SET qty=1 WHERE owner=? AND item=? AND qty=0',{i,item})==1
     end
   end
   return update('UPDATE lab_items SET qty=qty+? WHERE owner=? AND item=? AND qty>=?',{n,i,item,math.max(0,-n)})==1
 end
 function Bridge.HasItem(i,item) return scalar('SELECT qty FROM lab_items WHERE owner=? AND item=?',{i,item})==1 end
 function Bridge.ChargeBank(i,n) return change(i,'bank',-n) end
 function Bridge.CreditBank(i,n) return change(i,'bank',n) end
 function Bridge.RemoveCash(i,n) return change(i,'cash',-n) end
 function Bridge.AddCash(i,n) return change(i,'cash',n) end
 do
-- embed ui
 end
 mod='gangs'
 do local Config
-- embed gangs
 local Game={}
 local opts,answer
 function Game.InputDialog() return answer end
 function Game.OpenMenu(_,_,options)
   opts=options
   local lines={'Gang management'}
   for _,opt in ipairs(opts) do lines[#lines+1]=opt.title..' '..(opt.description or '') end
   Bridge.Reply(1,lines)
 end
 local function TriggerServerEvent(k,v) source=1 handlers[k](v) end
-- menu
 function api.selectGang(title,input)
   handlers['palm6_gangs:openMenu'](menu)
   for _,opt in ipairs(opts) do
     if opt.title==title then answer=input opt.onSelect() return end
   end
   error(title)
 end
 end
 mod='mdt'
 do local Config
-- embed mdt
 end
 mod='economy'
 do local Config
-- embed economy
 end
 mod='courier'
 do local Config
-- embed courier
 end
 local function fire(i,k,v) source=i handlers['palm6_'..k](v) end
 local function vault() return api.gangsGetSummary().totalVault end
 mod='gangs'
 local resumed=scalar('SELECT COUNT(*) FROM palm6_gangs')==1
 if not resumed then
   fire(1,'gangs:requestMenu') api.selectGang('Create a gang',{'Harbor Test','HBR'})
   assert(menu and menu.inGang,last or 'creation')
   api.selectGang('Deposit to vault',{700}) assert(vault()==700,last)
   fire(4,'gangs:withdraw',100) assert(vault()==700)
   api.selectGang('Withdraw from vault',{200}) assert(vault()==500,last)
   assert(scalar("SELECT qty FROM lab_items WHERE owner=1 AND item='cash'")==500)
   assert(not Bridge.RemoveCash(1,501))
   print('LAB_GANG_PASS')
   fire(1,'courier:post',{bounty=100,pickup={x=1,y=0,z=0},dropoff={x=0,y=0,z=0}})
   fire(2,'courier:accept',1)
   fire(2,'courier:complete',1)
   assert(scalar('SELECT payout_pending FROM courier_postings WHERE id=1')==0)
   assert(scalar('SELECT status FROM courier_postings WHERE id=1')=='taken')
   q("INSERT INTO lab_items VALUES (2,'bank',0)")
 else
   fire(2,'courier:complete',1) fire(2,'courier:complete',1)
   assert(scalar("SELECT qty FROM lab_items WHERE owner=2 AND item='bank'")==100)
   assert(scalar('SELECT status FROM courier_postings WHERE id=1')=='complete')
   print('LAB_COURIER_RESTART_PASS')
 end
 fire(1,'gangs:requestMenu') handlers['palm6_gangs:openMenu'](menu)
 assert(table.concat(panel.rows,' '):find('500'))
 mod='economy'
 hooks.economy(mod)
 cmds.economy(1,{})
 assert(vault()==500 and table.concat(panel.rows,' '):find('500'))
 print('LAB_ECONOMY_PASS')
 mod='mdt'
 hooks.mdt(mod)
 if not resumed then
   cmds.bolo(1,{'Off duty rejected'}) assert(last:find('on duty'))
   cmds.bolo(3,{'Missing item rejected'}) assert(last:find('tablet'))
   cmds.bolo(2,{'Harbor vehicle notice'})
   assert(scalar('SELECT COUNT(*) FROM palm6_mdt_bolos')==1,last)
 end
 cmds.bolos(2,{})
 assert(table.concat(panel.rows,' '):find('Harbor vehicle notice'))
 assert(change(2,'mdt_tablet',-1))
 cmds.mdt(2,{}) assert(last:find('tablet'))
 assert(not change(2,'mdt_tablet',-1))
 assert(change(2,'mdt_tablet',1))
 assert(not change(2,'mdt_tablet',1))
 if resumed then
   cmds.boloclear(2,{'1'})
   assert(scalar('SELECT resolved_by FROM palm6_mdt_bolos WHERE id=1')=='lab2')
 end
 mod='inventory'
 Bridge.Reply(2,{ExtraItems.mdt_tablet.label,'Weight: '..ExtraItems.mdt_tablet.weight..' g','Quantity: '..scalar("SELECT qty FROM lab_items WHERE owner=2 AND item='mdt_tablet'")})
 print('LAB_MDT_INVENTORY_PASS')
 -- Operator-only simulation on the same fixtures. No real character IDs,
 -- money or player positions are accepted from clients.
 local busy=false
 local function action(args)
   local op=args[1]
   if op=='economy' then
     mod='economy' cmds.economy(1,{})
   elseif op=='gang' or op=='deposit' or op=='withdraw' then
     mod='gangs'
     if op~='gang' then
       local n=tonumber(args[2])
       assert(n and n>0 and n<=1000 and n%1==0,'amount 1..1000')
       fire(1,'gangs:'..op,n)
     end
     fire(1,'gangs:requestMenu')
     handlers['palm6_gangs:openMenu'](menu)
   elseif op=='inventory' or op=='take' or op=='give' then
     mod='inventory'
     if op~='inventory' then assert(change(2,'mdt_tablet',op=='take' and -1 or 1),'invalid inventory change') end
     Bridge.Reply(2,{'MDT Tablet','Quantity: '..scalar("SELECT qty FROM lab_items WHERE owner=2 AND item='mdt_tablet'")})
     if not Bridge.HasItem(2,'mdt_tablet') then snapshots.mdt=nil end
   elseif op=='bolo' or op=='bolos' or op=='boloclear' then
     mod='mdt' snapshots.mdt=nil
     table.remove(args,1)
     cmds[op](2,args)
   else error('unknown lab action') end
   print('P6_ACTION '..op..' '..(last or 'ok'))
 end
 operator=function(args)
   if busy then return end
   busy=true
   last=nil
   local ok,err=pcall(action,args)
   if not ok then print('P6_ACTION_ERROR '..tostring(err)) end
   busy=false
 end
 print('P6_OPERATOR_READY')

end)
