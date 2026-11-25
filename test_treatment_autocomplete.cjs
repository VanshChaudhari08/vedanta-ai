const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const autocomplete=fs.readFileSync('static/js/treatment-search.js','utf8');
const controller=fs.readFileSync('static/js/youtube.js','utf8');
const vocabulary={crops:[
  {name:'Tomato',aliases:['tomato'],diseases:['early blight','late blight','bacterial spot','septoria leaf spot']},
  {name:'Potato',aliases:['potato'],diseases:['early blight','late blight']},
  {name:'Bell Pepper',aliases:['bell pepper','pepper','capsicum'],diseases:['bacterial spot']},
  {name:'Banana',aliases:['banana'],diseases:['panama disease']}
],diseases:['early blight','late blight','blight','bacterial spot','panama disease','leaf spot'],
 topics:['treatment','symptoms','prevention','organic management'],diseaseAliases:{}};
class Element {
  constructor(tag='div',text=''){this.tag=tag;this._text=text;this.children=[];this.events={};this.attrs={};this.dataset={};this.hidden=false;this.value='';this.isConnected=true;
    this.classList={add:()=>this.hidden=true,remove:()=>this.hidden=false};}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join('');}
  set textContent(value){this._text=value;this.children=[];}
  set innerHTML(_){throw new Error('Unsafe HTML rendering');}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this._text='';this.children=nodes;}
  setAttribute(k,v){this.attrs[k]=v;}
  removeAttribute(k){delete this.attrs[k];}
  getAttribute(k){return this.attrs[k];}
  addEventListener(k,fn){(this.events[k] ||= []).push(fn);}
  fire(k,event={}){event.target ||= this;event.preventDefault ||= ()=>{event.prevented=true;};for(const fn of this.events[k] || [])fn(event);return event;}
  contains(node){return node===this || this.children.some(c=>c.contains(node));}
  focus(){this.fire('focus');}
  scrollIntoView(){}
}
function fixture(feed=false){
  const requests=[],timers=new Map();let id=0;
  const section=new Element(),form=new Element('form'),input=new Element('input'),list=new Element(),clear=new Element('button');
  section.dataset={liveSearch:'true',defaultFeed:feed ? 'latest':'',minQueryLength:'3',debounceMs:'500',initialQuery:''};
  const status=new Element(),results=new Element(),retry=new Element('button');
  section.parts={form,suggestions:list,clear,status,results,retry};
  section.querySelector=s=>section.parts[s.match(/youtube-(\w+)/)[1]];
  form.elements={namedItem:name=>name==='q'?input:null};form.append(input,list,clear);
  const script=new Element('script',JSON.stringify(vocabulary));
  const document=new Element('document');document.documentElement={lang:'en'};
  document.querySelector=()=>section;document.getElementById=id=>id==='videoSearchVocabulary'?script:null;
  document.createElement=tag=>new Element(tag);document.createTextNode=text=>new Element('#text',text);
  const window=new Element('window');window.setTimeout=(fn,delay)=>{timers.set(++id,{fn,delay});return id;};window.clearTimeout=id=>timers.delete(id);
  const fetch=(url,options)=>new Promise(resolve=>requests.push({url,options,resolve}));
  const context={window,document,fetch,AbortController,URL,URLSearchParams,Map,Set,Date,Number,Error};
  vm.createContext(context);vm.runInContext(autocomplete,context);vm.runInContext(controller,context);
  return {window,document,section,form,input,list,clear,status,results,retry,requests,timers,
    type(text){input.value=text;input.fire('input');},
    tick(){const pending=[...timers.values()];timers.clear();for(const timer of pending)timer.fn();},
    submit(){form.fire('submit');},suggest:text=>window.VedantaTreatmentSearch.suggestions(text,vocabulary)};
}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function respond(request,data,status=200){request.resolve({ok:status<400,status,json:async()=>data});}
const result={videos:[{videoId:'abcdefghijk',title:'Tomato early blight',channelTitle:'Fixture',thumbnail:'https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg',publishedAt:'2025-01-01',duration:'PT2M',categories:['Disease Overview'],category:'Disease Overview',language:'en'}]};

