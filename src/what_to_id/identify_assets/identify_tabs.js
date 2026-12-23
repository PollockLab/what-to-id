// The controls that lead to a level: the tabs, the kinds of a tab that shows several, and the ways out of an empty one. Each draws into the box it is given.
var IdentifyTabs=(function(){
'use strict';
// each level explains itself from the glossary, by level number; a kind's own entry
var XK=[0,'level-clear-matches','level-close-calls','level-narrow-it-down','level-odd-shots','level-might-be-wrong'],
  KX=[0,0,'level-close-calls',0,'level-odd-shots','level-might-be-mislabelled'];
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function button(cls,text,go){var b=el('button',cls,text);b.type='button';b.onclick=go;return b;}
// the glossary entry of level lv, or of its kind k in the tab of several
function key(lv,k){return lv===5?KX[k]||XK[5]:XK[lv];}
// levels: [level, name, description]; pick(level)
function tabs(box,levels,pick){
  levels.forEach(function(x){
    var t=button('tab',null,function(){pick(x[0]);});t.id='tab'+x[0];t.dataset.lv=x[0];
    if(XK[x[0]])t.dataset.explain=XK[x[0]];t.setAttribute('role','tab');t.setAttribute('aria-controls','panel');t.append(el('span',null,x[1]),el('b',null,''),el('span','cut'));
    box.appendChild(t);
  });
  box.onkeydown=function(e){
    var k=['ArrowLeft','ArrowRight','Home','End'].indexOf(e.key),all=[].filter.call(box.children,function(t){return t.getClientRects().length;});
    if(k<0)return;e.preventDefault();
    var at=all.indexOf(document.activeElement),to=k===2?0:k===3?all.length-1:(at+(k?1:-1)+all.length)%all.length;
    all[to].focus();all[to].click();
  };
}
// All, then each of ks ([kind, name, records]); n: the tab's records, on: the kind chosen, 0 for All; pick(kind) draws the control again
function kinds(box,ks,n,on,pick){
  box.hidden=!ks.length;box.textContent='';if(!ks.length)return;
  var g=el('div','seg');g.setAttribute('role','radiogroup');g.setAttribute('aria-label','Kind of possible error');
  [[0,'All',n]].concat(ks).forEach(function(x){
    var b=button('segb',x[1]+' '+I18N.nf.format(x[2]),function(){pick(x[0]);});
    if(KX[x[0]])b.dataset.explain=KX[x[0]];b.setAttribute('role','radio');b.setAttribute('aria-checked',String(on===x[0]));b.tabIndex=on===x[0]?0:-1;
    g.appendChild(b);});
  g.onkeydown=function(e){var d={ArrowLeft:-1,ArrowRight:1}[e.key],all=[].slice.call(g.children),at=all.indexOf(document.activeElement);
    if(!d||at<0)return;e.preventDefault();all[(at+d+all.length)%all.length].click();
    var c=box.querySelector('[aria-checked=true]');if(c)c.focus();};
  box.append(el('span','klbl','Kind of possible error'),g);
}
// others: the levels that do have records, [level, name, records]
var CLR;
function none(box,others,pick){
  box.textContent='';
  var fc=document.getElementById('fclear');  // absent in Explore, whose map is beside the list
  box.append(others.length?'None at this level here. Try ':fc?'No records match these filters.':'No records here: zoom out or widen the filters.');
  others.forEach(function(l,k){
    box.append(k?(k===others.length-1?' or ':', '):'',button(null,l[1]+(l[2]===null?'':' ('+I18N.nf.format(l[2])+')'),function(){pick(l[0]);}));});
  if(others.length)box.append('.');
  if(!fc)return;
  if(!CLR){CLR=button(null,'Clear filters');WtidCarry.clear(CLR,function(){fc.click();});}  // on a phone fc is in the filter sheet
  box.append(' ',CLR);
}
function nobody(box,user,all,part){box.textContent='';box.append('No records observed by '+user+(part?' in a level':'')+' here. ',button(null,'Show all records, your genera first',all));}
return {tabs:tabs,kinds:kinds,none:none,nobody:nobody,key:key};
})();
