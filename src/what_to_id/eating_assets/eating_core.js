// What the Food web page reads: feeding observations (iNaturalist's Eating and Eaten by fields, foodweb-obs.json) and observations whose
// description or tags talk about food (foodweb-text.json) set against the metaweb (metaweb.json, pairs [predator, prey, p]).
// EatingCore.init(metaweb, obsFile, textFile) first; then the readers. A record is {o, pred, prey}: its taxon and what its field names,
// null when the field names no taxon (the prey of an Eating observation, the predator of an Eaten by one). Link out only.
var EatingCore=(function(){
'use strict';
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function genus(n){return n.split(' ')[0];}
// a: an observed name, m: a metaweb name (species or higher, here genus)
function is(a,m){return !!a&&!!m&&(a===m||m.indexOf(' ')<0&&genus(a)===m);}
// a: an observed name, m: a metaweb name or a clade it may lie in
function hit(a,m){return is(a,m)||within(a,m);}
// x: a name asked about, which may be a clade, m: a metaweb name
function cov(x,m){return is(x,m)||within(m,x);}
var M=null,G={},names=null,ids=null,tid=null,ALL=null,R={all:[],text:[]};
function pl(n,w){return n+' '+w+(n===1?'':'s');}
// common name by Latin name (the metaweb's, then the observations'), and Latin name by taxon id
function common(M,O){var c=new Map(Object.entries(M.common||{}));O.forEach(function(o){if(o.t[2])c.set(o.t[0],o.t[2]);});return c;}
function idsOf(O){var m=new Map();O.forEach(function(o){m.set(String(o.t[1]),o.t[0]);if(o.f)m.set(String(o.f[1]),o.f[0]);});return m;}
// iNaturalist taxon id by Latin name, '' when no observation names the taxon (the metaweb carries no ids)
function taxonId(n){return tid.get(n)||'';}
function label(n){return names.get(n)||n;}
// a taxon from outside the data (the picker's iNaturalist search): its common name and id, so labels and exports carry it
function add(n,c,id){if(c&&!names.has(n))names.set(n,c);if(id&&!tid.has(n))tid.set(n,id);}
// a hash value (Latin name, common name or taxon id) as a Latin name the data knows, or null
function find(v,pool){
  if(!v||v==='0')return null;
  if(ids.has(v)&&pool.has(ids.get(v)))return ids.get(v);
  if(pool.has(v))return v;
  var w=v.toLowerCase(),hit=null;pool.forEach(function(_,n){if(!hit&&(n.toLowerCase()===w||(names.get(n)||'').toLowerCase()===w))hit=n;});
  return hit;
}
// whether Latin name n is clade or lies below it, by the metaweb's parent table, else by genus
var WI=new Map(),PP=new Map();
function within(n,clade){var k=n+'|'+clade;if(!WI.has(k))WI.set(k,within0(n,clade));return WI.get(k);}
function within0(n,clade){
  var g=genus(n);
  for(var k=0;n&&k<40;k++,n=M.parent&&M.parent[n])if(n===clade)return true;
  return clade.indexOf(' ')<0&&g===clade;
}
// whether a predator is in a class: by its ancestors in the metaweb, a species the table lacks by its genus
function inClass(n,c){return within(n,c)||within(genus(n),c);}
// the order under class c that name n sits in, by the metaweb's parent and rank tables; with no order rank on the way, the group right below c
// (classes like Mammalia or Insecta have subclasses between them and their orders, which would give one group); a species the table lacks by its genus
function below(n,c){var o=null,up=null;for(var m=n,k=0;m&&k<40;k++,m=M.parent&&M.parent[m]){if(m===c)return o||up;if(M.rank&&M.rank[m]==='order')o=m;up=m;}return n&&n.indexOf(' ')>0?below(genus(n),c):null;}
function roles(o){return o.k==='by'?{o:o,pred:o.f?o.f[0]:null,prey:o.t[0]}:{o:o,pred:o.t[0],prey:o.f?o.f[0]:null};}
// the animal is unresolved when unnamed or named above species
function open(x,side){var n=x[side];return !n||n.indexOf(' ')<0;}
function p(pred,prey){var k=pred+'|'+prey;if(!PP.has(k))PP.set(k,p0(pred,prey));return PP.get(k);}
function p0(pred,prey){var b=0;M.pairs.forEach(function(q){if(cov(pred,q[0])&&cov(prey,q[1])&&q[2]>b)b=q[2];});return b;}
// photographed before: a feeding observation's field names the pair to species
function seen(pred,prey){return R.all.some(function(x){return x.pred&&x.prey&&hit(x.pred,pred)&&hit(x.prey,prey);});}
var PY=new Map(),PD=new Map();
// memoised: the evidence loop asks once per record, thousands of times
function preys(x){if(!PY.has(x))PY.set(x,M.pairs.filter(function(q){return cov(x,q[0]);}).sort(function(a,b){return b[2]-a[2];}));return PY.get(x);}
function preds(y){if(!PD.has(y))PD.set(y,M.pairs.filter(function(q){return cov(y,q[1]);}).sort(function(a,b){return b[2]-a[2];}));return PD.get(y);}
// the stand-in's p = 1 - 0.5^records as the records it counts
function words(p){return p<0.6?'one record':p<0.8?'two records':'three or more records';}
// The picker's groups follow the Life groups setting (map_groups.js): in iNaturalist mode Plantae holds the split ones.
function plants(G){var m=MapGroups({groups:Object.keys(G||{})});if(!m.gmap)return G;var o={};
  m.groups.forEach(function(g){o[g]=g==='Plantae'?'Plants':G[g];});return o;}
function init(metaweb,file,text){
  metaweb.groups=plants(metaweb.groups);M=metaweb;G=file.globi||{};PY.clear();PD.clear();var O=file.obs,T=(text&&text.obs)||[];R.all=O.map(roles);R.text=T.map(roles);names=common(M,O.concat(T));ids=idsOf(O.concat(T));tid=new Map();O.concat(T).forEach(function(o){tid.set(o.t[0],o.t[1]);if(o.f)tid.set(o.f[0],o.f[1]);});ALL=new Map();
  M.pairs.forEach(function(x){ALL.set(x[0],1);ALL.set(x[1],1);});Object.keys(M.parent||{}).forEach(function(n){ALL.set(n,1);ALL.set(M.parent[n],1);});
  O.concat(T).forEach(function(o){ALL.set(o.t[0],1);if(o.f)ALL.set(o.f[0],1);});
}
// GloBI's term for an observation field by its name ('eats', 'preys on', 'eaten by'), '' when GloBI does not read the field
function ro(fn){return G[fn]||'';}
// the fields the records came from, most used first, as [[name, observations]]
function fields(file){return Object.entries(file.n.fields||{});}
// the page's "How this is made" note
function how(file,text){return 'Pairs: '+M.source+'. '+M.rule+'. Photographed before: '+pl(file.n.obs,'observation')+(file.field||!Object.keys(G).length?' with the '+(file.field||'Eating or Eaten by')+' field':' of an animal with one of the '+Object.keys(G).length+' observation fields GloBI reads as feeding')+' (fetched '+file.fetched+'), '+file.n.named+' name a taxon in the field.'+
  (text?' Searched for food: '+pl(text.n,'observation')+' of a metaweb predator whose description or tags say eating, eats, ate, feeding, prey or caught, or are tagged predation, eating or feeding. Comments cannot be searched through the iNaturalist API, so they are not read.':file.field?'':' The description and tag search was not available.');}
// a radiogroup of links [value, text, full question] (to(value) the address of each, for a new tab or a copied link) in the box: arrows move and pick, one tab stop, ticked() marks the current value
function seg(box,items,pick,to){
  items.forEach(function(x,i){var b=el('a',null,x[1]);b.href='#';b.to=function(){return to(x[0]);};b.setAttribute('role','radio');b.dataset.q=x[0];b.setAttribute('aria-label',x[2]);b.title=x[2];
    b.onclick=function(e){if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;e.preventDefault();pick(x[0]);};b.onkeydown=function(e){if(e.key===' '){e.preventDefault();b.click();}var j=e.key==='ArrowRight'||e.key==='ArrowDown'?1:e.key==='ArrowLeft'||e.key==='ArrowUp'?-1:0;
      if(j){e.preventDefault();var k=i,n;do{k=(k+j+items.length)%items.length;n=box.children[k];}while(n.hidden);n.focus();n.click();}};box.append(b);});
}
function ticked(box,v){[].forEach.call(box.children,function(b){b.setAttribute('aria-checked',String(b.dataset.q===v));b.tabIndex=b.dataset.q===v?0:-1;});}
return {init:init,seg:seg,ticked:ticked,taxonId:taxonId,add:add,el:el,pl:pl,label:label,find:find,hit:hit,cov:cov,within:within,inClass:inClass,below:below,open:open,p:p,seen:seen,preys:preys,preds:preds,words:words,how:how,ro:ro,fields:fields,
  R:R,M:function(){return M;},all:function(){return ALL;}};
})();
