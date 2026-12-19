'use strict';
const byId = id => document.getElementById(id);
const provider = id => providers.find(p => p.id === id);
const presets = {
  bot:{ram:1,cpu:0.25,disk:5,arch:'any',access:'managed',ipv4:'flex'},
  hermes:{ram:2,cpu:1,disk:10,arch:'any',access:'root',ipv4:'flex'},
  website:{ram:1,cpu:0.5,disk:10,arch:'any',access:'managed',ipv4:'public'},
  worker:{ram:2,cpu:1,disk:10,arch:'any',access:'managed',ipv4:'flex'}
};
const initial = () => ({profile:{...presets.bot,preset:'bot',card:'nocard',purpose:'personal'},chain:[],confirmed:{},expiry:{},settings:{interval:'60',failures:'3',backup:'24 hours',approval:'Manual approval'}});
const key='free-vps-switchboard.v1';
const readState=()=>{
  const base=initial();
  try{
    const saved=JSON.parse(localStorage.getItem(key)||'null');
    if(!saved) return base;
    return {...base,profile:{...base.profile,...saved.profile},settings:{...base.settings,...saved.settings},chain:[...new Set((saved.chain||[]).filter(id=>provider(id)))],confirmed:saved.confirmed||{},expiry:saved.expiry||{}};
  }catch{return base}
};
let state=readState(), category='all', generated=false, planContent='';
let demo={phase:'ready',primary:'oci-arm',standby:'altare'},demoOptionsReady=false;
function persist(){try{localStorage.setItem(key,JSON.stringify(state));}catch{}}
const esc = s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const dateNow=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
const today=()=>{const a=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());return ['year','month','day'].map(t=>a.find(x=>x.type===t).value).join('-')};
const daysLeft = str => str && /^\d{4}-\d{2}-\d{2}$/.test(str) ? Math.round((Date.parse(str+'T00:00:00Z')-Date.parse(today()+'T00:00:00Z'))/86400000):null;
const finite = p=>p.type==='trial'||p.type==='limited'||p.id==='hax'||p.id==='woiden';
function evaluate(p,profile,deadline,confirmation=false){
  const blocked=[], checks=[];
  if(p.id==='freemach') blocked.push('Published capacity is full');
  if(profile.card==='nocard'&&p.card==='required') blocked.push('Payment card / billing method required');
  if(profile.card==='nocard'&&p.card==='conditional') checks.push('Verify no-card eligibility');
  if(profile.access==='root'&&p.kind!=='VM') blocked.push('Managed runtime, not full VPS');
  if(profile.arch!=='any'){
    if(p.arch==='unknown'||p.arch==='both') checks.push('Confirm selected image / runtime architecture');
    else if(profile.arch!==p.arch) blocked.push('Incompatible CPU architecture');
  }
  if(profile.ipv4==='public'){
    if(p.ipv4==='no'||p.ipv4==='nat') blocked.push('No dedicated public IPv4 included');
    if(p.ipv4==='paid') blocked.push('Public IPv4 exceeds recurring free allowance');
    if(p.ipv4==='verify') checks.push('Confirm public IPv4 at ₹0');
  }
  for(const [resource,have,need] of [['RAM',p.ram,profile.ram],['CPU',p.cores,profile.cpu],['Disk',p.disk,profile.disk]]){
    if(have===null) checks.push(resource+' limit depends on allocation / credits');
    else if(have<need) blocked.push('Insufficient '+resource+' ('+have+' < '+need+')');
  }
  if(p.type==='community') checks.push('Confirm current allocation, permitted use and maintenance / renewal rules');
  if(p.id==='student') checks.push('Verify current student eligibility');
  if(profile.purpose==='commercial'&&(p.id==='student'||p.type==='community')) checks.push('Confirm commercial use is expressly permitted');
  if(p.type==='trial'||p.type==='limited') checks.push('Confirm remaining eligible time, credits, ancillary charges and usage terms');
  if(p.id==='gcp') checks.push('Check all network / disk costs and monthly limits');
  if(p.group==='Oracle') checks.push('Check home-region capacity, idle-reclaim risk and all shared quotas');
  if(p.kind==='Container') checks.push('Confirm runtime, port, outbound network and persistence');
  const left=daysLeft(deadline);
  if(left!==null && left<=0) blocked.push('Entered expiry / renewal deadline reached');
  if(left!==null && left>0 && left<=7) checks.push('Deadline within '+left+' day(s); prepare exit now');
  if(finite(p)&&!deadline) checks.push('Record actual expiry / renewal deadline before relying on it');
  // Confirmation is user attestation only; it never overrides hard conflicts or expiry.
  const ready=Boolean(confirmation)&&blocked.length===0&&(!finite(p)||!!deadline)&&!(left!==null&&left<=0);
  return {status:blocked.length?'bad':checks.length?'warn':'ok',blocked,checks,ready,left};
}
const fit = p=>evaluate(p,state.profile,state.expiry[p.id],state.confirmed[p.id]);
const fitLabel = f=>f.status==='bad'?'Blocked':f.status==='warn'?'Verify first':'Fits on paper';
const badge = p=>'<span class="pill '+typeInfo[p.type][1]+'">'+typeInfo[p.type][0]+'</span>';
const mark = p=>'<span class="mark" style="color:'+p.brand+'">'+esc(p.mark)+'</span>';
const fitTag=f=>'<span class="fit-tag '+f.status+'">'+fitLabel(f)+'</span>';
const showToast=(msg)=>{const t=byId('toast');t.textContent=msg;t.classList.add('show');clearTimeout(showToast.timer);showToast.timer=setTimeout(()=>t.classList.remove('show'),3000)};
const allFields=['preset','ram','cpu','disk','arch','card','access','ipv4','purpose'];
function syncProfile(){allFields.forEach(k=>byId(k).value=state.profile[k]);Object.keys(state.settings).forEach(k=>byId(k).value=state.settings[k])}
function invalidate(){if(generated){byId('planOutput').hidden=true;generated=false;planContent='';}}
function renderCatalog(){
  const query=byId('search').value.toLowerCase().trim();
  let list=providers.filter(p=>(category==='all'||p.type===category)&&(!byId('noCard').checked||p.card==='none')&&(!byId('selectedOnly').checked||state.chain.includes(p.id))&&(!query||[p.name,p.offer,p.duration,p.cpu,p.storage,p.signup,p.uptime,p.notes,p.network,p.availability,p.kind,typeInfo[p.type][0]].join(' ').toLowerCase().includes(query)));
  const order=byId('sort').value, rank={ok:3,warn:2,bad:1};
  if(order==='fit')list.sort((a,b)=>rank[fit(b).status]-rank[fit(a).status]||b.level-a.level);
  else if(order==='ram')list.sort((a,b)=>(b.ram??-1)-(a.ram??-1));
  else if(order==='duration')list.sort((a,b)=>((b.type==='always'||b.type==='managed')?999:b.months??-1)-((a.type==='always'||a.type==='managed')?999:a.months??-1));
  else if(order==='name')list.sort((a,b)=>a.name.localeCompare(b.name));
  byId('resultCount').textContent=list.length+' of '+providers.length+' offers · '+state.chain.length+' selected';
  byId('providerRows').innerHTML=list.length?list.map(p=>{
    const f=fit(p),sel=state.chain.includes(p.id);
    const reasons=f.blocked.length?f.blocked:f.checks;
    return '<tr class="'+(sel?'chosen':'')+'"><td><div class="provider-head">'+mark(p)+'<div><div class="provider-name">'+esc(p.name)+'</div><div class="offer-name">'+esc(p.offer)+' · '+p.kind+'</div>'+badge(p)+'<br><button class="details-link" data-details="'+p.id+'">Details &amp; sources</button></div></div></td><td><span class="cell-title">'+esc(p.duration)+'</span><span class="td-sub">'+esc(p.availability)+'</span></td><td><span class="cell-title">'+esc(p.cpu)+'</span><span class="td-sub">'+(p.ram===null?'RAM varies / unknown':p.ram+' GB RAM'+(p.id==='oci-arm'||p.id==='altare'?' total':''))+' · '+esc(p.storage)+'</span><span class="td-sub">'+esc(p.network)+'</span></td><td><span class="cell-title '+(p.card==='none'?'ok':p.card==='required'?'warn':'')+'">'+({none:'No card stated',required:'Card / billing required',conditional:'Conditional / verify'}[p.card])+'</span><span class="td-sub">'+esc(p.signup)+'</span></td><td><span class="cell-title">'+esc(p.suit)+'</span><span class="td-sub">'+esc(p.uptime)+'</span>'+fitTag(f)+(reasons.length?'<span class="td-sub">'+esc(reasons[0])+(reasons.length>1?' (+ '+(reasons.length-1)+' more)':'')+'</span>':'')+'</td><td><button aria-label="'+(sel?'Remove ':'Add ')+esc(p.name+' '+p.offer)+'" aria-pressed="'+sel+'" class="add-btn" data-select="'+p.id+'">'+(sel?'✓':'+')+'</button></td></tr>';
  }).join(''):'<tr><td colspan="6"><div class="empty"><strong>No matching offers</strong>Change the category, search or filters.</div></td></tr>';
}
function renderChain(){
  byId('navSelected').textContent=state.chain.length;byId('plannerJump').textContent='Plan ('+state.chain.length+')';byId('chainCount').textContent=state.chain.length+' selected';
  byId('chain').innerHTML=state.chain.length?state.chain.map((id,i)=>{
    const p=provider(id),f=fit(p),role=i===0?'MAIN HOST':i===1?'BACKUP':'BACKUP '+i;
    const conflicts=[...f.blocked,...f.checks];
    const warning=state.chain.slice(0,i).some(other=>provider(other).group===p.group);
    return '<div class="chain-row"><div class="chain-top">'+mark(p)+'<div class="chain-title"><small>'+role+' · '+esc(p.kind)+'</small><strong>'+esc(p.name)+'</strong><div class="offer-name">'+esc(p.offer)+'</div></div><div class="chain-buttons"><button class="icon-btn" data-move="'+id+'" data-dir="-1" aria-label="Move '+esc(p.name)+' up" '+(i===0?'disabled':'')+'>↑</button><button class="icon-btn" data-move="'+id+'" data-dir="1" aria-label="Move '+esc(p.name)+' down" '+(i===state.chain.length-1?'disabled':'')+'>↓</button><button class="icon-btn" data-remove="'+id+'" aria-label="Remove '+esc(p.name)+'">×</button></div></div><div class="chain-sub">'+badge(p)+' '+fitTag(f)+'<br>'+esc(conflicts.join(' · ')||'No obvious requirement conflict.')+(warning?'<br><strong class="warn">Same provider fault domain as an earlier candidate.</strong>':'')+'</div><div class="chain-controls"><label class="check"><input type="checkbox" data-confirm="'+id+'" '+(state.confirmed[id]?'checked':'')+'> Eligibility, capacity &amp; workload tested</label>'+(finite(p)?'<label class="chain-date">Actual expiry / renewal date<input type="date" data-date="'+id+'" value="'+esc(state.expiry[id]||'')+'"></label>':'')+'</div>'+(state.confirmed[id]?(f.ready?'<small class="ok">User-confirmed, subject to ongoing limits.</small>':'<small class="warn">Confirmation cannot override blockers or missing dates.</small>'):'')+'</div>';
  }).join(''):'<div class="empty"><strong>No hosts chosen yet</strong>Choose one main host and at least one backup from the provider list.</div>';
  const ready=state.chain.filter(id=>fit(provider(id)).ready),groups=new Set(ready.map(id=>provider(id).group)), selectedGroups=new Set(state.chain.map(id=>provider(id).group));
  byId('readinessNumber').textContent=ready.length+' / '+state.chain.length;
  byId('readinessFill').style.width=(state.chain.length?ready.length/state.chain.length*100:0)+'%';
  byId('readinessText').textContent=state.chain.length===0?'Choose one main host and one backup to get started.':groups.size>=2&&ready.includes(state.chain[0])?'You confirmed a main host and a backup from another provider. Real recovery still needs testing.':selectedGroups.size<2?'Add a backup from a different provider. Two offers from one provider may stop together.':'Some choices still need checking. Your plan will show what to confirm.';
  byId('generate').disabled=state.chain.length===0;
}
function refresh(){persist();invalidate();renderCatalog();renderChain()}
function toggle(id){if(!provider(id))return;if(state.chain.includes(id))state.chain=state.chain.filter(x=>x!==id);else state.chain.push(id);refresh()}
function details(id){
  const p=provider(id),f=fit(p);
  const section=(title,body)=>'<div class="detail-section"><h3>'+title+'</h3><p>'+esc(body)+'</p></div>';
  byId('detailBody').innerHTML='<div class="section-heading"><div><span class="eyebrow">OFFER EVIDENCE · 07 DEC 2026</span><h2>'+esc(p.name)+'</h2><p>'+esc(p.offer)+' · '+p.kind+'</p></div>'+mark(p)+'</div>'+badge(p)+' '+fitTag(f)+section('Duration / compute',p.duration+' · '+p.cpu+' · '+(p.ram!==null?p.ram+' GB RAM. ':'RAM not fixed. ')+p.storage)+section('Network',p.network)+section('Signup',p.signup)+section('24×7 suitability',p.uptime)+section('Important limits',p.notes)+section('Workload checks',[...f.blocked,...f.checks].join(' · ')||'Meets the entered figures on paper; confirm on a real instance.')+'<div class="detail-section"><h3>Provider-published evidence</h3>'+p.refs.map(r=>'<a href="'+esc(sources[r][1])+'" target="_blank" rel="noopener noreferrer">'+esc(sources[r][0])+' ↗</a>').join('')+'</div>';
  byId('details').showModal();
}
function generatePlan(){
  const list=state.chain.map(provider);if(!list.length)return '';
  const p=state.profile,s=state.settings,ready=list.filter(x=>fit(x).ready),readyGroups=new Set(ready.map(x=>x.group)),primary=list[0],distinct=new Set(list.map(x=>x.group)),durable=list.filter(x=>x.type==='always'||x.type==='managed').filter(x=>fit(x).ready);
  const gaps=[];
  if(!fit(primary).ready)gaps.push('Primary is not ready: resolve blockers and confirm eligibility, deployment compatibility and quota.');
  if(readyGroups.size<2)gaps.push('Fewer than two confirmed independent providers. This is a proposed chain, not high availability.');
  if(distinct.size<list.length)gaps.push('Multiple entries share a provider/account fault domain; they do not add independent redundancy.');
  if(!durable.length)gaps.push('No confirmed open-ended provider; credits, renewal or capacity restrictions may leave a gap.');
  if(list.length===1)gaps.push('Only one selected offer; there is no real standby.');
  if(p.purpose==='commercial')gaps.push('Before business use, confirm commercial terms, security, data residency, backup retention and acceptable use with each provider.');
  const text=[
    'FREE VPS SWITCHBOARD — PROPOSED FALLBACK RUNBOOK',
    'Prepared '+today()+' (India) · provider-source snapshot 2026-12-07',
    'Planning only. No server, account, credentials, traffic or external system changed.',
    '',
    'WORKLOAD',
    (byId('preset').selectedOptions[0]?.textContent||p.preset)+' | minimum '+p.ram+' GB RAM · '+p.cpu+' approximate sustained CPU · '+p.disk+' GB disk',
    'Architecture: '+p.arch+' | '+(p.access==='root'?'full VPS/root required':'managed runtime acceptable')+' | '+(p.ipv4==='public'?'dedicated public IPv4 required':'IPv6/forwarded port acceptable')+' | '+(p.card==='nocard'?'no card':'card available')+' | '+p.purpose,
    '',
    'PROPOSED PROVIDER CHAIN',
    ...list.flatMap((x,i)=>{const f=fit(x);return [(i===0?'PRIMARY':i===1?'STANDBY':'FALLBACK '+i)+': '+x.name+' — '+x.offer+' ['+typeInfo[x.type][0]+']','  '+x.duration+' · '+x.suit+' · '+(f.ready?'User-confirmed candidate':fitLabel(f)+'; NOT READY'),...(finite(x)?['  Entered deadline: '+(state.expiry[x.id]||'not supplied')+(f.left!==null?' ('+f.left+' days from today)':'')]:[]),...(f.blocked.length?['  Blockers: '+f.blocked.join('; ')]:[]),...(f.checks.length?['  Checks: '+f.checks.join('; ')]:[]),'  Constraint: '+x.uptime,'  Evidence: '+x.refs.map(r=>sources[r][1]).join(' | ')]}),
    '',
    'READINESS GAPS',
    ...(gaps.length?gaps.map(x=>'• '+x):['• At least two independent candidates attested by you; still not a guaranteed SLA.']),
    '',
    'PREPARE (before any switch)',
    '1. Confirm each account is eligible, available in your region, and genuinely free for your exact configuration. Record remaining credits, current expiry and renewal window. Verify IP, disk, images, egress, backup and tax/billing meters separately. Do not enter payment details or upgrade solely because this planner suggests an offer.',
    '2. Package the workload into a portable image or reproducible runtime; use compatible ARM64/x86 builds where needed. Managed hosts need a supported template and may not support a VM image or root. Keep source, dependencies, non-secret config and recovery instructions outside the primary.',
    '3. Export an encrypted, versioned backup to an independently accessible location every '+s.backup+'. Include durable files, DB state, job queue offsets and configuration. Keep credentials in an approved secret store, never the plan. Test restore and measure recovery time and data loss.',
    '4. Independently verify network access and reachability from the chosen standby; do not keep an idle VM alive artificially. Establish provider-account limits, a real health endpoint and alerts; monitor free-quota/expiry separately from app liveness.',
    '',
    'SWITCH TRIGGERS',
    '• Failed health checks: '+s.failures+' consecutive failures at '+s.interval+' seconds apart (nominal detection window ~'+Math.round(Number(s.interval)*Number(s.failures)/60*10)/10+' min; not an observed guarantee). Confirm provider status and distinguish transient errors from an actual outage.',
    '• Credit/expiry: review actual balance; plan migration before deadline, at least 7 days ahead where possible. For weekly-renewal services verify immediately and obey the official manual window. Never wait for deletion or create repeat trial accounts.',
    '• Reclaim / quota / suspension notice: checkpoint data, evaluate compliant candidates, and switch only if the next candidate is genuinely available and fits. No artificially generated activity or policy bypass.',
    '',
    'RECOVERY SEQUENCE — '+s.approval,
    '1. Reconfirm the failure; notify operator and freeze new jobs/writes if the old instance still responds. Use a lease or fencing mechanism so two workers do not execute the same queue or send duplicate messages.',
    '2. Walk the ordered chain. Skip blocked, expired, unconfirmed, unsuitable or unavailable candidates. Prefer an independently confirmed fallback with current quota and the same runtime/architecture. Verify each time.',
    '3. Restore from last known-good encrypted backup. Validate checksum and schema, secrets, network egress, permissions and health endpoint. Keep workload in read-only or dry-run mode until checks pass.',
    '4. Once old writer is fenced, start replacement worker or update a separately authorized reverse proxy / DNS / routing endpoint after approval. DNS caching and restore time can cause downtime; verify externally and watch real job completion.',
    '5. Check logs, quotas and duplicate-job controls. If validation fails, stop the candidate and move to the next approved one. Roll back only if safe and the old writer can be fenced correctly.',
    '6. If no compliant, genuinely free candidate remains, pause jobs safely, preserve backups and alert the operator. Obtain separate approval for paid capacity or a local recovery host. Do not rotate identities, abuse credits, auto-upgrade or evade restrictions.',
    '',
    'RECOVERY TARGETS',
    'Backup cadence: '+s.backup+' (nominal checkpoint interval; actual data loss must be measured). RTO and RPO are not guaranteed. Trial durations cannot be added into an assured free-uptime total. No provider connection, billing action or live failover has been executed.',
    ''
  ].join('\n');
  byId('planStatus').textContent=fit(primary).ready&&readyGroups.size>=2?'User-attested independent pair · verify actual recovery before relying on it.':'Proposed only · unresolved readiness or coverage gaps.';
  byId('planVisual').innerHTML='<div class="plan-nodes">'+list.map((x,i)=>{const f=fit(x);return '<div class="plan-node"><small>'+(i===0?'PRIMARY':i===1?'STANDBY':'FALLBACK '+i)+'</small><strong>'+esc(x.name)+'</strong><small>'+esc(x.offer)+'</small><span class="'+(f.ready?'ok':'warn')+' small">'+(f.ready?'User-confirmed':'Not ready')+'</span></div>'}).join('')+'</div>';
  byId('planText').textContent=text;byId('planOutput').hidden=false;generated=true;planContent=text;return text;
}
function demoPair(){return {primary:provider(demo.primary),standby:provider(demo.standby)}}
function renderDemo(){
  const primarySelect=byId('demoPrimary'),standbySelect=byId('demoStandby');
  if(!demoOptionsReady){
    const options=providers.map(p=>'<option value="'+esc(p.id)+'">'+esc(p.group+' · '+p.name+' — '+p.offer)+'</option>').join('');
    primarySelect.innerHTML=options;standbySelect.innerHTML=options;demoOptionsReady=true;
  }
  primarySelect.value=demo.primary;standbySelect.value=demo.standby;
  const {primary,standby}=demoPair(),independent=primary&&standby&&primary.group!==standby.group;
  const note=byId('demoPairNote');
  note.className='demo-note'+(independent?'':' warn');
  note.textContent=independent?'Different catalog provider groups selected. This is only a planning-level distinction; actual independence is not verified.':'Choose offers from different provider groups. Entries under one group may share an outage or account fault domain.';
  byId('demoFail').disabled=!independent||demo.phase==='outage';
  byId('demoFence').disabled=demo.phase!=='outage';
  byId('demoRecover').disabled=demo.phase!=='outage'||!byId('demoFence').checked||!independent;
  byId('demoActive').textContent=demo.phase==='complete'?'Standby · active (simulated)':demo.phase==='outage'?'Primary · outage simulated':'Primary · ready';
  byId('demoStateDetail').textContent=demo.phase==='complete'?'Synthetic workload state restored and verified in this browser. No traffic was routed.':demo.phase==='outage'?'The primary is marked unavailable in the walkthrough. Confirm fencing before simulating recovery.':'No workload has been moved. Start the outage walkthrough when ready.';
  const items=demo.phase==='ready'?['Waiting for you to start the simulated outage.']:
    demo.phase==='outage'?['Primary outage marked in the browser only.','Check that primary and standby are from different provider groups.','Fence the old writer before restoring data.']:
    ['Primary outage marked in the browser only.','Different provider groups selected (planning check only).','Old writer fencing attested by you for this simulation.','Synthetic backup restored to the simulated standby.','Synthetic state verified; simulated active role moved to standby.','Traffic and DNS unchanged; real routing remains manual.'];
  const done=demo.phase==='complete'?5:demo.phase==='outage'?1:0;
  const current=demo.phase==='outage'?2:-1;
  byId('demoTimeline').innerHTML=items.map((item,i)=>'<li class="'+(i<done?'done':i===current?'current':'pending')+'">'+esc(item)+'</li>').join('');
}
function startDemoOutage(){
  const {primary,standby}=demoPair();if(!primary||!standby||primary.group===standby.group){renderDemo();return}
  demo.phase='outage';byId('demoFence').checked=false;renderDemo();
}
function simulateDemoRecovery(){
  const {primary,standby}=demoPair();
  if(demo.phase!=='outage'||!byId('demoFence').checked||!primary||!standby||primary.group===standby.group){renderDemo();return}
  const sampleState={service:'switchboard-demo',revision:7,message:'Synthetic state copied to standby.'};
  const backup=JSON.stringify(sampleState),restored=JSON.parse(backup);
  if(JSON.stringify(restored)!==backup){showToast('Demo verification failed; standby was not marked active.');return}
  demo.phase='complete';renderDemo();
}
function resetDemo(){demo.phase='ready';byId('demoFence').checked=false;renderDemo()}
function startProductTour(){
  const createTour=typeof window!=='undefined'&&window.driver&&window.driver.js&&window.driver.js.driver;
  if(!createTour){showToast('The guided tour did not load. Use the three start cards above to move through the page.');document.getElementById('quickStartTitle').scrollIntoView({behavior:'smooth'});return}
  const tour=createTour({showProgress:true,allowClose:true,nextBtnText:'Next',prevBtnText:'Back',doneBtnText:'Done',steps:[
    {element:'#workload',popover:{title:'1. Choose what you want to run',description:'Start with a bot, assistant, website, or background task. Exact server settings are optional.'}},
    {element:'#catalog',popover:{title:'2. Compare free offers',description:'Check how long each offer lasts, what sign-up needs, and its real uptime limits. Select a main host and a backup.'}},
    {element:'#planner',popover:{title:'3. Arrange your choices',description:'The first choice is your main host. Add another provider as a backup, then generate a plain-language runbook.'}},
    {element:'#switch-demo',popover:{title:'4. Practice a switch safely',description:'This walkthrough only changes a demo state in your browser. It never connects to providers or moves real data.'}}
  ]});
  tour.drive();
}
byId('startTour').addEventListener('click',startProductTour);
byId('startTourCard').addEventListener('click',startProductTour);
byId('demoPrimary').addEventListener('change',()=>{demo.primary=byId('demoPrimary').value;resetDemo()});
byId('demoStandby').addEventListener('change',()=>{demo.standby=byId('demoStandby').value;resetDemo()});
byId('demoFail').addEventListener('click',startDemoOutage);
byId('demoFence').addEventListener('change',renderDemo);
byId('demoRecover').addEventListener('click',simulateDemoRecovery);
byId('demoReset').addEventListener('click',resetDemo);
allFields.forEach(k=>byId(k).addEventListener('change',()=>{
  if(k==='preset'){
    const val=byId(k).value;if(presets[val])state.profile={...state.profile,...presets[val]};state.profile.preset=val;syncProfile();
  }else if(['ram','cpu','disk'].includes(k)){
    const el=byId(k),v=Number(el.value);state.profile[k]=Number.isFinite(v)?Math.max(Number(el.min),Math.min(Number(el.max),v)):Number(el.min);state.profile.preset='custom';syncProfile();
  }else {state.profile[k]=byId(k).value;if(['arch','access','ipv4'].includes(k)){state.profile.preset='custom';syncProfile();}}
  state.confirmed={};refresh();
}));
Object.keys(state.settings).forEach(k=>byId(k).addEventListener('change',()=>{state.settings[k]=byId(k).value;refresh()}));
byId('resetProfile').addEventListener('click',()=>{state.profile=initial().profile;state.confirmed={};syncProfile();refresh();showToast('Profile reset; readiness confirmations cleared.')});
document.querySelectorAll('[data-type]').forEach(b=>b.addEventListener('click',()=>{category=b.dataset.type;document.querySelectorAll('[data-type]').forEach(x=>{x.classList.toggle('active',x===b);x.setAttribute('aria-pressed',String(x===b))});renderCatalog()}));
['search','noCard','selectedOnly','sort'].forEach(k=>byId(k).addEventListener(k==='search'?'input':'change',renderCatalog));
byId('providerRows').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.select)toggle(b.dataset.select);if(b.dataset.details)details(b.dataset.details)});
byId('chain').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.remove){toggle(b.dataset.remove);return}if(b.dataset.move){const i=state.chain.indexOf(b.dataset.move),j=i+Number(b.dataset.dir);if(j>=0&&j<state.chain.length){[state.chain[i],state.chain[j]]=[state.chain[j],state.chain[i]];refresh()}}});
byId('chain').addEventListener('change',e=>{const t=e.target;if(t.dataset.confirm){state.confirmed[t.dataset.confirm]=t.checked;refresh()}if(t.dataset.date){if(t.value)state.expiry[t.dataset.date]=t.value;else delete state.expiry[t.dataset.date];state.confirmed[t.dataset.date]=false;refresh()}});
byId('suggestBtn').addEventListener('click',()=>{
  const candidates=providers.filter(p=>fit(p).status!=='bad').sort((a,b)=>b.level-a.level||(a.card==='none'?-1:0)-(b.card==='none'?-1:0));
  const groups=new Set(state.chain.map(id=>provider(id).group));let added=0;
  for(const p of candidates){if(added>=3)break;if(groups.has(p.group))continue;state.chain.push(p.id);groups.add(p.group);added++}
  refresh();showToast(added?'Added '+added+' conditional candidate(s). Verify each before relying on it.':'No additional non-blocked independent candidates match your profile.');
});
byId('clear').addEventListener('click',()=>{state.chain=[];state.confirmed={};state.expiry={};refresh();showToast('Chain cleared.')});
byId('generate').addEventListener('click',()=>{generatePlan();byId('planOutput').scrollIntoView({behavior:'smooth',block:'start'})});
byId('copy').addEventListener('click',async()=>{if(!planContent)return;try{await navigator.clipboard.writeText(planContent);showToast('Runbook copied.')}catch{const t=document.createElement('textarea');t.value=planContent;t.style.position='fixed';t.style.opacity='0';document.body.appendChild(t);t.select();const ok=document.execCommand('copy');t.remove();showToast(ok?'Runbook copied.':'Copy failed. Select the runbook text manually or download it.')}});
byId('download').addEventListener('click',()=>{if(!planContent)return;const u=URL.createObjectURL(new Blob([planContent],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=u;a.download='vps-fallback-runbook.txt';a.click();setTimeout(()=>URL.revokeObjectURL(u),5000);showToast('Runbook download prepared.')});
document.querySelectorAll('.nav').forEach(a=>a.addEventListener('click',()=>{document.querySelectorAll('.nav').forEach(x=>x.classList.toggle('active',x===a))}));
byId('details').addEventListener('click',e=>{if(e.target===byId('details')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close()}});
syncProfile();renderCatalog();renderChain();renderDemo();
