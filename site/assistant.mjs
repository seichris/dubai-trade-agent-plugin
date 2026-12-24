// Match only published price units. Never interpolate a missing weight or volume band.
export const examples=["250 g with a battery to Germany","500 kraft mailer boxes","Storage in Dubai","Air from China to Dubai","Find a Taobao supplier"];
const cities={berlin:"Germany",munich:"Germany",paris:"France",madrid:"Spain",stockholm:"Sweden",amsterdam:"Netherlands",rome:"Italy",milan:"Italy",rotterdam:"Netherlands",vienna:"Austria",prague:"Czech Republic",warsaw:"Poland","new york":"United States","los angeles":"United States"};
const amount=n=>"AED "+n.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
const names={boxes:"Packaging",warehouse:"Warehousing",fulfilment:"Pick and pack",courier:"Local courier","cn-dubai":"China → Dubai","dubai-us":"Dubai → US","dubai-eu":"Dubai → EU"};
const publicRow=r=>["verified","reviewed"].includes(r.state)&&Number.isFinite(r.aed)&&r.aed>=0&&/^https:\/\//.test(r.source);
function target(q,rates){
 const countries=new Set(rates.filter(r=>r.lane==="dubai-eu").flatMap(r=>r.countries||[r.country]).filter(Boolean));
 const matches=[...countries].filter(c=>q.includes(c.toLowerCase()));
 for(const [city,country] of Object.entries(cities))if(q.includes(city))matches.push(country);
 if(/\b(?:usa|us|united states|america|u\.s\.a?)\b/.test(q.replace(/\b(?:give|show|tell|help|send) us\b/g,"")))matches.push("United States");
 return [...new Set(matches)];
}
export function lookup(raw,rates,previous={}){
 const q=raw.toLowerCase().replace(/(\d),(?=\d{3}\b)/g,"$1").trim();
 const dests=target(q,rates),destination=dests[0];
 const weights=[...q.matchAll(/(\d+(?:\.\d+)?)\s*(kg|kilos?|kilograms?|g|grams?)\b/g)];
 const weight=weights.length?Number(weights[0][1])*(weights[0][2][0]==="g"?0.001:1):null;
 const china=/\b(china|shenzhen|guangzhou|yiwu|shanghai|taobao|1688|aliexpress)\b/.test(q);
 const uae=/\b(dubai|uae|abu dhabi|sharjah|ajman)\b/.test(q);
 const boxes=/\b(mailer[s]?|box(?:es)?|packaging|cartons?|sleeves?)\b/.test(q);
 const storage=/\b(storage|warehouse|warehousing|shelf|pallets?)\b/.test(q);
 const fulfil=/\b(fulfil[l]?ment|pick and pack|pick & pack|pick pack)\b/.test(q);
 const shipping=/\b(ship|shipping|air|sea|courier|parcel|freight|postage|deliver|delivery|send|ups|dhl)\b/.test(q);
 const unknownTarget=shipping&&!destination&&!china&&/\bto\s+(?!dubai|uae|the uae|abu dhabi|sharjah|ajman|europe|the eu|eu\b|send|ship|deliver|courier|post)[a-z]/.test(q);
 const region=/\b(eu|europe)\b/.test(q);
 const knownOutside=/\b(uk|london|united kingdom|switzerland|norway|canada|australia|india|qatar|bahrain|kuwait|oman|saudi|riyadh|jeddah|ksa|japan|singapore|pakistan)\b/.test(q);
 const supply=/\b(suppliers?|factories|factory|sourcing|taobao|aliexpress|1688|manufactur\w+|engraving|inspection)\b/.test(q);
 let lane=storage?"warehouse":fulfil?"fulfilment":boxes&&!weight?"boxes":destination?destination==="United States"?"dubai-us":"dubai-eu":region?"dubai-eu":china&&shipping?"cn-dubai":shipping&&uae?"courier":"";
 const fragment=/^(?:and |what about |how about |instead |for |to )?(?:\d+(?:\.\d+)?\s*(?:kg|g|kilograms?|grams?|units?|boxes)?|with (?:a )?(?:lithium )?batter(?:y|ies)|air|sea|dhl|ups|express|same day|next day|by air|by sea)[.?! ]*$/.test(q);
 if(!lane&&fragment)lane=previous.lane||"";
 const outbound=lane.startsWith("dubai-");
 const follow=previous.lane&&(fragment||outbound&&previous.lane.startsWith("dubai-")&&(!weight||!destination));
 const country=destination||(outbound&&!region&&follow?previous.country:"");
 const kg=weight??(follow?previous.kg:null);
 const battery=/lithium|batter|bicino/.test(q)||!!(follow&&previous.battery);
 const tiers=lane==="boxes"?[...new Set((q.replace(/\d+(?:\.\d+)?\s*[x×]\s*\d+(?:\.\d+)?(?:\s*[x×]\s*\d+(?:\.\d+)?)?/g,"").match(/\b\d{1,7}\b(?!\s*(?:mm|cm|kg|g|x|×|days?|weeks?|colou?rs?))/g)||[]).filter(n=>n!=="1688"&&Number(n)>0))]:[];
 const quantity=tiers.length===1?Number(tiers[0]):null;
 const ctx={lane,country,kg,battery,quantity};
 const brief={kind:lane==="boxes"?"Packaging":storage||fulfil||lane==="warehouse"||lane==="fulfilment"?"Service":lane?"Freight":"Product",
  item:lane?names[lane]:raw.trim().slice(0,100),spec:raw.trim(),quantities:tiers.slice(0,6).join(", ")};
 if(outbound&&country)brief.spec+="\nRoute for review: Dubai → "+country+(kg?" · "+kg+" kg":"")+(battery?" · confirm battery acceptance":"");
 const answer=(message,rows=[],options=[])=>({ctx,brief,message,options,rows,link:lane?"/rates?"+new URLSearchParams({lane,...(country&&lane==="dubai-eu"?{country}:{}),...(kg&&outbound?{kg}:{})}):"/rates"});
 if(/^(?:pricing|fees?|what (?:do you|does jeeblana) charge|how much (?:is|does) jeeblana(?: cost)?)[?.! ]*$/.test(q))return answer("JeebLana charges AED 0 during the pilot. Provider charges and shipping are separate. We don’t collect order payments.");
 if(tiers.length>1)return answer("Check one quantity at a time for exact price bands, or send all quantities in one supplier brief.",[],tiers.slice(0,5).map(n=>n+" boxes"));
 if(knownOutside||unknownTarget||dests.length>1||weights.length>1||china&&destination||/\bfrom (?:the )?(?:usa?|germany|france|europe|italy)\b|\bto (?:china|shenzhen|guangzhou)\b/.test(q)){
  return answer("I can’t match that entire route or combination to a single price. Check one leg and one packed weight at a time, or request a custom quote.",[],examples.slice(0,2));
 }
 if(!lane||supply&&!shipping&&!boxes){
  return answer(supply||china?"A seller needs to confirm this. I can prepare a brief for the sourcing team. You’ll review it before sending, then receive replies in your private inbox.":"I can check UAE packaging, storage, fulfilment and courier rates, China to Dubai freight, and parcels from Dubai to the EU or US. For a new product or service, request supplier quotes.",[],examples.slice(0,3));
 }
 if(!rates.length)return answer("The rate catalogue is temporarily unavailable. Please try again or prepare a supplier request.");
 if(outbound&&!country)return answer("Which EU destination should I check from Dubai?",[],["Germany","France","Sweden"]);
 if(outbound&&!kg)return answer("What is the packed weight of one parcel to "+country+"?",[],["250 g","500 g","1 kg"]);
 let rows=rates.filter(r=>publicRow(r)&&(r.lane==="uae"?r.category:r.lane)===lane);
 let intro=names[lane]+" · UAE reference prices. The billing units and conditions vary.";
 if(outbound){
  rows=rows.filter(r=>r.kg===kg&&(lane==="dubai-us"||r.countries?.includes(country)||r.country===country));
  intro="Dubai → "+country+" · "+kg+" kg packed. Base prices only. Dimensions, surcharges and import charges can change the total.";
 }else if(lane==="cn-dubai"){
  intro="China → Dubai. Each price has a different billing basis. Confirm freight, handling and taxes before combining costs.";
  if(/\bsea\b/.test(q))rows=rows.filter(r=>r.mode==="sea"||/sea|m³/i.test(r.basis));
  else if(kg||battery||/\bair\b/.test(q))rows=rows.filter(r=>r.mode!=="sea"&&!/sea|m³/i.test(r.basis));
  rows=rows.filter(r=>{
    if(r.kg)return !kg||r.kg===kg;
    if(r.minKg&&kg&&r.minKg>kg)return false;
    if(r.provider==="Cargix"&&r.mode==="air"){
      if(battery&&!/batter/i.test(r.basis))return false;
      if(kg)return kg<=15?/up to 15/i.test(r.basis)&&!(kg<=1&&/each next/i.test(r.basis)):kg>=100?/100 kg/i.test(r.basis):/16 to 99/i.test(r.basis);
    }
    return true;
  });
 }else if(lane==="boxes"){
  rows=rows.filter(r=>!quantity||(!r.quantity||quantity===r.quantity)&&(!r.minQty||quantity>=r.minQty));
  if(/custom|printed|logo/.test(q)&&!/unprinted/.test(q))rows=rows.filter(r=>!/unprinted/i.test(r.basis));
  if(/mailer/.test(q))rows=rows.filter(r=>/mailer/i.test(r.basis));
  if(/kraft/.test(q))rows=rows.filter(r=>/kraft/i.test(r.basis));
  if(/unprinted/.test(q))rows=rows.filter(r=>/unprinted/i.test(r.basis));
  intro="UAE packaging benchmarks"+(quantity?" · "+quantity.toLocaleString("en-US")+" pieces":"")+". Confirm size, material, print, tooling and delivery with the seller. These are local alternatives, not Chinese factory quotes.";
 }else if(lane==="courier"){
  if(/same.day/.test(q))rows=rows.filter(r=>/same.day/i.test(r.basis));
  if(/next.day/.test(q))rows=rows.filter(r=>/next (business )?day/i.test(r.basis));
  if(kg)intro+=" Check that the provider accepts "+kg+" kg.";
 }
 if(/\b(ups|dhl|fedex|aramex)\b/.test(q))rows=rows.filter(r=>[r.provider,r.carrier].some(p=>p&&q.includes(p.toLowerCase().split(" ")[0])));
 if(!rows.length)return answer("No current public match for this specification. I won’t substitute another weight or quantity. Prepare a request to check with a provider.");
 if(outbound)rows.sort((a,b)=>a.aed-b.aed);
 if(battery&&lane!=="boxes")intro+=" Lithium battery acceptance is unconfirmed. Request written approval for the exact device.";
 return answer(intro,rows.map(r=>{
  let value=(r.from?"From ":"")+amount(r.aed)+(r.highAed?" – "+amount(r.highAed):"");
  if(r.feeAed)value+=" + "+amount(r.feeAed)+" per shipment";
  if(quantity&&/per piece/i.test(r.basis)){
   const total=price=>amount(Math.round(price*100)*quantity/100);
   value+=" × "+quantity+" = "+(r.from?"from ":"")+total(r.aed)+(r.highAed?" – "+total(r.highAed):"");
  }
  return {value,provider:r.provider,scope:r.basis+(r.minQty?" · minimum "+r.minQty:""),note:r.check,source:r.source,observed:r.observed};
 }),outbound?["250 g","500 g","1 kg"].filter(x=>!x.startsWith(kg<1?String(kg*1000):String(kg))):[]);
}
