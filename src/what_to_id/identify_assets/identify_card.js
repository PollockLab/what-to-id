// Photo-first cards: the photo fills the card and flips through the observation and the reference photos the compare boxes
// hold (.cmp: the suggestion or look-alike, then the label), with the runner-up between them once asked for. Arrows, the
// arrow keys on a focused card, and a swipe flip it. Under it one line names the species the card proposes ("<i>X</i>?"),
// a muted one where the claim comes from and the place, and a tag on the photo the margin bucket. The rest of the card
// (copy, Top N%, gap, range, common name, +N more, Agree) stays in the card, hidden, and is lent to the compare panel
// while it shows that card. IdentifyCard(ctx), ctx {ref(name) a promise of the taxon (iNaturalist API v1), or of {name}}.
var IdentifyCard=(function(){
'use strict';
var NS='http://www.w3.org/2000/svg';
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function svg(d){var s=document.createElementNS(NS,'svg'),p=document.createElementNS(NS,'path');s.setAttribute('viewBox','0 0 24 24');
  s.setAttribute('aria-hidden','true');p.setAttribute('d',d);s.appendChild(p);return s;}
function txt(li,sel){var e=li.querySelector(sel);return e?I18N.raw(e):'';}  // the English the modules wrote, whatever the page language
return function(ctx){
  var lent=[];
  // the frames in order: the observation, the proposed species, the runner-up, the label
  function frames(car){
    var f=car.querySelectorAll('.cmp figure');
    return [car.querySelector('.ph'),f[1],car.querySelector('.run'),f[0]].filter(Boolean);
  }
  function show(car,k){
    var fs=frames(car),n=fs.length;k=(k+n)%n;car.dataset.at=k;
    fs.forEach(function(f,j){f.classList.toggle('on',j===k);});
    var r=fs[k];if(r&&r.classList.contains('run')&&!r.dataset.asked)runner(r);
    var d=car.querySelector('.dots');d.replaceChildren();
    for(var j=0;n>1&&j<n;j++)d.appendChild(el('span',j===k?'on':null));
    car.querySelector('.cap').textContent=k?(fs[k].querySelector('figcaption')||{}).textContent||'':'';
    [].forEach.call(car.querySelectorAll('.flip:not(.shr)'),function(b){b.hidden=n<2;});
  }
  function runner(f){
    f.dataset.asked=1;
    ctx.ref(f.dataset.name).then(function(t){var p=t&&t.default_photo,img=f.querySelector('img');
      if(p){img.src=String(p.medium_url||p.url||p.square_url).replace(/\/(square|small)\./,'/medium.');f.title=t.name+(p.attribution?'. Photo '+p.attribution:'');}
      else f.querySelector('figcaption').textContent='Runner-up: no reference photo';});
  }
  function flip(car,d){show(car,+car.dataset.at+d);}
  // the photo box: the observation's .ph inside, the arrows and dots over it
  function car(ph){
    var c=el('div','car'),tag=el('span','tag'),cap=el('span','cap'),dots=el('span','dots');
    c.dataset.at=0;tag.hidden=true;dots.setAttribute('aria-hidden','true');
    [['flip prv','Previous photo','M15 5l-7 7 7 7',-1],['flip nxt','Next photo','M9 5l7 7-7 7',1]].forEach(function(x){
      var b=el('button',x[0]);b.type='button';b.setAttribute('aria-label',x[1]);b.hidden=true;b.appendChild(svg(x[2]));
      b.onclick=function(e){e.stopPropagation();flip(c,x[3]);};c.appendChild(b);});
    // Share: the card's own address, #record=<id>, which opens its level with it first
    var sh=el('button','flip shr');
    WtidCarry.share(sh,function(){var li=c.closest('.card');return li?['record='+li.dataset.id]:[];});
    c.prepend(ph);c.append(tag,cap,dots,sh);
    var x0=null;  // a swipe flips, and its click does not open the panel
    c.addEventListener('pointerdown',function(e){x0=e.pointerType==='mouse'?null:e.clientX;});
    c.addEventListener('pointerup',function(e){if(x0==null)return;var dx=e.clientX-x0;x0=null;
      if(Math.abs(dx)>40){flip(c,dx<0?1:-1);c.dataset.swiped=1;setTimeout(function(){delete c.dataset.swiped;},50);}});
    c.addEventListener('click',function(e){if(c.dataset.swiped)e.stopPropagation();},true);
    return c;
  }
  // the card's lines and tag, from what its hidden title holds (call again when the title or the place changes)
  function face(li,place){
    var t=li.querySelector('.title'),c=li.querySelector('.car');if(!t||!c)return;
    var label=txt(t,'.name i'),look=txt(t,'.look i'),com=txt(t,'.com'),m=/(close call|fair margin|clear margin)$/.exec(txt(t,'.why')),
      run=t.querySelector('.why [data-la]'),old=t.querySelector('.face'),f=el('div','face'),hl=el('div','hl'),from=el('div','from');
    if(place!=null)li.dataset.place=place;place=li.dataset.place||'';
    hl.appendChild(look||label?I18N.nm(look||label):el('span',null,li.querySelector('.ph.bad')?'':'Loading…'));if(look)hl.append('?');
    from.append(look?'from ':'',look?I18N.nm(label):I18N.names==='common'?'':com,(look||com&&I18N.names!=='common')&&place?' · ':'',place);
    f.append(hl,from);if(old)old.replaceWith(f);else t.append(f);
    var tg=c.querySelector('.tag');tg.hidden=!m;tg.textContent=m?m[1].charAt(0).toUpperCase()+m[1].slice(1):'';
    var r=c.querySelector('.run');
    if(run&&(!r||r.dataset.name!==run.textContent)){
      var fg=el('figure','run'),img=el('img');img.alt='Runner-up '+run.textContent+', reference photo';img.onerror=function(){img.removeAttribute('src');};
      fg.dataset.name=run.textContent;fg.append(img,el('figcaption',null,'Runner-up'));if(r)r.replaceWith(fg);else c.appendChild(fg);}
    else if(!run&&r)r.remove();
    show(c,Math.min(+c.dataset.at,frames(c).length-1));
  }
  // the hidden detail goes to the panel's slot while the panel shows the card, and back after; null takes it back
  function lend(li,slot){
    lent.forEach(function(x){x[0].replaceWith(x[1]);});lent=[];
    if(!li||!slot)return;
    [].forEach.call(li.querySelectorAll('.title .com,.title .sugg,.det'),function(n){var m=document.createComment('');n.before(m);lent.push([m,n]);slot.appendChild(n);});
  }
  function keys(li){
    li.addEventListener('keydown',function(e){var d={ArrowLeft:-1,ArrowRight:1}[e.key],c=li.querySelector('.car');
      if(e.target===li&&d&&c&&frames(c).length>1){e.preventDefault();flip(c,d);}});
  }
  // A record that left Needs ID or iNaturalist since the pool was built: 1; on level 3, one with an ID at species (an ID there would not be the first, so not an improving one): 2.
  function gone(li,o){return !o||o.quality_grade!=='needs_id'?1:li.dataset.lv==='3'&&IdentifyNarrow.taken(o)?2:0;}
  function med(o){var p=o.photos&&o.photos[0];return p&&String(p.url).replace('/square.','/medium.');}
  // a late list's photos at hand before it replaces the cards on screen: the observations of ids into cache, the photos of the first n decoded; ms at most
  var AH={};  // the last ask: a redraw of the same cards shares it
  function ahead(ids,n,cache,ms){
    var k=ids.join();if(AH.k===k)return AH.p;AH.k=k;
    return AH.p=Promise.race([new Promise(function(ok){setTimeout(ok,ms);}),AtlasSearchMeta.fetchObservations(ids,function(u){return fetch(I18N.api(u));},cache).then(function(){
      return Promise.all(ids.slice(0,n).map(function(id){var o=cache.get(id),u=o&&med(o),img=new Image();if(u){img.src=u;return img.decode().catch(function(){});}}));})]).catch(function(){}).then(function(){if(AH.k===k)AH.k='';});
  }
  // iNaturalist's answer for the first cards, kept a day from the last visit so their photos paint before it answers again
  // (the fetch still checks each); entries marked s. The grid's first 24, then those kept before and fetched again, 48 at most.
  // A cold load starts from the build's snapshot of the default list's first cards (IDENTIFY_CONFIG.snap); what this browser kept, fresher, wins.
  var SK='wtid-identify-obs',KEPT=null;
  function kept(){if(!KEPT){KEPT={};(IDENTIFY_CONFIG.snap||[]).forEach(function(o){KEPT[o.id]=o;});try{var s=JSON.parse(localStorage.getItem(SK));if(s&&Date.now()-s.t<864e5)s.o.forEach(function(o){KEPT[o.id]=o;});}catch(e){}}return KEPT;}
  function keep(grid,cache){
    var o=[],ids=[].slice.call(grid.querySelectorAll('.card'),0,24).map(function(c){return +c.dataset.id;}).concat(Object.keys(kept()).map(Number));
    ids.forEach(function(id){var x=cache.get(id),t=x&&x.taxon;if(!x||x.quality_grade!=='needs_id'||o.length>=48||o.some(function(y){return y.id===id;}))return;
      o.push({s:1,id:id,quality_grade:x.quality_grade,observed_on:x.observed_on,place_guess:x.place_guess,photos:med(x)?[{url:x.photos[0].url}]:[],
        taxon:t&&{id:t.id,name:t.name,preferred_common_name:t.preferred_common_name,rank_level:t.rank_level},
        identifications:(x.identifications||[]).map(function(d){return {current:d.current,taxon:d.taxon&&{rank_level:d.taxon.rank_level}};})});});
    KEPT={};o.forEach(function(x){KEPT[x.id]=x;});try{localStorage.setItem(SK,JSON.stringify({t:Date.now(),o:o}));}catch(e){}
  }
  // the first row's photos load at once and first, the rest as they near the screen
  function hi(img,e){img.fetchPriority=e?'high':'auto';img.loading=e?'eager':'lazy';}
  function eager(li){li.e=1;var i=li.querySelector('.ph img');if(i)hi(i,1);}
  // resolves once the first row's photos are in or failed, or their fetch did (at once with no first row drawn), ms at most, 4 s while
  // iNaturalist has not answered: the bulk downloads wait for it
  function row(ms){var g=document.getElementById('grid'),t0=Date.now(),t,iv;return new Promise(function(ok){
    function done(){clearTimeout(t);clearInterval(iv);g.removeEventListener('load',f,true);g.removeEventListener('error',f,true);ok();}
    function f(){if([].every.call(g.querySelectorAll('.card'),function(li){var i=li.querySelector('.ph img');return !li.e||(i?i.complete:!li.w||Date.now()-t0>4e3);}))done();}
    t=setTimeout(done,ms);iv=setInterval(f,100);g.addEventListener('load',f,true);g.addEventListener('error',f,true);f();});}  // a fetch's end has no event: polled
  return {car:car,face:face,lend:lend,keys:keys,gone:gone,med:med,ahead:ahead,kept:kept,keep:keep,hi:hi,eager:eager,row:row,paint:function(li){var c=li.querySelector('.car');if(c)show(c,+c.dataset.at);}};
};
})();
