// One candidate species in the compare panel: its name, a row of its iNaturalist reference photos to step through, a small BC
// range map with the record's point on it, and the first sentence of its Wikipedia summary.
// IdentifyRefs(ctx), ctx {T (IdentifyText), size(url, name), link(a) (sends a link to the shared iNaturalist tab),
// range() the IdentifyRanges or null}. row(t, role, i, from) is the section for taxon t (iNaturalist API v1, whole) in the role's
// words, for the record with index i, from the lines that say who linked it to the record; paint(sec) draws its map once it is on the page; step(sec, d) moves its photos by one;
// repaint() draws the maps again (the theme changed).
var IdentifyRefs=(function(){
'use strict';
var TAXON='https://www.inaturalist.org/taxa/',MAXP=12;
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function svg(d){var NS='http://www.w3.org/2000/svg',s=document.createElementNS(NS,'svg'),p=document.createElementNS(NS,'path');
  s.setAttribute('viewBox','0 0 24 24');s.setAttribute('aria-hidden','true');p.setAttribute('d',d);s.appendChild(p);return s;}
// the first sentence of iNaturalist's Wikipedia summary as text, at most 140 characters, and the whole summary; null without one
function gist(html){
  var d=html?(new DOMParser().parseFromString(html,'text/html').body.textContent||'').trim():'',s=(/^.*?[.!?](?=\s|$)/.exec(d)||[d])[0];
  return d?[s.length>140?s.slice(0,139).replace(/\s+\S*$/,'')+'…':s,d]:null;
}
function seasonStat(counts,mo){
  if(!counts||counts.length!==12)return null;
  var total=0,most=1,k;for(k=0;k<12;k++){total+=counts[k];if(counts[k]>most)most=counts[k];}
  if(total<10)return null;
  var pct=mo>=0?Math.round(100*counts[mo]/total):0;
  var win=mo>=0?counts[(mo+11)%12]+counts[mo]+counts[(mo+1)%12]:total;
  var odd=mo>=0&&total>=20&&pct<5&&(win/total)<0.15;
  return {total:total,most:most,pct:pct,odd:odd};
}
var fn=function(ctx){
  var T=ctx.T,maps=[],slow=matchMedia('(prefers-reduced-motion: reduce)');
  function strip(t,role){
    var ps=(t.taxon_photos||[]).map(function(x){return x.photo;}).filter(Boolean).slice(0,MAXP),w=el('div','cpphw'),s=el('div','cpph');
    if(!ps.length&&t.default_photo)ps=[t.default_photo];
    if(!ps.length)return [el('p','muted cpnone',T.noPhoto),null];
    s.tabIndex=0;s.setAttribute('role','group');s.setAttribute('aria-label',T.refGroup(t.name));
    ps.forEach(function(p){var img=el('img');img.loading='lazy';img.alt=T.refPhoto(role,t.name);
      img.src=ctx.size(p.url||p.square_url,'medium');img.title='Photo '+(p.attribution||'');s.appendChild(img);});
    var b=[['prv',T.prevPhotos,'M15 5l-7 7 7 7',-1],['nxt',T.nextPhotos,'M9 5l7 7-7 7',1]].map(function(x){
      var e=el('button','cpflip '+x[0]);e.type='button';e.setAttribute('aria-label',x[1]);e.tabIndex=-1;e.appendChild(svg(x[2]));
      e.onclick=function(ev){ev.stopPropagation();step(s,x[3]);};return e;});
    function edge(){b[0].hidden=s.scrollLeft<4;b[1].hidden=s.scrollLeft+s.clientWidth>=s.scrollWidth-4;}
    s.addEventListener('scroll',edge,{passive:true});setTimeout(edge,0);
    w.append(s,b[0],b[1]);w.edge=edge;
    return [w,s];
  }
  function step(s,d){
    var k=s.firstElementChild;if(!k)return;
    s.scrollBy({left:d*(k.offsetWidth+6),behavior:slow.matches?'auto':'smooth'});
  }
  function drawSeason(box,t,counts,mo){
    var st=seasonStat(counts,mo);if(!st){box.hidden=true;return;}
    var total=st.total,most=st.most,pct=st.pct,odd=st.odd,k;
    var NS='http://www.w3.org/2000/svg',s=document.createElementNS(NS,'svg');
    s.setAttribute('viewBox','0 -10 120 44');s.setAttribute('class','cpsea-svg');
    s.setAttribute('role','img');s.setAttribute('aria-label',T.seasonLabel(t.name,total,mo,pct));
    function mk(tag,attrs,txt){var e=document.createElementNS(NS,tag);for(var p in attrs)e.setAttribute(p,attrs[p]);if(txt!=null)e.textContent=txt;return e;}
    for(k=0;k<12;k++){
      if(!counts[k])continue;
      var h=Math.max(1.5,counts[k]/most*24);
      s.appendChild(mk('rect',{x:k*10+1,y:(24-h).toFixed(1),width:8,height:h.toFixed(1),rx:1,class:k===mo?'cpsea-bar now':'cpsea-bar'}));
    }
    s.appendChild(mk('path',{d:'M0 24.5H120',class:'cpsea-ax'}));
    if(mo>=0&&mo<12){
      var cx=mo*10+5;
      s.appendChild(mk('line',{x1:cx,y1:-3,x2:cx,y2:24,class:'cpsea-pin'}));
      s.appendChild(mk('circle',{cx:cx,cy:-5.5,r:3,class:'cpsea-dot'}));
    }
    [['J',5],['A',35],['J',65],['O',95]].forEach(function(q){s.appendChild(mk('text',{x:q[1],y:33,class:'cpsea-lbl'},q[0]));});
    var p=el('p',odd?'cpsea-cap odd':'cpsea-cap',T.seasonCap(mo,pct,total,odd));
    box.hidden=false;box.replaceChildren(s,p);
  }
  function row(t,role,i,from){
    var c=el('section','cpref'),head=el('div','cphead'),h=el('h3'),tools=el('div','cptools'),body=el('div','cprow'),ph=strip(t,role),a,
      g=gist(t.wikipedia_summary),m=el('div','cpmap'),cv=el('canvas'),cap=el('p','cpmapcap'),sea=el('div','cpsea');
    sea.hidden=true;
    h.append(el('span','muted',role+' '),I18N.nm(t.name,t.preferred_common_name));if(t.preferred_common_name&&I18N.names==='both')h.append(' ',el('span','muted',t.preferred_common_name));
    if(t.id){a=el('a',null,T.taxonPage);a.href=TAXON+t.id;ctx.link(a);a.setAttribute('aria-label',T.taxonPageOf(t.name));tools.append(IdentifyNarrow.copy(t.name),a);}
    if(ph[1])tools.prepend(el('span','muted cpn',T.photos(ph[1].childElementCount)));
    body.append(ph[0]);m.append(cv,cap,sea);body.append(m);
    head.append(h,tools);c.append(head);from.forEach(function(s){c.append(el('p','cpsrc muted',s));});c.append(body);
    if(g){var w=el('p','cpsum muted',g[0]);w.title=g[1];c.append(w);}
    c.step=function(d){if(ph[1])step(ph[1],d);};
    c.paint=function(){
      var r=ctx.range(),x=r&&r.mini(cv,i,t.name);
      if(ph[0].edge)ph[0].edge();
      drawSeason(sea,t,ctx.season&&t.id?ctx.season(t.id):null,ctx.obsMonth?ctx.obsMonth():-1);
      m.classList.toggle('none',!x&&sea.hidden);cv.hidden=!x;
      if(maps.indexOf(c)<0)maps.push(c);
      if(!x){cap.textContent=T.rangeNone;return;}
      if(x.wait){cap.textContent='';x.wait.then(function(){if(c.isConnected)c.paint();},function(){});return;}
      cv.setAttribute('role','img');cv.setAttribute('aria-label',T.rangeLabel(t.name,x.inside));
      cap.textContent=x.inside?T.rangeIn:T.rangeOut;
    };
    return c;
  }
  return {row:row,paint:function(c){c.paint();},step:function(c,d){if(c)c.step(d);},
    repaint:function(){maps=maps.filter(function(c){return c.isConnected;});maps.forEach(function(c){c.paint();});}};
};
fn.seasonStat=seasonStat;
return fn;
})();
