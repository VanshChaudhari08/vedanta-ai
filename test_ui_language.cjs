const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const code=fs.readFileSync('static/js/ui-language.js','utf8');
function setup(content){
 const window={};const document={getElementById:()=>content===null?null:{textContent:content}};
 vm.runInNewContext(code,{window,document});return window.VedantaI18n;
}
test('interface messages use the selected catalog while names and metadata remain unchanged',()=>{
 const ui=setup(JSON.stringify({'Settings':'Localized settings','Website Language':'Localized language'}));
 assert.equal(ui.t('Settings'),'Localized settings');
 assert.equal(ui.t('Apple Rust Leaf'),'Apple Rust Leaf');
 assert.equal(ui.t('Original video title'),'Original video title');
});
test('empty or damaged catalog falls back to English without blocking the page',()=>{
 for(const catalog of [null,'broken json','{}'])assert.equal(setup(catalog).t('Settings'),'Settings');
});
test('translated parameterized notices preserve original crop and disease names',()=>{
 const ui=setup(JSON.stringify({'General %(crop)s: %(disease)s':'Localized %(crop)s: %(disease)s'}));
 assert.equal(ui.t('General %(crop)s: %(disease)s',{crop:'Banana',disease:'Pestalotiopsis'}),'Localized Banana: Pestalotiopsis');
});
