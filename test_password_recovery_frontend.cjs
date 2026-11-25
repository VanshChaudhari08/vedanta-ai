const test=require('node:test');const assert=require('node:assert/strict');const vm=require('node:vm');const fs=require('node:fs');
function setup({response={next_url:'/reset-password'},ok=true,fail=false,wait=false,timer=false}={}) {
 const events={};const requests=[];const navigation=[];const button={textContent:'Verify OTP',disabled:false};
 const status={classList:{remove(){},add(){}},textContent:''};
 const form={action:'/api/auth/verify-otp',dataset:{loading:'Verifying...'},reportValidity:()=>true,fields:{otp:'123456',csrfmiddlewaretoken:'csrf-value'},reset(){this.resetCalled=true;},querySelector:()=>button,addEventListener(event,fn){this[event]=fn;}};
 const passwordInputs=[{type:'password'},{type:'password'}];
 const toggle={pressed:'false',textContent:'Show passwords',getAttribute(){return this.pressed;},setAttribute(_,v){this.pressed=v;},addEventListener(_,fn){this.click=fn;}};
 const expiry={dataset:{otpExpires:new Date(Date.now()+300000).toISOString()}};
 const resend={dataset:{resendAt:new Date(Date.now()+60000).toISOString()},disabled:false};const count={textContent:''};
 const code={value:'123456',focus(){}};
 const document={querySelectorAll(selector){if(selector==='[data-recovery-form]')return [form];if(selector==='[data-recovery-submit]')return timer?[button,resend]:[button];if(selector.includes('new_password'))return passwordInputs;return [];},querySelector(selector){return {'[data-recovery-status]':status,'[data-otp-expires]':timer?expiry:null,'[data-resend-at]':timer?resend:null,'[data-otp-countdown]':count,'[data-resend-countdown]':count,'[name="otp"]':code,'[data-toggle-recovery-password]':toggle}[selector]||null;}};
 let resolve;const fetch=async(url,options)=>{requests.push({url,options});if(fail)throw Error('network');if(wait)await new Promise(r=>resolve=r);return {ok,json:async()=>response};};
 const window={location:{assign:url=>navigation.push(url),replace:url=>navigation.push(url),reload:()=>navigation.push('reload')},setInterval(){},addEventListener(name,fn){events[name]=fn;}};
 class FormData{constructor(target){this.target=target;}entries(){return Object.entries(this.target.fields);}}
 vm.runInNewContext(fs.readFileSync('static/js/password-recovery.js','utf8'),{document,window,fetch,FormData,Date});
 return {form,button,status,requests,navigation,resend,toggle,passwordInputs,events,submit:()=>form.submit({preventDefault(){}}),resolve:()=>resolve()};
}
test('OTP is submitted with CSRF and redirects without putting credentials in the URL',async()=>{const s=setup();await s.submit();assert.equal(s.requests[0].url,'/api/auth/verify-otp');assert.equal(s.requests[0].options.headers['X-CSRFToken'],'csrf-value');assert.equal(JSON.parse(s.requests[0].options.body).otp,'123456');assert.deepEqual(s.navigation,['/reset-password']);assert.equal(s.form.resetCalled,true);});
test('invalid OTP stays on the page with an accessible error',async()=>{const s=setup({ok:false,response:{error:'Invalid verification code.'}});await s.submit();assert.equal(s.status.textContent,'Invalid verification code.');assert.equal(s.navigation.length,0);assert.equal(s.button.disabled,false);});
test('expired reset authorization redirects to recovery',async()=>{const s=setup({ok:false,response:{error:'Start again',next_url:'/forgot-password'}});await s.submit();assert.deepEqual(s.navigation,['/forgot-password']);});
test('duplicate submissions are ignored until the pending request completes',async()=>{const s=setup({wait:true});const pending=s.submit();assert.equal(s.button.disabled,true);await s.submit();assert.equal(s.requests.length,1);s.resolve();await pending;assert.equal(s.button.disabled,false);});
test('network failure restores the submit button for retry',async()=>{const s=setup({fail:true});await s.submit();assert.match(s.status.textContent,/Please try again/);assert.equal(s.button.disabled,false);});
test('cooldown prevents resend and show/hide is keyboard accessible',()=>{const s=setup({timer:true});assert.equal(s.resend.disabled,true);s.toggle.click.call(s.toggle);assert.equal(s.passwordInputs[0].type,'text');assert.equal(s.toggle.pressed,'true');s.toggle.click.call(s.toggle);assert.equal(s.passwordInputs[0].type,'password');});
test('history restoration refreshes server authorization',()=>{const s=setup();s.events.pageshow({persisted:true});assert.deepEqual(s.navigation,['reload']);});
test('server error contents use textContent and external redirects are ignored',async()=>{const s=setup({ok:false,response:{error:'<img src=x onerror=alert(1)>'}});await s.submit();assert.equal(s.status.textContent,'<img src=x onerror=alert(1)>');const other=setup({response:{next_url:'https://example.com/'}});await other.submit();assert.equal(other.navigation.length,0);});
