(() => {
"use strict";
const tg=window.Telegram?.WebApp; tg?.ready();tg?.expand();
const API="https://nyan-wallet-qwert.duckdns.org";
const app=document.getElementById("app"),status=document.getElementById("status"),dialog=document.getElementById("editor");
let state,tab=new URLSearchParams(location.search).get("countries")==="free"?"countries":"overview",selectedSeason=null,busy=false,formAction,formKey,countryFilter=new URLSearchParams(location.search).get("countries")==="free"?"free":"all";
const names={draft:"Черновик",registration:"Регистрация",active:"Сезон идёт",paused:"Пауза",finished:"Сезон завершён",submitted:"На рассмотрении",needs_revision:"На доработке",approved:"Одобрено",in_progress:"В работе",completed:"Выполнено",rejected:"Отклонено",cancelled:"Отозвано"};
const kinds={decision:"Государственное решение",announcement:"Объявление",transfer:"Перевод другой стране",registration:"Заявка на страну"};
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
function button(text,fn,cls){const n=el("button",text,cls);n.type="button";n.onclick=fn;return n}
function card(title){const n=el("section",undefined,"card");if(title)n.append(el("h2",title));return n}
function date(v){return v?new Date(v).toLocaleString("ru-RU",{timeZone:"Europe/Moscow"})+" мск":""}
function amount(v){return Number(v||0).toLocaleString("ru-RU")}
function co(id){return state.countries.find(x=>x.id===Number(id))}
async function api(path,body){
 if(!tg?.initData)throw Error("Открой NYAN WORLD внутри Telegram через Nyan Wallet");
 const controller=new AbortController();let timer;
 const operation=(async()=>{
  const r=await fetch(API+"/api/world"+path,{method:body?"POST":"GET",headers:{"Content-Type":"application/json","X-Telegram-Init-Data":tg.initData},body:body?JSON.stringify(body):undefined,cache:"no-store",signal:controller.signal});
  let d;try{d=await r.json()}catch{throw Error("Сервер вернул неполный ответ. Нажми «Обновить».")}
  if(!r.ok)throw Error(typeof d?.detail==="string"?d.detail:"Ошибка сервера ("+r.status+"). Нажми «Обновить».");
  return d;
 })();
 const deadline=new Promise((_,reject)=>{timer=setTimeout(()=>{reject(Error("Сервер не ответил за 90 секунд. Нажми «Обновить» или проверь соединение."));controller.abort()},90000)});
 try{return await Promise.race([operation,deadline])}finally{clearTimeout(timer)}
}
let loadGeneration=0;
async function load(){
 const generation=++loadGeneration;
 const waking=setTimeout(()=>{if(generation===loadGeneration)status.textContent="Сервер просыпается после перерыва. Ещё немного…"},8000);
 try{
  status.className="";status.textContent="Загружаем…";
  const next=await api("/state"+(selectedSeason?"?season_id="+selectedSeason:""));
  if(generation!==loadGeneration)return;
  if(!next||!["countries","requests","ledger","audit","notices"].every(k=>Array.isArray(next[k])))throw Error("Не удалось прочитать данные кабинета. Нажми «Обновить».");
  state=next;render();status.textContent="";window.NyanWorldRules?.restore(state.season?.id)
 }catch(e){
  if(generation!==loadGeneration)return;
  status.className="error";status.textContent=e.message||"Не удалось загрузить кабинет. Нажми «Обновить».";
 }finally{clearTimeout(waking)}
}
async function act(kind,data,key=operationId()){return api("/actions",{kind,data,operation_id:key})}
function operationId(){if(typeof window.crypto?.randomUUID==="function")return window.crypto.randomUUID();const bytes=new Uint8Array(16);window.crypto.getRandomValues(bytes);bytes[6]=(bytes[6]&15)|64;bytes[8]=(bytes[8]&63)|128;const h=[...bytes].map(b=>b.toString(16).padStart(2,"0")).join("");return h.slice(0,8)+"-"+h.slice(8,12)+"-"+h.slice(12,16)+"-"+h.slice(16,20)+"-"+h.slice(20)}
function field(label,value="",type="text",options){const l=el("label",label);const n=el(options?"select":type==="textarea"?"textarea":"input");if(!options&&type!=="textarea")n.type=type;if(options)for(const [v,t] of options){const o=el("option",t);o.value=v;n.append(o)}n.value=value??"";if(type==="number"){n.step="1";n.max="1000000000000000";n.min="-1000000000000000"}l.append(n);document.getElementById("fields").append(l);return n}
function check(label,value){const l=el("label");const n=el("input");n.type="checkbox";n.checked=!!value;l.append(n,document.createTextNode(label));document.getElementById("fields").append(l);return n}
function indicatorFields(values={}){const wrap=el("div");document.getElementById("fields").append(el("h3","Показатели"),wrap);function add(k="",v=0){const row=el("div",undefined,"indicator-row"),key=el("input"),val=el("input");key.placeholder="Название";key.setAttribute("aria-label","Название показателя");key.value=k;val.type="number";val.step="1";val.value=v;val.setAttribute("aria-label","Значение показателя");row.append(key,val,button("×",()=>row.remove()));wrap.append(row)}Object.entries(values).forEach(([k,v])=>add(k,v));wrap.after(button("Добавить показатель",()=>add()));return ()=>Object.fromEntries([...wrap.children].filter(r=>r.children[0].value.trim()).map(r=>[r.children[0].value.trim(),num(r.children[1])]))}
function num(n){if(!n.value.trim())throw Error("Заполни числовое поле");const v=Number(n.value);if(!Number.isSafeInteger(v)||Math.abs(v)>1e15)throw Error("Нужно целое число в допустимых пределах");return v}
function optional(n){return n.value.trim()?num(n):null}
let editorFocus=null;
const fallbackBackdrop=el("div",undefined,"world-dialog-backdrop");
fallbackBackdrop.hidden=true;document.body.append(fallbackBackdrop);
dialog.setAttribute("aria-labelledby","form-title");dialog.setAttribute("aria-modal","true");dialog.setAttribute("role","dialog");
function restoreEditor(){fallbackBackdrop.hidden=true;document.documentElement.classList.remove("world-dialog-open");if(editorFocus?.isConnected)editorFocus.focus()}
function showEditor(){
 editorFocus=document.activeElement;
 if(!dialog.open){
  try{if(typeof dialog.showModal!=="function")throw Error("fallback");dialog.showModal()}
  catch{dialog.classList.add("world-dialog-fallback");dialog.setAttribute("open","");fallbackBackdrop.hidden=false}
 }
 document.documentElement.classList.add("world-dialog-open");
 document.getElementById("close").focus();
}
function hideEditor(){
 if(dialog.classList.contains("world-dialog-fallback")){dialog.removeAttribute("open");restoreEditor()}
 else if(typeof dialog.close==="function"){dialog.close();restoreEditor()}
 else{dialog.removeAttribute("open");restoreEditor()}
}
function open(title,build){
 document.getElementById("fields").replaceChildren();document.getElementById("form-title").textContent=title;
 document.getElementById("form-error").textContent="";document.getElementById("submit").hidden=false;document.getElementById("submit").textContent="Сохранить";
 formAction=null;formKey=null;formAction=build();if(formAction)formKey=operationId();showEditor();
}
function readOnly(title,render){
 open(title,()=>{render(document.getElementById("fields"));return null});
 document.getElementById("submit").hidden=true;
}
document.getElementById("close").onclick=()=>{if(!busy)hideEditor()};
dialog.addEventListener("close",restoreEditor);
document.getElementById("form").onsubmit=async e=>{e.preventDefault();if(busy||!formAction)return;busy=true;document.getElementById("submit").disabled=true;document.getElementById("close").disabled=true;try{const {kind,data}=formAction();await act(kind,data,formKey);hideEditor();await load()}catch(err){document.getElementById("form-error").textContent=err.message+" Если связь прервалась, нажми сохранить ещё раз: операция защищена от повтора."}finally{busy=false;document.getElementById("submit").disabled=false;document.getElementById("close").disabled=false}};
dialog.addEventListener("cancel",e=>{if(busy)e.preventDefault()});
document.addEventListener("keydown",e=>{
 if(!dialog.open||!dialog.classList.contains("world-dialog-fallback"))return;
 if(e.key==="Escape"){e.preventDefault();if(!busy)hideEditor()}
 if(e.key==="Tab"){
  const list=[...dialog.querySelectorAll('button,input,textarea,select,a[href]')].filter(n=>!n.disabled&&!n.hidden&&!n.closest("[hidden]"));
  const first=list[0],last=list.at(-1);if(!first)return;
  if(e.shiftKey&&(document.activeElement===first||!dialog.contains(document.activeElement))){e.preventDefault();last.focus()}
  else if(!e.shiftKey&&(document.activeElement===last||!dialog.contains(document.activeElement))){e.preventDefault();first.focus()}
 }
});
function countryInformation(c){
 readOnly("Информация о стране: "+c.name,box=>{
  const identity=el("dl",undefined,"country-info-identity");
  identity.append(el("dt","Страна"),el("dd",c.name),el("dt","Руководитель"),el("dd",c.leader||"Не указан"),el("dt","Участие"),el("dd",c.occupied||(c.player_id!==undefined&&c.player_id!==null)?"Игрок назначен":"Страна свободна"));
  box.append(identity);
  if(c.frozen)box.append(el("p","Подача действий этой страны приостановлена.","muted"));
  if(c.budget!==undefined){
   const g=el("div",undefined,"grid");
   for(const [label,value] of [["Бюджет",c.budget],["Доход за период",c.income],["Расход за период",c.expense],["Долг",c.debt],...Object.entries(c.indicators||{})]){
    const item=el("div",label,"metric");item.append(el("strong",amount(value)));g.append(item)
   }
   box.append(el("p","Валюта: "+state.season.currency,"muted"),g);
   if(c.notes)box.append(el("p",c.notes,"country-info-notes"));
  }else{
   box.append(el("p","Бюджет, внутренние показатели и заметки доступны руководителю страны и организатору.","muted"));
  }
 });
}
function seasonForm(s={}){open(s.id?"Настройки сезона":"Новый сезон",()=>{const name=field("Название",s.name||""),currency=field("Название игровой валюты",s.currency||"Мировые единицы"),status=field("Состояние",s.status||"draft","text",Object.entries(names).filter(([k])=>["draft","registration","active","paused","finished"].includes(k))),rules=field("Правила",s.rules||"","textarea"),chat=field("Ссылка на Telegram чат",s.chat_url||""),sel=check("Сделать этот сезон текущим",s.id===state.active_season_id);return ()=>({kind:"season",data:{id:s.id,name:name.value,currency:currency.value,status:status.value,rules:rules.value,chat_url:chat.value,select:sel.checked}})})}
function countryForm(c={}){open(c.id?"Настройки страны":"Добавить страну",()=>{const name=field("Страна",c.name),leader=field("Руководитель государства",c.leader),player=field("Telegram ID игрока. Пусто: страна свободна",c.player_id,"number"),income=field("Доход за расчётный период",c.income||0,"number"),expense=field("Расход за расчётный период",c.expense||0,"number"),debt=field("Государственный долг",c.debt||0,"number");const opening=!c.id?field("Начальный бюджет",0,"number"):null;const frozen=check("Приостановить подачу действий страны",c.frozen),notes=field("Заметки в кабинете страны",c.notes||"","textarea"),ind=indicatorFields(c.indicators);return ()=>({kind:"country",data:{id:c.id,season_id:state.season.id,name:name.value,leader:leader.value,player_id:optional(player),income:num(income),expense:num(expense),debt:num(debt),opening_budget:opening?num(opening):0,frozen:frozen.checked,notes:notes.value,indicators:ind()}})})}
function budgetForm(c,kind){open(kind==="transfer"?"Перевод из бюджета":kind==="cycle"?"Начислить доходы и расходы":"Изменить бюджет",()=>{let delta,target,sum;if(kind==="budget")delta=field("Изменение бюджета: плюс начислит, минус спишет",0,"number");if(kind==="transfer"){target=field("Страна получателя","","text",state.countries.filter(x=>x.id!==c.id).map(x=>[x.id,x.name]));sum=field("Сумма",0,"number")}if(kind==="cycle")document.getElementById("fields").append(el("p","Будет применено: "+amount(c.income)+" дохода и "+amount(c.expense)+" расхода. Повторный отдельный расчёт создаст новый период."));const reason=field("Основание или название периода","","textarea");return ()=>({kind,data:{country_id:c.id,delta:delta?num(delta):undefined,recipient_id:target?Number(target.value):undefined,amount:sum?num(sum):undefined,reason:reason.value}})})}
function pendingRegistration(){return state.requests.find(r=>r.kind==="registration"&&["submitted","needs_revision","approved"].includes(r.status))}
function freeCountry(c){return !c.occupied&&c.player_id==null&&!c.frozen}
const countryFlags={"россия":"🇷🇺","сша":"🇺🇸","китай":"🇨🇳","франция":"🇫🇷","германия":"🇩🇪","великобритания":"🇬🇧","турция":"🇹🇷","северная корея":"🇰🇵","кндр":"🇰🇵","польша":"🇵🇱","украина":"🇺🇦","казахстан":"🇰🇿","израиль":"🇮🇱","нидерланды":"🇳🇱","молдова":"🇲🇩","таиланд":"🇹🇭","иран":"🇮🇷","эстония":"🇪🇪","финляндия":"🇫🇮","япония":"🇯🇵","южная корея":"🇰🇷","монголия":"🇲🇳","бельгия":"🇧🇪","латвия":"🇱🇻","италия":"🇮🇹","сербия":"🇷🇸"};
function countryLabel(c){const flag=countryFlags[c.name.trim().toLocaleLowerCase("ru")];return (flag?flag+" ":"")+c.name}
function countryRank(c){return freeCountry(c)?0:(c.occupied||c.player_id!=null)?1:2}
function sortedCountries(rows){return [...rows].sort((a,b)=>countryRank(a)-countryRank(b)||a.name.localeCompare(b.name,"ru"))}
function registrationForm(c){
 if(pendingRegistration())return;
 open("Вступить в NYAN WORLD",()=>{
  const box=document.getElementById("fields");
  box.append(el("h3",countryLabel(c)));
  if(c.leader)box.append(el("p","Руководитель: "+c.leader));
  box.append(el("p","После одобрения ты сможешь управлять этой страной. Бот сообщит о решении."));
  const link=el("a","Прочитать правила");const url=new URL("./nyan-world-rules.html",location.href);url.search=location.search;url.hash=location.hash;url.searchParams.set("world_rules_season",state.season.id);link.href=url.href;box.append(link);
  const accepted=check("Ознакомился с правилами",false);accepted.required=true;
  const submit=document.getElementById("submit");submit.textContent="Подать заявку на эту страну";
  return ()=>{
   if(!accepted.checked)throw Error("Подтверди ознакомление с правилами");
   return {kind:"submit",data:{country_id:c.id,kind:"registration",title:"Участие: "+c.name,body:"Хочу управлять страной "+c.name+". С правилами NYAN WORLD ознакомлен."}};
  };
 });
}
function submitForm(c,r){if(!r&&!state.my_country_id)return registrationForm(c);open(r?"Доработать заявку":"Новое действие",()=>{const kind=field("Вид заявки",r?.kind||(!state.my_country_id?"registration":"decision"),"text",Object.entries(kinds).filter(([k])=>state.my_country_id?k!=="registration":k==="registration"));const title=field("Заголовок",r?.title||""),body=field("Опиши действие, его обоснование и ожидаемый результат",r?.body||"","textarea");return ()=>({kind:r?"resubmit":"submit",data:{id:r?.id,country_id:c.id,kind:kind.value,title:title.value,body:body.value}})})}
function review(r){open("Рассмотреть заявку #"+r.id,()=>{const status=field("Решение",["approved","in_progress"].includes(r.status)?r.status:"approved","text",["approved","in_progress","needs_revision","rejected","cancelled"].map(k=>[k,names[k]])),comment=field("Комментарий организатора",r.comment,"textarea");const e=r.effects||{},delta=field("Изменение бюджета при применении последствий",e.budget_delta||0,"number"),income=field("Новый доход. Пусто: без изменений",e.income,"number"),expense=field("Новый расход. Пусто: без изменений",e.expense,"number"),debt=field("Новый долг. Пусто: без изменений",e.debt,"number"),target=field("Получатель перевода, если нужен",e.recipient_id||"","text",[["","Без перевода"],...state.countries.filter(c=>c.id!==r.country_id).map(c=>[c.id,c.name])]),sum=field("Сумма перевода",e.transfer_amount||"","number"),due=field("Плановый срок, по мск",r.due_at?new Date(new Date(r.due_at).getTime()+3*3600000).toISOString().slice(0,16):"","datetime-local"),ind=indicatorFields(e.indicators);document.getElementById("fields").append(el("p","Одобрение сохраняет последствия. Их применение выполняется отдельной кнопкой. Плановый срок служит ориентиром, автоматического списания нет.","muted"));return ()=>{const eff={budget_delta:num(delta),indicators:ind()};for(const [k,n] of [["income",income],["expense",expense],["debt",debt]])if(n.value!=="")eff[k]=num(n);if(target.value){eff.recipient_id=Number(target.value);eff.transfer_amount=num(sum)}return {kind:"review",data:{id:r.id,status:status.value,comment:comment.value,effects:eff,due_at:due.value?due.value+":00+03:00":""}}}})}
function confirmAction(title,kind,data){open(title,()=>{document.getElementById("fields").append(el("p","Подтверди действие. Результат будет записан в историю."));return ()=>({kind,data})})}
function showHistory(r){readOnly("История заявки #"+r.id,box=>{box.textContent="Загружаем…";api("/requests/"+r.id+"/history").then(d=>{box.replaceChildren();for(const item of d.items){const v=JSON.parse(item.body),n=el("div",undefined,"record");n.append(el("strong",names[v.status]||v.status),el("small",date(item.created_at)),el("p",v.body),el("p",v.comment));box.append(n)}}).catch(e=>box.textContent=e.message)})}
function render(){app.replaceChildren();const nav=el("nav",undefined,"tabs");const tabs=[["overview","Кабинет"],["requests","Заявки"],["countries","Страны"],["ledger","Бюджет"],["assets","Активы"]];if(state.is_owner)tabs.push(["admin","Управление"],["audit","История управления"]);for(const [key,title] of tabs){const b=button(title,()=>{tab=key;render()});b.setAttribute("aria-selected",String(tab===key));nav.append(b)}app.append(nav);
if(state.is_owner){const bar=el("div",undefined,"actions");bar.append(button("Новый сезон",()=>seasonForm()));if(state.seasons.length){const s=el("select");s.setAttribute("aria-label","Просматриваемый сезон");for(const se of state.seasons){const o=el("option",se.name+(se.id===state.active_season_id?" · текущий":""));o.value=se.id;s.append(o)}s.value=state.season?.id||"";s.onchange=()=>{selectedSeason=Number(s.value);load()};bar.append(s)}app.append(bar)}
if(!state.season){app.append(card("Сезон готовится"));return}
const se=state.season,own=co(state.my_country_id);
const rulesLink=el("a","Правила ивента");const rulesURL=new URL("./nyan-world-rules.html",location.href);rulesURL.search=location.search;rulesURL.hash=location.hash;rulesURL.searchParams.set("world_rules_season",se.id);rulesLink.href=rulesURL.href;app.append(rulesLink);
if(tab==="overview"){const head=card(se.name);head.append(el("span",names[se.status],"chip"));if(se.chat_url){const a=el("a","Открыть чат ивента");a.href=se.chat_url;a.target="_blank";a.rel="noopener";head.append(el("p"),a)}if(se.rules)head.append(el("p",se.rules));app.append(head);if(own){const n=countryCard(own);n.classList.add("hero-card");app.append(n);if(!own.frozen&&se.status==="active")app.append(button(state.requests.some(r=>r.kind!=="registration")?"Подать действие":"Первое решение",()=>submitForm(own),"primary"))}else if(!state.is_owner){
 const pending=pendingRegistration();
 if(pending){const waiting=card(pending.status==="needs_revision"?"Заявка требует уточнения":"Заявка отправлена");waiting.append(el("p",co(pending.country_id)?.name||"Выбранная страна"),el("p",pending.status==="needs_revision"?(pending.comment||"Посмотри комментарий организатора во вкладке Заявки."):"Бот сообщит о решении организатора."),button("Посмотреть заявку",()=>{tab="requests";render()}));app.append(waiting)}
 else if(["registration","active"].includes(se.status))app.append(button("Выбрать страну",()=>{tab="countries";countryFilter="free";render()},"primary"));
 else app.append(el("p","Вступление в этот сезон пока закрыто.","empty"));
}const ns=card("Уведомления");for(const v of state.notices){const n=el("div",undefined,"record"+(!v.is_read?" notice":""));n.append(el("p",v.body),el("small",date(v.created_at)));ns.append(n)}if(!state.notices.length)ns.append(el("p","Пока нет уведомлений","muted"));else ns.append(button("Отметить прочитанными",()=>confirmAction("Прочитать уведомления","read_notices",{})));app.append(ns)}
if(tab==="countries"){
if(state.is_owner)app.append(button("Добавить страну",()=>countryForm(),"primary"));
const filter=el("select");filter.id="country-filter";filter.setAttribute("aria-label","Фильтр стран");
for(const [value,title] of [["all","Все страны"],["free","Свободные страны"]]){const option=el("option",title);option.value=value;filter.append(option)}
filter.value=countryFilter;app.append(filter);
const search=el("input");search.id="country-search";search.type="search";search.placeholder="Найти страну";search.setAttribute("aria-label","Поиск страны");app.append(search);
const alphabet=el("nav");alphabet.id="country-alphabet";alphabet.setAttribute("aria-label","Страны по алфавиту");app.append(alphabet);
const count=el("p",undefined,"muted");count.id="country-count";count.setAttribute("aria-live","polite");app.append(count);
const list=el("div");list.id="country-list";app.append(list);
let letter="";
function drawCountries(){
 list.replaceChildren();alphabet.replaceChildren();
 const query=search.value.trim().toLocaleLowerCase("ru");
 const available=sortedCountries(state.countries.filter(c=>(countryFilter!=="free"||freeCountry(c))&&c.name.toLocaleLowerCase("ru").includes(query)));
 const letters=[...new Set(available.map(c=>c.name.trim().charAt(0).toLocaleUpperCase("ru")))].sort((a,b)=>a.localeCompare(b,"ru"));
 if(letter&&!letters.includes(letter))letter="";
 for(const value of ["",...letters]){const b=button(value||"Все буквы",()=>{letter=value;drawCountries()});b.setAttribute("aria-pressed",String(letter===value));alphabet.append(b)}
 const rows=available.filter(c=>!letter||c.name.trim().charAt(0).toLocaleUpperCase("ru")===letter);
 count.textContent="Найдено: "+rows.length+" // свободные страны показаны первыми";
 for(const c of rows)list.append(countryCard(c));
 if(!rows.length)list.append(el("p",query?"По запросу ничего не найдено":countryFilter==="free"?"Свободных стран пока нет":"Страны ещё не добавлены","empty"));
}
filter.onchange=()=>{countryFilter=filter.value;letter="";drawCountries()};search.oninput=()=>{letter="";drawCountries()};drawCountries()
}
if(tab==="requests"){const filter=el("select");filter.setAttribute("aria-label","Фильтр заявок");for(const [v,t] of [["open","Открытые"],["all","Все"],...Object.entries(names).filter(([k])=>["submitted","needs_revision","approved","in_progress","completed","rejected","cancelled"].includes(k))]){const o=el("option",t);o.value=v;filter.append(o)}app.append(filter);const list=el("div");app.append(list);function draw(){list.replaceChildren();const rows=state.requests.filter(r=>filter.value==="all"||filter.value==="open"?!["completed","rejected","cancelled"].includes(r.status)||filter.value==="all":r.status===filter.value);for(const r of rows){const n=card("#"+r.id+" · "+r.title);n.append(el("span",names[r.status],"chip"),el("p",(co(r.country_id)?.name||"Страна")+" · "+(kinds[r.kind]||r.kind)),el("p",r.body),el("small",date(r.updated_at)+" · версия "+r.revision));if(r.comment)n.append(el("p","Организатор: "+r.comment));if(r.due_at)n.append(el("p","Плановый срок: "+date(r.due_at)));const e=r.effects||{};if(Object.keys(e).length){const detail=el("div");for(const [k,label] of [["budget_delta","Изменение бюджета"],["income","Новый доход"],["expense","Новый расход"],["debt","Новый долг"],["transfer_amount","Перевод"]])if(e[k]!==undefined)detail.append(el("p",label+": "+amount(e[k])));for(const [k,v] of Object.entries(e.indicators||{}))detail.append(el("p",k+": "+amount(v)));n.append(detail)}const actions=el("div",undefined,"actions");actions.append(button("История",()=>showHistory(r)));if(state.is_owner){if(!["completed","rejected","cancelled"].includes(r.status))actions.append(button("Рассмотреть",()=>review(r)));if(["approved","in_progress"].includes(r.status))actions.append(button("Применить последствия",()=>confirmAction("Применить последствия заявки #"+r.id,"apply",{id:r.id}),"primary"))}else{if(r.status==="needs_revision")actions.append(button("Доработать",()=>submitForm(co(r.country_id),r)));if(["submitted","needs_revision"].includes(r.status))actions.append(button("Отозвать",()=>confirmAction("Отозвать заявку","withdraw",{id:r.id})))}n.append(actions);list.append(n)}if(!rows.length)list.append(el("p","Заявок с таким статусом нет","empty"))}filter.onchange=draw;draw()}
if(tab==="assets")renderAssets();
if(tab==="ledger"){const box=card("Операции государственных бюджетов");box.append(el("p","Валюта: "+se.currency+". Эти средства не связаны с лапкоинами.","muted"));for(const x of state.ledger){const n=el("div",undefined,"record");n.append(el("strong",(co(x.country_id)?.name||"Страна")+" · "+(x.delta>0?"+":"")+amount(x.delta)),el("p",x.reason),el("small",date(x.created_at)+" · остаток "+amount(x.balance_after)));if(state.is_owner&&!x.reversal_of)n.append(button("Исправить операцию",()=>open("Обратная операция",()=>{const reason=field("Причина исправления","","textarea");document.getElementById("fields").append(el("p","Для перевода будут обращены обе стороны. История сохранится."));return ()=>({kind:"reverse",data:{id:x.id,reason:reason.value}})})));box.append(n)}if(!state.ledger.length)box.append(el("p","Операций пока нет","empty"));app.append(box)}
if(tab==="admin"){app.append(button("Редактор сводки",()=>{location.href="./nyan-world-news-editor.html"+location.search+location.hash},"primary"));const n=card("Управление сезоном");n.append(el("p","Участник только подаёт заявки. Изменения бюджетов и показателей выполняются по твоим решениям."),button("Настройки сезона",()=>seasonForm(se)));if(se.id!==state.active_season_id)n.append(button("Сделать текущим",()=>confirmAction("Выбрать сезон","select_season",{id:se.id})));n.append(button("Добавить страну",()=>countryForm()));app.append(n);for(const c of state.countries)app.append(countryCard(c))}
if(tab==="audit"){const box=card("История управления");for(const a of state.audit){const n=el("div",undefined,"record");const labels={season:"Настройки сезона",select_season:"Выбор сезона",country:"Настройки страны",budget:"Изменение бюджета",transfer:"Перевод",cycle:"Расчёт доходов и расходов",asset_save:"Настройки актива",reverse:"Исправление операции",submit:"Новая заявка",resubmit:"Доработка",withdraw:"Отзыв заявки",review:"Рассмотрение",apply:"Применение последствий",read_notices:"Чтение уведомлений"};n.append(el("strong",labels[a.kind]||a.kind),el("small",date(a.created_at)+" · ID "+a.actor_id));const p=JSON.parse(a.payload);if(p.title||p.name)n.append(el("p",p.title||p.name));if(p.reason||p.comment)n.append(el("p",p.reason||p.comment));if(p.country_id)n.append(el("p","Страна: "+(co(p.country_id)?.name||p.country_id)));box.append(n)}app.append(box)}
}
const assetLabels={building:"Строительство",operating:"Работает",suspended:"Приостановлен",retired:"Списан"};
let assetCountry=null;
function assetForm(cid,a={}){
 open(a.id?"Настройки актива":"Новый актив",()=>{
  const title=field("Название",a.title||""),description=field("Описание",a.description||"","textarea");
  const status=field("Статус",a.status||"building","text",Object.entries(assetLabels));
  const remaining=field("Периодов до запуска",a.remaining??3,"number");
  const condition=field("Состояние, %",a.condition??100,"number");
  const income=field("Доход за период",a.income??0,"number"),expense=field("Расход за период",a.expense??0,"number");
  let req,investment;
  if(!a.id){
   const used=new Set((state.assets||[]).map(x=>x.request_id));
   req=field("Выполненная заявка","","text",[["","Без заявки"],...state.requests.filter(r=>r.country_id===cid&&r.kind==="decision"&&r.status==="completed"&&!used.has(r.id)).map(r=>[r.id,r.title])]);
   investment=field("Новые вложения",0,"number");
   document.getElementById("fields").append(el("p","При связи с выполненной заявкой повторного списания нет. Без заявки вложения списываются из казны.","muted"));
  }
  return ()=>({kind:"asset_save",data:{id:a.id,country_id:cid,title:title.value,description:description.value,status:status.value,remaining:num(remaining),condition:num(condition),income:num(income),expense:num(expense),...(a.id?{}:{request_id:req.value?Number(req.value):null,investment:req.value?0:num(investment)})}});
 });
}
function renderAssets(){
 const head=card("Активы государства");head.classList.add("hero-card");
 head.append(el("p","Предприятия, энергетика и инфраструктура. Доходы и расходы действующих активов входят в расчётный период.","muted"));app.append(head);
 if(!Array.isArray(state.assets)){head.append(el("p","Реестр ещё не подключён к серверу."));return}
 const available=state.countries.filter(c=>state.is_owner||c.id===state.my_country_id);
 if(!available.length){head.append(el("p","Сначала выбери страну."));return}
 if(!available.some(c=>c.id===assetCountry))assetCountry=state.my_country_id||available[0].id;
 if(state.is_owner){
  const sel=el("select");sel.setAttribute("aria-label","Страна активов");
  for(const c of available){const o=el("option",c.name);o.value=c.id;sel.append(o)}
  sel.value=assetCountry;sel.onchange=()=>{assetCountry=Number(sel.value);render()};app.append(sel);
 }
 const rows=state.assets.filter(a=>a.country_id===assetCountry);
 const active=rows.filter(a=>a.status==="operating");
 const gross=active.reduce((n,a)=>n+Math.floor(a.income*a.condition/100),0);
 const costs=active.reduce((n,a)=>n+a.expense,0);
 const grid=el("div",undefined,"grid");
 for(const [label,value] of [["В работе",active.length],["Доход активов",gross],["Расход активов",costs],["Сальдо активов",gross-costs]]){
  const m=el("div",label,"metric");m.append(el("strong",amount(value)));grid.append(m);
 }head.append(grid,el("small","Прогноз без случайных событий"));
 if(state.is_owner&&state.season.id===state.active_season_id)app.append(button("Добавить актив",()=>assetForm(assetCountry),"primary"));
 if(!rows.length)app.append(card("Активов пока нет"));
 for(const a of rows){
  const n=card(a.title);n.append(el("span",assetLabels[a.status]||a.status,"chip"));
  if(a.description)n.append(el("p",a.description));
  const g=el("div",undefined,"grid");
  for(const [label,value] of [["Вложения",amount(a.investment)],["Доход",amount(a.income)],["Расход",amount(a.expense)],["Состояние",a.condition+"%"]]){
   const m=el("div",label,"metric");m.append(el("strong",value));g.append(m);
  }
  const progress=el("progress");progress.max=100;progress.value=a.condition;progress.setAttribute("aria-label","Состояние актива");progress.style.width="100%";progress.style.accentColor="#922954";
  n.append(g,progress);
  if(a.status==="building")n.append(el("p","До запуска: "+a.remaining+" расчётных периодов"));
  const last=(state.asset_periods||[]).find(p=>p.asset_id===a.id);
  if(last)n.append(el("p",last.event),el("small","Последний период: доход "+amount(last.income)+", расход "+amount(last.expense)));
  if(state.is_owner&&state.season.id===state.active_season_id&&a.status!=="retired")n.append(button("Настроить",()=>assetForm(assetCountry,a)));
  app.append(n);
 }
}
function countryCard(c){const n=card(countryLabel(c));if(c.leader)n.append(el("p",c.leader));n.append(el("span",c.frozen?"Действия приостановлены":c.occupied||(c.player_id!==null&&c.player_id!==undefined)?"Игрок назначен":"Свободна","chip"));const info=button("Информация о стране",()=>countryInformation(c),"country-info-open");info.setAttribute("aria-haspopup","dialog");n.append(info);if(c.budget!==undefined){n.append(el("div",amount(c.budget),"balance"),el("small",state.season.currency));const g=el("div",undefined,"grid");for(const [label,v] of [["Доход за период",c.income],["Расход за период",c.expense],["Долг",c.debt],...Object.entries(c.indicators||{})]){const x=el("div",label,"metric");x.append(el("strong",amount(v)));g.append(x)}n.append(g);if(c.notes)n.append(el("p",c.notes))}if(state.is_owner){n.append(el("p","Игрок: "+(c.player_id||"не назначен"),"muted"));const a=el("div",undefined,"actions");a.append(button("Настройки",()=>countryForm(c)),button("Бюджет",()=>budgetForm(c,"budget")),button("Перевод",()=>budgetForm(c,"transfer")),button("Расчёт периода",()=>budgetForm(c,"cycle")));n.append(a)}else if(!state.my_country_id&&["registration","active"].includes(state.season.status)&&freeCountry(c)&&!pendingRegistration()){n.append(button("Подать заявку на страну",()=>registrationForm(c)))}return n}
document.getElementById("refresh").onclick=load;
document.getElementById("back").onclick=e=>{e.preventDefault();location.href="./index.html"+location.search+location.hash};
load();
})();