test('local suggestions narrow from crop to blight and contain no duplicates',()=>{
  const f=fixture();
  for(const q of ['t','to','tom','tomato'])assert.ok(f.suggest(q).length>0,q);
  const general=f.suggest('tomato');assert.ok(general.includes('Tomato early blight treatment'));
  for(const q of ['tomato blight','tomato blight leaf disease']){
    const options=f.suggest(q);assert.ok(options.some(s=>s.includes('early blight')));assert.ok(options.some(s=>s.includes('late blight')));
    assert.ok(options.every(s=>s.toLowerCase().includes('tomato')&&s.toLowerCase().includes('blight')));
    assert.ok(options.length<=8);assert.equal(new Set(options).size,options.length);
  }
  assert.ok(f.suggest('tomato early blight').every(s=>s.includes('early blight')));
  assert.ok(f.suggest('pepper bacterial spot').length>0);assert.ok(f.suggest('banana panama disease').length>0);
});
test('short input only suggests locally and fast typing sends one debounced search',()=>{
  const f=fixture();f.type('t');f.tick();f.type('to');f.tick();assert.equal(f.requests.length,0);
  f.type('tom');f.type('tomato');assert.equal(f.timers.size,1);
  assert.equal([...f.timers.values()][0].delay,500);assert.equal(f.requests.length,0);
  f.tick();assert.equal(f.requests.length,1);assert.match(f.requests[0].url,/api\/youtube\/search\?q=tomato/);
  assert.equal(f.input.attrs['aria-expanded'],'true');assert.ok(f.list.children.some(c=>c.children.some(child=>child.tag==='mark')));
});
test('keyboard arrows select options, Enter submits selected query, Escape and outside close',()=>{
  const f=fixture();f.type('tomato blight');
  f.input.fire('keydown',{key:'ArrowDown'});assert.equal(f.input.attrs['aria-activedescendant'],'videoSuggestion0');
  f.input.fire('keydown',{key:'ArrowDown'});assert.equal(f.list.children[1].attrs['aria-selected'],'true');
  f.input.fire('keydown',{key:'ArrowUp'});const selected=f.list.children[0].textContent;
  const event=f.input.fire('keydown',{key:'Enter'});assert.equal(event.prevented,true);assert.equal(f.input.value,selected);
  assert.equal(f.requests.length,1);assert.equal(f.list.hidden,true);assert.equal(f.timers.size,0);
  f.type('tomato');f.input.fire('keydown',{key:'Escape'});assert.equal(f.list.hidden,true);
  f.input.fire('focus');assert.equal(f.list.hidden,false);f.document.fire('pointerdown',{target:new Element()});assert.equal(f.list.hidden,true);
});
test('touch/click selection fills input; clear restores latest feed without inserting diagnosis',()=>{
  const f=fixture(true);assert.match(f.requests[0].url,/feed=latest/);
  f.type('banana panama');const option=f.list.children[0],value=option.textContent;
  const down=option.fire('pointerdown');assert.equal(down.prevented,true);option.fire('click');
  assert.equal(f.input.value,value);assert.equal(f.requests.length,2);assert.equal(f.list.hidden,true);
  f.clear.fire('click');assert.equal(f.input.value,'');assert.match(f.requests[2].url,/feed=latest/);assert.equal(f.clear.hidden,true);
});
test('out-of-order responses cannot overwrite a more specific query, and backspace invalidates',async()=>{
  const f=fixture();f.type('tomato');f.tick();f.type('tomato early blight');
  assert.equal(f.requests[0].options.signal.aborted,true);f.tick();
  respond(f.requests[1],result);await flush();const rendered=f.results.textContent;
  respond(f.requests[0],{videos:[]});await flush();assert.equal(f.results.textContent,rendered);
  f.type('to');f.tick();assert.equal(f.results.children.length,0);assert.equal(f.requests.length,2);
});
test('repeated normalized searches use response cache while manual search cancels debounce',async()=>{
  const f=fixture();f.type('Tomato early blight');f.submit();assert.equal(f.timers.size,0);
  respond(f.requests[0],result);await flush();f.type('  TOMATO   EARLY BLIGHT  ');f.tick();await flush();
  assert.equal(f.requests.length,1);assert.ok(f.results.children.length>0);
});
test('no results, quota failure, retry and incomplete query have accurate states',async()=>{
  const f=fixture();f.type('tomato');f.tick();respond(f.requests[0],{videos:[]});await flush();
  assert.equal(f.status.textContent,'No relevant treatment videos found. Try another plant or disease name.');
  f.type('tomato blight');f.tick();respond(f.requests[1],{error:'quota_exceeded'},503);await flush();
  assert.equal(f.status.textContent,'Unable to load YouTube videos right now. Please try again.');assert.equal(f.retry.hidden,false);
  f.retry.fire('click');assert.equal(f.requests.length,3);
  f.type('tom');f.tick();respond(f.requests[3],{videos:[],incomplete:true});await flush();
  assert.match(f.status.textContent,/Keep typing/);
});
test('IME composition waits for completion before suggestions and live request',()=>{
  const f=fixture();f.input.fire('compositionstart');f.type('tomato');f.tick();assert.equal(f.requests.length,0);
  f.input.fire('compositionend');f.tick();assert.equal(f.requests.length,1);
});
