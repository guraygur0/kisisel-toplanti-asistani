"""izle.html: kayıt klasöründe tek dosyalık oynatıcı — ses + eşzamanlı döküm + ekran kareleri.

Satıra tıkla → o ana atlar. Konuşmacı süzgeci, arama, işaretler, konuşma süresi çubukları.
Dış bağlantı yok; veri sayfaya gömülü, ses ve kareler klasördeki dosyalardan okunur.
"""
from __future__ import annotations

import html
import json
import os
import re

from .ayar import oku_json

SABLON = r"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__BASLIK__</title>
<style>
html{color-scheme:light dark}
:root{--z:#fafaf7;--k:#fff;--y:#1d1d1b;--s:#6b6b66;--c:#e6e4dd;--v:#2f6fdd;--sec:#fff6d6}
@media(prefers-color-scheme:dark){:root{--z:#141413;--k:#1e1e1c;--y:#ecebe6;--s:#9c9a93;--c:#33322f;--v:#7aa7ff;--sec:#3a3420}}
*{box-sizing:border-box}body{margin:0;font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--z);color:var(--y)}
header{position:sticky;top:0;z-index:5;background:var(--k);border-bottom:1px solid var(--c);padding:12px 20px}
h1{font-size:17px;margin:0 0 6px}.ust{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
audio{flex:1;min-width:260px;height:36px}input[type=search]{padding:7px 10px;border:1px solid var(--c);border-radius:8px;background:var(--z);color:var(--y);min-width:200px}
select,button{padding:6px 9px;border:1px solid var(--c);border-radius:8px;background:var(--z);color:var(--y);cursor:pointer}
.kisiler{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.kisi{font:inherit;background:none;display:flex;align-items:center;gap:6px;padding:3px 9px;border:1px solid var(--c);border-radius:99px;font-size:13px;cursor:pointer;user-select:none}
.kisi.kapali{opacity:.45;text-decoration:line-through}.kisi i{width:9px;height:9px;border-radius:50%;display:inline-block}
.kisi b{font-weight:500}.kisi small{color:var(--s)}
main{max-width:980px;margin:0 auto;padding:12px 20px 80px}
.s{display:grid;grid-template-columns:70px 1fr;gap:10px;padding:6px 8px;border-radius:8px;cursor:pointer}
.s:hover{background:var(--k)}.s.simdi{background:var(--sec)}
.z{font:inherit;border:0;background:none;padding:0;text-align:left;align-self:start;color:var(--s);font-variant-numeric:tabular-nums;font-size:13px;padding-top:2px}
.kim{font-weight:600;margin-right:6px;color:var(--r,inherit)}
@media(prefers-color-scheme:dark){.kim{color:color-mix(in srgb,var(--r,currentColor) 60%,#fff)}}
.supheli{opacity:.6}
.kare img{height:180px;max-width:100%;object-fit:contain;object-position:left;border-radius:8px;border:1px solid var(--c);display:block}
.isaret{font-weight:600}mark{background:#ffe06680;color:inherit;border-radius:3px}
.bos{color:var(--s);padding:30px;text-align:center}
#not{max-width:980px;margin:12px auto 0;padding:6px 24px 14px;background:var(--k);border:1px solid var(--c);border-radius:12px}
#not>div{max-height:45vh;overflow:auto}#not summary{cursor:pointer;font-weight:600;padding:6px 0}#not h3{font-size:15px;margin:14px 0 4px}#not ul{margin:4px 0;padding-left:20px}
#not a{color:var(--v);cursor:pointer;font-variant-numeric:tabular-nums}
#buyuk{position:fixed;inset:0;background:#000c;display:none;align-items:center;justify-content:center;z-index:9}
#buyuk img{max-width:95vw;max-height:95vh}
#don{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);z-index:6;padding:9px 16px;background:var(--v);color:var(--z);border:0;font-weight:600}
:focus-visible{outline:2px solid var(--v);outline-offset:2px}
@media(max-width:600px){header{padding:8px 12px}h1{font-size:15px}.ust{gap:8px}audio{flex-basis:100%}input[type=search]{flex:1;min-width:0}
 .kisiler{flex-wrap:nowrap;overflow-x:auto}.kisi{flex:none}main{padding:8px 8px 80px}.s{grid-template-columns:56px minmax(0,1fr);gap:4px}}
</style></head><body>
<header>
 <h1>__BASLIK__</h1>
 <div class="ust">
  <audio id="ses" controls preload="metadata" src="kayit.m4a"></audio>
  <select id="hiz" title="Oynatma hızı" aria-label="Oynatma hızı"><option>1</option><option>1.25</option><option selected>1.5</option><option>1.75</option><option>2</option></select>
  <input id="ara" type="search" placeholder="Dökümde ara…" aria-label="Dökümde ara">
  <label style="font-size:13px"><input id="takip" type="checkbox" checked> takip et</label>
  <label style="font-size:13px"><input id="karegizle" type="checkbox"> kareleri gizle</label>
 </div>
 <div class="kisiler" id="kisiler"></div>
</header>
<details id="not" open hidden><summary>Toplantı notu</summary><div></div></details>
<main id="liste"></main>
<button id="don" hidden>Çalan yere dön</button>
<div id="buyuk"><img alt=""></div>
<script>
const V=__VERI__;
const RENK=["#2f6fdd","#d9480f","#2b8a3e","#ae3ec9","#8a6d00","#0c8599","#c2255c","#5c940d","#1864ab","#a61e4d"];
const ses=document.getElementById("ses"),liste=document.getElementById("liste");
const kapali=new Set();const renk={};
V.konusmacilar.forEach((k,i)=>renk[k.kim]=RENK[i%RENK.length]);
// Arama büyük/küçük ve aksan ayırmaz (butce=bütçe, ISTANBUL=İstanbul); uzunluk korunur ki vurgu kaymasın.
const HARF={};const sade=t=>t.replace(/[^\x00-\x40\x5b-\x7f]/g,c=>HARF[c]??=(c.toLocaleLowerCase("tr").normalize("NFD")[0]||c).replace("ı","i"));
const sakla=(a,d)=>{try{if(d===undefined)return localStorage.getItem("tutanak:"+a);localStorage.setItem("tutanak:"+a,d)}catch{return null}};
const sure=s=>{s=Math.max(0,Math.floor(s));const h=Math.floor(s/3600),m=Math.floor(s%3600/60),n=s%60;return(h?h+":"+String(m).padStart(2,"0"):String(m).padStart(2,"0"))+":"+String(n).padStart(2,"0")};
const kac=t=>t.replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const kd=document.getElementById("kisiler");
V.konusmacilar.forEach(k=>{const e=document.createElement("button");e.className="kisi";e.title="Göster / gizle";e.setAttribute("aria-pressed","true");
 e.innerHTML=`<i style="background:${renk[k.kim]}"></i><b>${kac(k.kim)}</b><small>%${k.pay} · ${sure(k.sure)}</small>`;
 e.onclick=()=>{kapali.has(k.kim)?kapali.delete(k.kim):kapali.add(k.kim);e.setAttribute("aria-pressed",String(!e.classList.toggle("kapali")));ciz()};kd.appendChild(e)});
if(V.not){ // küçük Markdown: başlık, madde, onay kutusu, kalın; [SS:DD] o ana atlar
 const sat=t=>kac(t).replace(/`/g,"").replace(/\*\*(.+?)\*\*/g,"<b>$1</b>").replace(/\[((?:\d+:)?\d{1,2}:\d{2})\]/g,(x,z)=>`<a href="#" data-z="${z.split(":").reduce((a,b)=>a*60+ +b,0)}">[${z}]</a>`);
 let h="",ul=false;for(const s of V.not.split("\n")){const m=s.match(/^\s*[-*] (.*)/);
  if(m){if(!ul){h+="<ul>";ul=true}h+="<li>"+sat(m[1].replace(/^\[ \]/,"☐").replace(/^\[[xX]\]/,"☑"))+"</li>";continue}
  if(ul){h+="</ul>";ul=false}if(/^#\s/.test(s)||/^---/.test(s)||!s.trim())continue;
  const b=s.match(/^#{2,}\s+(.*)/);h+=b?`<h3>${sat(b[1])}</h3>`:`<p>${sat(s)}</p>`}
 const n=document.getElementById("not");n.hidden=false;n.querySelector("div").innerHTML=h+(ul?"</ul>":"");
 n.onclick=e=>{if(e.target.dataset.z){e.preventDefault();git(+e.target.dataset.z)}}}
let satirlar=[],simdiki=null;
function ciz(){
 const ham=document.getElementById("ara").value.trim();const q=sade(ham);const kg=document.getElementById("karegizle").checked;
 liste.innerHTML="";satirlar=[];
 for(const o of V.olaylar){
  if(o.tur==="soz"&&kapali.has(o.kim))continue;if(o.tur==="kare"&&(kg||q))continue;
  if(q&&!(o.sade??=sade(o.metin||"")).includes(q))continue;
  const d=document.createElement("div");d.className="s";d.dataset.t=o.t;
  let ic;
  if(o.tur==="soz"){let m=kac(o.metin);if(q){m="";let i=0,j;
     while((j=o.sade.indexOf(q,i))>=0){m+=kac(o.metin.slice(i,j))+"<mark>"+kac(o.metin.slice(j,j+q.length))+"</mark>";i=j+q.length}m+=kac(o.metin.slice(i))}
   ic=`<span class="kim" style="--r:${renk[o.kim]||"inherit"}">${kac(o.kim)}</span><span class="${o.guven<0.55?"supheli":""}">${m}</span>`;d.dataset.son=o.son}
  else if(o.tur==="kare")ic=`<div class="kare"><img loading="lazy" src="${o.dosya}" alt="ekran ${sure(o.t)}"></div>`;
  else ic=`<span class="isaret">⭐ ${kac(o.metin)}</span>`;
  d.innerHTML=`<button class="z">${sure(o.t)}</button><div>${ic}</div>`;
  d.onclick=ev=>{if(ev.target.tagName==="IMG"){buyut(ev.target.src);return}git(o.t)};
  liste.appendChild(d);if(o.tur==="soz")satirlar.push(d)}
 if(!liste.children.length)liste.innerHTML='<div class="bos">Eşleşen satır yok.</div>';
 simdiki=null;isaretle(!q)}
const takip=document.getElementById("takip"),don=document.getElementById("don");
let elle=false; // kullanıcı kendisi kaydırdı: çalan satır onu geri çekmesin
const birak=()=>{if(takip.checked&&simdiki){elle=true;don.hidden=false}};
function don_(){elle=false;don.hidden=true;simdiki=null;isaretle(true)}
function git(t){elle=false;don.hidden=true;ses.currentTime=t;ses.play()}
function isaretle(kaydir){const t=ses.currentTime;let a=0,b=satirlar.length;
 while(a<b){const o=a+b>>1;+satirlar[o].dataset.t<=t+0.15?a=o+1:b=o}
 const bul=satirlar[a-1]||null;if(bul===simdiki)return;
 if(simdiki)simdiki.classList.remove("simdi");simdiki=bul;if(!bul)return;bul.classList.add("simdi");
 if(!kaydir||!takip.checked||elle||!t)return;
 const uzak=Math.abs(bul.getBoundingClientRect().top)>innerHeight*2||matchMedia("(prefers-reduced-motion:reduce)").matches;
 bul.scrollIntoView({block:"center",behavior:uzak?"instant":"smooth"})}
don.onclick=don_;takip.onchange=()=>{if(takip.checked)don_();else don.hidden=true};
addEventListener("wheel",e=>{if(!e.target.closest("#not"))birak()},{passive:true});addEventListener("touchmove",birak,{passive:true});
addEventListener("mousedown",e=>{if(e.clientX>=document.documentElement.clientWidth)birak()});
const yer="yer:"+V.baslangic;let sonyer=0; // uzun kaydı kaldığın yerden sürdür
ses.addEventListener("loadedmetadata",()=>{const y=+sakla(yer);if(y>5&&y<ses.duration-10&&!ses.currentTime)ses.currentTime=y},{once:true});
ses.addEventListener("timeupdate",()=>{isaretle(true);if(Math.abs(ses.currentTime-sonyer)>3)sakla(yer,sonyer=ses.currentTime)});
const hiz=document.getElementById("hiz");if([...hiz.options].some(o=>o.value===sakla("hiz")))hiz.value=sakla("hiz");
hiz.onchange=()=>{ses.defaultPlaybackRate=ses.playbackRate=+hiz.value;sakla("hiz",hiz.value)};ses.defaultPlaybackRate=ses.playbackRate=+hiz.value;
document.getElementById("ara").oninput=ciz;document.getElementById("karegizle").onchange=ciz;
const by=document.getElementById("buyuk");function buyut(s){by.querySelector("img").src=s;by.style.display="flex"}by.onclick=()=>by.style.display="none";
document.addEventListener("keydown",e=>{if(e.key==="Escape")by.style.display="none";
 if(/^(AUDIO|SELECT|SUMMARY)$/.test(e.target.tagName)||e.target.type==="search"||e.ctrlKey||e.altKey||e.metaKey)return;
 if(/^(PageUp|PageDown|ArrowUp|ArrowDown|Home|End)$/.test(e.key))birak();
 if(e.code==="Space"&&/^(BUTTON|INPUT|A)$/.test(e.target.tagName))return;
 if(e.code==="Space"){e.preventDefault();ses.paused?ses.play():ses.pause()}
 if(e.code==="ArrowRight")ses.currentTime+=5;if(e.code==="ArrowLeft")ses.currentTime-=5});
// fareyle tıklanan düğme odakta kalmasın: ardından boşluk tuşu oynat/duraklat olsun
addEventListener("click",e=>{const d=e.target.closest("button,input[type=checkbox]");if(d&&e.detail)d.blur()});
ciz();
</script></body></html>
"""


def olustur(klasor: str) -> str:
    yol = os.path.join(klasor, "dokum.json")
    if not os.path.exists(yol):
        raise SystemExit("Önce işle: tutanak isle")
    veri = oku_json(yol)
    veri.pop("kelimeler", None)
    ny = os.path.join(klasor, "not.md")
    if os.path.exists(ny):
        with open(ny, encoding="utf-8") as f:
            veri["not"] = re.sub(r"\A---\n.*?\n---\n", "", f.read(), flags=re.S).strip()
    baslik = html.escape(f"{veri.get('ad', '')} · Tutanak")
    gomulu = json.dumps(veri, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    sayfa = SABLON.replace("__BASLIK__", baslik).replace("__VERI__", gomulu)
    hedef = os.path.join(klasor, "izle.html")
    with open(hedef, "w", encoding="utf-8") as f:
        f.write(sayfa)
    return hedef
