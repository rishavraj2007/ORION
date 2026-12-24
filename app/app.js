"use strict";
const $=id=>document.getElementById(id);
const ticket=location.hash.slice(1);
history.replaceState(null,"","/");
let turns=[],generation=0;
$("clearChat").onclick=()=>{generation++;turns=[];$("messages").replaceChildren()};
let timer, paired=false, running=false;
function notice(msg){clearTimeout(timer);$("notice").textContent=msg;$("notice").hidden=false;timer=setTimeout(()=>$("notice").hidden=true,4200)}
function lock(){
 turns=[];generation++;paired=false;$("private").hidden=true;$("locked").hidden=false;$("status").textContent="Not paired";
 for(const id of ["tasks","list","messages","stats"])$(id).replaceChildren();
 document.querySelectorAll("form").forEach(f=>f.reset())
}
async function api(path,body={}){
 const response=await fetch("/"+path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),cache:"no-store",signal:AbortSignal.timeout(path==="ask"?98000:12000)});
 if(response.status===403)lock();
 const data=await response.json();
 if(!response.ok)throw Error(data.error||"Please reconnect.");
 return data;
}
function go(id){
 for(const panel of document.querySelectorAll("#private section"))panel.hidden=panel.id!==id;
 for(const btn of document.querySelectorAll("nav button"))btn.classList.toggle("active",btn.dataset.go===id);
 scrollTo(0,0)
}
function append(id,tag,value){
 let node=document.createElement(tag);node.textContent=value;$(id).append(node);return node
}
async function refresh(){
 if(running)return;running=true;
 try{
 let state=await api("state");
 paired=true;$("private").hidden=false;$("locked").hidden=true;$("status").textContent="● Connected";
 $("stats").textContent=(state.battery==null?"AC power":state.battery+"% battery")+"   ·   "+state.free+" GiB free";
 for(let [id,items,hint] of [["tasks",state.tasks,"No open tasks"],["list",state.notes,"No notes yet"]]){
 $(id).replaceChildren();if(!items.length)append(id,"p",hint);for(let item of items)append(id,"li",item)
 }
 }catch(e){if(paired)$("status").textContent="Offline";notice(e.message)}finally{running=false}
}
for(let btn of document.querySelectorAll("[data-go]"))btn.onclick=()=>go(btn.dataset.go);
$("newnote").onclick=()=>{go("notes");$("addnote").querySelector("textarea").focus()};
$("refresh").onclick=refresh;
$("logout").onclick=async()=>{try{await api("logout");lock()}catch(e){notice("Check the laptop and revoke access there.")}};
for(let [id,path] of [["addtask","task"],["addnote","note"],["ask","ask"]]){
 $(id).onsubmit=async e=>{
 e.preventDefault();const box=$(id).querySelector("input,textarea"),btn=$(id).querySelector("button");
 const text=box.value.trim();if(!text||btn.disabled)return;
 const requestId=generation;const label=btn.textContent;btn.disabled=box.disabled=true;btn.textContent="…";
 try{
 let data=await api(path,{text,model:$("model").value,history:path==="ask"?turns:[]});if(path==="ask"&&requestId!==generation)return;box.value="";
 if(path==="ask"&&paired){append("messages","article",text);const answer=append("messages","article",data.answer);
 const tag=document.createElement("small");tag.textContent=(data.source||"ORION")+"\n";answer.prepend(tag);
 if(data.source==="Gemma"||data.source==="Nemotron")turns=[...turns,[text.slice(0,400),data.answer.slice(0,700)]].slice(-3);
 else turns=[];$(id).scrollIntoView({block:"end"})}
 else{notice("Saved to ORION");await refresh()}
 }catch(e){notice(e.message)}finally{btn.disabled=box.disabled=false;btn.textContent=label}
 }
}
go("home");
(async()=>{if(ticket){try{await api("pair",{ticket})}catch(e){notice("QR expired or already used.")}}await refresh()})();
setInterval(()=>{if(paired&&!document.hidden)refresh()},25000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&paired)refresh()})
