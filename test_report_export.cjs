const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
function setup({pending=false,loading=false,token='signed-current-videos',url='/user/reports/scan/12/download/'}={}) {
  let handler; const alerts=[]; const submissions=[]; const frames=[];
  const section={dataset:{exportToken:token,exportLoading:String(loading)},querySelector:()=>({querySelector:()=>null})};
  const document={addEventListener:(_,fn)=>handler=fn,getElementById:()=>({textContent:JSON.stringify(url)}),
    querySelector(selector){if(selector.includes('inline-recommendations'))return section;if(selector.includes('guidance-pending'))return pending?{}:null;if(selector.includes('guidanceToken'))return {value:'csrf-value'};return null;},
    createElement(type){if(type==='input')return {};if(type==='iframe'){const frame={style:{},setAttribute(){},remove(){this.removed=true;},contentDocument:{body:{textContent:'Complete report'},querySelector:selector=>selector==='.report-document'?{}:null},contentWindow:{addEventListener(event,callback){frame[event]=callback;}}};frames.push(frame);return frame;}return {inputs:[],append(input){this.inputs.push(input);},submit(){submissions.push({action:this.action,target:this.target,method:this.method,fields:Object.fromEntries(this.inputs.map(x=>[x.name,x.value]))});},remove(){}};},body:{append(){}}};
  vm.runInNewContext(fs.readFileSync('static/js/report-export.js','utf8'),{document,window:{alert:message=>alerts.push(message)}});
  return {alerts,submissions,frames,section,click(format){handler({target:{closest:()=>({dataset:{diagnosticExport:format}})}});}};
}
test('print and PDF use complete server export and current signed videos',()=>{
 for(const format of ['print','pdf']){const s=setup();s.click(format);assert.equal(s.submissions.length,1);assert.equal(s.submissions[0].method,'POST');assert.equal(s.submissions[0].fields.format,format);assert.equal(s.submissions[0].fields.video_token,'signed-current-videos');assert.equal(s.submissions[0].fields.csrfmiddlewaretoken,'csrf-value');}
});
test('pending guidance cannot silently generate a partial report',()=>{const s=setup({pending:true});s.click('pdf');assert.equal(s.submissions.length,0);assert.match(s.alerts[0],/still loading/);});
test('videos loading without a snapshot require completion',()=>{const s=setup({loading:true,token:''});s.click('pdf');assert.equal(s.submissions.length,0);assert.equal(s.alerts.length,1);});
test('visible cached videos can be exported during background refresh',()=>{const s=setup({loading:true});s.click('print');assert.equal(s.submissions.length,1);});
test('missing saved scan shows a useful message',()=>{const s=setup({url:''});s.click('pdf');assert.equal(s.submissions.length,0);assert.match(s.alerts[0],/Scan History/);});

test('Print Result targets an invisible frame and never opens a new tab',()=>{
 const s=setup();s.click('print');assert.equal(s.submissions[0].target,'vedanta-report-print-frame');
 assert.equal(s.frames.length,1);assert.equal(s.frames[0].style.left,'-10000px');
 s.frames[0].onload();s.frames[0].afterprint();assert.equal(s.frames[0].removed,true);
});
test('failed print preparation shows an error and removes the frame',()=>{
 const s=setup();s.click('print');s.frames[0].contentDocument.querySelector=()=>null;s.frames[0].onload();
 assert.equal(s.frames[0].removed,true);assert.match(s.alerts[0],/could not be prepared/);
});
test('repeated print requests replace the previous frame',()=>{
 const s=setup();s.click('print');s.click('print');assert.equal(s.frames.length,2);assert.equal(s.frames[0].removed,true);
});
