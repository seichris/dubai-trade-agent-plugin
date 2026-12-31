import {api,node,badge,flash} from "./inbox.js";

const time=value=>new Date(value).toLocaleString();
const button=(label,fn,cls="back")=>{
 const b=node("button",label,cls);
 b.type="button";b.onclick=fn;return b;
};
function field(target,label,value,max){
 const box=node("label",label),el=node(max>180?"textarea":"input");
 el.maxLength=max;el.value=value||"";
 if(el.tagName==="TEXTAREA")el.rows=4;
 box.append(el);target.append(box);return el;
}
function details(label){
 const box=node("details");box.append(node("summary",label));return box;
}
export function attachOutreach(target,row,useRows){
 const id=row.id;
 const container=node("section",null,"outreach");
 target.append(container,node("hr"));
 let inFlight=false;
 const fetchState=async()=>{
  if(inFlight)return;
  inFlight=true;
  try{render(await api("outreach",{action:"get",id}))}
  catch(e){flash(e.message,true)}
  finally{inFlight=false}
 };
 async function change(data){
  if(inFlight||!container.isConnected)return;
  inFlight=true;container.inert=true;
  try{
   await api("outreach",{...data,id});
   flash("Saved to the private sourcing desk.");
   render(await api("outreach",{action:"get",id}));
  }catch(e){flash(e.message,true)}
  finally{inFlight=false;container.inert=false}
 }
 function render({kit,shops,replies,published}){
  const line=node("div",null,"line");
  line.append(node("h3","Taobao outreach"),button("Refresh outreach",fetchState));
  container.replaceChildren(line);
  if(!kit&&published){container.append(node("small","Published request · Outreach closed."));return}
  container.append(badge(published?"Published · Automation stopped":!kit?"Queued for preparation":kit.hold?"On hold":shops.length+" of 5 shops"),
    node("p","Private operator notes. Only submitted specifications go to suppliers. Check all quote details before publishing.","fine"));
  if(kit?.hold)container.append(node("p",kit.hold));
  if(!published){
   const edit=details(kit?"Search and Chinese enquiry":"Prepare manually");
   const search=field(edit,"Search terms",kit?.search,160),rfq=field(edit,"Chinese enquiry",kit?.rfq,2000);
   edit.append(button("Save preparation",()=>change({action:"prepare",search:search.value,rfq:rfq.value,version:kit?.version||0,hold:kit?.hold||""})));
   container.append(edit);
   if(kit)container.append(button(kit.hold?"Resume outreach":"Pause outreach",()=>{
    if(kit.hold&&!confirm("Resume automatic supplier outreach for this brief?"))return;
    change({action:"prepare",version:kit.version,search:kit.search,rfq:kit.rfq,hold:kit.hold?"":"Paused by operator"});
   }));
  }
  for(const s of shops){
   const card=node("article",null,"offer"),head=node("div",null,"line");
   const shop=node("a",s.shop+" ↗");shop.href="https://item.taobao.com/item.htm?id="+s.listing;shop.target="_blank";shop.rel="noopener noreferrer";
   head.append(shop,badge(s.phase));card.append(head);
   if(s.phase==="Unconfirmed")card.append(node("strong","Check chat history before any further contact."));
   if(s.note)card.append(node("p",s.note));
   if(s.checked)card.append(node("small","Checked "+time(s.checked)));
   if(s.message){
    const receipt=details("Outgoing message · "+(s.confirmed?"confirmed":"reserved"));
    receipt.append(node("p",s.message),node("small",s.evidence||"Delivery has not been verified."));card.append(receipt);
   }
   for(const reply of replies.filter(r=>r.listing===s.listing)){
    const info=details("Reply · "+time(reply.created)+(reply.review?"":" · Awaiting review"));
    info.append(node("p",reply.body));
    const review=reply.review;
    if(review){
     info.append(node("strong",review.summary));
     if(review.followup)info.append(node("p","Suggested question · "+review.followup));
     for(const r of review.rows)info.append(node("p",r.quantity+" units · "+(r.amount?r.currency+" "+r.amount:"Total unknown")+" · "+r.terms));
     if(review.rows.length)info.append(button("Add to editable comparison",()=>useRows(s.shop,review.rows)));
    }
    card.append(info);
   }
   if(s.phase!=="Closed"){
    const manual=details("Add a reply or close this shop");
    const body=field(manual,"Relevant supplier reply only. Omit names, addresses, links and contact details.","",2000);
    manual.append(button("Save reply for review",()=>change({action:"reply",listing:s.listing,version:s.version,body:body.value}),"movie"),
     button("Close shop",()=>{
      if(confirm("Stop monitoring this shop for this request?"))change({action:"shop",listing:s.listing,version:s.version,shop:s.shop,phase:"Closed",note:s.note});
     },"danger"));
    card.append(manual);
   }
   container.append(card);
  }
  if(kit&&!kit.hold&&!published&&shops.length<5){
   const add=details("Shortlist a shop");
   const shop=field(add,"Verified shop name","",90),listing=field(add,"Taobao item ID","",22);
   add.append(button("Add to shortlist",()=>change({action:"shop",version:0,listing:listing.value.trim(),shop:shop.value.trim(),phase:"Shortlisted",note:"Added by operator"})));
   container.append(add);
  }
 }
 fetchState();
}
