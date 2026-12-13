{const b=document.body,d=document,now=Date.now(),$$=(s,r=d)=>[...r.querySelectorAll(s)];
const st={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
// относительное время для свежих новостей
const rel=r=>$$("time[data-t]",r).forEach(t=>{const m=Math.round((now-new Date(t.dataset.t))/6e4);if(m>=0&&m<60)t.textContent=Math.max(m,1)+" "+b.dataset.min;else if(m>=60&&m<300&&!t.textContent.includes(","))t.textContent=Math.floor(m/60)+" "+b.dataset.hrs});rel(d);
// тема
const tbtn=d.querySelector("[data-theme-toggle]");if(tbtn)tbtn.onclick=()=>{const r=d.documentElement,cur=r.dataset.theme||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"),n=cur==="dark"?"light":"dark";r.dataset.theme=n;st.set("theme",n)};
// вкладки городов на главной
$$(".hub [data-tab]").forEach(btn=>btn.onclick=()=>{const k=btn.dataset.tab;$$(".hub [data-tab]").forEach(x=>x.setAttribute("aria-selected",x===btn));
 let shown=false;$$("[data-hero]").forEach(h=>{const on=h.dataset.hero===k;h.hidden=!on;if(on)shown=true});if(!shown)$$("[data-hero]").forEach(h=>h.hidden=h.dataset.hero!=="all");
 $$("#chron li").forEach(li=>li.hidden=k!=="all"&&li.dataset.city!==k);
 $$(".grid4 .card").forEach(c=>c.hidden=k!=="all"&&c.dataset.city!==k&&$$(".grid4 .card").some(x=>x.dataset.city===k));
 const w=$$("[data-wx]");if(w.length){const has=w.some(x=>x.dataset.wx===k);w.forEach(x=>x.hidden=has?x.dataset.wx!==k:x.dataset.wx!=="hamburg")}st.set("hub",k)});
{const k=st.get("hub"),btn=k&&d.querySelector(`.hub [data-tab="${k}"]`);if(btn&&k!=="all")btn.click()}
// фильтр рубрик
$$(".chips").forEach(c=>c.addEventListener("click",e=>{const x=e.target.closest("button");if(!x)return;$$("button",c).forEach(y=>y.classList.toggle("on",y===x));const f=x.dataset.filter;
 $$(".item[data-cat]").forEach(i=>i.hidden=!!f&&i.dataset.cat!==f);$$(".day").forEach(h=>{const n=h.nextElementSibling;h.hidden=n&&!$$(".item",n).some(i=>!i.hidden)})}));
// копировать ссылку
d.addEventListener("click",e=>{const c=e.target.closest("[data-copy]");if(!c)return;navigator.clipboard&&navigator.clipboard.writeText(c.dataset.copy).catch(()=>{});c.title=b.dataset.copied;c.style.borderColor="var(--tg)"});
// «Слушать»: озвучка браузером (Web Speech API, бесплатно)
const synth=window.speechSynthesis;let cur=null;
d.addEventListener("click",e=>{const btn=e.target.closest(".listen");if(!btn)return;if(!synth){btn.disabled=true;return}
 const lbl=btn.querySelector("span");if(cur===btn){synth.cancel();return}synth.cancel();
 const el=d.getElementById(btn.dataset.listen)||btn.closest("article");const txt=$$("h1,h2,h3,.standfirst,.dek,.sut li,.body,.why p,p",el).map(x=>x.textContent).filter((v,i,a)=>a.indexOf(v)===i).join(". ");
 const u=new SpeechSynthesisUtterance(txt);u.lang={ru:"ru-RU",uk:"uk-UA",de:"de-DE",en:"en-GB",tr:"tr-TR",pl:"pl-PL",ar:"ar-SA"}[b.dataset.lang]||b.dataset.lang;u.rate=1.02;
 const reset=()=>{btn.classList.remove("on");lbl.textContent=b.dataset.listen;cur=null};u.onend=reset;u.onerror=reset;cur=btn;btn.classList.add("on");lbl.textContent=b.dataset.stop;synth.speak(u)});
addEventListener("pagehide",()=>synth&&synth.cancel());
// быстрое чтение в окне (ссылка остаётся обычной для Google)
const dlg=d.getElementById("qr");
if(dlg&&dlg.showModal&&!d.querySelector(".art#art")){d.addEventListener("click",async e=>{const a=e.target.closest("a[data-quick]");if(!a||e.metaKey||e.ctrlKey||e.shiftKey||e.button)return;e.preventDefault();
  const body=dlg.querySelector(".qr-body");body.innerHTML='<p class="meta">…</p>';dlg.showModal();
  try{const h=await (await fetch(a.href)).text(),doc=new DOMParser().parseFromString(h,"text/html"),art=doc.querySelector(".art");
   if(!art)throw 0;$$("a[href]",art).forEach(x=>x.href=new URL(x.getAttribute("href"),a.href).href);$$("img[src]",art).forEach(x=>x.src=new URL(x.getAttribute("src"),a.href).href);
   body.replaceChildren(art);const op=d.createElement("a");op.href=a.href;op.className="more";op.textContent="↗ "+(doc.title.split("|")[0]||"");body.append(op);rel(body);
   try{history.pushState({qr:1},"",a.href)}catch(_){}}catch(_){location.href=a.href}});
 dlg.querySelector("[data-qr-close]").onclick=()=>dlg.close();dlg.addEventListener("click",e=>{if(e.target===dlg)dlg.close()});
 dlg.addEventListener("close",()=>{synth&&synth.cancel();if(history.state&&history.state.qr)history.back()});addEventListener("popstate",()=>{if(dlg.open)dlg.close()})}
// плашка Telegram
const bar=d.getElementById("tgbar");if(bar){const cl=+st.get("tgbar-closed")||0;
 if(now-cl>2592e5){const s=()=>{if(scrollY>Math.min(900,Math.max(300,(d.documentElement.scrollHeight-innerHeight)*.5))){bar.hidden=false;d.body.style.paddingBottom="96px";removeEventListener("scroll",s)}};addEventListener("scroll",s,{passive:true})}
 bar.querySelector("[data-close]").onclick=()=>{bar.hidden=true;d.body.style.paddingBottom="";st.set("tgbar-closed",now)}}
// поиск
const q=d.getElementById("q");if(q){let idx=null;const res=d.getElementById("res"),esc=s=>s.replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const run=()=>{const v=q.value.trim().toLowerCase();if(!idx||v.length<2){res.innerHTML="";return}const w=v.split(/\s+/);
  const hits=idx.filter(a=>{const s=(a.t+" "+a.x+" "+a.c).toLowerCase();return w.every(x=>s.includes(x))}).slice(0,50);
  const hl=s=>{let o=esc(s);w.forEach(x=>{if(x.length>1)o=o.replace(new RegExp("("+x.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")+")","gi"),"<mark>$1</mark>")});return o};
  res.innerHTML=hits.length?hits.map(a=>`<article class="item"><div class="it">${esc(new Date(a.d).toLocaleDateString())}</div><div><div class="kick"><span class="k-city">${esc(a.c)}</span></div><h3><a href="${esc(a.u)}">${hl(a.t)}</a></h3><p>${hl(a.x)}</p></div></article>`).join(""):`<p class="empty">${esc(q.dataset.none)}</p>`};
 fetch(q.dataset.index).then(r=>r.json()).then(j=>{idx=j;const p=new URLSearchParams(location.search).get("q");if(p)q.value=p;run()}).catch(()=>{});
 q.addEventListener("input",run);q.focus()}
}
