const $=s=>document.querySelector(s), filters=$('#filters');
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
const time=v=>new Date(v).toLocaleTimeString();
function table(id,rows,empty){const t=$(id);if(!t)return;t.replaceChildren(...(rows.length?rows:[[empty]]).map(r=>{const tr=el('tr');r.forEach(v=>tr.append(el('td','',v)));return tr}))}
let last='never';
async function poll(){
  const st=$('#status');
  try{
    const r=await fetch('/api/live?'+new URLSearchParams(new FormData(filters)),{cache:'no-store',signal:AbortSignal.timeout(5000)});
    if(r.status==401){location.href='/login';return}
    if(!r.ok)throw Error(r.status);
    const d=await r.json();last=time(d.updated);st.className='';st.textContent='Live. Last update '+last;
    const mine=d.mine||[], role=document.body.dataset.role;
    const totals=d.sessions.reduce((a,s)=>[a[0]+s.taken,a[1]+s.capacity], [0,0]);
    const metrics=role==='participant'?[['Available sessions',d.sessions.filter(s=>s.active&&s.taken<s.capacity).length],['My check-ins',mine.length],['Seats available',totals[1]-totals[0]]]:[['Sessions shown',d.sessions.length],['Checked in',totals[0]],['Seats remaining',totals[1]-totals[0]]];
    $('#metrics').replaceChildren(...metrics.map(([k,v])=>{const c=el('div','metric');c.append(el('small','',k),el('strong','',v));return c}));
    $('#jars').replaceChildren(...(d.sessions.length?d.sessions.map(s=>{const c=el('div','session-card'),g=el('div','track'),w=el('div','fill');w.style.width=Math.min(100,s.taken/s.capacity*100)+'%';g.append(w);c.append(el('b','',s.title),el('small','',!s.active?'Closed':mine.includes(s.id)?'You are checked in':s.taken>=s.capacity?'Full':'Open'),g,el('div','',`${s.taken} / ${s.capacity} seats taken`));return c}):[el('p','','No sessions yet.')]));
    table('#rows',d.rows.map(x=>[x[0],x[1],x[2],time(x[3])]),'No check-ins match.');
    table('#audit',d.audit.map(x=>[time(x[0]),...x.slice(1)]),'No actions yet.');
    const sel=$('#codes');
    if(sel&&document.activeElement!==sel){const v=sel.value;sel.replaceChildren(...d.codes.map(c=>new Option(c[1],c[0])));if(v)sel.value=v}
  }catch(e){st.className='stale';st.textContent='Disconnected. Data may be stale. Last update '+last}
}
if(filters){filters.onsubmit=e=>e.preventDefault();(async function loop(){await poll();setTimeout(loop,2000)})()}
const kiosk=$('#kiosk');let pending={};
if(kiosk)kiosk.onsubmit=async e=>{
  e.preventDefault();const d=Object.fromEntries(new FormData(kiosk)),k=d.code+d.session_id;
  d.idem=pending[k]||=Date.now()+'-'+Math.random().toString(36).slice(2);
  const out=$('#result');let res;
  try{const r=await fetch('/api/checkin',{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':$('meta[name=csrf]').content},body:JSON.stringify(d)});
    res=await r.json();delete pending[k]}
  catch(x){res={status:'rejected',message:'No connection. Press Check in again; it is safe to retry.'}}
  out.replaceChildren(el('div','drop '+res.status,res.message));poll()
};
const left=$('#left');
if(left)setInterval(()=>{const s=Math.ceil((new Date(left.dataset.expires)-Date.now())/1000);left.textContent=s>0?`Expires in ${s}s`:'Expired. Get a new code.'},500);
