"use strict";
const endpoint="https://dubai-trade-public-rates.wimyz8pp.workers.dev/catalogue";
const $=id=>document.getElementById(id);
const labels={all:"All rates","cn-dubai":"China → Dubai","dubai-eu":"Dubai → EU","dubai-us":"Dubai → US",courier:"UAE couriers",boxes:"Packaging",warehouse:"Storage",fulfilment:"Fulfilment"};
const section=r=>r.lane==="uae"?r.category:r.lane;
const active=r=>["verified","reviewed"].includes(r.state);
const money=x=>x.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
const args=new URLSearchParams(location.search);
let lane=Object.hasOwn(labels,args.get("lane"))?args.get("lane"):"all",rates=[];
function make(tag,text,className){
  const element=document.createElement(tag);
  if(text!==undefined)element.textContent=text;
  if(className)element.className=className;
  return element;
}
function card(r){
  const row=make("article",undefined,"rate");
  const who=make("div"),amount=make("div"),scope=make("div"),link=make("div");
  who.append(make("strong",r.provider),make("small",labels[section(r)]));
  const price=(r.from?"From ":"")+"AED "+money(r.aed)+(r.highAed?"–"+money(r.highAed):"");
  amount.append(make("strong",price,"price"));
  if(r.minQty)amount.append(make("small","Minimum "+r.minQty+" pcs"));
  if(r.quantity && r.provider==="Duboxx")amount.append(make("small","AED "+money(r.aed/r.quantity)+" per piece"));
  if(!active(r))amount.append(make("small","Last recorded only","held"));
  scope.append(make("span",r.basis),make("small",r.check));
  if(r.countries)scope.append(make("small","Destinations include "+r.countries.join(", ")+"."));
  const source=make("a","Source");
  source.href=r.source;source.target="_blank";source.rel="noopener noreferrer";source.setAttribute("aria-label",r.provider+" source for "+r.basis);
  link.append(source,make("small","Checked "+r.observed));
  if(r.dated && r.dated!==r.observed)link.append(make("small","Listed "+r.dated));
  if(!active(r))link.append(make("small",({unavailable:"Source unavailable",review:"Change under review",stale:"Check overdue",expired:"Guide out of date"})[r.state]||"Review needed","held"));
  row.append(who,amount,scope,link);
  return row;
}
function configure(){
  const local=r=>lane==="all"||section(r)===lane;
  const subset=rates.filter(local);
  const countries=[...new Set(subset.filter(r=>r.lane==="dubai-eu").flatMap(r=>r.countries||[r.country]))].sort();
  const weights=[...new Set(subset.map(r=>r.kg).filter(Boolean))].sort((a,b)=>a-b);
  $("dest-label").hidden=lane!=="dubai-eu";
  $("kg-label").hidden=!weights.length;
  $("dest").replaceChildren(new Option("All destinations",""),...countries.map(c=>new Option(c,c)));
  $("kg").replaceChildren(new Option("All weights",""),...weights.map(n=>new Option(n<1?n*1000+" g":n+" kg",String(n))));
  for(const btn of $("lanes").children)btn.setAttribute("aria-pressed",String(btn.dataset.lane===lane));
}
function shippingTools(){
  const kg=Number($("kg").value);
  const target=lane==="dubai-us"?"the United States":$("dest").value||"[EU country]";
  const weight=kg?(kg<1?kg*1000+" g":kg+" kg"):"[packed weight]";
  const fields=["len","wid","hei"].map(id=>$(id));
  const valid=fields.every(f=>f.value&&f.checkValidity());
  const dims=fields.map(f=>f.valueAsNumber);
  const volume=dims.reduce((v,n)=>v*Math.ceil(n),1);
  const bill=Math.ceil(Math.max(kg,volume/5000)*2)/2;
  $("dimension").textContent=!valid?"Enter three positive dimensions up to 300 cm.":!kg?"Select a packed weight in the parcel filter.":
    "At "+weight+" actual weight, UPS bills "+bill+" kg by weight and volume. "+
    (bill>Math.ceil(kg*2)/2?"Use the "+bill+" kg price band instead. ":"")+
    "The table stays at the selected weight. Verify service limits.";
  $("enquiry").textContent="Please quote a single electronic device from Dubai to "+target+
    " [postcode], packed weight "+weight+", outside dimensions "+(valid?dims.join(" × ")+" cm":"[L × W × H in cm]")+
    ". It contains [count] installed rechargeable lithium-ion battery/batteries rated [Wh each]. UN 38.3 test summary [availability]. Can you confirm acceptance, account approval, required packaging, marks and documents in writing? Please itemize the billable weight, base rate, pickup, fuel, battery charges, taxes, duties and any other fees. Include transit time, quote validity and who pays each charge.";
}
function render(){
  const q=$("query").value.trim().toLowerCase().split(/\s+/);
  const country=$("dest-label").hidden?"":$("dest").value;
  const weight=$("kg").value,state=$("state").value;
  const rows=rates.filter(r=>(lane==="all"||section(r)===lane)&&
    (!country||country===r.country||r.countries?.includes(country))&&
    (!weight||r.kg===Number(weight))&&(!state||active(r)===(state==="active"))&&
    q.every(word=>[r.provider,r.basis,r.check,r.destination,r.country,...(r.countries||[]),labels[section(r)]].join(" ").toLowerCase().includes(word)));
  if(weight&&(country||lane==="dubai-us"))rows.sort((a,b)=>Number(active(b))-Number(active(a))||a.aed-b.aed);
  $("battery").hidden=!["dubai-us","dubai-eu"].includes(lane);
  const count=new Set(rows.map(r=>r.provider)).size;
  $("summary").textContent=rows.length+" rates · "+count+(count===1?" provider":" providers")+" · "+rows.filter(r=>!active(r)).length+" flagged";
  shippingTools();
  $("hint").textContent=weight?"Parcel references only. The 250 g examples use the 500 g tariff if the box fits that band. Check terms before comparing.":"Grouped by service and provider. Prices use different units and may exclude fees.";
  $("rows").replaceChildren(...(rows.length?rows.map(card):[make("p","No matches. Try another destination, weight or search term.")]));
  const params=new URLSearchParams();
  if(lane!=="all")params.set("lane",lane);
  if(country)params.set("country",country);
  if(weight)params.set("kg",weight);
  history.replaceState(null,"",location.pathname+(params.size?"?"+params:""));
}
function choose(key){
  lane=key;$("query").value="";$("state").value="";configure();render();
}
async function start(){
  const response=await fetch(endpoint,{credentials:"omit",referrerPolicy:"no-referrer",signal:AbortSignal.timeout(15000)});
  if(!response.ok)throw Error("Unavailable");
  rates=(await response.json()).rates;
  const statuses=new Map(rates.map(r=>[r.source.split("#")[0],r.state]));
  const verified=[...statuses.values()].filter(state=>state==="verified").length;
  $("check-status").textContent=verified+" of "+statuses.size+" sources currently have a successful automated check. Other sources are manually reviewed or flagged. Flagged rates stay out of the plugin.";
  for(const id of ["len","wid","hei"])$(id).oninput=shippingTools;
  const order=Object.keys(labels);
  rates.sort((a,b)=>order.indexOf(section(a))-order.indexOf(section(b))||a.provider.localeCompare(b.provider)||
    (a.destination||"").localeCompare(b.destination||"")||(a.kg||a.quantity||a.cbm||a.minKg||0)-(b.kg||b.quantity||b.cbm||b.minKg||0));
  for(const [key,name] of Object.entries(labels)){
    const btn=make("button",name);btn.type="button";btn.dataset.lane=key;btn.onclick=()=>choose(key);$("lanes").append(btn);
  }
  configure();
  if(args.get("country"))$("dest").value=args.get("country");
  if(args.get("kg"))$("kg").value=args.get("kg");
  for(const id of ["query","dest","kg","state"])$(id).oninput=render;
  $("clear").onclick=()=>choose("all");render();
}
start().catch(()=>{
  $("summary").textContent="Prices could not be loaded.";
  const retry=make("a","Reload catalogue");retry.href=location.href;$("rows").replaceChildren(retry);
});
