// The page's chrome around the modules' own controls: the mode control, the inline range, Research Grade and
// confidence filters and the At risk and Invasive chips sit on the bar row (the search bar, identify_bar.js, holds What,
// When and Where); the You button opens the User box (map_user.js) in a popover, with a loading line until its data is in.
// The result line counts the cards from the batch caption (which becomes its title).
// A help sheet holds the page notes, totals, progress, the level description and the keys.
// The modules keep writing their own controls and hash keys; this only moves and names them.
(function(){
'use strict';
function $(id){return document.getElementById(id);}
function has(k){return new RegExp('(^|&)'+k+'=').test(location.hash.slice(1));}
function labels(){
  var g=has('run')&&!$('sortb').hidden;$('sortb').firstChild.textContent=($('sortb').dataset.name?'Sort: '+$('sortb').dataset.name:'Prioritize')+(g?' · grouped':'')+(has('out')?' · range':'')+' ';
  $('uload').hidden=!$('usrbox').hidden;
}
function count(){
  var cap=I18N.raw($('cap')),m=/^[\d,.\s ]+/.exec(cap),busy=$('grid').getAttribute('aria-busy')==='true',n=busy?'':$('none').hidden?(m?m[0].trim():''):'0';  // busy: the caption is still the last list's
  var st=I18N.raw($('status'));  // loading and load errors stay in sight while the totals sit in the help sheet
  // the heading relates its cards to the tab's records: "22,902 cards · 3 per species of 324,594 records", and level 3's to its records before the Best x%
  var tb=document.querySelector('[role=tab][aria-selected=true] b'),pr=/up to (\d+) per/.exec(cap),ct=/, (the most confident \d+% across [^,;]+)/.exec(cap),
    rel=tb&&tb.textContent?(pr?' · '+pr[1]+' per species':'')+' of '+(tb.title||tb.textContent)+' records'+(ct?', '+ct[1]:''):'';
  var ck=document.body.dataset.checking,bad=/^Could not/.test(st);  // ck: lookups pending that hide cards (identify_www.js)
  $('count').textContent=ck?'Checking '+ck+' species…':n?n+' cards':/^(Loading|Reading the p(rovinc|lac)es|Could not)/.test(st)?st:busy?'Loading records…':'';$('count').title=n?cap:$('count').textContent;  // raw English, translated when it lands
  if(n&&rel&&!ck){var r=document.createElement('span');r.className='rel';r.textContent=rel;$('count').appendChild(r);}  // a phone keeps the short heading
  $('count').classList.toggle('err',bad&&!/Trying again/.test(st));  // read whole; a countdown stays on one line, so the cards do not move
  if(n&&/^(Loading all the records|Reading the p(rovinc|lac)es)/.test(st)){var l=document.createElement('span');l.className='ld';l.textContent=st;$('count').appendChild(l);}  // the pool or the province file is still coming: the status sits in the help sheet
  if(bad&&(n||ck)){var e=document.createElement('span');e.className='bad';e.textContent=st;$('count').appendChild(e);}  // a load error stays beside the count
  $('pshow').textContent=n?'Show '+n+' cards':'Close';
  [].forEach.call(document.querySelectorAll('.sdone .n'),function(s){s.textContent=n||(busy?'…':'0');});
}
function sheets(){
  [].forEach.call(document.querySelectorAll('dialog.sheet'),function(d){
    [].forEach.call(d.querySelectorAll('.shx,.sdone'),function(b){b.onclick=function(){d.close();};});
    d.addEventListener('click',function(e){if(e.target===d)d.close();});  // a click on the backdrop
    d.addEventListener('keydown',function(e){  // Tab wraps inside, where a modal alone would let it out to the browser
      if(e.key!=='Tab')return;
      var f=[].filter.call(d.querySelectorAll('button,select,input,a[href],summary,[tabindex="0"]'),function(x){return x.offsetParent&&!x.disabled&&!x.matches('details:not([open]) :not(summary)');});
      var a=f[0],z=f[f.length-1];
      if(e.shiftKey?document.activeElement===a:document.activeElement===z){e.preventDefault();(e.shiftKey?z:a).focus();}});
    [].forEach.call(document.querySelectorAll('[aria-controls="'+d.id+'"]'),function(b){
      b.onclick=function(){b.focus();d.showModal();};});  // Safari does not focus a clicked button, and the sheet gives the focus back to what had it
  });
}
// the Sort and Names popovers open under their buttons, the Names one right-aligned; on a phone the CSS makes them bottom sheets
function popovers(){
  var native=typeof HTMLElement!=='undefined'&&typeof HTMLElement.prototype.showPopover==='function';
  var pairs=[['sortpop','sortb',420],['setpop','setb',280]];
  function place(p,b,w){
    [].forEach.call(p.querySelectorAll('details details'),function(d){d.open=true;});  // the genera threshold shows at once
    var r=b.getBoundingClientRect();
    p.style.setProperty('--pt',r.bottom+6+'px');p.style.setProperty('--pl',Math.max(8,Math.min(r.right-w,innerWidth-w-8))+'px');
  }
  function close(p){if(native){if(p.matches(':popover-open'))p.hidePopover();}else{p.hidden=true;p.classList.remove('open');}}
  $('pshow').onclick=function(){close($('sortpop'));};
  pairs.forEach(function(x){
    var p=$(x[0]),b=$(x[1]);
    if(native){
      p.addEventListener('beforetoggle',function(e){if(e.newState==='open')place(p,b,x[2]);});
    }else{
      p.removeAttribute('popover');
      p.hidden=true;
      b.addEventListener('click',function(){
        var open=p.hidden;
        pairs.forEach(function(y){close($(y[0]));});
        if(open){place(p,b,x[2]);p.hidden=false;p.classList.add('open');}
      });
    }
  });
  if(!native){
    document.addEventListener('keydown',function(e){
      if(e.key!=='Escape')return;
      pairs.forEach(function(x){var p=$(x[0]);if(!p.hidden){close(p);$(x[1]).focus();}});
    });
    document.addEventListener('click',function(e){
      pairs.forEach(function(x){var p=$(x[0]),b=$(x[1]);if(!p.hidden&&!p.contains(e.target)&&!b.contains(e.target))close(p);});
    });
  }
}
// A phone keeps the rows above the photos few: the kinds of a level, At risk, Introduced and Clear filters sit in the filter sheet, About under How it works.
// A wider screen has them beside the tabs, the bar and the count.
var PHONE=matchMedia('(max-width:760px)');
function dock(){
  var q=$('qchips'),c=$('fclear'),k=$('kind'),s=$('bsheet');
  if(PHONE.matches){s.querySelector('.sbody').prepend(k,q);if(c)s.querySelector('.sfoot>span').append(c);$('intro').querySelector('p').append(' ',$('helpb'));}
  else{$('tabs').after(q);$('qrow').after(k);if(c)$('bar').after(c);$('showall').after($('helpb'));}
}
// the first-step line under the bar: gone for good once dismissed (the page's own script drops it before first paint)
function start(){
  $('skipph').onclick=function(e){  // the first card on show, or the batches to pick from
    e.preventDefault();var c=[].find.call(document.querySelectorAll('li.card,.gpick'),function(x){return x.offsetParent;});if(c)c.focus();};
  dock();PHONE.addEventListener('change',dock);
  popovers();
  sheets();labels();count();
  var mo=new MutationObserver(function(){labels();count();});
  ['cap','status'].forEach(function(id){mo.observe($(id),{childList:true,characterData:true,subtree:true});});
  mo.observe(document.body,{attributes:true,attributeFilter:['data-checking']});mo.observe($('grid'),{attributes:true,attributeFilter:['aria-busy']});
  ['none','batch'].forEach(function(id){mo.observe($(id),{attributes:true,subtree:true,attributeFilter:['hidden']});});
  mo.observe($('usrbox'),{attributes:true,attributeFilter:['hidden'],childList:true,subtree:true});
  document.addEventListener('change',labels);
  addEventListener('hashchange',labels);
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
