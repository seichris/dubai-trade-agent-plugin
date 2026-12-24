import {$,node,flash,api,date,brief,offers} from "./inbox.js";
const canonical="https://jeeblana.com";
const ws=(action,params={})=>api("workspace",{action,...params});
const tool=(name,args)=>ws("tool",{name,args});
const error=e=>flash(e.message||"Try again in the browser you connected.",true);
const random=()=>Array.from(crypto.getRandomValues(new Uint8Array(32)),v=>v.toString(16).padStart(2,"0")).join("");
function bind(button,fn){
  button.onclick=async()=>{
    button.disabled=true;flash();
    try{await fn()}catch(e){error(e)}finally{button.disabled=false}
  };
  return button;
}
const button=(title,fn,cls="back")=>bind(node("button",title,cls),fn);
let page=0;
async function list(){
  const data=await tool("list_requests",{page});
  $("prev").hidden=!page;$("next").hidden=data.nextPage===null;
  const container=$("shared");container.replaceChildren();
  if(!data.requests.length)container.append(node("p","No requests on this page."));
  for(const row of data.requests){
    const detail=node("div");
    container.append(button(row.item+" · "+row.stage,async()=>{
      if(detail.childElementCount){detail.replaceChildren();return}
      const record=await tool("get_request",{id:row.id});
      detail.append(brief(record.brief));
      if(record.result)detail.append(offers(record.result));
      detail.append(button("Stop sharing",async()=>{await ws("unshare",{id:row.id});await list();flash("Sharing stopped.")},"danger"));
    },"entry"),detail);
  }
}
// App authorization happens in another tab. Refresh the inbox on return.
document.addEventListener("visibilitychange",()=>{
  if(document.visibilityState==="visible"&&location.origin===canonical)load().catch(error);
});
async function load(){
  const {apps,drafts}=await ws("overview");
  $("apps").replaceChildren();$("drafts").replaceChildren();
  if(!apps.length)$("apps").append(node("p","No apps connected here yet."));
  if(!drafts.length)$("drafts").append(node("p","No drafts awaiting approval."));
  for(const app of apps){
    $("apps").append(node("strong",app.host),node("small","Connected "+date(app.created)+" · Ends "+date(app.expires)),
      button("Disconnect",async()=>{await ws("disconnect",{id:app.id});await load();flash("Access revoked.")},"danger"));
  }
  for(const row of drafts){
    const a=node("a",row.item+" →","entry");a.href="/connect?draft="+row.id;$("drafts").append(a);
  }
  await list();
}
async function review(id){
  const row=await ws("preview",{id}),panel=$("review");
  panel.hidden=false;
  const check=node("input");check.type="checkbox";
  const label=node("label",null,"consent");
  label.append(check,node("span","I approve this exact brief for WEB3 LLC to store for up to 90 days and share with relevant suppliers for quotes. All apps connected to this inbox may read the brief and published replies."));
  const controls=node("div",null,"buttons");
  const approve=button("Submit request →",async()=>{
    if(!check.checked)return;
    const slot="jeeb.proposal."+id;
    const key=localStorage.getItem(slot)||random();
    localStorage.setItem(slot,key);
    const result=await ws("approve",{id,key,consent:true,brief:row.brief});
    localStorage.setItem("sourcing.v1."+result.id,key);
    localStorage.removeItem(slot);
    location.replace("/requests#"+key);
  },"");
  approve.disabled=true;
  check.onchange=()=>{approve.disabled=!check.checked};
  controls.append(approve,button("Discard",async()=>{await ws("discard",{id});location.replace("/connect")},"danger"));
  const privacy=node("a","Privacy notice ↗");privacy.href="/privacy";privacy.target="_blank";privacy.rel="noopener";
  panel.append(node("p","Review before sending","label"),brief(row.brief),
    node("p","AED 0 pilot fee. Remove private details before submitting. If anything is wrong, discard this draft and ask for a revised one."),privacy,label,controls);
  panel.scrollIntoView({block:"start"});
}
bind($("copy"),async()=>{await navigator.clipboard.writeText(canonical+"/mcp");$("copy").textContent="Copied"});
bind($("next"),async()=>{page++;await list()});
bind($("prev"),async()=>{if(page)page--;await list()});
$("receipt").oninput=()=>$("found").replaceChildren();
bind($("inspect"),async()=>{
  const text=$("receipt").value.trim();
  const match=text.match(/^https:\/\/(?:jeeblana\.com|www\.jeeblana\.com|dubai-trade-agent\.wimyz8pp\.workers\.dev)\/requests(?:\.html)?#([a-f0-9]{64})$/);
  if(!match)throw Error("Paste the full private link from your request.");
  const key=match[1],row=await api("status",{},key);
  if($("receipt").value.trim()!==text)return;
  $("found").replaceChildren(brief(row.brief),button("Share this request with connected apps",async()=>{
    await ws("share",{key,consent:true});
    localStorage.setItem("sourcing.v1."+row.id,key);
    $("found").replaceChildren();$("receipt").value="";page=0;await list();flash("Request shared.");
  }));
});
async function start(){
  if(location.origin!==canonical){location.replace(canonical+"/connect");return}
  await load();
  const id=new URLSearchParams(location.search).get("draft");
  if(id)await review(id);
}
start().catch(error);
