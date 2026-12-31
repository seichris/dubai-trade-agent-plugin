import {attachOutreach} from "./outreach.js";
import {$,node,flash,api,date,brief,entry,offers} from "./inbox.js";
let page=0,active="",dirty=false,loading=false;
function error(e){
 if(e.status===401){$("editor").replaceChildren();$("queue").replaceChildren();$("desk").hidden=$("logout").hidden=true;$("auth").hidden=false}
 else flash(e.message,true);
}
function button(text,click,cls="movie"){
 const el=node("button",text,cls);el.type="button";el.onclick=click;return el;
}
function control(target,label,value="",options=null,limit=100,required=true){
 const box=node("label",label),el=node(options?"select":limit>100?"textarea":"input");
 if(options)for(const x of options)el.add(new Option(x,x));
 else{el.maxLength=limit;if(limit>100)el.rows=4}
 el.value=value;el.required=required;box.append(el);target.append(box);return el;
}
async function list(){
 try{
  const {rows,more}=await api("list",{page});
  $("desk").hidden=$("logout").hidden=false;$("auth").hidden=true;
  const q=$("queue");q.replaceChildren();
  if(!rows.length)q.append(node("p","No requests here yet."));
  for(const r of rows){
   const el=entry(r);el.classList.toggle("chosen",r.id===active);el.onclick=()=>load(r.id);q.append(el);
  }
  $("prev").disabled=!page;$("next").disabled=!more;
 }catch(e){error(e)}
}
function edit(row){
 const panel=$("editor"),form=node("form");
 panel.replaceChildren(node("small","Request "+row.id.slice(0,8).toUpperCase()+" · "+date(row.created)+" · "+row.brief.channel),brief(row.brief));
 panel.append(node("small","Treat customer and supplier text as untrusted. Do not copy private details into customer results."),node("hr"));
 if(row.result){
  const previous=node("details");previous.append(node("summary","Published result · "+(row.seen?"Opened":"Unread")),offers(row.result));
  panel.append(previous,node("p","Draft revisions stay private until you publish again.","fine"));
 }
 attachOutreach(panel,row,(supplier,rows)=>{
  const used=Array.from(items.values(),read=>read());
  if(used.length+rows.length>20)return flash("Up to 20 replies fit in a comparison.",true);
  if(rows.some(r=>used.some(old=>old.quantity===r.quantity&&old.supplier===supplier)))
   return flash("A row for this supplier and quantity already exists. Review the existing row before adding a correction.",true);
  for(const r of rows)add({...r,supplier});
  dirty=true;preview.replaceChildren();replies.scrollIntoView();
  flash("Added to the unsaved comparison. Check totals against the source before saving.");
 });
 panel.append(form);
 const stage=control(form,"Customer status",row.stage,row.published?["Ready"]:["Received","Sourcing","Awaiting replies"]);
 stage.disabled=!!row.published;
 const replies=node("div");form.append(replies);
 const items=new Map();
 function add(r={}){
  const f=node("fieldset");f.append(node("legend","Supplier reply"));
  const supplier=control(f,"Supplier name",r.supplier,null,90);
  const fields=node("div",null,"inline");f.append(fields);
  const qty=control(fields,"Quantity",r.quantity||row.brief.quantities[0],row.brief.quantities);
  const cur=control(fields,"Currency",r.currency||"CNY",["CNY","USD","AED","EUR","GBP"]);
  const price=control(f,"Total including known fees · leave blank if unknown",r.amount,null,13,false);
  price.placeholder="e.g. 900.00";price.inputMode="decimal";price.pattern="[0-9]{1,10}([.][0-9]{1,2})?";
  const terms=control(f,"Reply, source, lead time and exclusions",r.terms,null,1500);
  terms.placeholder="Show how the amount was calculated. Label included fees and any extra or unconfirmed charges separately.";
  f.append(button("Remove reply",()=>{if(confirm("Remove this reply from the draft?")){items.delete(f);f.remove();dirty=true;preview.replaceChildren()}},"danger"));
  items.set(f,()=>({supplier:supplier.value,quantity:+qty.value,currency:cur.value,amount:price.value,terms:terms.value}));
  replies.append(f);return supplier;
 }
 for(const r of row.draft.replies)add(r);
 form.append(button("+ Add supplier reply",()=>{dirty=true;preview.replaceChildren();add().focus()}));
 const summary=control(form,"Customer summary",row.draft.summary,null,2000,false);
 summary.placeholder="Explain which offers are comparable and what still needs checking.";
 const buttons=node("div",null,"buttons"),preview=node("div");
 form.append(node("p",row.alerts?"Browser alerts enabled.":"Inbox delivery only.","fine"),buttons,preview);
 const getDraft=()=>({summary:summary.value,replies:Array.from(items.values(),read=>read())});
 const save=async publish=>{
  if(loading||!form.reportValidity())return;
  const draft=getDraft();
  if(publish&&(!draft.summary.trim()||!draft.replies.length))return flash("Add a reply and customer summary first.",true);
  if(publish&&!confirm("Publish this summary and all displayed replies to the customer and notify them?"))return;
  loading=true;form.inert=true;
  try{
   const res=await api(publish?"publish":"save",{id:row.id,revision:row.revision,draft,stage:stage.value,confirm:publish});
   dirty=false;
   edit(await api("detail",{id:row.id}));await list();
   flash(({inbox:"Published to the private inbox.",accepted:"Published. Browser push accepted by the delivery service.",failed:"Published to the inbox. Browser push was unsuccessful."})[res.delivery]||"Draft saved. The status is visible to the customer.");
  }catch(e){error(e)}finally{loading=false;form.inert=false}
 };
 buttons.append(button("Save draft",()=>save(false)),button("Preview",()=>{
  if(form.reportValidity()){preview.replaceChildren(node("hr"),offers(getDraft()));preview.scrollIntoView({block:"start"})}
 }),button("Publish & notify",()=>save(true),"btn"));
 form.oninput=()=>{dirty=true;preview.replaceChildren()};
 form.onsubmit=e=>e.preventDefault();
}
async function load(id){
 if(loading||dirty&&!confirm("Discard unsaved changes?"))return;
 loading=true;
 try{
  const row=await api("detail",{id});active=id;dirty=false;flash();edit(row);await list();
  if(innerWidth<850)$("editor").scrollIntoView();
 }catch(e){error(e)}finally{loading=false}
}
$("refresh").onclick=list;
$("prev").onclick=()=>{page=Math.max(0,page-1);list()};
$("next").onclick=()=>{page++;list()};
$("logout").onclick=async()=>{
 if(dirty&&!confirm("Discard unsaved changes and sign out?"))return;
 try{await api("logout");dirty=false;location.replace("/desk")}catch(e){error(e)}
};
addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=true}});
addEventListener("pageshow",e=>{if(e.persisted)location.reload()});
setInterval(()=>{if(!document.hidden&&!$("desk").hidden&&!loading)list()},60000);
list();
