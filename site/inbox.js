export const $=id=>document.getElementById(id);
export function node(tag,text,cls){
 const el=document.createElement(tag);
 if(text!=null)el.textContent=text;
 if(cls)el.className=cls;
 return el;
}
export function flash(message="",err=false){
 const el=$("feedback");el.textContent=message;el.classList.toggle("error",err);el.hidden=!message;
}
export const date=t=>new Date(t).toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"});
export const badge=(s,label=s)=>node("span",label,"badge"+(s==="Ready"?" ready":""));
export async function api(route,body={},key=null){
 const headers={"Content-Type":"application/json"};
 if(key)headers.Authorization="Bearer "+key;
 const res=await fetch("/api/"+route,{method:"POST",headers,body:JSON.stringify(body),cache:"no-store",redirect:"error",signal:AbortSignal.timeout(22000)});
 const result=await res.json();
 if(!res.ok)throw Object.assign(new Error(result.error||"Please try again."),{status:res.status});
 return result;
}
export function brief(b){
 const block=node("div");
 block.append(node("p",b.kind+" · "+b.city,"label"),node("h2",b.item),node("p",b.spec),
   node("strong","Quantities · "+b.quantities.map(n=>n.toLocaleString("en-US")).join(" / ")),node("p","Needed · "+b.deadline));
 return block;
}
export function entry(row){
 const el=node("button",null,"entry");
 el.append(badge(row.stage,row.published&&!row.seen?"New result":row.stage),node("strong",row.brief.item),node("span",row.brief.city),
  node("small",date(row.created)+" · "+row.id.slice(0,8).toUpperCase()+" · "+row.brief.channel));
 return el;
}
export function offers(data){
 const block=node("div");
 block.append(node("h2","Your sourcing update"),node("p",data.summary));
 for(const r of data.replies){
  const card=node("article",null,"offer");
  card.append(node("strong",r.supplier),node("p",r.quantity.toLocaleString("en-US")+" units · "+(r.amount?"Quoted amount "+r.currency+" "+r.amount:"Amount unconfirmed"),"label"),node("p",r.terms));
  if(r.amount&&r.quantity>1){
   const per=(Number(r.amount)/r.quantity).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:4});
   card.append(node("small","Quoted amount per unit ≈ "+r.currency+" "+per+" · check the terms for extra charges"));
  }
  block.append(card);
 }
 block.append(node("small","Confirm the terms and remaining costs before ordering. No purchase has been made."));
 return block;
}
