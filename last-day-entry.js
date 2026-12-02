(()=>{
"use strict";
const tg=window.Telegram?.WebApp;
if(!tg?.initData)return;
const host=document.getElementById("wallet-view");
if(!host)return;
const api="https://nyan-wallet-bridge.qwertsyik.workers.dev";
try{sessionStorage.setItem("nyan_last_day_init",tg.initData)}catch(_){}
fetch(api+"/api/last-day/status",{headers:{"X-Telegram-Init-Data":tg.initData},cache:"no-store",signal:AbortSignal.timeout(8000)})
.then(r=>r.ok?r.json():null).then(s=>{
 if(!s||(!s.visible&&!s.owner))return;
 let b=document.createElement("button");b.id="last-day-open";b.type="button";
 b.style.cssText="display:block;width:100%;margin:16px 0;padding:20px;text-align:left;border:1px solid #625661;border-radius:22px;background:#28242a;color:#eee8ec;font:inherit;box-shadow:0 6px 24px #29222a22";
 const t=document.createElement("strong");t.textContent="ничего не вечно.";t.style.cssText="font-size:22px;display:block;letter-spacing:-.04em";
 const sub=document.createElement("small");sub.textContent=s.visible?"найдена последняя запись · открыть архив":"предпросмотр · только для владельца";sub.style.cssText="display:block;color:#b9adb7;margin-top:8px";b.append(t,sub);
 b.onclick=()=>{location.href="./last-day.html"+location.search+location.hash};
 const mount=()=>{if(!host.contains(b))host.prepend(b)};mount();new MutationObserver(mount).observe(host,{childList:true});
}).catch(()=>{});
})();