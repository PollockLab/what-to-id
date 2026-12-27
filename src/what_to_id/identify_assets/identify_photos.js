// The drawn cards' observations from iNaturalist: each card's photo, date and place (and a batch record's name) and, signed in, its Agree buttons.
// IdentifyPhotos(ctx), ctx {cache the observations by id (a Map the page shares), card (IdentifyCard), inat (IdentifyInat), acts(li,t,o) (IdentifyAgree),
// signal() the abort signal of the photos loading, cmp() the compare panel, looks() the look-alikes once read, bt() Batches shows, x() IdentifyUnconfirmed,
// swap(li), drop(i), recount() (the page's refill of a gone card), status(t,err)}. Returns {photos(lis,next), fill(li,o)}.
var IdentifyPhotos=(function(){
'use strict';
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
return function(ctx){
  var CACHE=ctx.cache,CARD=ctx.card;
  // Fills the photos of the cards just drawn (a record gone is refilled by the next one); a card whose photo is already on its way (a kept card) waits for that one.
  // When iNaturalist does not answer, the cards that never got their observation say so, offer a retry and are asked again on a timer. `next`: ids fetched in the same request, the next
  // records, so a card's refill is usually answered already.
  function photos(lis,next){
    var sig=ctx.signal(),asked=false;lis=lis.filter(function(li){return !(li.w&&!li.w.aborted);});if(!lis.length&&!(next&&next.length))return;lis.forEach(function(li){li.w=sig;});
    function land(){var fresh=[],dirty=0;lis.forEach(function(li){
      if(!li.isConnected)return;var id=+li.dataset.id,o=CACHE.get(id);if(!CACHE.has(id))return lost(li);
      var g=CARD.gone(li,o);if(!g)return fill(li,o);
      var nl=ctx.swap(li);if(nl===undefined){li.remove();if(g>1)ctx.drop(+li.dataset.i);return;}
      dirty=1;if(nl)fresh.push(nl);else li.remove();});
      if(dirty)ctx.recount();
      if(fresh.length){var nc=fresh.filter(function(li){return !CACHE.has(+li.dataset.id);}),cmp=ctx.cmp();
        if(nc.length)photos(nc);
        if(cmp&&ctx.looks()){cmp.fill(fresh);fresh.forEach(CARD.paint);}}
      if(!ctx.bt())CARD.keep(document.getElementById('grid'),CACHE);}
    AtlasSearchMeta.fetchObservations(lis.map(function(li){return +li.dataset.id;}).concat(next||[]),function(u){asked=true;return fetch(I18N.api(u),{signal:sig});},CACHE).then(function(){land();if(asked&&TRY)answered();else if(!document.querySelector('li.card .ph.bad'))tell('');},
      function(){if(!(sig&&sig.aborted)){land();later();}}).then(function(){lis.forEach(function(li){li.w=null;});});
  }
  // Others identify the same records meanwhile: the drawn cards are asked again when the tab is shown again or its window gets the focus back (iNaturalist open in a second window never hides the tab), at most once a minute and in one
  // request, and a record that left Needs ID since is refilled as on its first answer. ttl=-1: iNaturalist otherwise answers from a 5 minute cache.
  // "None yet" reads its species again at most every 5 minutes (up to 10 requests). No timer: an idle tab asks nothing. A failed ask changes nothing.
  var RC=Date.now(),RS=RC;
  function recheck(){
    if(document.hidden||Date.now()-RC<6e4)return;RC=Date.now();
    var lis=[].slice.call(document.querySelectorAll('li.card[data-id]')),now=new Map(),X=ctx.x();
    if(X&&Date.now()-RS>=3e5){RS=Date.now();X.refresh();}
    if(!lis.length)return;
    AtlasSearchMeta.fetchObservations(lis.map(function(li){return +li.dataset.id;}),function(u){return fetch(I18N.api(u+'&ttl=-1'));},now).then(function(){
      var out=lis.filter(function(li){var id=+li.dataset.id;return li.isConnected&&(!CACHE.has(id)||CARD.gone(li,now.get(id)));});  // gone, or answered for the first time
      now.forEach(function(o,id){CACHE.set(id,o);});
      if(out.length)photos(out);if(TRY)answered();
    },function(){});
  }
  document.addEventListener('visibilitychange',recheck);addEventListener('focus',recheck);
  // Requests refused during one wait share its retry. The wait doubles each time, up to five tries, and is random within that, so people sharing one address do not all ask again together.
  var TRY=0,TT=0,WAIT=0,SAID='';
  function tell(t){var s=I18N.raw(document.getElementById('status'));if(t?t!==s:SAID&&s===SAID)ctx.status(t,!!t);SAID=t;}  // an empty t clears only a message from here
  function later(){
    var bad=document.querySelector('li.card .ph.bad');  // cards that show their photo are asked again without a word
    if(!TT){
      if(TRY>4)return tell(bad?'Could not load the photos. iNaturalist is not answering, try again in a few minutes.':'');
      WAIT=Math.round((10<<TRY++)*(1+Math.random()));TT=setTimeout(missing,WAIT*1000);}
    tell(bad?'Could not load the photos. Trying again in '+WAIT+' s.':'');
  }
  function answered(){TRY=0;tell('');missing();}  // iNaturalist is back
  // every card without its observation or its photo, in one request
  function missing(){
    clearTimeout(TT);TT=0;var lis=[].slice.call(document.querySelectorAll('li.card[data-id]')).filter(function(li){return !CACHE.has(+li.dataset.id)||li.querySelector('.ph.bad');}),a=document.activeElement,c=a&&a.closest('.ph.bad');
    if(c)c.closest('li').focus({preventScroll:true});  // the Retry pressed goes away
    lis.forEach(function(li){var ph=li.querySelector('.ph');if(ph.classList.contains('bad')){ph.classList.remove('bad','in');ph.textContent='Loading photo';CARD.face(li);}});if(lis.length)photos(lis);else tell('');
  }
  // a card whose observation did not load: "Photo unavailable" and Retry, which asks again for all such cards
  function lost(li){
    var ph=li.querySelector('.ph'),b=el('button','lnk','Retry');if(ph.querySelector('img'))return;b.type='button';
    b.onclick=function(e){e.stopPropagation();tell('');missing();};
    ph.classList.add('bad');ph.replaceChildren(el('span',null,'Photo unavailable'),b);CARD.face(li);
  }
  // a card whose image URL failed to load: "Photo unavailable" and Retry without another API call
  function imgLost(li,ph,img,u){
    img.removeAttribute('src');
    var b=el('button','lnk','Retry');b.type='button';
    b.onclick=function(e){
      e.stopPropagation();
      if(document.activeElement===b)li.focus({preventScroll:true});
      loadImg(li,ph,u);
    };
    ph.classList.add('bad','in');ph.replaceChildren(img,el('span',null,'Photo unavailable'),b);CARD.face(li);
  }
  function loadImg(li,ph,u){
    ph.classList.remove('bad','in');ph.textContent='';
    var img=el('img');CARD.hi(img,li.e);
    img.onload=function(){ph.classList.add('in');};
    img.onerror=function(){if(ctx.bt()){img.removeAttribute('src');ph.classList.add('in');}else imgLost(li,ph,img,u);};
    img.src=u;ph.appendChild(img);IdentifyAlt(li);
  }
  // A card's photo, date and place (and a batch record's name) from its observation; a photo already shown stays.
  function fill(li,o){
    var ph=li.querySelector('.ph'),w=li.querySelector('.when'),t=o.taxon,u=CARD.med(o),img=ph.querySelector('img'),cmp=ctx.cmp();
    if(!li.dataset.i){var nm=el('div','name');nm.appendChild(el('i',null,t?t.name:'Unidentified'));
      li.querySelector('.title').replaceChildren(nm);if(t&&t.preferred_common_name&&I18N.names!=='latin')nm.after(el('div','com',t.preferred_common_name));}
    if(!img||img.getAttribute('src')!==u){
      if(u)loadImg(li,ph,u);else{ph.classList.remove('bad');ph.textContent='No photo on iNaturalist now';ph.classList.add('in');}}
    w.textContent=(o.observed_on||'Date unknown')+' · '+(o.place_guess||'Place unknown');w.title=w.textContent;CARD.face(li,o.place_guess||'');
    if(ctx.inat.user()&&t&&t.id&&!o.s&&!li.querySelector('.acts'))ctx.acts(li,t,o);
    if(cmp)cmp.landed(li);
  }
  return {photos:photos,fill:fill};
};
})();
