// Level 3 helpers: an improving ID there is the first at species, so a card carries its suggestion to iNaturalist
// (copy), says how high it ranks in its level (conf), what it beat and by how much (why) and whether a record already has
// a species ID (taken). Also the words under every card's photo (title) and between cards (more, mine).
var IdentifyNarrow=(function(){
'use strict';
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
// A button that copies the suggested name, its words saying whether it did.
function copy(name){
  var b=el('button','copy','Copy');b.type='button';b.setAttribute('aria-label','Copy '+name);b.setAttribute('aria-live','polite');
  b.onclick=function(){
    var c=navigator.clipboard,done=function(t){b.textContent=t;setTimeout(function(){b.textContent='Copy';},2000);};
    (c&&c.writeText?c.writeText(name):Promise.reject()).then(function(){done('Copied');},function(){done('Copy failed');});};
  return b;
}
// The confidence band of the record's place r (0 first) among n: 0 top 1%, 1 top 5%, 2 top 25%, 3 the rest.
function band(r,n){
  var p=(r+1)/n;
  return p<=0.01?0:p<=0.05?1:p<=0.25?2:3;
}
// "Best 1%" and so on from the record's place r (0 first) among n, else ''.
function conf(r,n){
  if(!n||r==null)return '';
  return ['Best 1%','Best 5%','Best 25%',''][band(r,n)];
}
// What a first list says of level 3's card i before the records are in (pool_first_narrow.py), null for any other card or once they are:
// L the page's look-alikes, whose lo holds the words; {conf, risky, why: [runner-up, margin] or null}
function first(L,i){
  var w=L&&L.lo.words&&L.lo.words[i];
  return w?{conf:['Best 1%','Best 5%'][w[0]],risky:!!w[1],why:w.length>2?[L.names[w[2]],w[3]]:null}:null;
}
// An observation (iNaturalist API v1) already at species or below, or with a current ID at species or below.
function taken(o){
  function sp(t){return !!(t&&t.rank_level&&t.rank_level<=10);}
  return sp(o.taxon)||(o.identifications||[]).some(function(d){return d.current!==false&&sp(d.taxon);});
}
// The one count line of level 3: cards drawn, the records behind the tab's count, the filters on (empty tags drop out).
function line(cards,records,tags,per){
  var nf=new Intl.NumberFormat(I18N.loc),t=tags.filter(Boolean);
  return nf.format(cards)+' cards to ID ('+nf.format(records)+' records'+(t.length?', '+t.join(', '):'')+'; '+per+' per suggested species)';
}
// Why the suggestion: the runner-up species in the clade and, in words, the margin over it (thousandths of cosine, 255 none).
function why(name,m){
  var d=el('div','why'),w=m===255?'':m<10?', close call':m<40?', fair margin':', clear margin';
  d.append('vs ',I18N.nm(name),w);
  d.title='Second best: '+name+(m===255?'':'. Margin '+(m/1000).toFixed(3)+' cosine; under 0.010 a close call, under 0.040 fair, else clear');
  return d;
}
// Species runs: rows (best first) regrouped by key(i), each group where its best card stood; sizes per key.
function runs(rows,key){
  var at=new Map(),out=[];
  rows.forEach(function(i){var k=key(i),g=at.get(k);if(!g){g=[];at.set(k,g);out.push(g);}g.push(i);});
  var flat=[].concat.apply([],out);flat.size=new Map(out.map(function(g){return [key(g[0]),g.length];}));return flat;
}
// A run's header: the species, its card count and up to three of its reference photos (ref(name) gives the taxon).
function head(name,n,ref){
  var li=el('li','sep run'),p=el('span','rp');
  li.append(I18N.nm(name),' · '+n+(n===1?' card':' cards'),p);
  ref(name).then(function(t){var ps=t&&t.taxon_photos?t.taxon_photos.map(function(x){return x.photo;}):t&&t.default_photo?[t.default_photo]:[];
    ps.slice(0,3).forEach(function(x){var im=el('img');im.alt='';im.loading='lazy';im.src=String(x.url||x.square_url).replace('/square.','/small.');p.append(im);});});
  return li;
}
// Under a card's photo: its label t ([name, common name]), and for a close call, a might-be-mislabelled record or a record above species what it looks like (lk).
// tags: level 3's copy button and what follows it, absent on other cards; y: its runner-up, [name, margin]
function title(t,lk,lv,tags,y){
  var box=el('div','title'),nm=el('div','name'),l=el('div','look'),g;
  nm.appendChild(el('i',null,t?t[0]:'Unidentified'));box.appendChild(nm);
  if(t&&t[1])box.appendChild(el('div','com',t[1]));
  if(lk&&(lv===2||lv===3||lv===5)){l.append(lv===3?'Looks most like ':'Looks more like ',el('i',null,lk));box.appendChild(l);}
  if(tags){g=el('div','sugg');g.append.apply(g,[copy(lk)].concat(tags.filter(Boolean)));if(y)box.appendChild(why(y[0],y[1]));box.appendChild(g);}
  return box;
}
function risky(){var e=el('span','maybe','possibly at risk');e.title='A close match for this record is listed at risk';return e;}
// "+N more <name>" on the first card of a cut species: go() picks that species, all its records
function more(name,n,go){
  var c=new Intl.NumberFormat(I18N.loc).format(n),b=el('button','sp','+'+c+' more '+name);
  b.type='button';b.onclick=go;return b;
}
// Where the user's genera end in the list, under My taxa first: after n cards, or before the first when none are theirs; top: the line that opens them.
function mine(n,top){
  var c=new Intl.NumberFormat(I18N.loc).format(n)+(n===1?' card':' cards');
  return el('li',top?'sep top':'sep',top?'Your genera first · '+c:n?'End of your genera · '+c:'None of your genera here. The rest follow.');
}
return {copy:copy,band:band,conf:conf,first:first,taken:taken,line:line,why:why,runs:runs,head:head,title:title,risky:risky,more:more,mine:mine};
})();
