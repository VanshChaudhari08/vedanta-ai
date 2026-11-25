const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const script=fs.readFileSync('static/js/vedanta.js','utf8');
const start=script.indexOf('  const profilePhotoInput =');
const end=script.indexOf('  });',script.indexOf('    reader.readAsDataURL(file);',start))+5;
const source=script.slice(start,end);
function setup(storage=new Map(),pathname='/admin/profile/',fail=false,account='1'){
 const input={files:[{size:120,type:'image/png'}],value:'photo',addEventListener(_,fn){this.change=fn;}};
 const status={};const images=[{src:'default'},{src:'default'}];
 const document={body:{dataset:{profileStorageKey:account ? 'vedanta-profile-photo-'+account : ''}},querySelector:s=>s==='[data-profile-photo]'?input:s==='[data-profile-preview]'?images[0]:status,querySelectorAll:()=>images};
 class FileReader {addEventListener(name,fn){this[name]=fn;}readAsDataURL(){this.result='data:image/png;base64,test';this.load();}}
 const localStorage={getItem:key=>storage.get(key),setItem:(key,value)=>{if(fail)throw Error('Quota');storage.set(key,value);},removeItem:key=>storage.delete(key)};
 vm.runInNewContext(source,{document,window:{location:{pathname}},localStorage,FileReader});
 return {input,status,images,storage};
}
test('admin photo saves locally and reloads in profile and header',()=>{
 const state=setup();state.input.change();
 assert.equal(state.storage.get('vedanta-profile-photo-1'),'data:image/png;base64,test');
 const reload=setup(state.storage,'/admin/dashboard/');
 assert.ok(reload.images.every(image=>image.src==='data:image/png;base64,test'));
});
test('different accounts and signed-out pages do not reuse a photo',()=>{
 const storage=new Map([['vedanta-profile-photo-2','user-two-photo'],['vedanta-user-profile-photo','legacy-photo']]);
 const account=setup(storage);assert.equal(account.images[0].src,'default');account.input.change();
 assert.equal(setup(storage,'/user/profile/',false,'2').images[0].src,'user-two-photo');
 assert.equal(setup(storage,'/',false,'').images[0].src,'default');
 assert.equal(storage.has('vedanta-user-profile-photo'),false);
});
test('invalid or oversized files do not overwrite local photo',()=>{
 const state=setup();state.input.files=[{size:3*1024*1024,type:'image/png'}];state.input.change();
 assert.equal(state.storage.size,0);assert.match(state.status.textContent,/2 MB/);
 state.input.files=[{size:120,type:'text/html'}];state.input.change();
 assert.equal(state.storage.size,0);assert.match(state.status.textContent,/JPG/);
});
test('storage failure displays a warning without claiming persistence',()=>{
 const state=setup(new Map(),'/admin/profile/',true);state.input.change();
 assert.equal(state.storage.size,0);assert.match(state.status.textContent,/could not save/);
});
