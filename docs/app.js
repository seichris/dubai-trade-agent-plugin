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
