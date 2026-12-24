import {$,node,flash,api,date,brief,entry,badge,offers} from "./inbox.js";
const prefix="sourcing.v1.";
const valid=k=>/^[a-f0-9]{64}$/.test(k);
const random=()=>Array.from(crypto.getRandomValues(new Uint8Array(32)),v=>v.toString(16).padStart(2,"0")).join("");
let current="",last=null,pending="",draft,epoch=0;
function remember(key,id){
 try{localStorage.setItem(prefix+id,key);return true}catch{return false}
}
function remove(id){try{localStorage.removeItem(prefix+id)}catch{}}
function link(){return location.origin+"/requests#"+current}
function screen(name){
 epoch++;
 history.replaceState({screen:name},"",location.pathname);
 for(const n of ["new","inbox","detail"])$(n).hidden=n!==name;
 $("switch").textContent=name==="inbox"?"New request":"My requests";
 document.title=({new:"Request quotes",inbox:"Private inbox",detail:"Sourcing update"})[name]+" · JeebLana";
 flash();window.scrollTo(0,0);
}
function start(){current="";last=null;screen("new")}
function fail(e){flash(e.message||"Something went wrong. Please retry.",true)}
async function inbox(silent=false){
 if(silent!==true){current="";last=null;screen("inbox")}
 const seq=epoch,list=$("list");
 if(silent!==true)list.replaceChildren(node("p","Checking your inbox…"));
 let keys;
 try{keys=Object.keys(localStorage).filter(k=>k.startsWith(prefix)).map(k=>[k.slice(prefix.length),localStorage.getItem(k)]).filter(([,key])=>valid(key))}
 catch{list.replaceChildren(node("p","Browser storage unavailable. Open your saved link."));return}
 const items=await Promise.all(keys.map(async ([id,key])=>{
  try{return {key,row:await api("status",{},key)}}catch(e){if(e.status===404)remove(id);else if(seq===epoch)fail(e)}
 }));
 if(seq!==epoch)return;
 list.replaceChildren();
 for(const {row,key} of items.filter(Boolean).sort((a,b)=>(b.row.published||b.row.created)-(a.row.published||a.row.created))){
  const item=entry(row);item.onclick=()=>openRequest(key);list.append(item);
 }
 if(!list.children.length)list.append(node("p","No saved requests on this device."));
}
async function openRequest(key){
 screen("detail");current=key;last=null;
 $("content").replaceChildren(node("p","Opening request…"));
 $("copy").parentElement.parentElement.hidden=true;
 await refresh();
}
async function refresh(){
 const key=current,seq=epoch;
 if(!key)return;
 try{
  const row=await api("status",{},key);
  if(seq!==epoch)return;
  if(last&&row.stage===last.stage&&row.published===last.published&&row.alerts===last.alerts)return;
  const first=!last;
  last=row;
  $("copy").parentElement.parentElement.hidden=false;
  $("manual").hidden=true;$("manual").value="";
  if(!remember(key,row.id))flash("Browser storage unavailable. Copy your private link now.",true);
  else {
   history.replaceState({screen:"detail",id:row.id},"",location.pathname);
   if(first&&!row.published)flash("Request received. Save the private link below.");
  }
  const card=node("div",null,"sheet");
  card.append(badge(row.stage),node("small","Request "+row.id.slice(0,8).toUpperCase()+" · "+date(row.created)),node("hr"));
  if(row.result){
    card.append(offers(row.result),node("hr"));
    if(!row.seen)await api("seen",{published:row.published},key).catch(()=>{});
    if(seq!==epoch)return;
    flash("Your sourcing update is ready.");
  }else card.append(node("p","We’ll post an update here after reviewing the supplier replies. You can close this tab."));
  card.append(brief(row.brief));
  $("content").replaceChildren(card);
  $("expires").textContent="Available through "+date(row.expires)+". Deleting removes the request and all replies from the active inbox.";
  $("push").textContent=row.alerts?"Turn off alerts":"Enable browser alerts";
  $("alerts").textContent=row.alerts?"Alerts are set up for one browser. Your private inbox always holds the full result.":"Optional browser notifications contain no quote details. You can also return to My requests.";
 }catch(e){if(seq===epoch){fail(e);if(!last)$("content").replaceChildren(node("p","Open your private link again or return to My requests."))}}
}
$("request").onsubmit=async ev=>{
 ev.preventDefault();flash();
 if(!$("fields").hidden){
  const b=Object.fromEntries(new FormData(ev.target));
  const parts=b.quantities.split(",").map(n=>n.trim());
  if(parts.length>6||parts.some(n=>!/^\d+$/.test(n)||+n<1||+n>10000000)||new Set(parts.map(Number)).size!==parts.length)return flash("Enter up to six unique whole quantities, for example 100, 500, 1000.",true);
  if(b.spec.trim().length<8||![b.item,b.city,b.deadline].every(x=>x.trim()))return flash("Fill in each field and include specifications.",true);
  draft={...b,quantities:parts.map(Number),channel:"Website"};
  $("preview").replaceChildren(brief(draft));$("fields").hidden=true;$("review").hidden=false;
  $("consent").checked=false;
  $("review").scrollIntoView({block:"center"});return;
 }
 if(!$("consent").checked)return flash("Approve what you want to share before submitting.",true);
 if(!pending)pending=random();
 $("submit").disabled=$("edit").disabled=$("switch").disabled=true;
 try{
  const key=pending;
  const row=await api("submit",{consent:true,brief:draft},key);
  remember(key,row.id);pending="";ev.target.reset();$("review").hidden=true;$("fields").hidden=false;
  await openRequest(key);
 }catch(e){fail(e)}
 finally{$("submit").disabled=$("edit").disabled=$("switch").disabled=false}
};
$("edit").onclick=()=>{$("review").hidden=true;$("fields").hidden=false;pending="";flash()};
$("switch").onclick=()=>$("inbox").hidden?inbox():start();
$("return").onclick=inbox;$("another").onclick=start;
$("share").onclick=async()=>{
 if(!last||!current)return;
 if(location.origin!=="https://jeeblana.com"){
   flash("Copy your private link. Open the connected inbox on jeeblana.com and choose Use a saved private link.");return;
 }
 const key=current;
 try{
   await api("workspace",{action:"overview"});
   await api("workspace",{action:"share",key,consent:true});
   if(current===key)flash("This request is available to all apps connected to this inbox.");
 }catch(e){fail(e)}
};
$("unshare").onclick=async()=>{
 if(!last||!current)return;
 const key=current;
 try{await api("unshare",{},key);if(current===key)flash("This request is no longer shared with any connected app.")}catch(e){fail(e)}
};
$("copy").onclick=async()=>{
 try{await navigator.clipboard.writeText(link());flash("Private link copied. Keep it safe.")}
 catch{$("manual").hidden=false;$("manual").value=link();$("manual").select()}
};
$("forget").onclick=()=>{if(confirm("Keep your link first. Forget this request on this device? Any enabled browser alerts will continue unless you turn them off first.")){remove(last.id);inbox()}};
$("erase").onclick=async()=>{
 if(!confirm("Delete this request and all replies permanently from the active inbox?"))return;
 const id=last.id,key=current;
 try{
  await api("delete",{confirm:id},key);remove(id);
  if(current===key){await inbox();flash("Request deleted.")}
 }catch(e){if(current===key)fail(e)}
};
$("push").onclick=async()=>{
 const key=current,previous=last;
 $("push").disabled=true;
 try{
  let subscription=null;
  if(!previous.alerts){
   if(!("serviceWorker" in navigator)||!("PushManager" in window)||!("Notification" in window))throw Error("Browser alerts are unavailable. Use your saved link instead.");
   if(await Notification.requestPermission()!=="granted")throw Error("Notifications are off. Your results still appear in the inbox.");
   await navigator.serviceWorker.register("/alerts.js");
   const sw=await navigator.serviceWorker.ready;
   const bytes=Uint8Array.from(atob(previous.pushKey.replace(/-/g,"+").replace(/_/g,"/")+"="),c=>c.charCodeAt(0));
   subscription=(await sw.pushManager.getSubscription())||await sw.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes});
  }
  await api("alerts",{subscription},key);
  if(current===key){await refresh();flash(subscription?"Browser alerts enabled.":"Alerts turned off for this request.")}
 }catch(e){fail(e)}finally{$("push").disabled=false}
};
const fragment=location.hash.slice(1);
if(fragment)history.replaceState(null,"",location.pathname);
let saved="";
try{
 if(history.state?.screen==="detail")saved=localStorage.getItem(prefix+history.state.id);
 const transfer=sessionStorage.getItem("jeeb.brief");
 sessionStorage.removeItem("jeeb.brief");
 if(transfer&&!fragment&&!saved){
  const prefill=JSON.parse(transfer);
  for(const field of ["item","spec","quantities","kind"]){
   if(typeof prefill[field]==="string")$("request").elements.namedItem(field).value=prefill[field];
  }
 }
 const item=sessionStorage.getItem("sourcingItem");
 sessionStorage.removeItem("sourcingItem");
 if(item&&!fragment&&!saved)$("request").elements.namedItem("item").value=item.slice(0,100);
}catch{}
if(valid(fragment))openRequest(fragment);
else if(valid(saved))openRequest(saved);
else if(fragment==="inbox"||history.state?.screen==="inbox")inbox();
else start();
setInterval(()=>{if(document.visibilityState==="visible"){if(current)refresh();else if(!$("inbox").hidden)inbox(true)}},30000);
