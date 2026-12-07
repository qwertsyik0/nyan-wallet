const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(require('path').join(__dirname,'../final-lavka-entry.js'),'utf8');
function navigate(input,start){
 const u=new URL(input);let target=null;
 vm.runInNewContext(source,{URL,URLSearchParams,window:{Telegram:{WebApp:{initDataUnsafe:{start_param:start}}}},
  document:{getElementById:()=>null},location:{href:u.href,search:u.search,hash:u.hash,replace:x=>{target=x}}});
 return target;
}
assert.equal(navigate('https://example.com/index.html?startapp=final_lavka#tgWebAppData=test',''),
 'https://example.com/final-lavka.html?startapp=final_lavka#tgWebAppData=test');
assert.equal(navigate('https://example.com/index.html?final_lavka_home=1#tgWebAppData=test','final_lavka'),null);
assert.equal(navigate('https://example.com/index.html#tgWebAppStartParam=final_lavka',''),
 'https://example.com/final-lavka.html#tgWebAppStartParam=final_lavka');
assert.equal(navigate('https://example.com/index.html',''),null);
console.log('Deep link, Telegram launch data, normal entry and return-to-Wallet guards: passed');
