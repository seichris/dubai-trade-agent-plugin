const quotes = [
  {
    "id": "A",
    "text": "USD 840 from the Shenzhen factory to the Dubai terminal in 3 days. We accept these devices with installed batteries for this leg. Service ends at the terminal."
  },
  {
    "id": "B",
    "text": "Shenzhen factory to Dubai USD 990. Dubai to Rotterdam warehouse USD 1,110. Allow 8 days overall. Dubai transfer charged separately at a rate to be confirmed. Devices with installed batteries accepted on both legs."
  },
  {
    "id": "C",
    "text": "USD 2,350 from the Shenzhen factory to your Rotterdam warehouse via Dubai, including the transfer. Transit time 7 days. Standard cargo rates apply."
  }
];
const el = id => document.getElementById(id);
for (const {id,text} of quotes) {
  const p=document.createElement('p');
  p.textContent=id+' — '+text;
  el('sources').append(p);
}
const states=[
  [null,'No complete quote yet','Ask B how much the Dubai transfer costs. The other two prices still leave a gap.','Apply B’s $320 reply'],
  [320,'B covers both legs','B confirms the transfer. C is $70 lower only if it accepts the installed batteries.','Replay the same reply'],
  [320,'Still $2,420','The same reply has already been counted. Imagine choosing B, then receiving a correction.','Apply the $350 correction'],
  [350,'Review the decision again','The correction replaces $320 with $350. The earlier selection needs fresh approval. Nothing has been booked.','Start over']
];
let index=0;
el('next').onclick=()=>{
  index=(index+1)%states.length;
  const [fee,title,reason,label]=states[index];
  el('cost').textContent='$'+(990+1110+(fee??0)).toLocaleString('en-US');
  el('scope').textContent=fee===null?'Transfer fee unknown':'Includes $'+fee+' transfer';
  el('result').textContent=title;
  el('reason').textContent=reason;
  el('step').textContent='0'+(index+1)+' / 04';
  el('next').textContent=label;
};

const examples = [
  ["您好！请报价100、500、1000个定制飞机盒，内尺寸140 × 100 × 55毫米，E瓦楞牛皮纸，单色印刷。请分列单价、起订量、打样费、刀模费、税费和到深圳的运费，注明装箱尺寸、毛重、交期和报价有效期。谢谢！",
   "Could you quote 100, 500 and 1,000 kraft E-flute mailers, 140 × 100 × 55 mm inside, printed in one colour? Please separate unit price, MOQ, sample, die, tax and delivery to Shenzhen. Include carton size, gross weight, lead time and quote validity."],
  ["您好！请报价100和500个铝外壳的激光打标服务，单面标志20 × 8毫米。请分列单价、最低收费、打样费、税费和深圳市内运费，并说明交期和报价有效期。谢谢！",
   "Please quote laser marking for 100 and 500 aluminium cases, one 20 × 8 mm logo per case. Separate unit price, minimum charge, sample fee, tax and local Shenzhen delivery. Include lead time and quote validity."],
  ["您好！请报价在深圳对500台自行车码表进行出货前抽检，检查外观、开机和包装。请说明抽样方案、报告内容、最低收费、差旅费、税费、最早可安排日期和报价有效期。谢谢！",
   "Could you quote a pre-shipment inspection of 500 bike computers in Shenzhen? Check finish, power-on and packaging. Specify sampling plan, report contents, minimum fee, travel, tax, availability and quote validity."]
];
let language = 'zh', mass = 0.25, catalog = [];
function preview() {
  el('message').lang=language;
  el('message').textContent=examples[el('job').selectedIndex][language==='zh'?0:1];
  el('copy').textContent='Copy draft';
}
function toggle(id,fn) {
  for(const button of el(id).children)button.onclick=()=>{
    for(const option of el(id).children)option.setAttribute('aria-pressed',String(option===button));
    fn(button.value);
  };
}
el('job').onchange=preview;
toggle('languages',value=>{language=value;preview()});
preview();
el('copy').onclick=async()=>{
  try{await navigator.clipboard.writeText(el('message').textContent);el('copy').textContent='Copied'}
  catch{el('copy').textContent='Select the text to copy'}
};
function renderPrices(){
  const place=el('destination').value,us=place==='US';
  const lane=us?'dubai-us':'dubai-eu';
  el('browse').href='rates.html?lane='+lane+(us?'':'&country='+place)+'&kg='+mass;
  const rows=catalog.filter(r=>r.kg===mass&&r.lane===lane&&(us||r.countries?.includes(place))&&
    (r.provider==='DHL Express'||r.basis.startsWith('Express Saver')));
  el('prices').replaceChildren();
  for(const r of rows.sort((a,b)=>a.aed-b.aed)){
    const row=document.createElement('a'),price=document.createElement('strong');
    row.href=r.source;row.target='_blank';row.rel='noopener noreferrer';
    row.textContent=r.provider==='UPS'?'UPS Express Saver':'DHL Express Worldwide';
    price.textContent='AED '+r.aed.toFixed(2);
    row.append(price);el('prices').append(row);
  }
  const note=document.createElement('small');
  note.textContent=rows.length?(mass===0.25?'Billed at 500 g. ':'')+'Base rates before fees. Check box dimensions.':'No current list rates available. Check the catalogue.';
  el('prices').append(note);
}
toggle('weights',value=>{mass=Number(value);renderPrices()});
el('destination').onchange=renderPrices;
fetch("https://dubai-trade-public-rates.wimyz8pp.workers.dev/",{credentials:"omit",referrerPolicy:"no-referrer",signal:AbortSignal.timeout(12000)})
  .then(r=>r.json()).then(data=>{catalog=data.rates;renderPrices()}).catch(()=>{catalog=[];renderPrices()});

// Pass the draft within this tab. The URL and the initial HTTP request contain no specifications.
el('begin').onsubmit=()=>{
  try{sessionStorage.setItem('sourcingItem', el('item').value.trim())}catch{}
};
