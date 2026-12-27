// Orthographic projection. Latitude rings in coasts.json are derived from
// Natural Earth 1:110m Land (public domain), longitudes rounded to 0.1°.
(() => {
  const globe = document.querySelector('#globe');
  const ctx = globe.getContext('2d');
  if (!ctx) return;
  const buttons = [...document.querySelectorAll('#markets button')];
  const rad = Math.PI / 180;
  const shenzhen = [114.06,22.54,'Shenzhen'];
  const dubai = [55.27,25.20,'Dubai'];
  const cities = {
    berlin: [13.41,52.52,'Berlin',62,27],
    nairobi: [36.82,-1.29,'Nairobi',67,17],
    newyork: [-74.01,40.71,'New York',19,43]
  };
  let city = cities.berlin, lon = city[3], lat = city[4], drift = 0;
  let startedAt = performance.now();
  let width, height, radius, frame, drag, visible = true;
  const media = matchMedia('(prefers-reduced-motion: reduce)');
  const land = [];
  function vector(lng,phi) {
    const k = Math.cos(phi*rad);
    return [k*Math.sin(lng*rad),Math.sin(phi*rad),k*Math.cos(lng*rad)];
  }
  function draw() {
    const cx = width/2, cy = height/2, r = radius;
    const a = (lon+drift)*rad, ca = Math.cos(a), sa = Math.sin(a);
    const cb = Math.cos(lat*rad), sb = Math.sin(lat*rad);
    function project([x,y,z], lift = 1) {
      const t = x*sa+z*ca;
      return [cx+r*lift*(x*ca-z*sa),cy-r*lift*(y*cb-t*sb),y*sb+t*cb];
    }
    function circle(x,y,size,fill) {
      ctx.fillStyle=fill; ctx.beginPath(); ctx.arc(x,y,size,0,Math.PI*2); ctx.fill();
    }
    ctx.clearRect(0,0,width,height);
    const wash=ctx.createRadialGradient(cx-r*.26,cy-r*.38,r*.08,cx,cy,r);
    wash.addColorStop(0,'#ffffff'); wash.addColorStop(.75,'#eef2ff'); wash.addColorStop(1,'#d7e0ff');
    ctx.save(); ctx.shadowColor='#526df332'; ctx.shadowBlur=r*.17; ctx.shadowOffsetY=r*.06;
    circle(cx,cy,r,wash); ctx.restore();
    // The graticule rotates with the land and disappears behind the horizon.
    ctx.lineWidth=.75; ctx.strokeStyle='#7c91dd32'; ctx.beginPath();
    function line(makePoint,start,end) {
      let drawing=false;
      for(let d=start;d<=end;d+=2){
        const [x,y,z]=project(makePoint(d));
        if(z>0) drawing ? ctx.lineTo(x,y) : ctx.moveTo(x,y);
        drawing=z>0;
      }
    }
    for(let i=-75;i<=75;i+=15) line(d=>vector(d,i),-180,180);
    for(let i=-180;i<180;i+=15) line(d=>vector(i,d),-90,90);
    ctx.stroke();
    ctx.fillStyle='#8495ec'; ctx.beginPath();
    for(const point of land){
      const [x,y,z]=project(point);
      if(z<.045) continue;
      const size=r*.006*(.44+.56*z);
      ctx.moveTo(x+size,y); ctx.arc(x,y,size,0,2*Math.PI);
    }
    ctx.fill();
    const travel = media.matches ? 2 : Math.min(2,(performance.now()-startedAt)/1050);
    function route(from,to,color,leg) {
      const start=vector(...from), end=vector(...to);
      const angle=Math.acos(start.reduce((sum,n,i)=>sum+n*end[i],0));
      ctx.beginPath(); let started=false, marker;
      for(let i=0;i<=96;i++){
        const f=i/96;
        const v=start.map((n,k)=>(n*Math.sin((1-f)*angle)+end[k]*Math.sin(f*angle))/Math.sin(angle));
        const [x,py,z]=project(v,1+.085*Math.sin(Math.PI*f));
        const y=py-r*.17*Math.sin(Math.PI*f);
        if(z>0 && Math.round((travel-leg)*96)===i) marker=[x,y];
        if(z>0) started ? ctx.lineTo(x,y) : ctx.moveTo(x,y);
        started=z>0;
      }
      ctx.strokeStyle=color; ctx.lineWidth=2.5; ctx.stroke();
      if(marker){circle(...marker,6,'white');circle(...marker,4,color);}
    }
    route(shenzhen,dubai,'#405bee',0); route(dubai,city,'#8051d6',1);
    const font=Math.max(12,Math.min(15,width/36));
    function pin(point,offset,primary=false) {
      const [x,y,z]=project(vector(...point));
      if(z<=0) return;
      const color=primary?'#2943e4':'#152856';
      circle(x,y,13,color+'25'); circle(x,y,7,'white'); circle(x,y,4.8,color);
      ctx.font='600 '+font+'px Arial, sans-serif';
      const w=ctx.measureText(point[2]).width+22,h=font+15;
      const left=Math.max(2,Math.min(x-w/2,width-w-2));
      const top=Math.max(2,Math.min(y+offset*(h/2+14)-h/2,height-h-2));
      ctx.save(); ctx.shadowColor='#182b662b'; ctx.shadowBlur=10;ctx.shadowOffsetY=3;
      ctx.fillStyle=primary?color:'white';ctx.beginPath();ctx.roundRect(left,top,w,h,9);ctx.fill();ctx.restore();
      ctx.fillStyle=primary?'white':color;ctx.textAlign='center';ctx.textBaseline='middle';
      ctx.fillText(point[2],left+w/2,top+h/2+1);
    }
    pin(shenzhen,1);pin(dubai,city===cities.nairobi?-1:1,true);pin(city,city===cities.nairobi?1:-1);
  }
  function animate() {
    cancelAnimationFrame(frame);
    if(!visible) return;
    if(media.matches){lon=city[3];lat=city[4];if(!drag)drift=0;}
    lon+=(city[3]-lon)*.14;lat+=(city[4]-lat)*.14;
    if(!drag)drift*=.86;
    draw();
    if(!drag && ((!media.matches && performance.now()-startedAt<2100) || Math.abs(lon-city[3])+Math.abs(lat-city[4])+Math.abs(drift)>.04))
      frame=requestAnimationFrame(animate);
  }
  function resize(){
    width=globe.clientWidth;height=globe.clientHeight;radius=height*.447;
    const scale=Math.min(devicePixelRatio,2.5);
    globe.width=Math.round(width*scale);globe.height=Math.round(height*scale);
    ctx.setTransform(scale,0,0,scale,0,0);animate();
  }
  buttons.forEach(button=>button.addEventListener('click',()=>{
    city=cities[button.value];
    startedAt=performance.now();
    document.querySelector('#item').placeholder = {berlin:'250 g to Germany',nairobi:'250 g to Nairobi',newyork:'500 g to the US'}[button.value];
    buttons.forEach(other=>other.setAttribute('aria-pressed',String(other===button)));
    document.querySelector('#itinerary').textContent='Example route · Shenzhen → Dubai → '+city[2];
    animate();
  }));
  globe.onpointerdown=e=>{
    drag={x:e.clientX,lon:drift};globe.setPointerCapture(e.pointerId);
  };
  globe.onpointermove=e=>{
    if(!drag)return;
    drift=Math.max(-90,Math.min(90,drag.lon+(drag.x-e.clientX)*120/width));
    animate();
  };
  globe.onlostpointercapture=()=>{drag=null;animate()};
  new ResizeObserver(resize).observe(globe);
  new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;animate()}).observe(globe);
  resize();
  fetch('coasts.json').then(r=>r.json()).then(rings=>{
    rings.forEach((xs,i)=>{
      const phi=i-88,step=1.23/Math.cos(phi*rad);
      for(let j=0;j<xs.length;j+=2){
        for(let x=Math.ceil(xs[j]/step)*step;x<xs[j+1];x+=step)land.push(vector(x,phi));
      }
    });
    animate();
  }).catch(()=>{ /* The graticule and routes still work offline. */ });
})();
