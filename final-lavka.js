(() => {
"use strict";
const tg=window.Telegram?.WebApp, $=id=>document.getElementById(id);
const PREVIEW=new URLSearchParams(location.search).get("preview")==="1";
const ROOT_APIS=["https://nyan-wallet-qwert.duckdns.org","https://nyan-wallet-153-76-175-145.sslip.io"];
const API_BASES=location.hostname==="qwertsyik0.github.io"||ROOT_APIS.includes(location.origin)?ROOT_APIS:[location.origin];
let API=API_BASES[0];
try{const saved=sessionStorage.getItem("final-lavka-api");if(API_BASES.includes(saved))API=saved}catch(_){}
const labels={price:"Спеццена",year:"Аккаунт по годам",discount:"Скидка",gift:"Подарок"};
const dialog=$("buy-dialog");let catalog=null,me=null,filter="all",selected=null,buying=false,loadId=0;
const pending=new Map();let clockOffset=0;
tg?.ready();tg?.expand();
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
function button(text,run,cls){const b=node("button",text,cls);b.type="button";b.onclick=run;return b}
function money(n){return Number(n).toLocaleString("ru-RU")}
function date(v){return new Date(v).toLocaleString("ru-RU",{timeZone:"Europe/Moscow",day:"numeric",month:"long",hour:"2-digit",minute:"2-digit"})+" мск"}
function notice(text,error=false){$("status").textContent=text;$("status").className="status"+(error?" error":"")}
function requestKey(sku){let key=pending.get(sku);try{key=key||localStorage.getItem("final-lavka-request:"+sku)}catch(_){}if(!key){const data=new Uint8Array(20);crypto.getRandomValues(data);key=Array.from(data,x=>x.toString(16).padStart(2,"0")).join("");pending.set(sku,key);try{localStorage.setItem("final-lavka-request:"+sku,key)}catch(_){}}return key}
function forgetKey(sku){pending.delete(sku);try{localStorage.removeItem("final-lavka-request:"+sku)}catch(_){}}
async function api(path,body,publicRead=false){
 if(!publicRead&&!tg?.initData)throw Error("Открой лавку внутри Telegram через Nyan Wallet");
 const targets=body===undefined?[API,...API_BASES.filter(base=>base!==API)]:[API];let last;
 for(const base of targets){
  const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),body===undefined?8000:25000);
  try{
   const headers={Accept:"application/json"};if(tg?.initData)headers["X-Telegram-Init-Data"]=tg.initData;
   if(body!==undefined)headers["Content-Type"]="application/json";
   const r=await fetch(base+"/api/final-lavka"+path,{method:body===undefined?"GET":"POST",headers,body:body===undefined?undefined:JSON.stringify(body),cache:"no-store",signal:ctrl.signal});
   let data;try{data=await r.json()}catch(_){throw Error("Сервер вернул неполный ответ")}
   if(!r.ok){const e=Error(typeof data.detail==="string"?data.detail:"Лавка пока недоступна");e.http=r.status;throw e}
   if(body===undefined){API=base;try{sessionStorage.setItem("final-lavka-api",base)}catch(_){}}
   return data;
  }catch(e){
   last=e;
   if(body!==undefined||e.http&&e.http<500)break;
  }finally{clearTimeout(timer)}
 }
 if(last?.name==="AbortError"||last instanceof TypeError)throw Error(body===undefined?"Telegram не может связаться с сервером. Попробуй другую сеть или VPN и открой ссылку заново.":"Ответ о покупке не получен. Проверь «Мои коды» или повтори попытку — вторично лапкоины не спишутся.");
 throw last||Error("Нет соединения с сервером");
}

