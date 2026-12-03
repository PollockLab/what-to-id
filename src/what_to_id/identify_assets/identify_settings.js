// The language links in the header (the current one is plain text) and the Names popover (#setpop, native radios): how species names show.
// A change saves and reloads; the Popover API closes it on Escape and returns focus to the gear, which after a reload takes it back (a language change leaves focus on the other language link).
// A card photo's alt names the record, except while its name is hidden
function IdentifyAlt(li){
  var im=li.querySelector('.ph img'),n=li.querySelector('i');if(!im)return;
  im.alt=document.documentElement.hasAttribute('data-blind')&&!li.classList.contains('rev')?'Photo of this record':'Photo of '+(n?n.textContent:'');
}
(function(){
'use strict';
function start(){
  var pop=document.getElementById('setpop'),b=document.getElementById('setb');
  [].forEach.call(document.querySelectorAll('.lng a'),function(a){
    if(a.lang===I18N.lang){a.removeAttribute('href');a.setAttribute('aria-current','true');}
    else a.addEventListener('click',function(e){e.preventDefault();I18N.set('lang',a.lang);});
  });
  [].forEach.call(pop.querySelectorAll('input[type=radio]'),function(i){
    i.checked=i.value===I18N[i.name];
    i.addEventListener('change',function(){I18N.set(i.name,i.value);});
  });
  // Name it first: against agreeing with a name because it is the one shown. Kept per browser; no reload, the CSS does the hiding.
  var bl=document.getElementById('blind'),on=false;try{on=localStorage.getItem('wtid-blind')==='1';}catch(e){}
  bl.checked=on;document.documentElement.toggleAttribute('data-blind',on);
  bl.addEventListener('change',function(){document.documentElement.toggleAttribute('data-blind',bl.checked);[].forEach.call(document.querySelectorAll('#grid .card'),IdentifyAlt);try{localStorage.setItem('wtid-blind',bl.checked?'1':'0');}catch(e){}});
  try{var w=sessionStorage.getItem('wtid-set');if(w){sessionStorage.removeItem('wtid-set');(w==='lang'?document.querySelector('.lng a[href]'):b).focus();}}catch(e){}
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
