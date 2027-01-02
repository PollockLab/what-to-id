// Reference photos on the cards that name a look-alike: the label's and the look-alike's iNaturalist default photo side by
// side under the record's photo, so the call is made against examples rather than a name alone.
// IdentifyCompare(ctx), ctx {taxa (the TAXA table), place (META.place_id), tax (each record's taxa row), look(i), why(i) (level 3's runner-up
// [name, margin], or null), obs(id) (the observation, once fetched), more(),
// similar (the URL of the look-alikes file, look_alikes.py, or null)}. fill(lis) adds them to the cards just drawn, 30 taxa to a request. Each photo links to its taxon page
// on iNaturalist and names its photographer and licence on hover, as the licences ask. Needs map_user.js (inatGate).
// open(li) shows the side panel: the observation's photos large and zoomable on the left, on the right the species the card
// names and its look-alikes (the model's runner-up, the species people confuse it with on iNaturalist) each with a row of reference photos and a
// small range map (identify_refs.js), as in iNaturalist's Compare. Up and down pick the species, left and right step its photos
// (with Shift the record's), z zooms; j, k, Enter, c, s, u (undo) and Esc work through the cards without a tab.
// ctx.range() is the IdentifyRanges once loaded, else null; ctx.explain(i,lv) the data of "Why this card?" (identify_why.js). Strings: identify_compare_text.js. Needs identify_zoom.js, identify_refs.js.
var IdentifyCompare=(function(){
'use strict';
var AO=null,AHEAD=3,MAX=30,ROWS=4,MINI=104,NOTAX=65535,TAXON='https://www.inaturalist.org/taxa/',TXT=IdentifyText;  // ROWS: look-alikes from people (look_alikes.py's KEEP). AHEAD: cards whose references load while the user is in iNat
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function ic(d){return '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+d+'"/></svg>';}
function size(u,s){return String(u).replace(/\/(square|small|medium)\./,'/'+s+'.');}
return function(ctx){
  var T,row,photo=new Map(),full=new Map(),api=inatGate({gap:1000}),now=inatGate({gap:1000,say:function(t){var m=box&&box.querySelector('#cprefs>.cpwait');if(m)m.textContent=t;}}),box=null,cur=null,rid=null;
  function data(taxa,tax){T=taxa;ctx.tax=tax;row=new Map();T.forEach(function(t,r){row.set(t[0],r);});}  // the first lists' table, then the pool's
  data(ctx.taxa,ctx.tax);
  // [label taxa row, look-alike taxa row] for a card that names a look-alike in the taxa table, else null
  function pair(i){
    var l=ctx.look(i),a=ctx.tax[i],b=l==null?undefined:row.get(l);
    return a!==NOTAX&&a<T.length&&b!==undefined?[a,b]:null;
  }
  function fig(r,cap){
    var f=el('figure'),a=el('a'),img=el('img');
    a.href=TAXON+T[r][2];IdentifyFlow.link(a);
    img.loading='lazy';img.alt=cap+' '+T[r][0]+', reference photo';img.dataset.t=T[r][2];
    img.onerror=function(){img.removeAttribute('src');};
    a.append(img);f.append(a,el('figcaption',null,cap));f.title=T[r][0];show(img);
    return f;
  }
  // the photo once known: {url, by} with by iNaturalist's attribution line, or null for none
  function show(img){
    var p=photo.get(+img.dataset.t),f=img.closest('figure');if(p===undefined||img.src)return;
    if(p){img.src=p.url;if(p.by)f.title+='. Photo '+p.by;}else f.title+=' (no reference photo)';
  }
  // the taxa not yet known, 30 to a request; full keeps each whole record for the panel, whose own gate (q) skips the cards' queue
  // a taxon already asked for waits on that request, so a redraw does not queue it again; the panel (q) asks on its own
  var pend=new Map();
  function taxa(ids,q){
    var want=ids.filter(function(id,k){return !photo.has(id)&&(q||!pend.has(id))&&ids.indexOf(id)===k;});
    for(var k=0;k<want.length;k+=MAX){var part=want.slice(k,k+MAX),ask=(q||api)('taxa/'+part.join(',')+'?preferred_place_id='+ctx.place).then(function(j){
      (j.results||[]).forEach(function(t){var d=t.default_photo;full.set(t.id,t);
        photo.set(t.id,d&&d.square_url?{url:size(d.square_url,'small'),by:d.attribution||''}:null);});
      part.forEach(function(id){if(!photo.has(id))photo.set(id,null);});}).catch(function(){});  // after a failure they stay unknown, to be asked again
      part.forEach(function(id){pend.set(id,ask);});}
    return Promise.all(ids.map(function(id){return pend.get(id);})).then(function(){
      ids.forEach(function(id){pend.delete(id);});});
  }
  // the boxes go in at once, their size fixed, so the photos landing later do not move the card; the cards on screen ask first
  function fill(lis){
    var want=[],imgs=[],h=innerHeight;
    function off(li){var r=li.getBoundingClientRect();return r.bottom<0||r.top>h?1:0;}
    lis.slice().sort(function(a,b){return off(a)-off(b);}).forEach(function(li){var pr=pair(+li.dataset.i);if(!pr)return;
      var old=li.querySelector('.cmp'),b=el('div','cmp');
      b.append(fig(pr[0],TXT.role.label),fig(pr[1],li.dataset.lv==='3'?TXT.role.suggested:TXT.role.lookalike));  // level 3: the species to propose
      if(old)old.replaceWith(b);else (li.querySelector('.car')||li.querySelector('.title')).appendChild(b);
      imgs.push.apply(imgs,b.querySelectorAll('img'));
      pr.forEach(function(r){want.push(T[r][2]);});});
    return taxa(want).then(function(){imgs.forEach(show);});
  }

  // The panel. A card's species: the one it names (level 3's suggestion, a look-alike), else its label.
  function cards(){return [].slice.call(document.querySelectorAll('#grid .card,#sgrid .card'));}
  // a look-alike the taxa table lacks keeps its name, with no taxon id (0) for photos
  function named(li){
    if(!li.dataset.i)return null;
    var i=+li.dataset.i,l=ctx.look(i),pr=pair(i);
    return pr?T[pr[1]]:l!=null?[l,'',0]:ctx.tax[i]<T.length?T[ctx.tax[i]]:null;
  }
  // a batch record comes without the pool: the taxon iNaturalist gives it, in a taxa row's shape
  function held(li){var o=!li.dataset.i&&(ctx.obs(+li.dataset.id)||own.get(+li.dataset.id)),t=o&&o.taxon;return t?[t.name,t.preferred_common_name||'',t.id]:null;}
  function build(){
    box=el('div');box.id='cpanel';box.setAttribute('role','dialog');box.setAttribute('aria-labelledby','cphead');box.tabIndex=-1;box.hidden=true;
    box.innerHTML='<div class="cptop"><h2 id="cphead"></h2><span id="cpat" class="muted"></span>'+
      '<button id="cpsh"></button><button type="button" id="cpx" class="arrow" aria-label="Close (Esc)">'+ic('M6 6l12 12M18 6L6 18')+'</button></div>'+
      '<p id="cplive" aria-live="polite" style="position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)"></p>'+
      '<div id="cpmini"><button type="button" hidden><img alt=""><span><b></b><span class="muted">Back to the photo</span></span></button></div>'+
      '<div class="cpbody"><div class="cpl"><div id="cpobs"></div><button type="button" id="cprev" class="more" aria-keyshortcuts="r" title="Show the current ID (r)">Show the current ID</button><div id="cpdet"></div></div>'+
      '<div class="cpr"><div id="cpwhy"></div><details id="cpexp"><summary>Why this card?</summary><ul></ul></details><div id="cprefs"></div><details id="cpkeys"><summary>Keyboard shortcuts</summary><p class="muted"></p></details></div></div>'+
      '<div class="cpbar"><div id="cpid"></div><button type="button" id="cpk" class="arrow" aria-label="Previous card (k)" aria-keyshortcuts="k">'+ic('M15 6l-6 6 6 6')+'</button>'+
      '<button type="button" id="cpj" class="arrow" aria-label="Next card (j)" aria-keyshortcuts="j">'+ic('M9 6l6 6-6 6')+'</button>'+
      '<button type="button" id="cps" class="more" aria-keyshortcuts="s" title="Skip (s)">Skip</button>'+
      '<span id="cpc"></span><span id="cpt" class="muted" role="status"></span><button type="button" id="cpa" class="more" aria-keyshortcuts="a" hidden></button><button type="button" id="cpo" class="btn" aria-keyshortcuts="Enter" title="Identify on iNaturalist (Enter)">Identify (Enter)</button></div>';
    document.body.appendChild(box);
    WtidCarry.share(box.querySelector('#cpsh'),function(){return cur?['record='+cur.dataset.id]:[];});
    if(matchMedia('(pointer: coarse)').matches){box.querySelector('#cpo').textContent='Identify on iNaturalist';box.querySelector('#cpkeys').hidden=true;}  // no Enter key on touch
    else box.querySelector('#cpkeys p').append(TXT.keys,ctx.range?' ':'',ctx.range?el('span',null,TXT.dot):'');
    box.querySelector('#cprefs').addEventListener('click',function(e){var c=e.target.closest('.cpref');if(c)pick_(rows.indexOf(c));});
    var redraw=function(){if(box&&!box.hidden)RF.repaint();};  // the maps read the theme's colours when drawn
    matchMedia('(prefers-color-scheme:dark)').addEventListener('change',redraw);
    new MutationObserver(redraw).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
    box.addEventListener('scroll',mini,{passive:true});box.querySelector('#cpmini button').onclick=function(){box.scrollTop=0;};
    box.addEventListener('click',mini);  // a thumbnail changes the photo without a scroll
    var foot=box.querySelector('.cpbar'),fit=new ResizeObserver(function(){box.style.setProperty('--foot',foot.offsetHeight+8+'px');mini();});  // Tab stops clear of the foot, one to three rows
    fit.observe(box);fit.observe(foot);
    box.querySelector('#cpx').onclick=close;box.querySelector('#cprev').onclick=function(){reveal(cur);};
    box.querySelector('#cpk').onclick=function(){go(-1);};box.querySelector('#cpj').onclick=function(){go(1);};
    box.querySelector('#cps').onclick=function(){IdentifyFlow.mark(cur,'Skipped');go(1);var l=box.querySelector('#cplive');if(!box.hidden)l.textContent='Skipped. '+l.textContent;};
    box.querySelector('#cpo').onclick=function(){
      var a=cur.querySelector('a.btn'),t=rows[act]?[rows[act].name]:named(cur),m=box.querySelector('#cpt'),c=navigator.clipboard;if(!a)return;
      if(t&&c&&c.writeText&&!(document.documentElement.hasAttribute('data-blind')&&!cur.classList.contains('rev')))c.writeText(t[0]).then(function(){m.textContent='Copied '+t[0]+', paste in iNat';clearTimeout(m.t);
        m.t=setTimeout(function(){m.textContent='';},4000);},function(){});
      a.click();IdentifyFlow.mark(cur,'Opened');go(1);};
    box.addEventListener('keydown',function(e){
      var t=e.target,k=e.key;
      if(k==='Tab'){  // focus stays in the open panel: Tab and Shift+Tab cycle its controls
        var f=[].filter.call(box.querySelectorAll('a[href],button,summary,input:not([type=radio]),input[type=radio]:checked,textarea,select,[tabindex="0"]'),function(x){return x.offsetParent&&!x.disabled&&!x.matches('details:not([open]) :not(summary)');}),a=f.indexOf(t);  // a posted Agree and a closed fold's links take no focus
        e.preventDefault();if(!f.length)return;
        var n=f[e.shiftKey?(a<=0?f.length-1:a-1):(a+1)%f.length];n.focus({preventScroll:!!n.closest('#cpmini')});return;}  // the bar is in view already
      if(e.metaKey||e.ctrlKey||e.altKey||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))return;
      if(k==='Escape'&&document.querySelector('#rpop:not([hidden]),#cpseapop:not([hidden])'))return;  // any open popover over the panel closes first
      if(k==='u'){var u=IdentifyFlow.undo();if(u){e.preventDefault();e.stopPropagation();open(u);}return;}
      var d={ArrowUp:-1,ArrowDown:1}[k];
      if(d){e.preventDefault();pick_(Math.max(0,Math.min(rows.length-1,act+d)));return;}
      d={ArrowLeft:-1,ArrowRight:1}[k];
      if(d){e.preventDefault();if(e.shiftKey){ZM.step(d);mini();}else RF.step(rows[act],d);return;}
      if(k==='z'){e.preventDefault();ZM.toggle();return;}
      if(k==='/'){var q=box.querySelector('#cpid input');if(q){e.preventDefault();q.focus();}return;}
      var b={Escape:'#cpx',j:'#cpj',k:'#cpk',s:'#cps',a:'#cpa:not([hidden]):not([disabled])',c:'#cpc .copy',Enter:t.closest('button,a,summary')?null:'#cpo'}[k];
      if(k==='r')b='#cprev';
      b=b&&box.querySelector(b);if(!b||!b.getClientRects().length)return;  // hidden while the name is: no Agree by key either
      e.preventDefault();e.stopPropagation();b.click();
    });
  }
  // where the panel scrolls as one column: the record's photo and name stay on top of the look-alikes once the large photo has scrolled off
  function mini(){
    var b=box.querySelector('#cpmini button'),st=box.querySelector('.cpstage'),im=b.querySelector('img'),
      room=!!b.parentNode.offsetParent,on=!!st&&room&&st.getBoundingClientRect().bottom<box.getBoundingClientRect().top+MINI;
    if(on){var u=st.querySelector('img').src;if(im.src!==u)im.src=u;
      if(b.hidden)b.querySelector('b').replaceChildren(...box.querySelector('#cphead').cloneNode(true).childNodes);}
    else if(b===document.activeElement||!room&&!b.hidden&&document.activeElement===document.body)(st||box).focus({preventScroll:true});  // a bar the CSS hid has lost its focus already
    b.hidden=!on;
  }
  function go(d){
    var all=cards(),at=all.indexOf(cur);
    if(d>0&&at===all.length-1&&ctx.more){ctx.more();all=cards();}
    var n=all[at+d];if(n)open(n);else if(d>0){close();if(ctx.end)ctx.end();}
  }
  // the open card's record in the address (#record=<id>, what a shared link opens); in Explore the page holds the address
  // Opening the panel is a step in the history, so Back closes it. Closing it another way leaves that step, which the next opening takes over.
  function mark(id,step){if(parent!==window)return;
    var t=location.hash.slice(1).split('&').filter(function(x){return x&&x.indexOf('record=')!==0;});if(id)t.push('record='+id);
    var s=history.state;step=step&&!(s&&s.cp)&&!/(^#|&)record=/.test(location.hash);
    history[step?'pushState':'replaceState'](step?{cp:1}:s,'','#'+t.join('&'));}
  if(parent===window)addEventListener('popstate',function(){
    var m=/(?:^#|&)record=(\d+)/.exec(location.hash),li=m&&cards().filter(function(c){return c.dataset.id===m[1];})[0];
    if(!li)close();else if(shown()!==li)open(li);});
  var was=null;  // the card that opened the panel and the list's place then: the panel narrows the list beside it, which moves every card
  function close(){if(!box||box.hidden)return;RF.closePop();if(ctx.range&&ctx.range())ctx.range().close();box.hidden=true;mark(0);if(ctx.lend)ctx.lend(null);document.body.classList.remove('cpon');
    if(cur&&cur.isConnected){cur.focus({preventScroll:true});if(was&&was[0]===cur)scrollTo(0,was[1]);cur.scrollIntoView({block:'nearest'});}cur=null;}  // nearest: a card opened out of view (Forward) is still brought in
  // the name Copy and c take: the picked species, the card's own until its rows are in
  function take(n){var c=box.querySelector('#cpc');if(c.dataset.name===n)return;c.dataset.name=n;c.replaceChildren();if(n)c.append(IdentifyNarrow.copy(n));}
  // the range file comes with the records: a press asks for both, and the page opens this card again with its maps
  function askMaps(){document.dispatchEvent(new Event('wtid-pool'));RF.repaint();box.focus({preventScroll:true});box.querySelector('#cplive').textContent=TXT.rangeWait;}
  // the candidate on show: its row is ringed and its photos answer the arrow keys
  var rows=[],act=0,ZM=IdentifyZoom(TXT,size),sfile=null,smap=null,curMo=-1,
    RF=IdentifyRefs({T:TXT,size:size,link:IdentifyFlow.link,range:function(){return ctx.range?ctx.range():null;},maps:ctx.maps,askMaps:askMaps,
      taxRow:function(n){var r=row.get(n);return r===undefined?null:r;},
      season:function(tid){return smap&&smap[tid]||null;},obsMonth:function(){return curMo;}});
  function loadSeason(){
    var u=typeof ctx.season==='function'?ctx.season():ctx.season;
    if(smap||!u)return Promise.resolve(smap||{});
    return sfile||(sfile=fetchOnce(u).then(EmbeddingsLayout.gunzip).then(function(b){
      smap=JSON.parse(new TextDecoder().decode(b));if(box&&!box.hidden){RF.repaint();if(cur)explain(cur);}return smap;
    }).catch(function(){sfile=null;return {};}));
  }
  function monthOf(o){var d=o&&o.observed_on,m=d&&/^\d{4}-(\d\d)/.exec(d);return m?+m[1]-1:-1;}
  function cardMo(li){var id=+li.dataset.id,m=monthOf(ctx.obs(id)||own.get(id));return m>=0?m:li.dataset.i&&ctx.obsMonth?ctx.obsMonth(+li.dataset.i):-1;}
  function pick_(k,still){  // still: chosen by the page, so the panel stays at the photo
    if(k<0||k>=rows.length)return;
    act=k;rows.forEach(function(c,j){c.classList.toggle('on',j===k);if(j===k)c.setAttribute('aria-current','true');else c.removeAttribute('aria-current');});take(rows[k].name);
    if(!still)rows[k].scrollIntoView({block:'nearest'});
  }
  // the look-alikes file, {taxon id: [[id, observations with both names]]} or, from an older table, [ids], read once; empty without one, and asked again after a failure
  var file=null;
  function table(){return file||(file=ctx.similar?fetchOnce(ctx.similar).then(EmbeddingsLayout.gunzip).then(function(b){return JSON.parse(new TextDecoder().decode(b));})
    .catch(function(){file=null;return {};}):Promise.resolve({}));}
  // each species' closest look-alikes, [taxon, whole; observations with both names, if known]: from the file, else a request a species (in Canada, look_alikes.py's PLACE), then one for the details of them all, kept for a repeat unless
  // iNaturalist did not answer. Above genus (t[3]) it has no look-alikes to give, so only the details are asked.
  var sims=new Map();
  function similar(ts){
    ts=ts.filter(function(t,k){return t[2]&&!sims.has(t[2])&&ts.findIndex(function(x){return x[2]===t[2];})===k;});if(!ts.length)return;
    var bad=new Set(),all=Promise.all(ts.map(function(t){return t[3]?[]:table().then(function(m){return m[t[2]]?m[t[2]].slice(0,ROWS).map(function(x){x=[].concat(x);return [{id:x[0]},x[1]];}):now('identifications/similar_species?place_id=6712&taxon_id='+t[2]).then(function(j){
      return (j.results||[]).filter(function(x){return x.taxon;}).slice(0,ROWS).map(function(x){return [x.taxon,x.count];});},function(e){if(e instanceof TypeError)bad.add(t[2]);return [];});});}))
      .then(function(l){return taxa(ts.map(function(t){return t[2];}).concat(l.flat().map(function(x){return x[0].id;})),now).then(function(){return l;});});
    ts.forEach(function(t,k){sims.set(t[2],all.then(function(l){if(bad.has(t[2])||!photo.has(t[2])||l[k].some(function(x){return !photo.has(x[0].id);}))sims.delete(t[2]);
      return l[k].map(function(x){return [full.get(x[0].id)||x[0],x[1]];}).filter(function(x){return x[0].name;});}));});
  }
  // the card's species, with whether it is above genus, once the observation says so
  function species(li){
    var t=named(li)||held(li),o=ctx.obs(+li.dataset.id)||own.get(+li.dataset.id),x=o&&o.taxon;
    return t&&[t[0],t[1],t[2],!!x&&x.id===t[2]&&x.rank_level>20];
  }
  // the next cards' look-alikes, four species to a block (two when the very next card waits), asked once one of the
  // next two cards has none yet
  function ahead(li){
    var all=cards(),at=all.indexOf(li)+1,ts=all.slice(at,at+8).map(species),lack=function(t){return t&&t[2]&&!sims.has(t[2]);};
    if(ts.slice(0,2).some(lack))similar(ts.filter(function(t,k){return lack(t)&&ts.findIndex(function(x){return x&&x[2]===t[2];})===k;}).slice(0,lack(ts[0])?2:4));
    all.slice(at,at+AHEAD).forEach(function(n){var y=why(n);if(y)rival(y[0]);});
  }
  // a species whole by its name (the runner-up, or a suggestion the first cards' short table lacks): from the taxa table, else iNaturalist's taxon of that exact name, else the name alone
  var rivals=new Map();
  function rival(name){
    if(!rivals.has(name)){var r=row.get(name),id=r===undefined?0:T[r][2];
      rivals.set(name,(id?taxa([id],now).then(function(){return full.get(id);})
        :now('taxa?rank=species&per_page=1&q='+encodeURIComponent(name)).then(function(j){var x=(j.results||[])[0];
          if(x&&x.name===name){full.set(x.id,x);return x;}},function(){rivals.delete(name);}))
        .then(function(x){return x||{id:id,name:name};}));}
    return rivals.get(name);
  }
  function why(li){return li.dataset.lv==='3'&&ctx.why?ctx.why(+li.dataset.i):null;}
  function role(li){  // without a look-alike the species is the card's own label, whatever its level
    return !li.dataset.i||li.dataset.lv==='1'||ctx.look(+li.dataset.i)==null?TXT.role.label:li.dataset.lv==='3'?TXT.role.suggested:TXT.role.lookalike;}
  // iNaturalist did not answer: say that, never that there is nothing. Opening the card again asks again.
  function refused(){
    var m=el('p','muted',TXT.refused+' '),b=el('button','lnk',TXT.retry);b.type='button';b.onclick=function(){rows=[];open(cur,true);};
    m.append(b);box.querySelector('#cplive').textContent=TXT.refused;return m;
  }
  // same: the card on show, opened again (the records landed): its rows, pick and place stay until the new rows are in
  function refs(li,same){
    var t=species(li),as=role(li),r=box.querySelector('#cprefs'),id=li.dataset.id,y=why(li),i=+li.dataset.i,
      lab=as===TXT.role.lookalike&&ctx.tax[i]<T.length?T[ctx.tax[i]][0]:null,nx=y?[y[0],TXT.role.runnerup,[TXT.byModel]]:lab&&t&&lab!==t[0]?[lab,TXT.role.label,[]]:null;if(!same){r.replaceChildren();rows=[];}
    curMo=cardMo(li);if(li.dataset.i)loadSeason();
    if(!t){var o=ctx.obs(+id)||own.get(+id);if(o!==false)r.append(el('p',o===undefined?'muted cpwait':'muted',o===undefined?TXT.loading:TXT.noSpecies));return;}  // refused: #cpobs says so
    if(!same)r.append(el('p','muted cpwait',TXT.loading));
    (t[2]?Promise.resolve():rival(t[0]).then(function(x){if(x.id)t=[x.name,x.preferred_common_name||'',x.id,false];})).then(function(){
      if(!cur||cur.dataset.id!==id)return [];  // left while the name search was out: ask nothing more for it
      similar([t]);return Promise.all([sims.get(t[2])||[],nx&&rival(nx[0])]);}).then(function(d){if(!cur||cur.dataset.id!==id)return;
        var main=full.get(t[2])||{id:t[2],name:t[0],preferred_common_name:t[1]},rv=d[1],sim=d[0],list=[[main,as,as===TXT.role.label?[]:[TXT.byModel]]];
        if(rv)list.push([rv,nx[1],nx[2].concat(sim.filter(function(s){return s[0].name===rv.name;}).map(function(s){return TXT.byPeople(s[1]);}))]);
        sim.filter(function(s){return s[0].name!==main.name&&!(rv&&s[0].name===rv.name);}).forEach(function(s){list.push([s[0],TXT.role.similar,[TXT.byPeople(s[1])]]);});
        var on=rows[act]&&rows[act].name,top=box.scrollTop,had=r.contains(document.activeElement);r.replaceChildren();  // the order is the data's
        var primary={id:main.id,name:main.name};
        rows=list.map(function(x){return RF.row(x[0],x[1],i,x[2],primary);});r.append.apply(r,rows);rows.forEach(RF.paint);
        if((t[2]?!sims.has(t[2]):!rivals.has(t[0]))||rv&&!rv.id&&!rivals.has(rv.name)){  // not kept: iNaturalist refused part of it, so nothing here says a photo or a look-alike does not exist
          r.querySelectorAll('.cpnone').forEach(function(x){x.textContent='';});r.prepend(refused());
        }else if(list.length===1&&!rv&&t[2])r.append(el('p','muted',t[3]||main.rank_level>20?TXT.coarse:TXT.noSimilar));
        pick_(Math.max(0,list.findIndex(function(x){return x[0].name===on;})),true);if(had)box.focus({preventScroll:true});box.scrollTop=top;
        ahead(li);});
  }
  // the observation the cards' request has not brought (yet): asked on the panel's own queue, null once iNaturalist has none, false when it did not answer
  var own=new Map();
  function fetchObs(li){
    var id=+li.dataset.id;if(own.has(id))return;own.set(id,undefined);
    now('observations?id='+id).then(function(j){var o=(j.results||[])[0]||null;if(o&&o.place_guess)o.place_guess=AtlasSearchMeta.place(o.place_guess);own.set(id,o);},function(){own.set(id,false);})
      .then(function(){if(cur===li){obs(li);if(!li.dataset.i)refs(li);}});
  }
  // Add ID: any taxon, under the bar when signed in (/ focuses it).
  // Agree (a): the card's own Agree, mirrored while it posts; signed out, Sign in to agree. Hidden without the app or a taxon.
  function agree(li){
    var b=box.querySelector('#cpa'),IN=ctx.inat,dt=box.querySelector('#cpdet'),ab=IN&&IN.on&&IN.user()&&(li.querySelector('.acts .act')||dt.querySelector('.acts .act'));if(AO)AO.disconnect();
    var pk=box.querySelector('#cpid'),me=IN&&IN.on&&IN.user()?li.dataset.id:'';
    // keep a picker for the same observation: obs() re-runs this on every card change, mid-typing too
    if(pk.dataset.obs!==me){pk.dataset.obs=me;pk.replaceChildren();if(me)pk.append(IN.picker(+li.dataset.id));}
    b.hidden=!(IN&&IN.on&&(ab||!IN.user()));if(b.hidden)return;
    if(!ab){b.textContent='Sign in to agree';b.disabled=false;b.title='';b.onclick=IN.start;return;}
    // the card may redraw its buttons, and lends its detail (Agree row too) to #cpdet, so read its current Agree each time
    var now=function(){return li.querySelector('.acts .act')||dt.querySelector('.acts .act')||ab;},sync=function(){var x=now();
      b.textContent=x.textContent+(x.disabled||matchMedia('(pointer: coarse)').matches?'':' (a)');b.disabled=x.disabled;b.title=x.getAttribute('aria-label');};
    sync();b.onclick=function(){now().click();};AO=new MutationObserver(sync);[li,dt].forEach(function(n){AO.observe(n,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['disabled']});});
  }
  document.addEventListener('wtid-account',function(){if(cur)agree(cur);});  // a sign in that ends while the panel is open
  function obs(li){
    var id=+li.dataset.id,o=ctx.obs(id)||own.get(id),v=box.querySelector('#cpobs'),ps=o&&o.photos||[],w=el('a','cpwhen'),im=li.querySelector('.ph img'),had=v.dataset.id===li.dataset.id&&v.contains(document.activeElement),
      put=function(l){v.append(ZM.view(l));if(had)v.querySelector('.cpstage').focus({preventScroll:true});};  // the photo in use keeps the focus, on its own card alone
    v.dataset.id=li.dataset.id;if(had)box.focus({preventScroll:true});v.replaceChildren();if(cur===li)agree(li);
    if(!o&&own.get(id)===undefined)fetchObs(li);
    if(!o&&own.get(id)!==null&&im&&im.naturalWidth)put([{url:im.src}]);  // the card's own photo until the others are in
    if(!o&&own.get(id)===false){v.append(refused());return;}
    if(!ps.length){v.append(el('p','muted',o||own.get(id)===null?TXT.noObs:TXT.loadingObs));return;}
    w.href=li.querySelector('.when').href;w.textContent=(o.observed_on||TXT.dateUnknown)+' · '+(o.place_guess||TXT.placeUnknown);IdentifyFlow.link(w);
    var mo=cardMo(li);if(mo!==curMo){curMo=mo;if(smap){RF.repaint();if(cur===li)explain(li);}}
    // the photo search's nearest photos to this record, each under the name it holds now (as the map's card links)
    var m=el('a','cplike','More like this');m.href='search.html#id='+id;m.target='_blank';m.rel='noopener';
    var c=el('a','cplike','Confirmed look-alikes');c.href='search.html#id='+id+'&show=confirmed';c.target='_blank';c.rel='noopener';
    put(ps);v.append(w,m);if(IDENTIFY_CONFIG.bc)v.append(c);  // Canada's photo search has no confirmed photos
  }
  // "Why this card?": one <details> for every card, so it stays open (or shut) from card to card
  function explain(li){
    var ex=box.querySelector('#cpexp'),d=ctx.explain&&li.dataset.i&&ctx.explain(+li.dataset.i,+li.dataset.lv);
    if(d&&smap&&curMo>=0){
      var t=species(li),st=t&&t[2]&&IdentifyRefs.seasonStat(smap[t[2]],curMo);
      if(st&&st.odd)d=Object.assign({},d,{season:TXT.seasonWhy(curMo,st.pct,st.total)});
    }
    ex.hidden=!(d&&IdentifyWhy.fill(ex.lastChild,d));
  }
  // quiet: the pick came from another pane, so it is not told back
  // Name it first (html[data-blind]): a record's name shows once asked for, or once the person posted their own ID on it
  function reveal(li){if(!li)return;li.classList.add('rev');IdentifyAlt(li);if(li===cur&&box)box.classList.add('rev');}
  document.addEventListener('wtid-posted',function(e){if(e.detail.on)reveal(document.querySelector('li.card[data-id="'+e.detail.obs+'"]'));});
  function open(li,quiet){
    if(!box)build();RF.closePop();if(ctx.range&&ctx.range())ctx.range().close();if(own.get(+li.dataset.id)===false)own.delete(+li.dataset.id);
    var same=cur&&cur.dataset.id===li.dataset.id&&rows.length>0,top=same?box.scrollTop:0;
    cur=li;var all=cards(),t=named(li),nm=li.querySelector('.title i'),
      sug=t&&li.dataset.lv!=='1'&&!(nm&&nm.textContent===t[0]);  // a name other than the record's own
    var h=box.querySelector('#cphead');h.replaceChildren(nm?I18N.nm(nm.textContent):el('i',null,'Record'));
    if(sug)h.append(' → ',I18N.nm(t[0]),'?');
    box.querySelector('#cpat').textContent=(all.indexOf(li)+1)+' of '+all.length+' shown';
    box.querySelector('#cplive').textContent=(all.indexOf(li)+1)+' of '+all.length+', '+(nm?nm.textContent:'Record')+(sug?' to '+t[0]:'');
    if(!same)take(t?t[0]:'');
    var y=why(li),wy=box.querySelector('#cpwhy');wy.replaceChildren();if(y)wy.append(IdentifyNarrow.why(y[0],y[1]));
    curMo=cardMo(li);explain(li);
    box.classList.toggle('rev',li.classList.contains('rev'));if(document.documentElement.hasAttribute('data-blind')&&!li.classList.contains('rev'))box.querySelector('#cplive').textContent=(all.indexOf(li)+1)+' of '+all.length;
    agree(li);obs(li);refs(li,same);if(ctx.lend)ctx.lend(li,box.querySelector('#cpdet'));
    var shut=box.hidden;if(shut)was=matchMedia('(min-width:900px)').matches&&[li,scrollY];box.hidden=false;box.setAttribute('aria-modal',matchMedia('(max-width:899px)').matches);mark(li.dataset.id,shut);document.body.classList.add('cpon');li.scrollIntoView({block:'nearest'});  // the step is taken first: Back then finds the list where it was
    [].forEach.call(document.querySelectorAll('.card.cur'),function(x){x.classList.remove('cur');});li.classList.add('cur');rid=li.dataset.id;
    if(!box.contains(document.activeElement)||document.activeElement===box)box.focus({preventScroll:true});box.scrollTop=top;mini();  // a button in use keeps focus; #cplive names the card
    if(!quiet&&parent!==window)parent.postMessage({type:'wtid-record',id:+li.dataset.id},location.origin);  // j, k, Skip and Enter move the map's card too
  }
  // the address's card, else id (the one a framed sign in left from), opened over the first cards: the records take a phone half a minute. draw(id) makes a card not drawn yet.
  function reopen(id,draw){
    var m=/(?:^#|&)record=(\d+)(?:&|$)/.exec(location.hash);id=m?+m[1]:id;if(!id||shown())return;
    open(cards().filter(function(c){return +c.dataset.id===id;})[0]||draw(id));
  }
  // a record picked in another pane: its card here is ringed and scrolled to, and the open panel moves to it; one not drawn yet is ringed when it is
  function pick(id){
    var li=id!=null&&document.querySelector('#grid .card[data-id="'+id+'"],#sgrid .card[data-id="'+id+'"]');
    if(shown()){if(li&&li!==cur)open(li,true);return;}
    if(id==null||!li&&document.body.classList.contains('bt'))return;  // a batch only rings the cards it shows
    [].forEach.call(document.querySelectorAll('.card.cur'),function(x){x.classList.remove('cur');});rid=String(id);
    if(li){li.classList.add('cur');li.scrollIntoView({block:'nearest'});}
  }
  // cards drawn again (a level switch, records that arrived): the ringed record's new card keeps its ring
  function ring(lis){lis.forEach(function(li){if(li.dataset.id===rid)li.classList.add('cur');});}
  // the look-alikes have just loaded: the open panel's explanation names them; or the records failed, and the range maps are offered again
  function again(){if(!shown())return;explain(cur);if(!ctx.range||!ctx.range())RF.repaint();}
  function shown(){return box&&!box.hidden?cur:null;}
  // the cards' request brought the observation: the panel showing it fills in
  function landed(li){if(box&&!box.hidden&&cur===li){if(li.dataset.i)obs(li);else open(li,true);}}  // a batch record the pool lacks: its name landed too
  return {ref:rival,fill:fill,pair:pair,open:open,reopen:reopen,again:again,close:close,landed:landed,pick:pick,ring:ring,shown:shown,data:data};
};
})();
