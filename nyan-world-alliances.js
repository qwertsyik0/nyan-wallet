(()=>{
"use strict";
const tg=window.Telegram?.WebApp;tg?.ready();tg?.expand();
const root=document.getElementById("alliances"),status=document.getElementById("status"),refresh=document.getElementById("refresh");
document.getElementById("back").href="./"+location.search+location.hash;
let busy=false,data;
const fmt=v=>Number(v||0).toLocaleString("ru-RU")+" GC";
const labels={open:"Голосование открыто",approved:"Принято",rejected:"Отклонено",expired:"Срок истёк",cancelled:"Отменено"};
const kinds={resolution:"Совместная резолюция",funding:"Финансирование страны",chair:"Выбор председателя",dissolve:"Роспуск союза"};
function el(tag,txt,cls){const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n}
function card(title){const n=el("section",undefined,"card");n.append(el("h2",title));return n}
function btn(title,fn,cls){const n=el("button",title,cls);n.type="button";n.onclick=fn;return n}
function field(form,label,tag="input",type="text"){const l=el("label",label),n=el(tag);if(tag==="input")n.type=type;l.append(n);form.append(l);return n}
function option(n,value,text){const o=el("option",text);o.value=value;n.append(o)}
function submit(form,label,fn){const b=el("button",label,"primary");b.type="submit";form.append(b);form.onsubmit=e=>{e.preventDefault();fn()}}
function section(title){const n=el("div",undefined,"alliance-section");n.append(el("h3",title));return n}
function country(id){return data.countries.find(x=>x.id===id)?.name||"Страна"}
function eligible(){return !!(data.active&&data.country&&!data.country.frozen)}
async function api(path,body){
 if(!tg?.initData)throw Error("Открой NYAN WORLD через @NyanWorld_bot.");
 const c=new AbortController(),timer=setTimeout(()=>c.abort(),90000);
 try{const r=await fetch("./api/world/"+path,{method:body?"POST":"GET",headers:{"X-Telegram-Init-Data":tg.initData,"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined,signal:c.signal,cache:"no-store"});const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Ошибка сервера.");return d}finally{clearTimeout(timer)}
}
async function load(){if(busy)return;busy=true;refresh.disabled=true;status.textContent="Загружаем…";try{data=await api("alliances");render();status.textContent=""}catch(e){status.textContent=e.message}finally{busy=false;refresh.disabled=false}}
async function action(kind,payload,question){
 if(busy||!confirm(question))return;
 busy=true;refresh.disabled=true;status.textContent="Выполняем операцию…";root.inert=true;
 try{await api("actions",{operation_id:crypto.randomUUID(),kind:"alliance_"+kind,data:payload});data=await api("alliances");render();status.textContent="Операция выполнена."}
 catch(e){status.textContent=e.message+" При неопределённом результате сначала обнови данные."}
 finally{busy=false;root.inert=false;refresh.disabled=false}
}
function render(){
 root.replaceChildren();
 const own=data.country,can=eligible(),ownCount=data.alliances.filter(a=>a.is_member).length;
 if(own){const c=card(own.name);c.append(el("p","Казна государства: "+fmt(own.budget)+" · Союзы: "+ownCount+"/"+data.max_memberships,"alliance-meta"));root.append(c)}
 else root.append(el("p","Для участия в союзах необходимо получить страну.","bank-note"));
 if(!data.active)root.append(el("p","Сезон не активен. Доступен просмотр.","bank-note"));
 const info=el("p","Одна страна — один голос. Большинство от действующих участников на момент открытия голосования. Срок — 24 часа. Создание: "+fmt(data.founding)+" в общую казну. Вступление бесплатное, взносы добровольные.","bank-note");root.append(info);
 if(can&&ownCount<data.max_memberships){
  const c=card("Создать союз"),form=el("form",undefined,"bank-form");
  const name=field(form,"Название");name.required=true;name.maxLength=100;
  const type=field(form,"Тип","select");for(const [v,t] of Object.entries(data.types))option(type,v,t);
  const charter=field(form,"Устав и цели","textarea");charter.required=true;charter.maxLength=3000;
  submit(form,"Создать за "+fmt(data.founding),()=>action("create",{name:name.value,type:type.value,charter:charter.value},"Создать союз и внести "+fmt(data.founding)+" из государственной казны?"));
  c.append(form);root.append(c)
 }
 const heading=el("h2","Международные организации · "+data.alliances.length);root.append(heading);
 if(!data.alliances.length)root.append(el("p","Союзов ещё нет. Можно создать первый.","bank-note"));
 for(const a of [...data.alliances].sort((a,b)=>Number(b.is_member)-Number(a.is_member)||a.id-b.id)){
  const c=card(a.name);c.append(el("p",data.types[a.type]+(a.is_member?" · Ваш союз":""),"alliance-meta"),el("div",fmt(a.treasury),"alliance-money"),el("p","Председатель: "+country(a.chair_id),"alliance-meta"),el("p","Участники ("+a.members.length+"): "+a.members.map(country).join(", "),"alliance-members"));
  const charter=el("details");charter.append(el("summary","Устав и цели"),el("p",a.charter,"alliance-text"));c.append(charter);
  const open=a.proposals.some(p=>p.status==="open");
  for(const i of a.invites.filter(i=>i.country_id===own?.id)){
   const n=section("Вас пригласили");n.append(el("p","Вступить в «"+a.name+"»?"));
   if(can){const actions=el("div",undefined,"alliance-actions");actions.append(btn("Принять",()=>action("answer",{alliance_id:a.id,invite_id:i.id,accept:true},"Вступить в союз?"),"primary"),btn("Отклонить",()=>action("answer",{alliance_id:a.id,invite_id:i.id,accept:false},"Отклонить приглашение?")));n.append(actions)}c.append(n)
  }
  if(a.is_member&&can){
   const chair=a.chair_id===own.id;
   const deposit=section("Общая казна"),df=el("form",undefined,"bank-form"),amt=field(df,"Добровольный взнос, GC","input","number");amt.min=100;amt.max=Math.min(10000,own.budget);amt.step=1;amt.value=100;amt.required=true;
   submit(df,"Внести средства",()=>action("deposit",{alliance_id:a.id,amount:Number(amt.value)},"Перевести "+fmt(amt.value)+" в общую казну? Взнос не возвращается при выходе."));deposit.append(df);c.append(deposit);
   if(chair){
    const choices=data.countries.filter(x=>x.available&&!a.members.includes(x.id)&&!a.invites.some(i=>i.country_id===x.id));
    if(choices.length){const n=section("Пригласить страну"),f=el("form",undefined,"bank-form"),sel=field(f,"Страна","select");for(const x of choices)option(sel,x.id,x.name);submit(f,"Отправить приглашение",()=>action("invite",{alliance_id:a.id,country_id:Number(sel.value)},"Пригласить "+country(Number(sel.value))+"?"));n.append(f);c.append(n)}
    if(a.invites.length)c.append(el("p","Ожидают ответа: "+a.invites.map(i=>country(i.country_id)).join(", "),"bank-note"))
   }
   if(!open){
    const n=section("Вынести решение на голосование"),f=el("form",undefined,"bank-form"),kind=field(f,"Вид решения","select");
    option(kind,"resolution",kinds.resolution);option(kind,"funding",kinds.funding);option(kind,"chair",kinds.chair);if(chair&&a.treasury===0)option(kind,"dissolve",kinds.dissolve);
    const title=field(f,"Название");title.maxLength=160;title.required=true;
    const body=field(f,"Обоснование","textarea");body.maxLength=2000;body.required=true;
    const target=field(f,"Страна","select"),amount=field(f,"Сумма, GC","input","number");amount.min=100;amount.max=Math.min(a.treasury,10000);amount.step=1;amount.value=100;
    function update(){const k=kind.value,t=k==="funding"||k==="chair";target.parentElement.hidden=!t;target.required=t;target.replaceChildren();if(t)for(const id of a.members.filter(id=>data.countries.some(x=>x.id===id&&x.available)&&(k!=="chair"||id!==a.chair_id)))option(target,id,country(id));amount.parentElement.hidden=k!=="funding";amount.required=k==="funding";amount.disabled=k!=="funding";target.disabled=!t}
    kind.onchange=update;update();
    submit(f,"Открыть голосование",()=>action("propose",{alliance_id:a.id,kind:kind.value,title:title.value,body:body.value,target_id:target.disabled?null:Number(target.value),amount:amount.disabled?0:Number(amount.value)},"Открыть голосование на 24 часа?"));
    n.append(f);c.append(n);
    if(!chair)c.append(btn("Покинуть союз",()=>action("leave",{alliance_id:a.id},"Покинуть союз? Взносы останутся в общей казне.")));
    else c.append(el("p","Чтобы выйти, председатель должен передать руководство голосованием. Роспуск доступен при пустой казне.","bank-note"))
   }else c.append(el("p","До завершения текущего голосования вступление и выход приостановлены.","bank-note"));
  }
  if(a.is_member||data.is_owner){
   const n=section("Голосования");if(!a.proposals.length)n.append(el("p","Решений пока нет.","bank-note"));
   for(const p of a.proposals){
    const pr=el("article",undefined,"alliance-proposal");pr.append(el("h3","#"+p.id+" · "+p.title),el("p",kinds[p.kind]+" · "+labels[p.status],"alliance-meta"),el("p",p.body,"alliance-text"));
    if(p.target_id)pr.append(el("p","Страна: "+country(p.target_id)+(p.amount?" · "+fmt(p.amount):"")));
    const needed=Math.floor(p.electorate.length/2)+1;
    pr.append(el("p","До "+new Date(p.expires_at).toLocaleString("ru-RU",{timeZone:"Europe/Moscow"})+" МСК · нужно "+needed+" голосов за","alliance-meta"),el("div","За: "+p.yes+" · Против: "+p.no+" · Не голосовали: "+(p.electorate.length-p.yes-p.no),"alliance-votes"));
    const bar=el("div",undefined,"alliance-chart"),part=el("span");part.style.width=(100*p.yes/Math.max(1,p.electorate.length))+"%";bar.append(part);pr.append(bar);
    if(p.my_vote)pr.append(el("p","Ваш голос: "+(p.my_vote==="yes"?"за":"против"),"bank-note"));
    if(data.active&&p.status==="open"){const actions=el("div",undefined,"alliance-actions");
     if(can&&a.is_member&&p.electorate.includes(own.id)&&!p.my_vote){for(const [choice,label] of [["yes","За"],["no","Против"]])actions.append(btn(label,()=>action("vote",{alliance_id:a.id,proposal_id:p.id,choice},"Подтвердить голос «"+label+"»? Изменить его нельзя."),choice==="yes"?"primary":undefined))}
     if(data.is_owner)actions.append(btn("Отменить",()=>{const reason=prompt("Причина отмены");if(reason?.trim())action("admin_cancel",{alliance_id:a.id,proposal_id:p.id,reason},"Отменить голосование?")}));
     pr.append(actions)
    }n.append(pr)
   }c.append(n);
   const hist=el("details");hist.append(el("summary","Последние операции казны"));if(!a.transactions.length)hist.append(el("p","Операций нет.","bank-note"));
   for(const t of a.transactions)hist.append(el("p",country(t.country_id)+" · "+(t.delta>=0?"+":"−")+fmt(Math.abs(t.delta))+" · "+t.reason+" · остаток "+fmt(t.balance_after),"alliance-meta"));c.append(hist)
  }root.append(c)
 }
}
refresh.onclick=load;load();
})();