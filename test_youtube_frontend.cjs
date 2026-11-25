const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/js/youtube.js','utf8');
class Element {
  constructor(tag='div') { this.tag=tag; this.children=[]; this.textContent=''; this.events={}; this.hidden=false;
    this.classList={add:()=>this.hidden=true, remove:()=>this.hidden=false}; }
  append(...items) {this.children.push(...items);}
  replaceChildren(...items) {this.children=items;}
  addEventListener(name,fn) {this.events[name]=fn;}
}
function section(crop='Apple',disease='Scab',scientificName='') {
  const root=new Element(); root.dataset={crop,disease}; root.isConnected=true;
  root.parts=Object.fromEntries(['status','retry','results','browse'].map(k=>[k,new Element()]));
  root.parts.cropSelect=new Element('select');
  root.querySelector=s=>s.includes('data-youtube-crop-select') ? root.parts.cropSelect : root.parts[s.match(/youtube-(\w+)/)[1]];
  root.dataset.scientificName=scientificName;
  return root;
}
function fixture(library = false, initial = '', feed = false, inline = false, crop = 'Apple', disease = 'Scab', scientificName = '') {
  const requests=[], timers=[]; const state={section:section(crop,disease,scientificName),observe:null};
  if (library) {
    const form = new Element('form'), input = new Element('input'), crop = new Element('select');
    input.value=''; crop.value='';
    form.elements={namedItem:name=>name==='q' ? input : null};
    state.section.parts.form=form; state.section.input=input; state.section.crop=crop;
    state.section.dataset.initialQuery=initial;
    if (feed) state.section.dataset.defaultFeed='latest';
  }
  if (inline) { state.section.dataset.inlineRecommendations='true'; delete state.section.parts.retry; delete state.section.parts.browse; }
  const content=new Element();
  const document={documentElement:{lang:'en'}, getElementById:()=>content,
    querySelector:()=>state.section, createElement:tag=>new Element(tag)};
  const window={addEventListener:()=>{}, setTimeout:fn=>{timers.push(fn);return timers.length;},clearTimeout:()=>{}};
  function MutationObserver(fn) {state.observe=fn;this.observe=()=>{};}
  const fetch=(url,options)=>new Promise(resolve=>requests.push({url,options,resolve}));
  vm.runInNewContext(source,{document,window,MutationObserver,fetch,AbortController,URL,URLSearchParams,Map,Date,Number,Error});
  return {state,requests,timers};
}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const respond=(request,data,status=200)=>request.resolve({ok:status<400,status,json:async()=>data});
const data={videos:[{videoId:'abcdefghijk',title:'<img src=x onerror=alert(1)>',channelTitle:'Fixture',thumbnail:'https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg',publishedAt:'2025-01-01',duration:'PT3M20S',language:'en',category:'Disease Identification & Symptoms',categories:['Disease Identification & Symptoms']}]};

test('video fetch loads independently and uses safe DOM text and official watch URL', async()=>{
  const f=fixture(); assert.equal(f.requests.length,1);
  assert.match(f.requests[0].url,/crop=Apple/);
  respond(f.requests[0],data); await flush();
  const container=f.state.section.parts.results;
  const body=container.children[1].children[0].children[1];
  assert.equal(body.children[0].textContent,data.videos[0].title);
  assert.equal(body.children.at(-1).href,'https://www.youtube.com/watch?v=abcdefghijk');
  assert.equal(f.state.section.parts.retry.hidden,true);
});
test('switching diagnoses aborts old request and ignores its late result',async()=>{
  const f=fixture(),old=f.state.section;
  old.isConnected=false; f.state.section=section('Tomato','Early Blight'); f.state.observe();
  assert.equal(f.requests[0].options.signal.aborted,true);
  respond(f.requests[0],data); await flush();
  assert.equal(f.state.section.parts.results.children.length,0);
  assert.match(f.requests[1].url,/crop=Tomato/);
  respond(f.requests[1],{videos:[]});await flush();
  assert.match(f.state.section.parts.status.textContent,/No matching videos/);
});
test('API failure leaves diagnosis in place and provides a retry',async()=>{
  const f=fixture(),root=f.state.section;
  respond(f.requests[0],{error:'network_timeout'},503);await flush();
  assert.equal(f.state.section,root);assert.equal(root.parts.retry.hidden,false);
  root.parts.retry.events.click();assert.equal(f.requests.length,2);
});
test('concurrent backend request polls without rendering stale content',async()=>{
  const f=fixture();respond(f.requests[0],{error:'loading'},202);await flush();
  assert.equal(f.timers.length,1);f.timers[0]();assert.equal(f.requests.length,2);
});
test('configuration and incomplete prediction errors do not offer repeated paid searches',async()=>{
  for(const error of ['not_configured','invalid_prediction']) {
    const f=fixture();respond(f.requests[0],{error},400);await flush();
    assert.equal(f.state.section.parts.retry.hidden,true);
  }
});

