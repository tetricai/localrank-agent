'use strict';
const el = id => document.getElementById(id);
const stages = ['fetch', 'audit', 'plan', 'report'];
const items = [...el('progress').querySelectorAll('li')];
let output;
let busy = false;
let mode = 'off';

function describeModel() {
  el('model').textContent = mode === 'off'
    ? 'Rule-based planning · Start with --model to enable AI.'
    : !el('ai').checked ? 'Use goal-based rules only.'
    : mode === 'local' ? 'Runs on this Mac with MLX.'
    : 'Page excerpts may be sent to the configured endpoint.';
}
el('ai').onchange = describeModel;
fetch('/config').then(res => res.json()).then(config => {
  mode = config.mode;
  el('sourceRow').hidden = !config.places;
  el('keyHint').hidden = Boolean(config.places);
  el('ai').disabled = mode === 'off';
  el('ai').checked = mode === 'local';
  describeModel();
}).catch(() => {
  el('model').textContent = 'Model settings unavailable. Reload to retry.';
});
el('help').onclick = () => el('guide').showModal();
el('close').onclick = () => el('guide').close();
el('url').oninput = () => el('url').setCustomValidity('');

const peerFields = ['peer1','peer2','peer3'].map(el);
const listingFields = {name:'business',phone:'phone',website:'website',address:'address'};
let sites = [], listing = {}, placeID = '';
function publicURL(value) {
  const raw = value.trim();
  const target = new URL(raw.includes('://') ? raw : 'https://'+raw);
  if (!['http:','https:'].includes(target.protocol) || !target.hostname.includes('.') ||
      target.username || target.password) throw new Error();
  return target.href;
}
function markButton(id, text) {
  const button = el(id);
  button.querySelector('span').textContent = text || '+';
  button.classList.toggle('added', Boolean(text));
}
document.querySelectorAll('.cancel').forEach(b=>b.onclick=()=>b.closest('dialog').close());
document.querySelectorAll('dialog input').forEach(field=>field.oninput=()=>field.setCustomValidity(''));
el('peers').onclick=()=>{
  peerFields.forEach((input,i)=>{input.value=sites[i] || '';input.setCustomValidity('');});
  el('peerDialog').showModal();
};
el('peerForm').onsubmit=e=>{
  e.preventDefault();
  const next = [];
  for (const input of peerFields) {
    if (!input.value.trim()) continue;
    try {
      const site=publicURL(input.value);
      if (next.includes(site)) throw new Error();
      next.push(site);
    } catch {
      input.setCustomValidity('Enter a distinct public website address.');
      input.reportValidity();
      return;
    }
  }
  sites = next;
  markButton('peers', sites.length);
  el('peerDialog').close();
};
function showSource(){
  el('manual').hidden=el('source').value==='api';
  el('live').hidden=!el('manual').hidden;
  el('place').setCustomValidity('');
  el('website').setCustomValidity('');
}
el('source').onchange=showSource;
el('listing').onclick=()=>{
  for (const [key,id] of Object.entries(listingFields)) el(id).value=listing[key] || '';
  el('place').value=placeID;
  el('source').value=placeID?'api':'manual';
  showSource();
  el('listingDialog').showModal();
};
el('listingForm').onsubmit=e=>{
  e.preventDefault();
  const live=el('source').value==='api';
  const next={};
  const place=live ? el('place').value.trim() : '';
  if (place && !/^[a-zA-Z0-9_-]{1,255}$/.test(place)){
    el('place').setCustomValidity('Enter a Place ID, not a Maps URL.');
    el('place').reportValidity();
    return;
  }
  if (!live) {
    for (const [key,id] of Object.entries(listingFields)) {
      const val=el(id).value.trim();
      if (val) next[key]=val;
    }
    if (next.website) {
      try {next.website=publicURL(next.website);}
      catch {
        el('website').setCustomValidity('Enter a public website address.');
        el('website').reportValidity();
        return;
      }
    }
  }
  listing=next;
  placeID=place;
  markButton('listing', placeID?'API':Object.keys(listing).length);
  el('listingDialog').close();
};

