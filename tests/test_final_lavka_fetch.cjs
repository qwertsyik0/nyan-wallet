const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(require('path').join(__dirname,'../final-lavka.js'),'utf8');
const code=source.slice(source.indexOf('async function api('),source.indexOf('\nfunction description('));
const roots=['https://nyan-wallet-qwert.duckdns.org','https://nyan-wallet-153-76-175-145.sslip.io'];
function client(fetch){const context={API:roots[0],API_BASES:roots,tg:{initData:'test-only'},fetch,AbortController,setTimeout,clearTimeout,TypeError,sessionStorage:{setItem(){}}};vm.createContext(context);vm.runInContext(code,context);return context;}
(async()=>{
 let calls=[];let c=client(async url=>{calls.push(url);if(calls.length===1)throw new TypeError('Failed to fetch');return {ok:true,json:async()=>({ok:true})}});
 await c.api('/catalog',undefined,true);assert.equal(calls.length,2);assert.equal(c.API,roots[1]);
 calls=[];c=client(async url=>{calls.push(url);throw new TypeError('Failed to fetch')});
 await assert.rejects(c.api('/buy',{sku:'usa',request_key:'test-only'}));assert.equal(calls.length,1,'POST must never be automatically sent to a second API');
 calls=[];c=client(async url=>{calls.push(url);return {ok:false,status:401,json:async()=>({detail:'Expired session'})}});
 await assert.rejects(c.api('/me'));assert.equal(calls.length,1,'Authentication failures must not be bypassed');
 console.log('Read-only network fallback, no POST retry, no auth-error fallback: passed');
})().catch(error=>{console.error(error);process.exit(1)});