test('Treatment Video search submits text to backend API instead of filtering placeholder cards',async()=>{
  const f=fixture(true), root=f.state.section;
  assert.equal(f.requests.length,0);
  root.input.value='Apple Rust Leaf';
  root.parts.form.events.submit({preventDefault(){}});
  assert.equal(f.requests.length,1);
  assert.match(f.requests[0].url,/q=Apple\+Rust\+Leaf/);
  respond(f.requests[0],data);await flush();
  assert.equal(root.parts.results.children.length,2);
});
test('editing Treatment Video search clears old results and ignores pending response',async()=>{
  const f=fixture(true),root=f.state.section;
  root.input.value='Apple rust';root.parts.form.events.submit({preventDefault(){}});
  root.input.value='Tomato early blight';root.input.events.input();
  assert.equal(f.requests[0].options.signal.aborted,true);
  respond(f.requests[0],data);await flush();
  assert.equal(root.parts.results.children.length,0);
  root.parts.form.events.submit({preventDefault(){}});
  assert.match(f.requests[1].url,/q=Tomato\+early\+blight/);
});
test('Treatment Video works with only a search input and no crop dropdown',()=>{
  const f=fixture(true,'Apple Rust Leaf');assert.equal(f.requests.length,1);
  f.state.section.input.value='Tomato early blight';
  f.state.section.parts.form.events.submit({preventDefault(){}});
  assert.match(f.requests[1].url,/q=Tomato\+early\+blight/);
});
test('Treatment Video displays backend validation message when crop is missing',async()=>{
  const f=fixture(true,'rust');
  respond(f.requests[0],{error:'invalid_prediction',message:'Include a crop name or select a crop.'},400);
  await flush();assert.equal(f.state.section.parts.status.textContent,'Include a crop name or select a crop.');
});

test('empty search opens latest feed without filling in a diagnosis',async()=>{
  const f=fixture(true,'',true),root=f.state.section;
  assert.equal(root.input.value,'');assert.equal(f.requests.length,1);
  assert.match(f.requests[0].url,/feed=latest/);
  respond(f.requests[0],{...data,feed:'latest'});await flush();
  assert.equal(root.parts.results.children[0].textContent,'Latest Plant Disease Videos');
  root.input.value='Apple rust';root.parts.form.events.submit({preventDefault(){}});
  assert.match(f.requests[1].url,/q=Apple\+rust/);
  root.input.value='';root.parts.form.events.submit({preventDefault(){}});
  assert.equal(f.requests.length,2); // Default feed reused from the in-page response cache.
  assert.equal(root.parts.results.children[0].textContent,'Latest Plant Disease Videos');
});

test('empty diagnosis recommendations expose retry and a real YouTube search action',async()=>{
  const f=fixture();respond(f.requests[0],{videos:[],crop:'Apple',disease:'Rust'});await flush();
  assert.equal(f.state.section.parts.retry.hidden,false);
  assert.equal(f.state.section.parts.browse.href,'https://www.youtube.com/results?search_query=Apple%20Rust');
  f.state.section.parts.retry.events.click();
  assert.equal(f.requests.length,2);assert.match(f.requests[1].url,/refresh=1/);
});
test('broader-condition recommendations are explicitly identified without confirming the diagnosis',async()=>{
  const f=fixture();respond(f.requests[0],{...data,crop:'Groundnut',disease:'Early Rust',matchedDisease:'Rust',matchScope:'broader_condition'});await flush();
  assert.equal(f.state.section.parts.status.textContent,'Related Rust videos for Groundnut; no exact video match for Early Rust.');
});