function progress(event, start) {
  if (event.error) throw new Error(event.error);
  if (event.stage==='compare') {
    items[1].textContent='Comparing site '+event.index+' of '+event.total;
    return;
  }
  const step = stages.indexOf(event.stage);
  if (step >= 0) {
    items.forEach((li,i) => li.className = i < step ? 'done' : i === step ? 'active' : '');
    if (event.count) items[1].textContent = 'Checked '+event.count+' signals · '+event.score+'/100';
    if (event.planner) items[2].textContent = 'Planned '+event.tasks+' tasks · '+event.planner;
    return;
  }
  if (event.stage !== 'done') throw new Error('Unexpected progress event.');
  output = event;
  const elapsed = ((performance.now() - start)/1000).toFixed(1);
  const work = event.report.plan;
  el('summary').textContent = 'Audit complete in '+elapsed+' s · View run details';
  el('steps').replaceChildren();
  for (const line of [
    '1. Read '+event.report.url,
    '2. '+items[1].textContent,
    ...(event.report.comparison ? ['Compared '+event.report.comparison.peers.length+' sites · '+event.report.comparison.skipped.length+' skipped'] : []),
    ...(event.report.listing ? ['Listing source · '+event.report.listing.source] : []),
    '3. '+items[2].textContent+' · Goal: '+work.goal,
    '4. Created HTML, Markdown and JSON reports'
  ]) {
    const li = document.createElement('li');
    li.textContent = line;
    el('steps').append(li);
  }
  // Keep the exported document standalone while using the app's own header on screen.
  const embedded = '<style>@media screen{header{height:0;background:none}nav{position:relative;height:0}.brand{display:none}#print{position:absolute;right:0;top:15px}.intro{margin-top:20px}.intro .kicker{line-height:35px}.intro h1{margin-top:14px}}</style>';
  el('report').srcdoc = event.html.replace('</head>',embedded+'</head>');
  el('home').hidden = true;
  el('results').hidden = false;
  el('log').open = false;
  window.scrollTo(0,0);
  el('back').focus({preventScroll:true});
}

async function run(demo) {
  if (busy) return;
  let url = el('url').value.trim();
  if (!demo) {
    try {
      url = publicURL(url);
    } catch {
      el('url').setCustomValidity('Enter a public website address, such as https://example.org');
      el('url').reportValidity();
      return;
    }
  }
  const payload = {
    url:demo ? '' : url, demo, city:el('city').value.trim(),
    goal:el('audit').elements.goal.value, ai:el('ai').checked
  };
  if (demo) payload.sample_compare=true;
  else Object.assign(payload,{sites,listing,place_id:placeID});
  const start = performance.now();
  busy = true;
  output = null;
  el('error').hidden = true;
  el('controls').disabled = true;
  el('sample').hidden = true;
  el('target').textContent = demo ? 'Juniper Bakery' : new URL(url).hostname;
  el('progress').hidden = false;
  items[0].textContent = demo ? 'Read sample page' : 'Fetch website';
  items[1].textContent = 'Check local SEO signals';
  items[2].textContent = payload.ai ? 'Plan with AI' : 'Prioritize fixes';
  items.forEach(item => item.className = '');
  if (window.innerWidth <= 740) el('side').scrollIntoView({block:'nearest'});
  try {
    const res = await fetch('/audit', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)
    });
    if (res.status === 409) throw new Error('Another audit is running. Try again when it finishes.');
    if (!res.ok) throw new Error('Could not start the audit. Check your inputs and reload if needed.');
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = '';
    while (true) {
      const {done,value} = await reader.read();
      if (done) break;
      const lines = (buffer+value).split('\n');
      buffer = lines.pop();
      for (const line of lines) if (line) progress(JSON.parse(line),start);
    }
    if (!output) throw new Error('The audit ended before the report was ready. Try again.');
  } catch (err) {
    el('error').textContent = err instanceof TypeError ? 'Connection lost. Check the local server and try again.' : err.message;
    el('error').hidden = false;
    el('error').scrollIntoView({block:'nearest'});
  } finally {
    busy = false;
    el('controls').disabled = false;
    el('sample').hidden = false;
    el('progress').hidden = true;
  }
}
el('audit').onsubmit = e => {e.preventDefault(); run(false);};
el('demo').onclick = () => run(true);
el('back').onclick = () => {
  el('results').hidden = true;
  el('home').hidden = false;
  el('report').removeAttribute('srcdoc');
  output = null;
  el('url').focus();
};
el('save').onclick = () => {
  const fmt = el('format').value;
  const data = fmt==='json' ? JSON.stringify(output.report,null,2) : fmt==='md' ? output.markdown : output.html;
  const type = {json:'application/json',md:'text/markdown',html:'text/html'}[fmt];
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([data],{type:type+';charset=utf-8'}));
  a.download = 'localrank-audit.'+fmt;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
};
