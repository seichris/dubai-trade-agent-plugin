import {$,node} from "./inbox.js";
import {examples,lookup} from "./assistant.mjs";
let context={},busy=false;
function choices(target,items){
 for(const item of items){
  const button=node("button",item);
  button.onclick=()=>ask(item);
  target.append(button);
 }
}
function quote(row){
 const card=node("article",null,"quote"),source=node("a","Provider source ↗ · Checked "+row.observed);
 source.href=row.source;source.target="_blank";source.rel="noopener noreferrer";
 card.append(node("strong",row.provider),node("b",row.value),node("p",row.scope),node("small",row.note),node("br"),source);
 return card;
}
function render(reply,box,raw){
 box.replaceChildren(node("span","JeebLana · Public prices", "label"),node("p",reply.message));
 const extra=node("details");
 extra.append(node("summary","Show "+(reply.rows.length-3)+" more rates"));
 reply.rows.forEach((row,i)=>(i<3?box:extra).append(quote(row)));
 if(reply.rows.length>3)box.append(extra);
 const tools=node("div",null,"tools"),request=node("a","Review a supplier request →","btn"),link=node("a","Browse rates");
 link.href=reply.link;request.href="/requests";
 request.onclick=ev=>{
  if(ev.ctrlKey||ev.metaKey||ev.shiftKey)return;
  try{sessionStorage.setItem("jeeb.brief",JSON.stringify(reply.brief))}catch{}
 };
 const project=node("a","Plan with AI →");
 project.href="/projects";
 project.onclick=()=>{try{sessionStorage.setItem("jl.idea",raw)}catch{}};
 tools.append(project,request,link);
 box.append(node("small","JeebLana fee · AED 0 during the pilot. Review and approve the brief before anything is sent."),tools);
 if(reply.options.length){
  const options=node("div",null,"choices");
  choices(options,reply.options);box.append(options);
 }
}
async function ask(text){
 const raw=text.trim();
 if(!raw||busy)return;
 busy=true;
 const user=node("p",raw,"question"),box=node("div","Checking the public catalogue…","sheet answer");
 $("starters").hidden=true;$("restart").hidden=false;$("restart").disabled=true;
 $("question").value="";$("ask").querySelector("button").disabled=true;
 $("dialogue").append(user,box);
 user.scrollIntoView({block:"start"});
 try{
  const res=await fetch("/api/rates",{credentials:"omit",signal:AbortSignal.timeout(11000)});
  if(!res.ok)throw Error();
  const reply=lookup(raw,(await res.json()).rates,context);
  context=reply.ctx;render(reply,box,raw);
 }catch{
  render({message:"I couldn’t load the catalogue. You can try again or prepare a request.",brief:{spec:raw},link:"/rates",options:[],rows:[]},box,raw);
 }finally{
  busy=false;$("restart").disabled=false;$("ask").querySelector("button").disabled=false;
 }
}
$("ask").onsubmit=e=>{e.preventDefault();ask($("question").value)};
$("restart").onclick=()=>{context={};$("dialogue").replaceChildren();$("starters").hidden=false;$("restart").hidden=true;$("question").value="";$("question").focus()};
choices($("starters"),examples);
let initial="";
try{initial=sessionStorage.getItem("jeeb.question")||"";sessionStorage.removeItem("jeeb.question")}catch{}
if(initial)ask(initial.slice(0,500));