test('diagnosis treatment groups appear before identification videos',async()=>{
  const f=fixture();
  const identification={...data.videos[0],videoId:'bcdefghijkl',category:'Disease Identification & Symptoms',categories:['Disease Identification & Symptoms'],treatmentRelevant:false};
  const treatment={...data.videos[0],category:'Treatment & Disease Management',categories:['Treatment & Disease Management'],treatmentRelevant:true};
  respond(f.requests[0],{videos:[identification,treatment],recommendationFocus:'treatment',treatmentVideoCount:1});await flush();
  assert.equal(f.state.section.parts.results.children[0].textContent,'Treatment & Disease Management');
});

test('diagnosis recommendations render video cards directly without a redirect or retry control',async()=>{
  const f=fixture(false,'',false,true);
  assert.match(f.requests[0].url,/crop=Apple/);
  respond(f.requests[0],data);await flush();
  assert.ok(f.state.section.parts.results.children.length>0);
  assert.equal(f.state.section.parts.retry,undefined);
  assert.equal(f.state.section.parts.browse,undefined);
});

test('inline diagnosis with unknown crop uses the general disease search mode',async()=>{
  const f=fixture(false,'',false,true,'Crop','Bacterial Spot'),root=f.state.section;
  assert.equal(f.requests.length,1);
  assert.match(f.requests[0].url,/disease=Bacterial\+Spot/);
  assert.doesNotMatch(f.requests[0].url,/crop=Crop/i);
  respond(f.requests[0],{...data,crop:'',disease:'Bacterial Spot',matchScope:'general_condition'});await flush();
  assert.ok(root.parts.results.children.length>0);
  assert.match(root.parts.status.textContent,/General Bacterial Spot videos/i);
});

test('crop selector switches from general to crop-specific recommendations',()=>{
  const f=fixture(false,'',false,true,'Crop','Bacterial Spot'),root=f.state.section;
  assert.doesNotMatch(f.requests[0].url,/crop=/i);
  root.parts.cropSelect.value='Tomato';
  root.parts.cropSelect.events.change();
  assert.equal(f.requests.length,2);
  assert.match(f.requests[1].url,/crop=Tomato/);
  assert.match(f.requests[1].url,/disease=Bacterial\+Spot/);
});

test('general recommendations pass optional scientific name as a search hint',()=>{
  const f=fixture(false,'',false,true,'','Bacterial Spot','Xanthomonas spp.');
  assert.match(f.requests[0].url,/scientific_name=Xanthomonas\+spp\./);
  assert.doesNotMatch(f.requests[0].url,/crop=Crop/i);
});

test('inline diagnosis with missing disease shows clear message and skips API request',()=>{
  const f=fixture(false,'',false,true,'Tomato',''),root=f.state.section;
  assert.equal(f.requests.length,0);
  assert.match(root.parts.status.textContent,/predicted condition is missing/i);
});
test('inline empty results show a useful no-match message without external controls',async()=>{
  const f=fixture(false,'',false,true);
  respond(f.requests[0],{videos:[]});await flush();
  assert.match(f.state.section.parts.status.textContent,/No relevant videos were found/);
  assert.equal(f.state.section.parts.results.children.length,0);
});

test('inline rare-condition fallback labels general crop management without changing the diagnosis',async()=>{
  const f=fixture(false,'',false,true);
  respond(f.requests[0],{...data,crop:'Banana',disease:'Pestalotiopsis',matchScope:'crop_management'});await flush();
  assert.ok(f.state.section.parts.results.children.length>0);
  assert.equal(f.state.section.parts.status.textContent,'General Banana disease-management videos; these are not specific to Pestalotiopsis.');
});