function description(p){return p.kind==="gift"?"К покупке аккаунта от "+money(p.minimum_rub)+" ₽":p.kind==="discount"?"На обычную цену одного аккаунта":"Покупка аккаунта по специальной цене"}
function headline(p){return p.kind==="discount"?"−"+p.percent+"%":p.kind==="gift"?"В подарок":money(p.offer_rub)+" ₽"}
function owned(sku){return me?.vouchers?.some(v=>v.offer.sku===sku)}
function availability(p){if(owned(p.sku))return "Код уже получен";if(!p.enabled||p.remaining===0)return "Нет кодов";if(!catalog?.opened)return "Лавка закрыта";if(!tg?.initData)return "Открыть в Telegram";if(me?.blocked)return "Недоступно";if(me?.balance==null)return "Открой кошелёк";return null}
function render(){
 $("products").replaceChildren();
 for(const p of catalog?.items||[]){
  if(filter!=="all"&&p.kind!==filter)continue;
  const card=node("article",undefined,"product");card.append(node("small",labels[p.kind]),node("h2",p.title),node("div",headline(p),"value"),node("p",description(p)));
  card.append(node("span",money(p.price)+" ЛК за код","lk-cost"));
  const unavailable=availability(p);const b=button(unavailable||"Получить код",()=>openOffer(p));b.disabled=Boolean(unavailable);card.append(b,node("span",p.remaining===null?"Личный код на 5 суток":"Доступно кодов: "+p.remaining,"remaining"));$("products").append(card);
 }
 $("balance").textContent=me?.balance==null?"— ЛК":money(me.balance)+" ЛК";
 $("codes-count").textContent=me?.vouchers?.length||0;
 $("manage-tab").hidden=!me?.is_owner;$("open-telegram").hidden=Boolean(tg?.initData);
 renderVouchers();
 if(me?.is_owner)renderSettings();
}
function effectiveStatus(v){if(v.status==="redeemed")return "redeemed";return Date.now()+clockOffset>=Date.parse(v.expires_at)?"expired":"active"}
function voucherCard(v,owner=false){
 const card=node("article",undefined,"voucher"),state=effectiveStatus(v),stateText={active:"Действует",expired:"Срок истёк",redeemed:"Использован"}[state];
 card.append(node("span",stateText,"badge "+state),node("h3",v.offer.title));
 const row=node("div",undefined,"code-row");row.append(node("span",v.code,"code"),button("Копировать",async e=>{const target=e.currentTarget;try{await navigator.clipboard.writeText(v.code);target.textContent="Скопировано"}catch(_){notice("Твой код: "+v.code)}}));card.append(row);
 card.append(node("p",description(v.offer)),node("p","До "+date(v.expires_at)),node("p","Получен за "+money(v.price)+" ЛК"));
 if(owner)card.append(node("div",(v.username?"@"+v.username+" · ":"")+"ID: "+v.telegram_id,"owner-details"));
 return card;
}
function renderVouchers(){
 const host=$("vouchers");host.replaceChildren();
 if(!me?.vouchers?.length)host.append(node("p",tg?.initData?"Здесь появятся твои личные промокоды.":"Открой лавку через Telegram, чтобы увидеть свои коды.","empty"));
 for(const v of me?.vouchers||[])host.append(voucherCard(v));
 $("my-id").textContent=tg?.initDataUnsafe?.user?.id?"Твой Telegram ID: "+tg.initDataUnsafe.user.id:"";
}
function showView(which){
 for(const id of ["catalog","codes","manage"]){$(id+"-view").hidden=id!==which;$(id+"-tab").classList.toggle("active",id===which)}
 if(which==="manage"&&me?.is_owner)loadOrders();
}
function openOffer(p){selected=p;$("buy-title").textContent=p.title;$("buy-description").textContent=headline(p)+". "+description(p);$("buy-price").textContent=money(p.price)+" лапкоинов";$("buy-error").textContent="";$("confirm-buy").disabled=me.balance<p.price;$("confirm-buy").textContent=me.balance<p.price?"Не хватает лапкоинов":"Получить код";dialog.showModal()}
$("close-dialog").onclick=()=>{if(!buying)dialog.close()};dialog.addEventListener("cancel",e=>{if(buying)e.preventDefault()});
$("confirm-buy").onclick=async()=>{
 if(buying||!selected)return;buying=true;const item=selected;$("confirm-buy").disabled=true;$("confirm-buy").textContent="Получаем код…";$("buy-error").textContent="";
 try{
  const result=await api("/buy",{sku:item.sku,request_key:requestKey(item.sku)});forgetKey(item.sku);
  me.balance=result.balance;me.vouchers=me.vouchers.filter(v=>v.id!==result.voucher.id);me.vouchers.unshift(result.voucher);
  render();dialog.close();showView("codes");notice("Промокод сохранён. Действует до "+date(result.voucher.expires_at));tg?.HapticFeedback?.notificationOccurred("success");
  api("/catalog",undefined,true).then(data=>{catalog=data;render()}).catch(()=>{});
 }catch(e){$("buy-error").textContent=e.message;$("confirm-buy").disabled=false;$("confirm-buy").textContent="Повторить попытку";if(e.http===409)api("/me").then(data=>{me=data;render()}).catch(()=>{})}
 finally{buying=false}
};
function renderSettings(){
 $("toggle-shop").textContent=catalog.opened?"Закрыть лавку":"Открыть лавку";$("settings").replaceChildren();
 for(const p of catalog.items){
  const box=node("div",undefined,"setting");box.append(node("h3",p.title+" · выдано "+p.sold));const fields=node("div",undefined,"setting-fields");
  const price=node("input");price.type="number";price.min="1";price.max="1000000";price.value=p.price;
  const stock=node("input");stock.type="number";stock.min=String(p.sold);stock.max="100000";stock.placeholder="Без ограничения";stock.value=p.stock??"";
  for(const [text,input] of [["Стоимость, ЛК",price],["Всего кодов",stock]]){const label=node("label",text);label.append(input);fields.append(label)}
  const enabled=node("input");enabled.type="checkbox";enabled.checked=p.enabled;const l=node("label");l.append(enabled,document.createTextNode("Доступно в каталоге"));
  const save=button("Сохранить",async()=>{save.disabled=true;try{await api("/owner/configure",{sku:p.sku,price:Number(price.value),stock:stock.value===""?null:Number(stock.value),enabled:enabled.checked});await load();notice("Предложение сохранено")}catch(e){notice(e.message,true)}finally{save.disabled=false}});
  box.append(fields,l,node("br"),save);$("settings").append(box);
 }
}
$("toggle-shop").onclick=async e=>{const b=e.currentTarget;b.disabled=true;try{await api("/owner/visibility",{opened:!catalog.opened});await load()}catch(e){notice(e.message,true)}finally{b.disabled=false}};
async function loadOrders(){try{const data=await api("/owner/orders");$("orders").replaceChildren();for(const v of data.orders)$("orders").append(voucherCard(v,true));if(!data.orders.length)$("orders").append(node("p","Покупок пока нет.","empty"))}catch(e){notice(e.message,true)}}
$("refresh-orders").onclick=loadOrders;
$("redeem-form").onsubmit=async e=>{
 e.preventDefault();const form=e.currentTarget,b=form.querySelector("button[type=submit]");if(b.disabled)return;
 const data=new FormData(form),code=String(data.get("code")).trim().toUpperCase(),uid=Number(data.get("telegram_id")),sum=Math.round(Number(data.get("amount"))*100);
 if(!/^[A-Z2-9]{7}$/.test(code)||!Number.isSafeInteger(uid)||uid<=0||!Number.isSafeInteger(sum)||sum<=0){notice("Проверь код, ID и сумму покупки",true);return}
 if(!confirm("Отметить код "+code+" использованным для ID "+uid+"?"))return;
 b.disabled=true;try{const result=await api("/owner/redeem",{code,telegram_id:uid,order_kopecks:sum});const message=result.repeated?"Этот код уже использован":"Код погашен. К оплате: "+(result.pay_kopecks/100).toLocaleString("ru-RU",{minimumFractionDigits:2})+" ₽";await loadOrders();await load();notice(message)}catch(e){notice(e.message,true)}finally{b.disabled=false}
};
async function load(){
 const generation=++loadId;
 try{
  const goods=PREVIEW?await fetch("./final-lavka-preview.json").then(r=>r.json()):await api("/catalog",undefined,true);
  if(generation!==loadId)return;catalog=goods;me=null;render();
  if(!PREVIEW&&tg?.initData){notice("Проверяем Telegram…");try{const profile=await api("/me");if(generation!==loadId)return;me=profile;clockOffset=Date.parse(profile.server_now)-Date.now();render()}catch(e){notice("Каталог открыт, но личный кабинет пока недоступен. "+e.message,true);return}}
  notice(PREVIEW?"Предпросмотр лавки. Здесь ничего не списывается.":catalog.opened?"":"Лавка готовится к открытию. Промокоды уже полученных покупок остаются доступными.");
 }catch(e){if(generation===loadId)notice("Не удалось загрузить лавку. "+e.message,true)}
}
for(const name of ["catalog","codes","manage"])$(name+"-tab").onclick=()=>showView(name);
for(const b of document.querySelectorAll("[data-filter]"))b.onclick=()=>{filter=b.dataset.filter;for(const x of document.querySelectorAll("[data-filter]")){const active=x===b;x.classList.toggle("active",active);x.setAttribute("aria-pressed",String(active))}render()};
for(const link of [$("back")]){const u=new URL(link.href);u.search=location.search;u.searchParams.delete("preview");u.searchParams.delete("startapp");u.searchParams.delete("tgWebAppStartParam");u.searchParams.set("final_lavka_home","1");u.hash=location.hash;link.href=u.href}
setInterval(()=>{if(!$("codes-view").hidden)renderVouchers()},30000);
load();
})();
