import {$,node,api,flash,date,brief,badge} from "./inbox.js";
const call=(action,args={})=>api("projects",{action,...args});
const random=()=>Array.from(crypto.getRandomValues(new Uint8Array(32)),v=>v.toString(16).padStart(2,"0")).join("");
let current=null,timer,epoch=0,review=null,pending="",busy=false;
const show=(id,on)=>$(id).hidden=!on;
function link(title,url){
 const a=node("a",title);a.href=url;return a;
}
function guard(fn){
 return async event=>{
  event?.preventDefault();
  if(busy)return;
  busy=true;flash();
  const button=event?.submitter||event?.currentTarget;
  if(button)button.disabled=true;
  try{await fn(event)}
  catch(e){
   if(e.status===401)guest();
   flash(e.message||"Try again in a minute.",true);
  }finally{busy=false;if(button)button.disabled=false}
 };
}
function stop(){
 clearTimeout(timer);epoch++;current=null;review=null;pending="";
}
function guest(){
 stop();show("account",false);show("guest",true);show("logout",false);
 $("login").reset();$("key").value="";show("signup",false);show("welcome",true);
 $("previewIdea").textContent=$("thought").value;show("previewIdea",!!$("thought").value);
}
$("newAccount").onclick=()=>{
 $("key").value=random();$("key").type="password";$("reveal").textContent="Show key";
 $("saved").checked=false;$("register").disabled=true;
 show("signup",true);show("welcome",false);
};
$("saved").onchange=()=>$("register").disabled=!$("saved").checked;
$("cancel").onclick=guest;
$("reveal").onclick=()=>{
 const hidden=$("key").type==="password";
 $("key").type=hidden?"text":"password";$("reveal").textContent=hidden?"Hide key":"Show key";
};
$("copy").onclick=guard(async()=>{
 try{await navigator.clipboard.writeText($("key").value);flash("Key copied. Save it somewhere private.")}
 catch{$("key").type="text";$("key").select();flash("Copy the selected key now.")}
});
$("register").onclick=guard(async()=>{
 if(!$("saved").checked)return;
 await call("signup",{key:$("key").value,consent:true});
 $("key").value="";await home();
});
$("login").onsubmit=guard(async e=>{
 await call("login",{key:e.target.elements.key.value.trim()});e.target.reset();await home();
});
async function leave(action){
 await call(action,{confirm:true});
 try{sessionStorage.removeItem("jl.idea")}catch{}location.replace("/projects");
}
$("logout").onclick=guard(()=>leave("logout"));
$("close").onclick=guard(async()=>{
 if(confirm("Delete this account and all its projects? Already submitted supplier requests must be removed separately from My requests."))await leave("close");
});
$("remove").onclick=guard(async()=>{
 if(!confirm("Delete this project? Submitted requests stay in My requests."))return;
 await call("remove",{id:current.id,confirm:current.id});await home();
});
function fresh(){
 stop();show("project",false);show("idea",true);flash();
 history.replaceState(null,"","/projects");
 for(const el of $("list").children)el.classList.remove("chosen");
 $("thought").focus();
}
$("fresh").onclick=guard(fresh);
async function home(id){
 stop();
 const {projects}=await call("list");
 show("guest",false);show("account",true);show("logout",true);
 $("list").replaceChildren();
 for(const p of projects){
  const button=node("button",null,"entry");
  button.dataset.id=p.id;
  button.append(node("small","Round "+p.version+" · "+date(p.updated)),node("strong",p.title));
  button.onclick=guard(()=>openProject(p.id));$("list").append(button);
 }
 const target=projects.find(p=>p.id===id)||(!$("thought").value&&projects[0]);
 if(target)await openProject(target.id);else fresh();
}
$("sample").onclick=()=>$("thought").value=$("thought").placeholder;
$("idea").onsubmit=guard(async()=>{
 const id=random().slice(0,24);
 await call("create",{id,consent:true,text:$("thought").value});
 $("thought").value="";await home(id);
});
$("refine").onsubmit=guard(async()=>{
 const {id,version}=current;
 await call("revise",{id,version,consent:true,text:$("change").value});
 $("change").value="";await home(id);
});
function status(p){
 const block=$("status");
 block.replaceChildren(node("p","Round "+p.version+" · Expires "+date(p.expires),"label"),
  node("h2",p.plan?.item||p.notes[0].text.slice(0,75)));
 if(p.version>=40)block.append(node("p","Round limit reached. Start another project to continue."));
 if(!p.plan)block.append(node("p","Preparing your plan in the background. You can leave and return. A retry can take up to 5 minutes.","sheet"));
}
function rates(data){
 const panel=node("div",null,"sheet");
 panel.append(node("h2","Public price checks"),node("p",data.message));
 let previous;
 for(const row of data.rows){
  if(row.units&&row.units!==previous)panel.append(node("h3",row.units.toLocaleString("en")+" units"));
  previous=row.units;
  const entry=node("div",null,"offer"),a=link(row.provider+" ↗",row.source);
  a.target="_blank";a.rel="noopener noreferrer";
  entry.append(a,node("strong"," · "+row.value),node("p",row.scope),node("small","Checked "+row.observed+" · "+row.note));panel.append(entry);
 }
 panel.append(link("Check another quantity or route →","/ask"));
 $("sources").replaceChildren(panel);
}
function draft(p){
 const plan=p.plan,submitted=p.requests.some(r=>r.version===p.version);
 const panel=node("div",null,"sheet");
 panel.append(badge(plan.manual?"Guided draft · AI unavailable":"AI draft · Check the details"),
  node("h3","Your next decision"),node("p",plan.question),node("h3","Launch plan"),node("p",plan.next));
 if(plan.partial)panel.append(node("p","This project has a long history. Some intermediate notes were omitted from the AI context. Check the full history before approving.","fine"));
 if(plan.chinese){
  const cn=node("details");
  cn.append(node("summary","Chinese enquiry · draft"),node("p",plan.chinese),node("small","Search terms · "+plan.search));
  panel.append(cn);
  cn.append(node("small","Based on the generated plan. Manual edits to the English brief do not update this translation."));
 }
 const action=node("button","Refine this idea →","back");
 action.onclick=()=>$("change").focus();
 if(p.version<40)panel.append(action);
 $("plan").replaceChildren(panel);
 show("request",!submitted);show("fields",true);show("review",false);
 if(!submitted){
  $("request").reset();
  for(const field of ["kind","item","spec","quantities","city","deadline"])
   $("request").elements.namedItem(field).value=field==="quantities"?plan.quantities.join(", "):plan[field];
 }
}
function replies(p){
 $("replies").replaceChildren();
 for(const r of p.requests){
  const box=node("div",null,"sheet");
  box.append(badge(r.stage),node("h3","Round "+r.version+" · "+r.brief.item));
  if(r.published){
   box.append(node("p",r.summary),node("small","Updated "+date(r.published)+" · Totals sorted within each currency. Check included costs and terms before choosing."));
   for(const g of r.groups){
    const group=node("section",null,"offer");
    group.append(node("strong",g.quantity.toLocaleString("en")+" units"));
    for(const q of g.quotes){
     const per=q.amount?" · "+(Number(q.amount)/g.quantity).toLocaleString("en",{maximumFractionDigits:4})+" per unit":"";
     group.append(node("p",q.supplier+" · "+(q.amount?q.currency+" "+q.amount+per:"Price pending")),node("small",q.terms));
    }
    for(const q of g.questions)group.append(node("p",q,"fine"));
    box.append(group);
   }
   const next=node("button","Prepare a follow-up →","movie");
   next.onclick=()=>{
    if($("change").value&&!confirm("Replace your unsaved revision with a follow-up?"))return;
    const gaps=r.groups.filter(g=>g.questions.length).map(g=>g.quantity+" units").join(", ");
    $("change").value="For "+r.brief.item+" "+(gaps||r.brief.quantities.join(", ")+" units")+", request updated totals with setup, freight, lead times and exclusions listed separately.";
    $("change").focus();
   };
   if(p.version<40)box.append(next);
  }else box.append(node("p","Your brief is with our sourcing team. You can leave this page. Published replies will appear here."));
  const details=node("details");details.append(node("summary","Submitted brief"),brief(r.brief));box.append(details);
  const a=link("View inbox & alerts →","/requests#inbox");
  try{if(localStorage.getItem("sourcing.v1."+r.id))a.onclick=()=>{
   a.href="/requests#"+localStorage.getItem("sourcing.v1."+r.id);
  }}catch{}
  box.append(a);$("replies").append(box);
 }
}
async function openProject(id){
 stop();const seq=epoch;
 show("idea",false);show("project",true);show("request",false);show("refine",false);
 for(const key of ["plan","sources","replies","history"])$(key).replaceChildren();
 $("status").textContent="Opening project…";$("change").value="";
 const p=await call("view",{id});if(seq!==epoch)return;
 current=p;history.replaceState(null,"","/projects#"+id);
 for(const el of $("list").children)el.classList.toggle("chosen",el.dataset.id===id);
 status(p);replies(p);
 for(const n of p.notes){
  if(n.question)$("history").append(node("strong",n.question),node("br"));
  $("history").append(node("small",date(n.at)),node("p",n.text));
 }
 if(p.plan){draft(p);rates(p.rates);show("refine",p.version<40)}
 else $("history").parentElement.open=true;
 if(p.plan)$("history").parentElement.open=false;
 if(!p.plan||p.requests.length)schedule(seq,id,p.plan?30000:6500);
}
function schedule(seq,id,ms){
 timer=setTimeout(async()=>{
  if(seq!==epoch)return;
  if(document.visibilityState==="visible"&&!busy){
   try{
    const p=await call("view",{id,poll:true});
    if(seq!==epoch)return;
    if(busy){schedule(seq,id,ms);return}
    if(p.version!==current.version){flash("Another tab updated this project. Reopen it to get the latest draft.");return}
    if(!current.plan&&p.plan){await openProject(id);return}
    if(JSON.stringify(p.requests)!==JSON.stringify(current.requests)){
     current.requests=p.requests;replies(p);flash("Your sourcing status has changed.");
    }
   }catch(e){if(e.status===401){guest();return}}
  }
  if(seq===epoch)schedule(seq,id,ms);
 },ms);
}
$("edit").onclick=()=>{show("review",false);show("fields",true);review=null;pending="";flash()};
$("request").onsubmit=guard(async e=>{
 if(!review){
  const fields=Object.fromEntries(new FormData(e.target)),nums=fields.quantities.split(",").map(n=>n.trim());
  if(nums.length>6||nums.some(n=>!/^\d+$/.test(n)||+n<1||+n>10000000)||new Set(nums.map(Number)).size!==nums.length)return flash("Enter up to six unique whole quantities.",true);
  review={...fields,quantities:nums.map(Number)};
  const source=node("details");
 source.append(node("summary","Check against your original notes"));
 source.open=true;
 for(const n of current.notes)source.append(node("p",n.text));
 $("preview").replaceChildren(brief(review),source);$("consent").checked=false;show("fields",false);show("review",true);
  $("review").scrollIntoView({block:"center"});return;
 }
 if(!$("consent").checked)return flash("Approve your brief before submitting.",true);
 const {id,version}=current;
 if(!pending)pending=random();
 const result=await call("submit",{id,version,brief:review,receipt:pending,consent:true});
 try{localStorage.setItem("sourcing.v1."+result.id,pending)}
 catch{location.replace("/requests#"+pending);return}
 await openProject(id);$("replies").scrollIntoView();flash("Request received. Open your inbox to save a private link or turn on alerts.");
});
try{$("thought").value=sessionStorage.getItem("jl.idea")||"";sessionStorage.removeItem("jl.idea")}catch{}
window.addEventListener("pageshow",e=>{if(e.persisted)location.reload()});
home(location.hash.slice(1)).catch(e=>{guest();if(e.status!==401)flash(e.message,true)});
