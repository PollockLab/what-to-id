// Toggletips: any element with data-explain="<key>" explains itself from #explain-data (glossary.py) in one shared
// popover. Hover opens it after 300 ms where there is a mouse, a click, tap, Enter or Space pins it, Esc or a click
// outside closes it; on a touch phone it is a bottom sheet. Listeners sit on document, so rows drawn later work too.
// Rule for controls: a tagged link, button or field keeps its own click and keys. It explains itself on hover or keyboard
// focus, and on a touch phone once a page load after its first tap; its definition is also its aria-describedby. Text
// inside or around a control is never a trigger.
(function(){
var D=document.getElementById('explain-data'),G=D?JSON.parse(D.textContent):{},
  CTRL='a,button,input,select,textarea,label,summary',pop,cur=null,pin=false,t=0,q=0,seen={},vh;
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text)e.textContent=text;return e;}
function hover(){return matchMedia('(hover:hover)').matches;}
function free(x){return !x.closest(CTRL)&&!x.querySelector(CTRL);}
function ctl(x){return x.matches(CTRL);}
function ax(x,v){if(!ctl(x))x.setAttribute('aria-expanded',v);}
function trig(e){
  var x=e.target&&e.target.closest&&e.target.closest('[data-explain]');
  return x&&G[x.dataset.explain]&&(ctl(x)||free(x))?x:null;
}
// role, tab stop and state for the triggers on the page; rows drawn later get them on the next frame
function prep(){
  [].forEach.call(document.querySelectorAll('[data-explain]'),function(x){
    // a control describes itself by its current key: a select tagged by the mode it shows swaps it
    var k=x.dataset.explain,id='xd-'+k,was=x.getAttribute('aria-describedby')||'',d=was.replace(/(^| )xd-\S+/g,'').trim();
    if(G[k]&&ctl(x)){
      if(!document.getElementById(id)){var s=el('span',null,G[k][0]);s.id=id;vh.appendChild(s);}
      d=(d+' '+id).trim();}
    if(d!==was){if(d)x.setAttribute('aria-describedby',d);else x.removeAttribute('aria-describedby');}
    if(!G[k]||!free(x)||x.hasAttribute('aria-controls'))return;
    x.setAttribute('role','button');if(!x.hasAttribute('tabindex'))x.tabIndex=0;
    x.setAttribute('aria-expanded','false');x.setAttribute('aria-controls','explain-pop');});
}
pop=el('div','xpop');pop.id='explain-pop';pop.setAttribute('role','dialog');var hasPop=typeof pop.showPopover==='function';if(hasPop)pop.popover='manual';pop.hidden=true;  // the top layer, so it also shows over an open popover
pop.tabIndex=-1;
var X=el('button','xx');X.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';X.type='button';X.setAttribute('aria-label','Close');
X.onclick=function(){close(true);};
var more=el('a','xmore','More');more.insertAdjacentHTML('beforeend','<svg style="margin-left:4px;vertical-align:-1px" viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>');more.target='_blank';more.rel='noopener';
pop.append(X,el('p','xdef'),el('p','xuse'),more);
vh=el('div','site-vh');(document.body||document.documentElement).append(pop,vh);
document.addEventListener('DOMContentLoaded',function(){var m=document.querySelector('main');if(m)m.append(vh);});  // inside a landmark, which the header's script runs before
function open(x,p,kb){
  clearTimeout(t);
  if(cur&&cur!==x)ax(cur,'false');
  var g=G[x.dataset.explain];cur=x;pin=p;
  pop.setAttribute('aria-label',x.textContent.trim()||x.dataset.explain);
  pop.children[1].textContent=g[0];
  pop.children[2].textContent=g[1]||'';pop.children[2].hidden=!g[1];
  var u=x.dataset.more||g[2];  // a trigger about one place links to that place
  if(u)more.href=u;else more.removeAttribute('href');more.hidden=!u;more.firstChild.data=g[3]||'More';
  ax(x,'true');pop.hidden=false;if(hasPop&&!pop.matches(':popover-open'))pop.showPopover();
  if(innerWidth>=600||hover()){var r=x.getBoundingClientRect(),w=pop.offsetWidth,h=pop.offsetHeight;
    pop.style.left=Math.max(8,Math.min(r.left,innerWidth-w-8))+'px';
    pop.style.top=Math.max(8,Math.min(r.bottom+h+12>innerHeight&&r.top>h+12?r.top-h-6:r.bottom+6,innerHeight-h-8))+'px';}
  else{pop.style.left=pop.style.top='';}
  if(kb)pop.focus();
}
function close(refocus){
  clearTimeout(t);
  if(pop.hidden)return;
  pop.hidden=true;if(hasPop&&pop.matches(':popover-open'))pop.hidePopover();ax(cur,'false');
  if(refocus)cur.focus();
  cur=null;
}
// mousemove, not mouseover: a layout shift under a resting pointer fires mouseover and would cover what was just clicked
var armed=null;
document.addEventListener('mousemove',function(e){
  if(!hover())return;
  var x=trig(e);
  if(pop.contains(e.target)||x&&x===cur){clearTimeout(t);armed=null;return;}
  if(x&&x!==armed){clearTimeout(t);armed=x;t=setTimeout(function(){armed=null;open(x,false,false);},300);}
  else if(!x)armed=null;
});
document.addEventListener('mouseout',function(e){
  var x=trig(e),r=e.relatedTarget,o=x||cur;
  if(!x&&!pop.contains(e.target))return;
  if(r&&(pop.contains(r)||o&&o.contains(r)))return;
  clearTimeout(t);armed=null;
  if(cur&&!pin)t=setTimeout(function(){close(false);},200);
});
document.addEventListener('click',function(e){
  var x=trig(e);if(!x)return;
  // a control's own click runs untouched; on touch its first tap a page load also shows it for a while
  if(ctl(x)){if(!hover()&&!seen[x.dataset.explain]){seen[x.dataset.explain]=1;open(x,false,false);
    t=setTimeout(function(){close(false);},5000);}return;}
  if(x===cur&&!pop.hidden&&(pin||e.detail===0)){close(e.detail===0);return;}
  open(x,true,e.detail===0);
});
// capture on window: Esc closes only the popover, not the panel or sheet it opened over
window.addEventListener('keydown',function(e){
  if(e.key!=='Escape'||pop.hidden)return;
  if(pin||hover()){e.stopPropagation();e.preventDefault();}  // a tap's passing tip was not asked for: Esc also reaches the sheet that tap opened
  var a=document.activeElement;close(a===cur||pop.contains(a));},true);
document.addEventListener('keydown',function(e){
  var x=(e.key==='Enter'||e.key===' ')&&trig(e);if(!x||ctl(x))return;
  e.preventDefault();
  if(x===cur&&!pop.hidden)close(true);else open(x,true,true);
});
document.addEventListener('pointerdown',function(e){
  if(!pop.hidden&&!pop.contains(e.target)&&!(cur&&cur.contains(e.target)))close(false);
});
document.addEventListener('focusin',function(e){
  var x=trig(e);if(x&&ctl(x)&&x.matches(':focus-visible')){clearTimeout(t);t=setTimeout(function(){open(x,false,false);},300);}
});
document.addEventListener('close',function(){if(!cur)clearTimeout(t);},true);  // a closing sheet gives its button the focus back: no reason to explain it
document.addEventListener('focusout',function(e){
  var x=trig(e);if(x&&ctl(x)){clearTimeout(t);if(x===cur)close(false);}
});
// a redraw that drops the open trigger (a recount rewriting its row) closes it
new MutationObserver(function(){if(!q)q=requestAnimationFrame(function(){q=0;if(cur&&!cur.isConnected)close(false);prep();});})
  .observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:['data-explain']});
prep();
})();
