'use strict';
const $ = id=>document.getElementById(id);
let result=null, selected=null, configured=false, changed=false;
const set=(id,value)=>{$(id).textContent=value;};
function statusText(text,error=false){
  $('state').hidden=!text;
  $('state').classList.toggle('error',error);
  set('state',text);
}
async function init(){
  const [config,industries]=await Promise.all(['/config','/industries'].map(async url=>(await fetch(url)).json()));
  for(const industry of industries) $('industry').add(new Option(industry,industry));
  configured=config.mode!=='off';
  $('ai').checked=config.mode==='local';
  $('ai').disabled=!configured;
  set('mode',!configured?'Rules only · No model configured':config.mode==='local'?'Local MLX · Selects a finding for each draft':'Only check names and IDs go to the configured model.');
  $('controls').disabled=false;
}
init().catch(()=>statusText('Could not open the local directory tools. Restart the server and reload.',true));

function link(url,text){
  const a=document.createElement('a');
  a.href=url;
  a.textContent=text;
  a.target='_blank';
  a.rel='noreferrer';
  return a;
}
function select(row,index){
  selected=row;
  [...$('rows').children].forEach((b,i)=>b.setAttribute('aria-pressed',String(index===i)));
  set('name',row.name);
  $('source').replaceChildren();
  if(!result.demo) $('source').append(link(row.website,'Website ↗'),link(row.source,'Map entry ↗'));
  $('auditInfo').hidden=row.draft===undefined;
  $('unverified').hidden=row.draft!==undefined;
  set('unverified',row.status==='No gaps'?'All checks passed. No outreach draft was created.':'We could not verify this page. Review the website manually before contacting the business.');
  if(row.draft===undefined) return;
  set('focus',row.focus+' · '+row.selection);
  set('finding',row.finding);
  set('checks','Page score '+row.score+'/100 · '+row.gaps.length+' checks to review');
  set('allGaps',row.gaps.join(' · '));
  set('fix',row.next_step);
  $('checks').parentElement.open=false;
  $('body').value=row.draft;
  $('subject').value=row.subject;
  set('copy','Copy draft');
}
function display(data){
  result=data;
  selected=null;
  changed=false;
  $('rows').replaceChildren();
  const rows=data.rows;
  if(!rows.length){
    $('results').hidden=true;
    statusText('No businesses with listed websites found near '+data.location+'. Try another industry or a wider radius.');
    return;
  }
  statusText('');
  set('meta',data.demo?'OFFLINE SAMPLE':'OPENSTREETMAP · '+$('radius').value+' KM RADIUS');
  set('title',data.industry+' · '+data.location);
  const audited=rows.filter(row=>row.score!==null).length;
  set('stats',rows.length+' businesses · '+audited+' audited · '+rows.filter(r=>r.draft).length+' drafts · '+(rows.length-audited)+' unverified');
  rows.forEach((row,index)=>{
    const b=document.createElement('button');
    b.className='lead';
    const label=document.createElement('span');
    label.textContent=row.name;
    const small=document.createElement('small');
    small.textContent=row.focus || row.status;
    label.append(small);
    const score=document.createElement('span');
    score.className='score'+(row.opportunity>=40?' high':'');
    score.textContent=row.opportunity??'—';
    b.append(label,score);
    b.onclick=()=>{
      select(row,index);
      if(innerWidth<=900) document.querySelector('.detail').scrollIntoView({block:'start'});
    };
    $('rows').append(b);
  });
  select(rows[0],0);
  $('results').hidden=false;
}
function eventReceived(e){
  if(e.error) throw new Error(e.error);
  if(e.stage==='locate') statusText('Finding the city…');
  if(e.stage==='discover') statusText('Looking for business websites near '+e.location+'…');
  if(e.stage==='audit') statusText('Checking '+e.index+' of '+e.total+' · '+e.name);
  if(e.stage==='done') display(e);
}
async function run(demo){
  if(changed && !confirm('Starting a new search will discard your draft edits. Continue?')) return;
  if(demo && !$('city').value.trim()){
    $('city').value='Portland, OR';
    $('industry').value='Bakery';
  }
  const payload={demo,industry:$('industry').value,city:demo?'Portland':$('city').value.trim(),
    ai:$('ai').checked,limit:Number($('limit').value),radius:Number($('radius').value)};
  if(!payload.city){$('city').focus();return;}
  result=null;
  changed=false;
  $('controls').disabled=true;
  $('empty').hidden=true;
  $('results').hidden=true;
  statusText('Starting search…');
  try {
    const response=await fetch('/leads',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    if(!response.ok) throw new Error(response.status===409?'An audit is already running. Try again when it finishes.':'Unable to start. Check the search fields and try again.');
    const stream=response.body.pipeThrough(new TextDecoderStream()).getReader();
    let partial='';
    while(true){
      const {done,value}=await stream.read();
      if(done) break;
      const lines=(partial+value).split('\n');
      partial=lines.pop();
      for(const line of lines) if(line) eventReceived(JSON.parse(line));
    }
    if(!result) throw new Error('The search ended unexpectedly. Try again.');
  } catch(err){
    statusText(err instanceof TypeError?'Check the local server and connection.':err.message,true);
  } finally {
    $('controls').disabled=false;
  }
}
$('sample').onclick=()=>run(true);
$('search').onsubmit=e=>{e.preventDefault();run(false);};
$('copy').onclick=async()=>{
  try {
    await navigator.clipboard.writeText('Subject: '+selected.subject+'\n\n'+selected.draft);
    set('copy','Copied');
  } catch {
    $('body').select();
    set('copy','Copy selected text manually');
  }
};
for(const id of ['body','subject']){
  $(id).oninput=()=>{
    selected[id==='body'?'draft':'subject']=$(id).value;
    changed=true;
    set('copy','Copy draft');
  };
}
function csvCell(value){
  let text=String(value??'');
  if(/^[\s]*[=+@＝＋＠－-]/u.test(text)) text="'"+text;
  return '"'+text.replaceAll('"','""')+'"';
}
$('download').onclick=()=>{
  const fields=result.columns;
  const lines=[fields,...result.rows.map(row=>fields.map(key=>row[key]))];
  const csv=lines.map(row=>row.map(csvCell).join(',')).join('\r\n')+'\r\n';
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob(['\uFEFF',csv],{type:'text/csv;charset=utf-8'}));
  a.download=result.demo?'localrank-sample.csv':'localrank-leads.csv';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
};
