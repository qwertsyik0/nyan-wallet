(()=>{"use strict";
const tg=window.Telegram?.WebApp,params=new URLSearchParams(location.search),hash=new URLSearchParams(location.hash.slice(1));
const start=tg?.initDataUnsafe?.start_param||params.get("startapp")||params.get("tgWebAppStartParam")||hash.get("tgWebAppStartParam");
if(["final_lavka","final_lavka_v3"].includes(start)&&params.get("final_lavka_home")!=="1"){const target=new URL("./final-lavka.html",location.href);target.search=location.search;target.hash=location.hash;location.replace(target.href);return}
const host=document.getElementById("wallet-view");if(!host||document.getElementById("final-lavka-open"))return;
const a=document.createElement("a");a.id="final-lavka-open";a.href="./final-lavka.html";
const url=new URL(a.href);url.search=location.search;url.hash=location.hash;a.href=url.href;
a.style.cssText="display:flex;align-items:center;gap:14px;padding:17px 18px;margin:16px 0;border:1px solid #efd8e2;border-radius:20px;background:#fff0f6;color:#6e2147;text-decoration:none;font:inherit";
const image=document.createElement("img");image.src="./assets/nyan-future-vote/nyanik.png";image.alt="";image.width=52;image.height=52;image.style.cssText="object-fit:contain;image-rendering:pixelated";
const text=document.createElement("span"),title=document.createElement("strong"),sub=document.createElement("small");title.textContent="Новое начало";title.style.cssText="display:block;font-size:19px;letter-spacing:-.03em";sub.textContent="Лавка личных промокодов";sub.style.cssText="display:block;font-size:12px;color:#a66a84;margin-top:3px";text.append(title,sub);a.append(image,text);
const mount=()=>{if(!host.contains(a))host.prepend(a)};const roots=location.hostname==="qwertsyik0.github.io"?["https://nyan-wallet-qwert.duckdns.org","https://nyan-wallet-153-76-175-145.sslip.io"]:[location.origin];
(async()=>{for(const root of roots){try{const r=await fetch(root+"/api/final-lavka/catalog",{cache:"no-store",signal:AbortSignal.timeout(8000)});if(!r.ok)continue;const data=await r.json();if(!data?.ok)continue;mount();new MutationObserver(mount).observe(host,{childList:true});return}catch(_){}}})();
})();
