// One candidate species in the compare panel: its name, a row of its iNaturalist reference photos to step through, an interactive
// range map (opens the enlarged #rpop popover with zoom and optional primary overlay), an interactive monthly seasonality chart
// (opens #cpseapop with all 12 months, per-month readout, and optional primary comparison curve), and its Wikipedia summary.
// IdentifyRefs(ctx), ctx {T (IdentifyText), size(url, name), link(a) (sends a link to the shared iNaturalist tab),
// range() the IdentifyRanges or null, maps() why it is null ('none', 'ask', 'wait' or 'fail'), askMaps() asks for it, season(tid), obsMonth(), taxRow(name)}.
var IdentifyRefs=(function(){
'use strict';
var TAXON='https://www.inaturalist.org/taxa/',MAXP=12,NS='http://www.w3.org/2000/svg',
  MONS=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function mk(tag,attrs,txt){var e=document.createElementNS(NS,tag);for(var p in attrs)e.setAttribute(p,attrs[p]);if(txt!=null)e.textContent=txt;return e;}
function svg(d){var s=mk('svg',{viewBox:'0 0 24 24','aria-hidden':'true'});s.appendChild(mk('path',{d:d}));return s;}
function expandIc(){
  var s=mk('svg',{viewBox:'0 0 24 24',width:'12',height:'12',fill:'none',stroke:'currentColor','stroke-width':'2.2','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'});
  s.appendChild(mk('path',{d:'M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7'}));
  var w=el('span','cpexp-ic');w.setAttribute('aria-hidden','true');w.appendChild(s);return w;
}
// the first sentence of iNaturalist's Wikipedia summary as text, at most 140 characters, and the whole summary; null without one. Many French
// summaries are only a page notice, a style sheet, or the name or infobox word above the text.
var SENT=/^(?:[^.!?]*\([Ss]yn\.)?.*?(?:[.!?](?=\s+[^a-zà-ÿ\s])|[.!?:]\s*$)/,NOTICE=/^(Cet article (est une ébauche|ne cite pas)|Cette page d.homonymie|Pour (les|l.) ?articles? homonymes?|Vous pouvez (partager|améliorer)|Si vous disposez|Ne doit pas être confondu)/;
function gist(html){
  if(!html)return null;
  var b=new DOMParser().parseFromString(html,'text/html').body,d,s;
  b.querySelectorAll('style,script').forEach(function(x){x.remove();});
  d=b.textContent.replace(/\.mw-parser-output[^{}]*\{[^{}]*\}/g,'').replace(/[ \t\n]+/g,' ').trim();
  while(NOTICE.test(d))d=d.slice((SENT.exec(d)||[d])[0].length).trim();
  s=(SENT.exec(d)||[d.length>140?d:''])[0];
  return s.split(/\s+/).length>3?[s.length>140?s.slice(0,139).replace(/\s+\S*$/,'')+'…':s,d]:null;
}
function seasonStat(counts,mo){
  if(!counts||counts.length!==12)return null;
  var total=0,most=1,peak=0,k;
  for(k=0;k<12;k++){total+=counts[k];if(counts[k]>most){most=counts[k];peak=k;}}
  if(total<10)return null;
  var pct=mo>=0?Math.round(100*counts[mo]/total):0;
  var win=mo>=0?counts[(mo+11)%12]+counts[mo]+counts[(mo+1)%12]:total;
  var winPct=mo>=0?Math.round(100*win/total):0;
  var odd=mo>=0&&total>=20&&pct<5&&(win/total)<0.15;
  return {total:total,most:most,peak:peak,peakPct:Math.round(100*counts[peak]/total),pct:pct,winPct:winPct,odd:odd};
}
var fn=function(ctx){
  var T=ctx.T,maps=[],slow=matchMedia('(prefers-reduced-motion: reduce)'),
    spop=null,SQ={btn:null,pin:false,t:0,tObj:null,counts:null,mo:-1,refName:null,refCounts:null,active:-1};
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
  function spopEl(){
    if(spop)return spop;
    spop=el('div','rpop spop');spop.id='cpseapop';spop.setAttribute('role','dialog');spop.hidden=true;
    spop.setAttribute('aria-label',T.seasonDialog);spop.tabIndex=-1;
    var top=el('div','spop-top'),title=el('div','spop-title'),x=el('button','rx');
    x.type='button';x.setAttribute('aria-label',T.seasonClose);
    x.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
    x.onclick=function(){closeSeasonPop(true);};
    top.append(title,x);
    var read=el('p','spop-read'),chart=el('div','spop-chart'),leg=el('ul','spop-leg'),foot=el('div','spop-foot'),
      sum=el('p','spop-sum'),lnk=el('a','spop-lnk',T.seasonAbout);
    lnk.href='terms.html#seasonality';lnk.target='_blank';lnk.rel='noopener';
    foot.append(sum,lnk);
    spop.append(top,read,chart,leg,foot);
    spop._title=title;spop._read=read;spop._chart=chart;spop._leg=leg;spop._sum=sum;
    spop.onmouseenter=function(){clearTimeout(SQ.t);};
    spop.onmouseleave=leaveSeasonPop;
    document.body.appendChild(spop);
    return spop;
  }
  function placeSeasonPop(){
    if(!spop||spop.hidden||!SQ.btn)return;
    if(innerWidth>=600||matchMedia('(hover:hover)').matches){
      var r=SQ.btn.getBoundingClientRect(),w=spop.offsetWidth,h=spop.offsetHeight;
      var left=r.left+w+8<=innerWidth?r.left:r.right-w>=8?r.right-w:Math.max(8,innerWidth-w-8);
      spop.style.left=Math.max(8,left)+'px';
      var top=r.bottom+h+12<=innerHeight?r.bottom+6:r.top-h-6>=8?r.top-h-6:Math.max(8,innerHeight-h-8);
      spop.style.top=top+'px';
    }else{spop.style.left=spop.style.top='';}
  }
  function renderSeasonPop(){
    if(!spop||!SQ.counts)return;
    var t=SQ.tObj,counts=SQ.counts,mo=SQ.mo,st=seasonStat(counts,mo);
    if(!st){closeSeasonPop(false);return;}
    var refSt=SQ.refCounts&&SQ.refName&&SQ.refName!==t.name?seasonStat(SQ.refCounts,-1):null;
    var total=st.total,peak=st.peak,maxShare=counts[peak]/total;
    if(refSt)maxShare=Math.max(maxShare,SQ.refCounts[refSt.peak]/refSt.total);
    var head=el('strong');head.append(I18N.nm(t.name,t.preferred_common_name));
    var sub=el('span','spop-sub muted',T.seasonTotal(total));
    spop._title.replaceChildren(head,sub);

    var H=80,W=336,CW=28,s=mk('svg',{viewBox:'0 -16 '+W+' 124',class:'spop-svg',role:'group','aria-label':T.seasonLabel(t.name,total,mo,st.pct)});
    // subtle horizontal reference lines at 50% and 100% of max scale
    [0,H/2].forEach(function(y){s.appendChild(mk('line',{x1:0,y1:y.toFixed(1),x2:W,y2:y.toFixed(1),class:'spop-grid'}));});
    var topLbl=refSt?Math.round(maxShare*100)+'%':st.most.toLocaleString(I18N.loc);
    s.appendChild(mk('text',{x:W-2,y:-3,class:'spop-ymax'},topLbl));
    var cols=[];
    function showMonth(m){
      SQ.active=m;
      var pct=Math.round(100*counts[m]/total);
      spop._read.textContent=T.seasonMonth(m,counts[m],pct,m===mo,m===peak);
      cols.forEach(function(g,idx){g.classList.toggle('act',idx===m);});
    }
    for(var k=0;k<12;k++){
      var share=counts[k]/total,bh=counts[k]?Math.max(2.5,(share/maxShare)*H):0,x=k*CW,pct=Math.round(100*share);
      var g=mk('g',{class:'spop-col'+(k===mo?' now':''),tabindex:'0',role:'button','aria-label':T.seasonMonth(k,counts[k],pct,k===mo,k===peak)});
      g.appendChild(mk('rect',{x:x+1,y:-12,width:CW-2,height:H+30,rx:3,class:'spop-hit'}));
      if(bh)g.appendChild(mk('rect',{x:x+5,y:(H-bh).toFixed(1),width:CW-10,height:bh.toFixed(1),rx:3,class:k===mo?'cpsea-bar now':'cpsea-bar'}));
      g.appendChild(mk('text',{x:x+CW/2,y:H+14,class:'spop-lbl'+(k===mo?' now':'')},MONS[k]));
      (function(idx){
        g.addEventListener('mouseenter',function(){showMonth(idx);});
        g.addEventListener('focus',function(){showMonth(idx);});
        g.addEventListener('click',function(ev){ev.stopPropagation();SQ.pin=true;showMonth(idx);});
        g.addEventListener('keydown',function(ev){
          var mv={ArrowLeft:-1,ArrowRight:1,Home:-99,End:99}[ev.key];
          if(mv==null)return;
          ev.preventDefault();ev.stopPropagation();
          var next=mv===-99?0:mv===99?11:(idx+mv+12)%12;
          cols[next].focus();showMonth(next);
        });
      })(k);
      s.appendChild(g);cols.push(g);
    }
    s.appendChild(mk('path',{d:'M0 '+(H+0.5)+'H'+W,class:'cpsea-ax'}));
    if(refSt){
      var pts=[];
      for(var j=0;j<12;j++){
        var rs=SQ.refCounts[j]/refSt.total,ry=H-(rs/maxShare)*H;
        pts.push((j*CW+CW/2).toFixed(1)+','+ry.toFixed(1));
      }
      s.appendChild(mk('polyline',{points:pts.join(' '),class:'spop-ref','aria-hidden':'true'}));
    }
    if(mo>=0&&mo<12){
      var cx=mo*CW+CW/2;
      s.appendChild(mk('line',{x1:cx,y1:-7,x2:cx,y2:H,class:'cpsea-pin'}));
      s.appendChild(mk('circle',{cx:cx,cy:-10,r:3.5,class:'cpsea-dot'}));
    }
    spop._chart.replaceChildren(s);
    spop._leg.textContent='';
    spop._leg.hidden=!refSt;
    if(refSt){
      var li1=el('li'),li2=el('li');
      li1.append(el('span','spop-sw spop-bar'),I18N.nm(t.name,t.preferred_common_name));
      li2.append(el('span','spop-sw spop-ref'),I18N.nm(SQ.refName),document.createTextNode(' ('+T.seasonShare+')'));
      spop._leg.append(li1,li2);
    }
    spop._sum.className=st.odd?'spop-sum odd':'spop-sum';
    spop._sum.textContent=T.seasonSummary(peak,st.peakPct,mo,st.winPct,st.odd);
    showMonth(mo>=0&&mo<12?mo:peak);
  }
  function openSeasonPop(btn,t,counts,mo,refName,refCounts,pinned,kb){
    if(!seasonStat(counts,mo))return;
    clearTimeout(SQ.t);
    document.dispatchEvent(new CustomEvent('wtid-pop-open',{detail:'cpseapop'}));
    if(SQ.btn&&SQ.btn!==btn)SQ.btn.setAttribute('aria-expanded','false');
    var p=spopEl();
    SQ={btn:btn,pin:pinned,t:0,tObj:t,counts:counts,mo:mo,refName:refName,refCounts:refCounts,active:mo>=0?mo:0};
    btn.setAttribute('aria-expanded','true');
    renderSeasonPop();
    p.hidden=false;
    placeSeasonPop();
    if(kb)p.focus();
  }
  function closeSeasonPop(refocus){
    if(!spop||spop.hidden)return;
    clearTimeout(SQ.t);spop.hidden=true;
    if(SQ.btn)SQ.btn.setAttribute('aria-expanded','false');
    if(refocus&&SQ.btn)SQ.btn.focus();
    SQ.btn=null;
  }
  function leaveSeasonPop(){
    clearTimeout(SQ.t);
    if(SQ.btn&&!SQ.pin)SQ.t=setTimeout(function(){closeSeasonPop(false);},220);
  }
  addEventListener('keydown',function(e){if(e.key==='Escape'&&spop&&!spop.hidden){e.stopPropagation();closeSeasonPop(true);}});
  addEventListener('pointerdown',function(e){
    if(spop&&!spop.hidden&&!spop.contains(e.target)&&!(SQ.btn&&SQ.btn.contains(e.target)))closeSeasonPop(false);});
  document.addEventListener('wtid-pop-open',function(e){if(e.detail!=='cpseapop')closeSeasonPop(false);});

  function drawSeason(box,t,counts,mo,primary){
    var st=seasonStat(counts,mo);if(!st){box.hidden=true;return;}
    var total=st.total,most=st.most,pct=st.pct,odd=st.odd,k;
    var s=mk('svg',{viewBox:'0 -10 120 44',class:'cpsea-svg',role:'img','aria-label':T.seasonLabel(t.name,total,mo,pct)});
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
    var btn=el('button','cpsea-btn');btn.type='button';
    btn.setAttribute('aria-haspopup','dialog');btn.setAttribute('aria-expanded',String(SQ.btn===btn&&spop&&!spop.hidden));
    btn.setAttribute('aria-controls','cpseapop');btn.title=T.seasonZoomHint;
    var frame=el('span','cpsea-frame');frame.append(s,expandIc());
    var cap=el('span',odd?'cpsea-cap odd':'cpsea-cap',T.seasonCap(mo,pct,total,odd));
    btn.append(frame,cap);
    var refCounts=function(){return primary&&primary.id&&primary.id!==t.id&&ctx.season?ctx.season(primary.id):null;};
    var refName=primary&&primary.name!==t.name?primary.name:null;
    btn.onclick=function(ev){
      ev.stopPropagation();
      if(SQ.btn===btn&&spop&&!spop.hidden&&(SQ.pin||ev.detail===0)){closeSeasonPop(ev.detail===0);return;}
      openSeasonPop(btn,t,counts,mo,refName,refCounts(),true,ev.detail===0);
    };
    btn.onmouseenter=function(){
      if(!matchMedia('(hover:hover)').matches)return;
      clearTimeout(SQ.t);if(SQ.btn===btn&&spop&&!spop.hidden)return;
      SQ.t=setTimeout(function(){openSeasonPop(btn,t,counts,mo,refName,refCounts(),false,false);},260);
    };
    btn.onmouseleave=leaveSeasonPop;
    box.hidden=false;box.replaceChildren(btn);
    if(SQ.btn&&SQ.tObj&&SQ.tObj.id===t.id&&!SQ.btn.isConnected){SQ.btn=btn;btn.setAttribute('aria-expanded',String(!!(spop&&!spop.hidden)));}
  }
  function row(t,role,i,from,primary){
    var c=el('section','cpref'),head=el('div','cphead'),h=el('h3'),tools=el('div','cptools'),body=el('div','cprow'),ph=strip(t,role),a,
      g=gist(t.wikipedia_summary),m=el('div','cpmap'),mbtn=el('button','cpmap-btn'),mframe=el('span','cpmap-frame'),
      cv=el('canvas'),mic=expandIc(),cap=el('span','cpmapcap'),sea=el('div','cpsea');
    mbtn.type='button';mbtn.disabled=true;mic.hidden=true;sea.hidden=true;
    mframe.append(cv,mic);mbtn.append(mframe,cap);
    h.append(el('span','muted',role+' '),I18N.nm(t.name,t.preferred_common_name));if(t.preferred_common_name&&I18N.names==='both')h.append(' ',el('span','muted',t.preferred_common_name));
    if(t.id){a=el('a',null,T.taxonPage);a.href=TAXON+t.id;ctx.link(a);a.setAttribute('aria-label',T.taxonPageOf(t.name));tools.append(IdentifyNarrow.copy(t.name),a);}
    if(ph[1])tools.prepend(el('span','muted cpn',T.photos(ph[1].childElementCount)));
    body.append(ph[0]);m.append(mbtn,sea);body.append(m);
    head.append(h,tools);c.append(head);from.forEach(function(s){c.append(el('p','cpsrc muted',s));});c.append(body);
    if(g){var w=el('p','cpsum muted',g[0]);w.title=g[1];c.append(w);}
    var mOpts=function(){return {compare:primary&&primary.name!==t.name?primary.name:null,taxRow:ctx.taxRow?ctx.taxRow(t.name):null};};
    mbtn.onclick=function(ev){
      ev.stopPropagation();
      var r=ctx.range();if(!r&&!mbtn.disabled)return ctx.askMaps();if(!r||!r.inspect||mbtn.disabled)return;
      r.inspect(mbtn,i,t.name,Object.assign(mOpts(),{kb:ev.detail===0}));
    };
    mbtn.onmouseenter=function(){
      var r=ctx.range();if(!r||!r.inspect||mbtn.disabled)return;
      r.inspect(mbtn,i,t.name,Object.assign(mOpts(),{hover:true}));
    };
    mbtn.onmouseleave=function(){
      var r=ctx.range();if(r&&r.inspect)r.inspect(mbtn,i,t.name,{leave:true});
    };
    c.name=t.name;c.step=function(d){if(ph[1])step(ph[1],d);};
    c.paint=function(){
      var r=ctx.range(),x=r&&r.mini(cv,i,t.name),why=!r&&ctx.maps?ctx.maps():'none';
      if(ph[0].edge)ph[0].edge();
      drawSeason(sea,t,ctx.season&&t.id?ctx.season(t.id):null,ctx.obsMonth?ctx.obsMonth():-1,primary);
      m.classList.toggle('none',!x&&sea.hidden);m.classList.toggle('ask',why==='ask');cv.hidden=!x;
      if(maps.indexOf(c)<0)maps.push(c);
      if(!x){
        mbtn.disabled=why!=='ask';mic.hidden=true;mbtn.removeAttribute('aria-haspopup');mbtn.removeAttribute('aria-controls');
        mbtn.removeAttribute('aria-expanded');mbtn.removeAttribute('title');
        cap.textContent={none:T.rangeNone,ask:T.rangeAsk,wait:T.rangeWait,fail:T.rangeFail}[why];return;
      }
      if(x.wait){mbtn.disabled=true;mic.hidden=true;cap.textContent='';x.wait.then(function(){if(c.isConnected)c.paint();},function(){});return;}
      mbtn.disabled=false;mic.hidden=false;
      mbtn.setAttribute('aria-haspopup','dialog');mbtn.setAttribute('aria-controls','rpop');
      if(!mbtn.hasAttribute('aria-expanded'))mbtn.setAttribute('aria-expanded','false');
      mbtn.title=T.rangeZoomHint;
      cv.setAttribute('role','img');cv.setAttribute('aria-label',T.rangeLabel(t.name,x.inside));
      cap.textContent=x.inside?T.rangeIn:T.rangeOut;
    };
    return c;
  }
  return {row:row,paint:function(c){c.paint();},step:function(c,d){if(c)c.step(d);},
    closePop:function(){closeSeasonPop(false);},
    repaint:function(){maps=maps.filter(function(c){return c.isConnected;});maps.forEach(function(c){c.paint();});if(spop&&!spop.hidden)renderSeasonPop();}};
};
fn.seasonStat=seasonStat;fn.gist=gist;
return fn;
})();
