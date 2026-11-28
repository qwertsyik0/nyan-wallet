const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),{JSDOM}=require("jsdom");
const root=path.resolve(__dirname,".."),tick=()=>new Promise(r=>setTimeout(r,15));
async function fixture(mode){
 const dom=new JSDOM(fs.readFileSync(path.join(root,"nyan-world.html"),"utf8"),{url:"https://example.test/nyan-world.html",runScripts:"outside-only"});
 const w=dom.window;w.Telegram={WebApp:{initData:"signed",ready(){},expand(){}}};
 const native=w.setTimeout.bind(w);w.setTimeout=(fn,ms,...args)=>native(fn,ms===20000?5:ms,...args);
 let current=mode;
 const valid={season:{id:1,status:"active",name:"test",currency:"GC"},is_owner:false,my_country_id:null,countries:[],requests:[],ledger:[],audit:[],notices:[]};
 w.fetch=async()=>{
  if(current==="fetch")return new Promise(()=>{});
  if(current==="body")return {ok:true,json:()=>new Promise(()=>{})};
  if(current==="invalid")return {ok:true,json:async()=>({ok:true})};
  if(current==="broken")return {ok:true,json:async()=>{throw Error("invalid json")}};
  return {ok:true,json:async()=>valid};
 };
 w.eval(fs.readFileSync(path.join(root,"nyan-world.js"),"utf8"));await tick();
 assert.notEqual(w.document.getElementById("status").textContent,"Загружаем…",mode);
 assert.equal(w.document.getElementById("status").className,"error",mode);
 current="ok";w.document.getElementById("refresh").click();await tick();
 assert.equal(w.document.getElementById("status").textContent,"",mode);
 assert.ok(w.document.getElementById("app").textContent.includes("Выбрать страну"));
 dom.window.close();
}
(async()=>{for(const mode of ["fetch","body","invalid","broken"])await fixture(mode);console.log("PASS: stalled request/body, invalid responses and recovery through Refresh")})().catch(e=>{console.error(e);process.exit(1)});
