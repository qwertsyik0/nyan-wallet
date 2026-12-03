(()=>{
"use strict";
const tg=window.Telegram?.WebApp;tg?.ready();tg?.expand();
const root=document.getElementById("bank"),status=document.getElementById("status"),refresh=document.getElementById("refresh");
document.getElementById("back").href="./"+location.search+location.hash;
let busy=false,data;
const labels={submitted:"На рассмотрении",active:"Действует",overdue:"Просрочен",closed:"Погашен",rejected:"Отклонён",cancelled:"Отозван"};
const fmt=v=>Number(v||0).toLocaleString("ru-RU")+" GC";
function el(tag,txt,cls){const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n}
function card(title){const n=el("section",undefined,"card");n.append(el("h2",title));return n}
function btn(title,fn,cls){const b=el("button",title,cls);b.type="button";b.onclick=fn;return b}
function field(form,label,tag="input",type="text"){const l=el("label",label),n=el(tag);if(tag==="input")n.type=type;l.append(n);form.append(l);return n}
async function api(path,body){
 if(!tg?.initData)throw Error("Открой NYAN WORLD через @NyanWorld_bot.");
 const c=new AbortController(),timer=setTimeout(()=>c.abort(),90000);
 try{const r=await fetch("./api/world/"+path,{method:body?"POST":"GET",headers:{"X-Telegram-Init-Data":tg.initData,"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined,signal:c.signal,cache:"no-store"});const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Ошибка сервера.");return d}finally{clearTimeout(timer)}
}
async function load(){if(busy)return;busy=true;refresh.disabled=true;status.textContent="Загружаем…";try{data=await api("bank");render();status.textContent=""}catch(e){status.textContent=e.message}finally{busy=false;refresh.disabled=false}}
async function action(kind,payload,question){
 if(busy||!confirm(question))return;
 busy=true;refresh.disabled=true;status.textContent="Выполняем операцию…";root.inert=true;
 try{await api("actions",{operation_id:crypto.randomUUID(),kind,data:payload});data=await api("bank");render();status.textContent="Операция выполнена."}
 catch(e){status.textContent=e.message+" При неопределённом результате сначала обнови данные."}
 finally{busy=false;root.inert=false;refresh.disabled=false}
}
function table(rows){const wrap=el("div",undefined,"bank-table-wrap"),t=el("table",undefined,"bank-lines"),head=el("thead"),tr=el("tr");for(const v of ["Период","Долг","Проценты","Платёж","Остаток"])tr.append(el("th",v));head.append(tr);t.append(head);const body=el("tbody");for(const p of rows){const r=el("tr");for(const v of [p.period,p.principal,p.interest,p.total,p.remaining])r.append(el("td",Number(v).toLocaleString("ru-RU")));body.append(r)}t.append(body);wrap.append(t);return wrap}
function quote(amount,rate,term){const rows=[];let rem=amount;const part=Math.ceil(amount/term);for(let n=1;rem>0&&n<=term;n++){const principal=Math.min(rem,part),interest=Math.ceil(rem*rate/100);rem-=principal;rows.push({period:n,principal,interest,total:principal+interest,remaining:rem})}return rows}
function render(){
 root.replaceChildren();
 const fund=card("Резерв банка");fund.append(el("div",fmt(data.reserve),"bank-stat"),el("p","Стартовый капитал: "+fmt(data.capital),"bank-note"),el("p","Кредиты выдаются из отдельного резерва. Возврат долга и процентов пополняет банк.","bank-note"));root.append(fund);
 if(data.country){const own=card(data.country.name);own.append(el("p","Государственная казна: "+fmt(data.country.budget)+"\nГосударственный долг: "+fmt(data.country.debt),"bank-summary"));root.append(own)}
 const products=card("Кредитные программы");for(const p of Object.values(data.products)){const row=el("div",undefined,"bank-product");row.append(el("strong",p.name),el("p",p.rate+"% за период · до "+p.term+" периодов","bank-note"));products.append(row)}root.append(products);
 const ownOpen=data.loans.some(l=>l.country_id===data.country?.id&&["submitted","active","overdue"].includes(l.status));
 if(data.active&&data.country&&!data.country.frozen&&!ownOpen){
 const box=card("Подать кредитную заявку"),form=el("form",undefined,"bank-form");
 const product=field(form,"Программа","select");for(const [k,p] of Object.entries(data.products)){const o=el("option",p.name+" · "+p.rate+"%");o.value=k;product.append(o)}
 const amount=field(form,"Сумма, GC","input","number");amount.min=data.min_amount;amount.max=data.max_amount;amount.value="1000";amount.required=true;amount.step=1;
 const term=field(form,"Срок, расчётных периодов","input","number");term.min=1;term.value=5;term.required=true;term.step=1;
 const purpose=field(form,"Цель кредитования","textarea");purpose.required=true;purpose.maxLength=1000;
 const preview=el("div"),submit=el("button","Отправить заявку","primary");submit.type="submit";form.append(preview,submit);
 function update(){const p=data.products[product.value];term.max=p.term;if(Number(term.value)>p.term)term.value=p.term;preview.replaceChildren();if(!amount.checkValidity()||!term.checkValidity())return;const rows=quote(Number(amount.value),p.rate,Number(term.value));preview.append(el("p","Общая сумма погашения: "+fmt(rows.reduce((a,x)=>a+x.total,0))),table(rows))}
 for(const n of [product,amount,term])n.addEventListener("input",update);update();form.onsubmit=e=>{e.preventDefault();action("bank_request",{country_id:data.country.id,product:product.value,principal:Number(amount.value),term:Number(term.value),purpose:purpose.value},"Отправить заявку организатору?")};box.append(form);root.append(box)
 }else if(!data.country&&!data.is_owner)root.append(el("p","Для подачи заявки необходимо получить страну.","bank-note"));
 const list=card(data.is_owner?"Кредитный реестр":"Мои кредиты");
 if(!data.loans.length)list.append(el("p","Кредитов и заявок пока нет.","muted"));
 for(const l of data.loans){const item=el("article",undefined,"bank-loan");item.append(el("h3","#"+l.id+" · "+l.country),el("strong",labels[l.status]||l.status),el("p",data.products[l.product].name+" · "+fmt(l.principal)+" · "+l.rate+"% · "+l.term+" периодов"),el("p","Цель: "+l.purpose));if(l.comment)item.append(el("p","Организатор: "+l.comment));if(["active","overdue","closed"].includes(l.status))item.append(el("p","Остаток основного долга: "+fmt(l.outstanding)+" · оплачено "+l.paid+" · пропущено "+l.missed));
 if(l.schedule.length){const details=el("details"),summary=el("summary","График платежей");details.append(summary,table(l.schedule));item.append(details)}
 if(l.history.length){const details=el("details");details.append(el("summary","История платежей"));for(const h of l.history)details.append(el("p",new Date(h.created_at).toLocaleString("ru-RU",{timeZone:"Europe/Moscow"})+" · "+(h.state==="paid"?fmt(h.principal+h.interest):"Просрочка")));item.append(details)}
 if(data.active){const actions=el("div",undefined,"bank-actions");
 if(l.status==="submitted"&&data.is_owner){actions.append(btn("Одобрить и выдать",()=>{const comment=prompt("Комментарий к решению (необязательно)","");if(comment!==null)action("bank_review",{id:l.id,approve:true,comment},"Выдать "+fmt(l.principal)+" стране "+l.country+"?")},"primary"),btn("Отклонить",()=>{const comment=prompt("Причина отказа");if(comment?.trim())action("bank_review",{id:l.id,approve:false,comment},"Отклонить заявку?")}))}
 if(l.status==="submitted"&&l.country_id===data.country?.id)actions.append(btn("Отозвать",()=>action("bank_cancel",{id:l.id},"Отозвать заявку?")));
 if(["active","overdue"].includes(l.status)&&(data.is_owner||l.country_id===data.country?.id))actions.append(btn("Погасить следующий платёж",()=>action("bank_repay",{id:l.id},"Списать "+fmt(l.schedule[0].total)+" из казны?"),"primary"));
 if(actions.childElementCount)item.append(actions)}list.append(item)}
 root.append(list,el("p","Проценты начисляются на остаток основного долга. Платёж списывается при проведении нового расчётного периода организатором или вручную. При нехватке средств платёж отмечается просроченным; штрафные проценты не добавляются.","bank-note"))
}
refresh.onclick=load;load();
})();