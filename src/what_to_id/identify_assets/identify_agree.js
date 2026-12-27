// Signed in: Agree with the record's taxon, and on a card that names a look-alike, ID it as that. The Identify link stays.
// signin draws the Batches tab's account line: who the IDs post as, and the unseen replies. Signing in and out is the header's (IN.account).
// IdentifyAgree(ctx), ctx {inat (IdentifyInat), taxa() the TAXA table, pair(i) the compare panel's pair for record i, track(name), study the page has the Batches tab}.
// Returns {acts(li,t,o) the row of Agree buttons under a card, signin()}.
var IdentifyAgree=(function(){
'use strict';
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
return function(ctx){
  var IN=ctx.inat,POSTED=new Map();  // observation:taxon -> Posting…/Posted this visit, so a card redrawn mid-post keeps its state
  function mark(k,s,off){if(off)POSTED.set(k,s);else POSTED.delete(k);
    document.querySelectorAll('.act[data-k="'+k+'"]').forEach(function(x){x.textContent=s||x.dataset.t;x.disabled=off;});}
  // any post or withdrawal on the page (a card, the panel, the Add ID box): its buttons and the study trace follow
  document.addEventListener('wtid-posted',function(e){var d=e.detail;mark(d.obs+':'+d.taxon,d.on?'Posted':'',d.on);
    if(d.on){IdentifyStudy.posted(d.obs,d.taxon,IN.user());ctx.track('post');}else IdentifyStudy.withdrawn(d.obs,d.taxon);});
  // how often the project takes an identified observation, and how often its observer's settings refuse
  // (a sweep's swept event is its own count: signed-out opens are receipt-out, whose IDs never reach the project)
  document.addEventListener('wtid-project',function(e){ctx.track(e.detail.swept?'swept':e.detail.on?'project-added':'project-refused');});
  document.addEventListener('wtid-receipt',function(){ctx.track(IN.user()?'receipt-in':'receipt-out');});
  function acts(li,t,o){
    var id=+li.dataset.id,pr=li.dataset.i&&ctx.pair(+li.dataset.i),row=el('div','acts'),TAXA=ctx.taxa();
    function act(text,taxon,label){
      var b=el('button','act',text),k=id+':'+taxon,u=IN.user();b.type='button';b.dataset.k=k;b.dataset.t=text;b.setAttribute('aria-label',label);
      if(POSTED.has(k)){b.textContent=POSTED.get(k);b.disabled=true;}
      else if(u&&(o.identifications||[]).some(function(x){return x.current&&x.user&&x.user.id===u.id&&x.taxon&&x.taxon.id===taxon;})){b.textContent='Your ID';b.disabled=true;}  // posted before this visit
      b.onclick=function(){mark(k,'Posting…',true);
        IN.identify(id,taxon).catch(function(e){mark(k,e&&e.message?'Not posted: '+e.message:'Not posted. Use Identify',false);signin();});};
      row.appendChild(b);
    }
    act('Agree',t.id,'Agree with '+t.name+' on iNaturalist');
    if(pr)act('ID as '+TAXA[pr[1]][0],TAXA[pr[1]][2],'Identify as '+TAXA[pr[1]][0]+' on iNaturalist');
    (li.querySelector('.det')||li).append(row);
  }
  var RT='';  // the unseen replies line, from identify_suggest.js
  document.addEventListener('wtid-replies',function(e){RT=e.detail;if(ctx.study)signin();});
  function signin(){
    var box=document.querySelector('#study .sin'),u=IN.user();if(!box)return;
    box.textContent='';if(!IN.on)return;
    box.append(el('span','muted',u?'IDs you add here are posted as '+u.login+' on iNaturalist.':'Sign in to add IDs from here.'));if(!u)return;
    // the replies are on iNaturalist's own dashboard: the Who panel that lists them is not on Batches
    var a=el('a',RT?'new':'',RT||'See replies to your IDs');a.href='https://www.inaturalist.org/home';IdentifyFlow.link(a);
    a.addEventListener('click',function(){document.dispatchEvent(new Event('wtid-replies-seen'));});box.append(' ',a);
  }
  return {acts:acts,signin:signin};
};
})();
