// The Identify page: every pool record at its level (pool-levels.bin, format in pool_levels.py) as a grid
// of cards under one tab per level. The selection is the map's: MapFilter's keep and rest over the pool shards, the group chips' verdict,
// the area and the lasso's ids (SpaceMask). Up to PER_SPECIES cards per species, best first, are drawn at view time;
// their photos come from iNaturalist 200 ids to a request as the cards are drawn, a batch at a time as the list scrolls.
// With the study (CFG.study, the URL of the one file every viewer fetches) a Batches tab comes first and is the default: it draws the study's batches (identify_study.js)
// as the same cards and never reads the pool (CFG.map off: Batches only), and a viewer signed in with iNaturalist (identify_inat.js) can post an ID from a card; the sign in line links to the replies to their IDs and says how many are unseen (identify_suggest.js).
(function(){
'use strict';
var CFG=IDENTIFY_CONFIG,L=EmbeddingsLayout,Meta=AtlasSearchMeta,PER_SPECIES=3,LIMIT=12,STEPS=16,NO_LOOK=65535,IO=null,T=0,TK=0,AB=null,D=IdentifyDecode;
var MAP=new URL(CFG.mapUrl,location.href).href,nf=I18N.nf,OBS='https://www.inaturalist.ca/observations/';
// embedded only in the split page (same origin); framed by another site, as openbiodiversity.ca does, Identify stands alone
var SPLIT=parent!==window&&(function(){try{return parent.location.origin===location.origin;}catch(e){return false;}})();
// one record opens its own page at the ID form; iNat's Identify grid would need a click on the tile first
function one(id){return OBS+id+'#comment-id-tabs';}
var CARD=IdentifyCard({ref:function(n){return CMP?CMP.ref(n):Promise.resolve(null);}}),TAB=[],SUBK=[],NK=1,KIND=null,SUB=null,KF=0,KC=[],UF=null,UON=false,MINE=[],CMP=null,BT=false,ST=null,SK='',IN=IdentifyInat(CFG.oauth);
// CFG.merge: the kinds (levels) a tab shows, in order; SUBK a kind's place in its tab
Object.keys(CFG.merge).forEach(function(t){CFG.merge[t].forEach(function(k,j){TAB[k]=+t;SUBK[k]=j;});NK=Math.max(NK,CFG.merge[t].length);});
var SP=null,META=null,SYNC=null,MORE=new Map(),TAXA=null,P=null,BYID=null,LEVEL=null,Q=null,LOOKS=null,LKS=false,WHY=null,WHYF=null,RK=null,PC=null,FT=null,N3=0,GP=null,R=null,MF=null,TF=null,PEND=null,WANT=null,RING=null,OX=null,PIDS=null,REC=-1,S={},KEEPIDS=null,SUBIDS=null,AREA='',VIEW='',ADM=null,ADMF=null,PROV=-1,MPROV='',SEL=null,view=[],shown=0,drawn=0,SW=0,LV=0,FROM=0,CACHE=new Map(),KEPT=[],PT=0,GO=false,FIRST=null,SHOWN,STAY=false,X=null,WW=null,BAR=null;
var RKF=function(){},LKF=RKF,PCF=RKF,RKW=true;  // fetch rank (level 3 only) / look-alikes (levels 2, 3, 5, Batches, Compare) once; level 3's count waits for the percentiles (the rank when the map lists none) under Best x%
// a card's Agree row and the Batches account line (identify_agree.js), its observation (identify_photos.js), the batch links (identify_batch.js)
var AG=IdentifyAgree({inat:IN,taxa:function(){return TAXA;},pair:function(i){return CMP&&CMP.pair(i);},track:track,study:CFG.study}),signin=AG.signin,
  PH=IdentifyPhotos({cache:CACHE,card:CARD,inat:IN,acts:AG.acts,signal:function(){return AB&&AB.signal;},cmp:function(){return CMP;},looks:function(){return LOOKS;},bt:function(){return BT;},x:function(){return X;},swap:swap,drop:drop,recount:recount,status:status}),photos=PH.photos,fill=PH.fill,
  NAV=IdentifyBatch({rows:function(){return view[LV]||[];},lv:function(){return LV;},id:function(i){return P.id[i];},per:PER_SPECIES,run:RUN,one:one,turn:turn,
    line3:function(t){return IdentifyNarrow.line(t,S.total[3],[GP&&RK&&GP.cut(S.all3),GP&&GP.gaplabel(),R&&R.label(3)],RUN()?'all':'up to '+PER_SPECIES);}});
function $(id){return document.getElementById(id);}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function status(t,err){var s=$('status');s.textContent=t;s.classList.toggle('err',!!err);$('serr').textContent=err?t:'';}  // Batches has no count line to show an error in
// A GoatCounter event when the page has its script (page_identify --goatcounter); never a login or record id.
function track(name){var g=window.goatcounter;if(g&&g.count&&!/[?&]code=/.test(location.search))try{g.count({path:'identify/'+name,title:name,event:true});}catch(e){}}
function get(url){return fetchOnce(url).then(L.gunzip,function(e){
  throw new Error('Could not load '+String(url).split('/').pop().split('?')[0]+' ('+e.message+')');});}

// The records the selection keeps, 1 each in SEL: MapFilter.keep for the taxa, the group chips' verdict, MapFilter.rest
// for the dates, months, show only and accuracy, then the area, the map's viewport, the lasso's ids and the User filter.
// kept(st) is that for the selection st: the search bar counts with one group or date filter left out.
function kept(st){
  var n=P.n,i,out=MF.keep(TF,MF.groupSet(st,TF),P.tax,P.grp,n,new Uint8Array(n));
  var ok=CH.groupPass(st.groups,META.groups,!!TF.inc);
  if(ok.indexOf(false)>=0)for(i=0;i<n;i++)if(!ok[P.grp[i]])out[i]=0;
  MF.rest(st,P.obs,P.up,P.flags,n,out);OX.rest(st,out,PIDS);
  var I=SpaceMask.areaIndex(AREA),V=SpaceMask.areaIndex(VIEW),m=[I&&SpaceMask.area(I,P),V&&SpaceMask.area(V,P),KEEPIDS&&SpaceMask.ids(KEEPIDS,P),SUBIDS&&SpaceMask.ids(SUBIDS,P)];
  m.forEach(function(v){if(v)for(var j=0;j<n;j++)out[j]&=v[j];});if(ADM&&PROV>=0)for(i=0;i<n;i++)if(ADM[i]!==PROV)out[i]=0;  // Where's province
  if(UF.active())for(i=0;i<n;i++)if(out[i]&&UF.drop(i))out[i]=0;
  return out;
}
function select(){UF.sync(P);SEL=kept(S);}
// kept(st) at the chosen level, as the bar's counts and histograms show it
function atLevel(st){var m=kept(st);for(var i=0;i<P.n;i++)if(m[i]&&LV!==6&&(LV?LEVEL[i]!==LV:!LEVEL[i]))m[i]=0;return m;}
// Per level the kept records best first: each kind of the tab in CFG.merge's
// order, then the quantized score (a bucket each), newest (highest id) first within a bucket; then at most PER_SPECIES of any one
// taxon, none cut when the level holds one taxon only. The kind control (KF) keeps one kind of its tab; KC counts the kinds. MORE: for the first card of a cut taxon, how many records it left out.
// With the range file (R), a level's records also pass its outside-its-range chip.
// Each level's slice is then ordered by GP.sort: the weighted prioritizers (confidence, blitz gap, at risk, invasive, outside range), then the finer
// confidence order or the base order (newest first by default). The filters (GP.pass) drop level 3 records outside the Best x% and cells outside the survey days range.
// What the per-species cap counts: the record's label, but on level 3 the suggested species (the label is a coarse rank there).
function ck(i,lv){var v=lv===3&&LOOKS?LOOKS.lo[i]|LOOKS.hi[i]<<8:NO_LOOK;return v===NO_LOOK?P.tax[i]:v;}
function RUN(){return /(^|&)run=1(&|$)/.test(location.hash.slice(1));}
// Under My taxa first the user's genera lead each level, each kind in turn, then the rest; MINE: how many cards they are, -1 without the mode.
function build(){
  var n=P.n,W=2*NK*STEPS,c=new Uint32Array(6*W+1),key=new Uint16Array(n),rk=UF.ranked(),i,k,lv,l,v,u=0,ts=0,run=RUN(),kf0=KF,out=[],total=[],kc=new Uint32Array(16),sel=SEL,lev=LEVEL,kd=KIND,lk=LOOKS,
    wm=WW&&WW.need()?new Int8Array(65536+TAXA.length+1).fill(-1):null;  // wm: At risk / Invasive's verdict per look-alike code (65536 + the taxon without one), asked once a build
  function wok(i){var v=lk?lk.lo[i]|lk.hi[i]<<8:NO_LOOK;if(v===NO_LOOK)v=65536+Math.min(P.tax[i],TAXA.length);if(wm[v]<0)wm[v]=WW.pass(i)?1:0;return wm[v]>0;}
  MINE=[];MORE.clear();if(R)R.prep();
  // a record is kept when every filter holds; u counts the level 3 records only the Best x% leaves out, and the filters apart from it still ask of them
  for(i=0;i<n;i++){
    if(!sel[i])continue;ts++;
    if(!(l=lev[i])||R&&!R.pass(i,l)||X&&!X.pass(i)||GP&&!GP.pass(i))continue;
    if(wm&&!wok(i))continue;
    if(kd[i]===3&&GP&&GP.past(i)){u++;continue;}
    key[i]=l*W+(rk&&UF.mine(i)?NK*STEPS:0)+(NK-1-SUB[i])*STEPS;c[key[i]+1]++;kc[kd[i]]++;
  }
  KC=[];kc.forEach(function(x,k){if(x)KC[k]=x;});
  for(k=1;k<c.length;k++)c[k]+=c[k-1];
  var at=c.slice(),order=new Int32Array(c[c.length-1]);
  for(k=0;k<n;k++){i=BYID[k];if(key[i])order[at[key[i]]++]=i;}  // key[i] is 0 unless the first loop kept the record
  // A level is sorted and cut when first read (the shown one at the end of build), so a build pays for one level, not five; the counts are known from the filter pass.
  function rows_(lv){
    var tot=new Uint32Array(65536*NK),taken=new Uint32Array(65536*NK),rows=[],a=c[lv*W],b=c[(lv+1)*W],nd=[],cut,t,i,k,kf=kf0&&TAB[kf0]===lv?kf0:0;
    if(GP)GP.sort(order.subarray(a,b),lv,key);  // the best last, as the cut reads from the end
    // the cut is per kind, so a merged tab lists each kind's level list in turn, as pool_levels writes them
    for(k=a;k<b;k++){i=order[k];if(kf&&KIND[i]!==kf){order[k]=-1;continue;}
      if(!tot[SUB[i]*65536+ck(i,lv)]++)nd[SUB[i]]=(nd[SUB[i]]||0)+1;}
    for(k=b-1;k>=a;k--){i=order[k];if(i<0)continue;t=SUB[i]*65536+ck(i,lv);cut=nd[SUB[i]]===1||lv===3&&run?Infinity:PER_SPECIES;
      if(taken[t]<cut){rows.push(i);if(!taken[t]++&&tot[t]>cut&&!(lv===3&&LOOKS))MORE.set(i,tot[t]-cut);}}
    if(GP&&!(lv===3&&run&&LOOKS))GP.mix(rows,key);  // runs group the cards themselves
    // the #record= card leads its level, even past the per-species cut
    if(REC>=0&&LEVEL[REC]===lv&&key[REC]&&rows[0]!==REC){k=rows.indexOf(REC);if(k>0)rows.splice(k,1);rows.unshift(REC);}
    if(lv===3&&run&&LOOKS)rows=IdentifyNarrow.runs(rows,looksOf);
    for(k=0;rk&&k<rows.length&&UF.mine(rows[k]);k++);MINE[lv]=rk?k:-1;
    return rows;
  }
  for(lv=1;lv<=5;lv++){total[lv]=c[(lv+1)*W]-c[lv*W];(function(lv){Object.defineProperty(out,lv,{configurable:true,enumerable:true,get:function(){
    var r=rows_(lv);Object.defineProperty(out,lv,{value:r,writable:true,configurable:true,enumerable:true});return r;}});})(lv);}
  // All needing ID (6): every kept record, level or not, in the base order (newest first); its list only while it shows
  out[6]=[];total[6]=ts;if(LV===6)for(k=n-1;k>=0;k--)if(SEL[i=BYID[k]]&&(CFG.bc||!wm||wok(i)))out[6].push(i);  // At risk / Introduced reach this list on the national page only: BC's keeps its order for a given hash
  if(LV===6&&!CFG.bc){if(wm)total[6]=out[6].length;out[6]=IdentifyList.spread(out[6],P.lonlat);}  // the tab's count follows the toggles, as the level tabs' do
  if(LV===6&&REC>=0&&(k=out[6].indexOf(REC))>0)out[6].unshift(out[6].splice(k,1)[0]);  // the #record= card leads here too
  view=out;S.total=total;S.all3=total[3]+u;if(LV>0&&LV<6)out[LV];  // the shown level now
}
// the look-alike's index in LOOKS.names, -1 for none: a cheaper key than its name
function lookCode(i){var v=LOOKS?LOOKS.lo[i]|LOOKS.hi[i]<<8:NO_LOOK;return v===NO_LOOK?-1:v;}
function looksOf(i){var v=LOOKS?LOOKS.lo[i]|LOOKS.hi[i]<<8:NO_LOOK;return v===NO_LOOK?null:LOOKS.names[v];}
// level 3's runner-up: [name, margin in thousandths, 255 none], or null; its place is in its suggestion's list
function whyOf(i){
  var v=WHY&&LOOKS?LOOKS.lo[i]|LOOKS.hi[i]<<8:NO_LOOK,c=WHY?WHY.lo[i]:255,r=v===NO_LOOK||c===255?null:WHY.runners[v];
  return r&&r[c]!=null?[WHY.names[r[c]],WHY.hi[i]===255?255:WHY.hi[i]*5]:null;
}
// Under a card's photo: its label, and for a close call, a might-be-mislabelled record or a record above species what it looks like.
function title(i,lv){
  var t=P.tax[i]<TAXA.length&&TAXA[P.tax[i]],box=el('div','title'),nm=el('div','name'),lk=looksOf(i),l=el('div','look');
  nm.appendChild(el('i',null,t?t[0]:'Unidentified'));
  box.appendChild(nm);
  if(t&&t[1])box.appendChild(el('div','com',t[1]));
  if(lv===3&&lk)l.append('Looks most like ',el('i',null,lk));
  if(lv===3&&lk&&!BT){var g=el('div','sugg'),cf=RK&&IdentifyNarrow.conf(RK[i],N3);g.appendChild(IdentifyNarrow.copy(lk));if(cf)g.appendChild(GP?GP.confBadge(i,cf):el('span','conf',cf));var gp=GP&&GP.badge(i);if(gp)g.appendChild(gp);if(LKS&&WW.maybe(i,t&&t[2]))g.appendChild(el('span','maybe','possibly at risk')).title='A close match for this record is listed at risk';}
  else if((lv===2||lv===5)&&lk)l.append('Looks more like ',el('i',null,lk));
  if(l.firstChild)box.appendChild(l);
  if(g){var y=whyOf(i);if(y)box.appendChild(IdentifyNarrow.why(y[0],y[1]));box.appendChild(g);}
  return box;
}
// A card tells the map which record it is on (hover and focus) and which was picked (click); links are left alone.
function tell(type,id){if(SPLIT)parent.postMessage({type:type,id:id},location.origin);}
// "+N more <name>" on the first card of a cut species: picks that species in the shared selection, all its records.
function more_(i){
  var t=TAXA[P.tax[i]],nm=t[1]||t[0],b=el('button','sp','+'+nf.format(MORE.get(i))+' more '+nm);
  b.type='button';b.setAttribute('aria-label','Show '+nf.format(MORE.get(i))+' more records of '+nm);
  b.onclick=function(){pick([{id:t[2],not:false}]);};
  return b;
}
function pick(picks){
  if(MF){S.picks=picks;TF=TX.filter(TAXA,picks);}
  else PEND=[sel(),picks.length?'taxa='+TX.write(picks):''].filter(Boolean).join('&');  // taken once the records load
  if(!SPLIT)IdentifyList.keep('taxa',TX.write(picks));  // embedded, the split page holds the address
  again();SYNC.send();
}
// i<0: a batch record the pool does not hold, its name filled in with its photo; old: the card drawn for it before, kept with its photo
function card(i,lv,id,old){
  id=i<0?id:P.id[i];
  var li=old||el('li','card'),det=el('div','det'),w=el('a','when','Date and place…'),a=el('a','btn','Identify'),o=CACHE.get(id)||!BT&&CARD.kept()[id];
  li.dataset.id=id;li.tabIndex=0;
  w.href=OBS+id;IdentifyFlow.link(w);
  a.href=one(id);a.setAttribute('aria-label','Identify this record on iNaturalist');
  var ac=old&&old.querySelector('.acts');  // its Agree buttons too, so a redraw keeps them and their state
  li.replaceChildren(old?old.querySelector('.car'):CARD.car(el('div','ph','Loading photo')),i<0?el('div','title'):title(i,lv),w);
  if(i>=0){li.dataset.i=i;li.dataset.lv=lv;}
  if(i>=0&&!BT){
    if(KIND&&CFG.merge[lv]&&!KF)li.insertBefore(el('div','kind',kindName(KIND[i])),w);
    if(UF&&UF.ranked()&&UF.mine(i))li.insertBefore(el('div','badge','Your genus'),w);
    if(MORE.has(i))det.appendChild(more_(i));
  }
  a.addEventListener('click',function(){track(BT?'study-card':'card-'+(KIND?KIND[i]:lv));});
  if(i>=0&&lv===3&&!BT)IdentifyFlow.identify(a,li);else IdentifyFlow.link(a);
  var row=R&&i>=0&&R.links(a,i,lv);li.append(a,det);if(row)det.prepend(row);if(ac)det.append(ac);  // the range words go with the detail
  li.onmouseenter=li.onfocus=function(){tell('wtid-focus',id);};
  // a click, Enter or Space opens the compare panel beside the list
  li.onclick=function(e){if(!e.target.closest('a,button')){if(CMP)CMP.open(li);else{WANT=id;tell('wtid-record',id);}}};
  li.onkeydown=function(e){if(e.target===li&&(e.key==='Enter'||e.key===' ')){e.preventDefault();if(CMP)CMP.open(li);else{WANT=id;tell('wtid-record',id);}}};
  IdentifyFlow.seen(li);CARD.face(li);if(!old)CARD.keys(li);
  if(!CARD.gone(li,o))fill(li,o);  // fetched already: no wait, no flash
  return li;
}
// Whether iNaturalist has answered for record i (drawn as level lv) and it is gone.
function left(i,lv){var id=P.id[i];return CACHE.has(id)&&CARD.gone({dataset:{lv:String(lv)}},CACHE.get(id));}
// A card of the grid whose record is gone is refilled in place with the next record not drawn yet (one of the same look-alike where the list is grouped),
// so the cards after it keep their places. With none left, the last card takes its place and the last slot goes. Returns the new card, null when the card
// went without one, undefined when this is not a grid card of a plain list (a batch's, or under "Your genera"). The record leaves the list as drop() does;
// the caller counts again.
function swap(li){
  var rows=view[LV],k=Array.isArray(rows)&&!BT&&li.parentNode===$('grid')&&!(MINE[LV]>=0)&&li.dataset.i?rows.indexOf(+li.dataset.i):-1;
  if(k<0||k>=drawn||drawn>rows.length)return;  // not a card of this list
  SW=1;
  var lk=rows.size&&looksOf(rows[k]),on=li.contains(document.activeElement);rows.splice(k,1);if(rows.n)rows.n--;drawn--;
  while(drawn<rows.length&&(!rows.size||looksOf(rows[drawn])===lk)){
    var i=rows[drawn],lv=LV===6&&LEVEL?LEVEL[i]:LV===6?0:LV;
    if(left(i,lv)){rows.splice(drawn,1);if(rows.n)rows.n--;continue;}
    var nl=card(i,lv);nl.e=li.e;drawn++;li.replaceWith(nl);if(on)nl.focus({preventScroll:true});return nl;
  }
  var end=[].filter.call($('grid').children,function(c){return c.classList.contains('card');}).pop();
  if(end&&end!==li&&k<drawn&&(!rows.size||looksOf(rows[drawn-1])===lk)){
    rows.splice(k,0,rows.splice(drawn-1,1)[0]);li.replaceWith(end);if(on)end.focus({preventScroll:true});}
  return null;
}
// build() for a list that stays on screen (the files that land late): the cards drawn stay first, even one the new list dropped, so drawn stays the head of the list and Show more draws no card twice.
function rebuild(){
  var o=view[LV],g=!FROM?[].map.call($('grid').querySelectorAll('.card'),function(c){return +c.dataset.i;}):[];build();var r=view[LV];
  if(!Array.isArray(o)||g.some(function(i){return o.indexOf(i)<0||o.indexOf(i)>=g.length;}))g=[];  // only cards that head the list as drawn (refills may reorder them): a grid left over from another list is not kept
  if(g.length&&Array.isArray(r)&&!r.size&&!(MINE[LV]>=0)){
    var s=new Set(g),t=g.concat(r.filter(function(i){return !s.has(i);}));for(var k=0;k<t.length;k++)r[k]=t[k];}
}
// a removed card leaves the list, so the caption, Show more and the batches count only cards that can show
function drop(i){var r=view[LV],k=r&&Array.isArray(r)?r.indexOf(i):-1;if(k<0)return;r.splice(k,1);if(r.n)r.n--;if(k<drawn)drawn--;if(k<FROM)FROM--;recount();}
function recount(){var r=view[LV],b=$('more');b.hidden=r.length<=drawn;b.textContent='Show more ('+nf.format(r.length-drawn)+' left)';NAV.redo();
  if(FROM&&FROM>=r.length)turn();}  // the shown batch emptied: the last one left takes the grid
document.addEventListener('wtid-account',function(){signin();SK='';paint();document.dispatchEvent(new Event('wtid-person'));});  // signed out, or a token that expired
IN.account(document.getElementById('acct'));
// The Batches tab's cards: the batch newest first, each a pool card when the pool holds it; drawn again only when
// the batch or what a card can show (the pool, the look-alikes, the ranges, the sign in) changed.
function find(id){var lo=0,hi=P.n-1,m,v;while(lo<=hi){m=(lo+hi)>>1;v=P.id[BYID[m]];if(v===id)return BYID[m];if(v<id)lo=m+1;else hi=m-1;}return -1;}
function drawIds(ids){
  if(BT&&WANT&&ids.indexOf(WANT)<0)ids=[WANT].concat(ids);  // a shared record no batch here holds: its card joins them
  var k=ids.join()+[!!BYID,!!LOOKS,!!R,!!IN.user()].join();if(k===SK)return;SK=k;
  if(AB)AB.abort();AB=new AbortController();
  var ol=$('sgrid'),lis=IdentifyLinks.order(ids).map(function(id){var i=BYID?find(id):-1;return i>=0?card(i,LEVEL[i]):card(-1,0,id);});
  ol.replaceChildren.apply(ol,lis);
  if(CMP)CMP.ring(lis);
  if(lis.length){photos(lis);if(CMP&&LOOKS){CMP.fill(lis);lis.forEach(CARD.paint);}}
  var wl=BT&&WANT&&ol.querySelector('.card[data-id="'+WANT+'"]');if(wl){WANT=null;CMP.open(wl);}
}
function mode(b){BT=b;document.body.classList.toggle('bt',b);if(!b)SK='';}  // leaving aborts the batch's photos
// Where the user's genera end in the list, under My taxa first: after n cards, or before the first when none are theirs.
// MINE counts cards (after the per-species cut), so both lines say cards.
function sep(n,top){var c=nf.format(n)+(n===1?' card':' cards');
  return el('li',top?'sep top':'sep',top?'Your genera first · '+c:n?'End of your genera · '+c:'None of your genera here. The rest follow.');}
// The next LIMIT cards of the chosen level; the button is the scroll sentinel and stays as the fallback.
function more(){
  var rows=view[LV]||[],ol=$('grid'),to=Math.min(rows.length,shown),lis=[],b=$('more'),nc=drawn>FROM?0:getComputedStyle(ol).gridTemplateColumns.split(' ').length;
  if(!drawn&&MINE[LV]>0)ol.appendChild(sep(MINE[LV],1));
  var skipped=0;
  for(var j=drawn;j<to;j++){
    if(!KEPT[j]&&!(MINE[LV]>=0)&&left(rows[j],LV===6&&LEVEL?LEVEL[rows[j]]:LV===6?0:LV)){rows.splice(j,1);if(rows.n)rows.n--;to=Math.min(rows.length,shown);j--;skipped=1;continue;}  // answered gone: never drawn
    if(j===MINE[LV])ol.appendChild(sep(j));
    if(rows.size&&CMP&&looksOf(rows[j])!==(j>FROM?looksOf(rows[j-1]):null))ol.appendChild(IdentifyNarrow.head(looksOf(rows[j]),rows.size.get(looksOf(rows[j])),CMP.ref));var li=card(rows[j],LV===6&&LEVEL?LEVEL[rows[j]]:LV===6?0:LV,0,KEPT[j]);if(j-FROM<nc)CARD.eager(li);if(!KEPT[j])ol.appendChild(li);lis.push(li);}
  drawn=to;KEPT=[];if(CMP)CMP.ring(lis);
  b.hidden=rows.length<=to;b.textContent='Show more ('+nf.format(rows.length-to)+' left)';if(skipped)recount();
  if(lis.length){photos(lis,rows.slice(to,to+Math.min(24,lis.length)).map(function(r){return P.id[r];}));if(CMP&&LOOKS){CMP.fill(lis);lis.forEach(CARD.paint);}}
  if(IO&&!b.hidden){IO.unobserve(b);IO.observe(b);}  // observe again: a tall pane may still show it
}
// the grid from the chosen batch's first card
function turn(){
  FROM=NAV.at();
  if(AB)AB.abort();AB=new AbortController();  // the photos still loading for cards that go
  $('grid').textContent='';drawn=FROM;shown=FROM+LIMIT;KEPT=[];more();
}
function study(){return SP=SP||fetch(CFG.study).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();}).then(function(d){
  return ST=IdentifyStudy.tab({data:d,size:CFG.deal,draw:drawIds,count:function(){},active:function(){return BT;},track:function(n){track('study-'+n);}});});}
// Draws the chosen level from its first card; STAY (the records replacing the first list) keeps the cards drawn and the scroll.
function paint(){
  if(BAR)BAR.update();
  [].forEach.call($('tabs').children,function(t){var on=BT?!t.dataset.lv:+t.dataset.lv===LV;t.setAttribute('aria-selected',on);t.tabIndex=on?0:-1;});
  if(BT){$('grid').removeAttribute('aria-busy');LKF();study().then(function(t){if(BT)t.show();},function(e){status('Could not load the batches: '+e.message,1);});return;}
  var x=CFG.levels.filter(function(l){return l[0]===LV;})[0];
  $('desc').textContent=x[2];kinds();$('panel').setAttribute('aria-labelledby','tab'+LV);
  var y=scrollY,cs=[].slice.call($('grid').children),rows=view[LV]||[],k=0,m=0,t=++PT;shown=STAY?Math.max(LIMIT,drawn-FROM):LIMIT;FROM=0;
  // the cards that lead the new list as they led the drawn one keep their nodes and photos (more() draws them again); the rest go, the last after the redraw (never an empty grid)
  if(!(MINE[LV]>=0)&&!rows.size)while(k<cs.length&&k<rows.length&&k<shown&&cs[k].dataset.i&&+cs[k].dataset.id===P.id[rows[k]])k++;
  cs.forEach(function(c,j){if(c.getBoundingClientRect().top<innerHeight)m=j+1;});  // late (STAY), a card on screen with its photo waits for the new one's (not the #record= card's list)
  if(STAY&&!GO&&REC<0&&k<m&&cs.slice(k,m).some(function(c){return c.querySelector('.ph img');})){STAY=false;CARD.ahead(rows.slice(0,shown).map(function(r){return P.id[r];}),m,CACHE,4000).then(function(){if(t===PT){GO=STAY=true;paint();}});return;}
  if(!k){if(AB)AB.abort();AB=new AbortController();}GO=false;  // the photos still loading for cards that go
  var old=cs.slice(k),last=old.pop();old.forEach(function(c){c.remove();});KEPT=cs.slice(0,k);drawn=SW=0;
  var kf=KF&&TAB[KF]===LV;  // the controls count the chosen kind, as the cards show it
  if(R&&LV<6)R.draw(kf?KF:LV,SEL,kf?KIND:LEVEL);
  if(X&&LV<6)X.draw(kf?KF:LV,SEL,kf?KIND:LEVEL);
  if(GP)GP.draw(LV);
  document.body.classList.toggle('l3',LV===3);  // shell.css holds level 3's late second lines
  if(LV===6)$('sortb').hidden=$('rg').hidden=true;  // its order is the base order, its filters the bar's
  IdentifyFlow.draw(LV);
  empty();
  more();if(LEVEL||$('grid').firstChild)$('grid').removeAttribute('aria-busy');if(last)last.remove();NAV.batch();scrollTo(0,STAY?y:0);STAY=false;
  if(LV===3&&WHYF)setTimeout(WHYF,0);
  if(LV!==1||WW&&WW.need())LKF();  // only levels 2, 3, 5 (and All needing ID) show a look-alike, and At risk / Invasive keep by it; level 3's order is by rank
  if(LV===3)RKF();
}
// A record clicked in the Where map: its level, its card first and its panel open, as #record= does on load. A record
// no level holds, or before the records land, is left alone so the map stays open; shut() closes it once the card is there.
function openRec(id,shut){if(!CMP||!LEVEL)return;var i=find(id),was=REC;if(i<0||!LEVEL[i])return;
  REC=i;if(LV!==LEVEL[i])choose(LEVEL[i]);else redraw();
  var li=document.querySelector('.card[data-id="'+id+'"]');if(!li){REC=was;return;}
  shut();CMP.open(li);}
function redraw(late){if(late===true)STAY=true;build();counts();paint();}  // late: records that arrived, not a choice, keep the scroll
function kindName(k){return (CFG.kinds.filter(function(x){return x[0]===k;})[0]||[0,''])[1];}
// The kind control (All, then each kind) over a tab that shows several kinds; hash kind=.
function kinds(){
  var box=$('kind'),ks=CFG.merge[LV];
  box.hidden=!ks;box.textContent='';if(!ks)return;
  var g=el('div','seg');g.setAttribute('role','radiogroup');g.setAttribute('aria-label','Kind of possible error');
  [[0,'All']].concat(ks.map(function(k){return [k,kindName(k)];})).forEach(function(x){
    var b=el('button','segb',x[1]+' '+nf.format(x[0]?KC[x[0]]||0:S.total[LV]||0)),on=KF===x[0]||(!x[0]&&TAB[KF]!==LV);
    b.type='button';if(KX[x[0]])b.dataset.explain=KX[x[0]];b.setAttribute('role','radio');b.setAttribute('aria-checked',String(on));b.tabIndex=on?0:-1;
    b.onclick=function(){KF=x[0];IdentifyList.keep('kind',KF||'');track('kind-'+KF);if(MF)redraw();else{SHOWN=null;early();}};
    g.appendChild(b);});
  g.onkeydown=function(e){var d={ArrowLeft:-1,ArrowRight:1}[e.key],all=[].slice.call(g.children),at=all.indexOf(document.activeElement);
    if(!d||at<0)return;e.preventDefault();all[(at+d+all.length)%all.length].click();
    var c=$('kind').querySelector('[aria-checked=true]');if(c)c.focus();};  // the click drew the control again
  box.append(g);
}
function counts(){
  [].forEach.call($('tabs').querySelectorAll('[data-lv]'),function(t){var lv=+t.dataset.lv,n=S.total[lv]||0,L=lv===3&&(GP||IdentifyGaps).label(),w=L&&(!GP||RKW&&!RK&&!PC);if(w&&GP)PCF();t.children[1].textContent=w?'…':I18N.cf.format(n);t.children[1].title=w?'':nf.format(n);t.lastChild.textContent=L&&(RK||PC||!GP)?' · '+L.toLowerCase():'';t.classList.toggle('zero',!n&&!w);});
}
// An empty level here points at the levels that do have records, rather than a dead end. Before the records land an
// empty list means not loaded yet, which the status line says, so the box stays shut.
function empty(){if(!LEVEL){$('none').hidden=true;return;}
  var box=$('none'),others=CFG.levels.filter(function(l){return l[0]!==LV&&S.total[l[0]];});
  box.hidden=!!(view[LV]||[]).length;box.textContent='';if(box.hidden)return;
  if(!others.length&&UF&&UF.active()&&UF.flags().split(',').indexOf('observer')>=0){  // the map's advice (zoom out) does not fit here
    var f=el('button',null,'Show all records, your genera first');f.type='button';f.onclick=function(){UF.first();};
    box.append('No records observed by '+S.user+' here. ',f);return;}
  box.append(others.length?'None at this level here. Try ':'No records here: zoom out or widen the filters.');
  others.forEach(function(l,k){var b=el('button',null,l[1]+' ('+nf.format(S.total[l[0]])+')');b.type='button';
    b.onclick=function(){choose(l[0]);};box.append(k?(k===others.length-1?' or ':', '):'',b);});
  if(others.length)box.append('.');
}
function choose(lv){
  LV=lv;mode(false);track('tab-'+lv);
  IdentifyList.level(lv);
  if(R)R.level(lv);if(R||lv===6)redraw();else paint();  // All needing ID builds its list only while it shows
}
// each level tab explains itself from the glossary, by level number
var XK=[0,'level-clear-matches','level-close-calls','level-narrow-it-down','level-odd-shots','level-might-be-wrong'],
  KX=[0,0,'level-close-calls',0,'level-odd-shots','level-might-be-mislabelled'];  // a kind's own entry
// The data of a card's "Why this card?" (identify_why.js): its level and rule, its place (level 3), the look-alike, the range words and what the weights and filters did.
function explain(i,lv){
  var l=lv===5?KIND[i]:lv,lk=looksOf(i),k=lv===5?KX[l]||XK[5]:XK[lv],lvl=CFG.levels.filter(function(x){return x[0]===lv;})[0],w=GP?GP.why(i,lv):[[],[]],
    r=R&&(lv===3?lk&&R.says(i,3):R.says(i,lv)),pc=lv===3?(RK?(RK[i]+1)/N3:PC&&PC[i]?PC[i]/100:null):null;
  return {rule:k&&lvl?[lv===5?kindName(l):lvl[1],k]:null,pct:pc,look:lk&&(lv===2||lv===3||lv===5)?[lv===3?'Looks most like':'Looks more like',lk]:null,
    range:r&&r!=='Range map'?[lv===3?'':'Label’s range',r]:null,by:w[0],kept:w[1]};
}
function tabs(){
  var box=$('tabs');
  CFG.levels.forEach(function(x){
    var t=el('button','tab'),n=el('b',null,'');t.type='button';t.id='tab'+x[0];t.dataset.lv=x[0];
    if(XK[x[0]])t.dataset.explain=XK[x[0]];t.setAttribute('role','tab');t.setAttribute('aria-controls','panel');t.append(el('span',null,x[1]),n,el('span','cut'));
    t.onclick=function(){if(P&&(MF||x[0]<6))choose(x[0]);};
    box.appendChild(t);
  });
  box.onkeydown=function(e){
    var k=['ArrowLeft','ArrowRight','Home','End'].indexOf(e.key),all=[].filter.call(box.children,function(t){return t.getClientRects().length;});
    if(k<0)return;e.preventDefault();
    var at=all.indexOf(document.activeElement),to=k===2?0:k===3?all.length-1:(at+(k?1:-1)+all.length)%all.length;
    all[to].focus();all[to].click();
  };
  IO=window.IntersectionObserver&&new IntersectionObserver(function(es){
    if(es.some(function(x){return x.isIntersecting;})){shown+=LIMIT;more();}},{rootMargin:'400px'});
  $('more').onclick=function(){shown+=LIMIT;more();};
  $('unpick').onclick=function(){pick([]);};
  $('go').addEventListener('click',function(){track('batch-'+LV+(KF?'-'+KF:''));});
  $('prev').onclick=function(){NAV.step(-1);};$('next').onclick=function(){NAV.step(1);};
}
function refresh(){
  if(PROV>=0&&!ADM&&ADMF)return need();  // a province is picked and its file not in: never draw the list without it
  select();LV=LV||IdentifyList.saved(CFG.levels);build();
  var kept=0,lev=0;
  for(var i=0;i<P.n;i++)if(SEL[i]){kept++;if(LEVEL[i])lev++;}
  S.kept=kept;
  // the leading number is the in-view count, which the split view's "to identify" reads
  status(nf.format(kept)+(VIEW?' in view':' records')+' · '+nf.format(lev)+' ');
  var why=el('a',null,'in a level');why.href='#about';why.onclick=function(e){e.preventDefault();$('about').open=true;$('about').scrollIntoView({block:'nearest'});};
  $('status').append(why,MORE.size?' · '+PER_SPECIES+' per species':'');
  counts();if(WW)WW.sync();$('unpick').hidden=SPLIT||!S.picks.length;
  if(!LV)LV=IdentifyList.first(CFG.levels,S.total);
  paint();
}
// The map's viewport moves often: one refresh once it rests for a moment, on a frame.
function soon(){clearTimeout(T);T=setTimeout(function(){requestAnimationFrame(again);},100);}
function again(){if(MF)refresh();else if(FIRST)early();}
// Until the records load: the selection so far, as MapFilter writes it.
function sel(){return PEND!==null?PEND:MapFilter.tokens(location.hash);}
// The first lists (pool-levels-first.bin, format in pool_levels.py) as pool-like columns, P, TAXA and LOOKS until the records load.
// The second file (each one group) appends to the first: its taxa and looks indices count on from the first file's.
function firstOf(F){
  var id=FIRST?FIRST.P.id:[],tax=FIRST?FIRST.P.tax:[],lk=FIRST?LOOKS.lo:[];
  Object.keys(F.s).forEach(function(k){var s=F.s[k];s.rows=s.rows.map(function(r,lv){
    var out=r.map(function(x){var i=id.length;id.push(x[0]);tax.push(x[1]);lk.push(x[2]);if(x[3])MORE.set(i,x[3]);return i;});
    out.n=s.n[lv];return out;});});
  if(FIRST){FIRST.P.n=id.length;Object.assign(FIRST.s,F.s);TAXA=TAXA.concat(I18N.taxa(F.taxa,F.fr));
    LOOKS={names:LOOKS.names.concat(F.looks),lo:lk,hi:new Uint8Array(id.length)};return early();}
  F.P={id:id,tax:tax,n:id.length};TAXA=I18N.taxa(F.taxa,F.fr);LOOKS={names:F.looks,lo:lk,hi:new Uint8Array(id.length)};  // lo holds the whole index
  // one group is a state the second file holds
  var g=/^groups=[^&]*$/.test(sel())?decodeURIComponent(sel().slice(7)):'';if(META.groups.indexOf(g)<0)g='';
  F.groups=MapGroups.sum(META,F.groups);FIRST=F;if(F.groups)IdentifyBar.row(META,F.groups,nf,g);early();  // the life-form row with the first cards
}
// The first list of the selection while the records load, when it is one built (no filter or one group) with no area, lasso,
// photo search or range toggle, and a map view that takes in every record: the split view's map posts its view on load,
// beside a phone it is hidden and posts ''. Any other selection waits for the records.
// Level 3 with the varied file waits too: the default order weighs variety there, which the first cards do not.
function early(){
  var h=location.hash.slice(1),b=FIRST.bbox,I=VIEW&&SpaceMask.areaIndex(VIEW),sv=IdentifyList.saved(CFG.levels),six=(sv||CFG.levels[0][0])===6,
    s=(!six||!CFG.bc&&!VIEW&&!PIDS&&IdentifyList.plain(h))&&!(sv===3&&META.files.varied)&&!AREA&&!MPROV&&!KEEPIDS&&!SUBIDS&&!/(^|&)(area|prov|out|rg)=/.test(h)&&(!VIEW||I&&[[0,1],[2,1],[2,3],[0,3]].every(function(c){
      return MapArea.inside(I,b[c[0]],b[c[1]]);}))&&FIRST.s[sel()]||null;
  if(six&&s&&!s.rows[6])s=null;  // All needing ID: the national default's list only, and only a first file that holds it
  if(s===SHOWN)return;SHOWN=s;P=s&&FIRST.P;
  if(!s){view=[];$('grid').textContent='';$('none').hidden=$('more').hidden=$('batch').hidden=true;
    [].forEach.call($('tabs').querySelectorAll('[data-lv] b'),function(t){t.textContent='';});status('Loading all the records for this selection…');return;}
  // a tab of several kinds starts as its first kind's list (or the chosen kind's), its count their sum
  view=s.rows.slice();S.total=s.total.slice();KC=s.total.slice();MINE=[];
  Object.keys(CFG.merge).forEach(function(tb){var ks=CFG.merge[tb];
    S.total[tb]=ks.reduce(function(x,k){return x+(s.total[k]||0);},0);view[tb]=s.rows[KF&&TAB[KF]===+tb?KF:ks[0]];});
  var g=/^groups=(.*)/.exec(sel());S.total[6]=g?(FIRST.groups||[])[META.groups.indexOf(decodeURIComponent(g[1]))]:META.shards.reduce(function(x,h){return x+h.n;},0);  // All needing ID: the pool, or its one group
  counts();
  if(!LV)LV=IdentifyList.saved(CFG.levels)||IdentifyList.first(CFG.levels,S.total);
  status('Showing the top records, loading all of them…');paint();
}
// A selection: the dates, months, groups, show only, accuracy and taxa out of a hash string; the area only when asked.
function take(str,withArea){
  var r=MF.read(new URLSearchParams(str));
  ['up','lo','hi','months','groups','only','acc','picks','user','umode','umin'].forEach(function(k){S[k]=r[k];});
  if(withArea){AREA=r.area;PROV=META.files.admin1?META.admin1.indexOf(MPROV||new URLSearchParams(str).get('prov')):-1;}
  TF=TX.filter(TAXA,S.picks);
  if(P)need();
}
// The address with the tokens drop() names replaced by add, standalone only: embedded, the split page holds it.
function rewrite(drop,add){
  if(!SPLIT)history.replaceState(null,'','#'+location.hash.slice(1).split('&').filter(function(x){return x&&!drop(x);}).concat(add).join('&'));
}
// The bar or the User box changed S: its part of the address follows S, then the split view and the cards.
function put(){
  TF=TX.filter(TAXA,S.picks);rewrite(MapFilter.tokens,MF.write(S).filter(MapFilter.tokens));SYNC.send();refresh();
}
function user(){
  var on=UF.active()||UF.ranked();if(on&&!UON)track('user-'+UF.flags().replace(/,/g,'-'));UON=on;
  put();document.dispatchEvent(new Event('wtid-person'));  // Your IDs follows a login typed in the User box
}
// The Where panel's area changed: its rings select, its hash keys (area, bcpark, park) are the address's.
function where(rings,h){AREA=rings;rewrite(function(x){return /^(area|park|bcpark)=/.test(x);},h?[h]:[]);refresh();}function prov(k){if(k!==undefined){PROV=k;rewrite(function(x){return /^prov=/.test(x);},k<0?[]:['prov='+encodeURIComponent(META.admin1[k])]);need();}return PROV;}  // the province picked (META.admin1's index, -1 none), in the address by name
// refresh(), once the province file is in when a province is picked (read on first need); a failed file drops the pick, as a missing one never offered it
function need(){
  if(PROV<0||ADM||!ADMF)return refresh();
  $('grid').setAttribute('aria-busy','true');status('Reading the provinces…');
  ADMF().then(function(b){if(!setadm(b)&&PROV>=0){PROV=-1;$('prov').value=-1;rewrite(function(x){return /^prov=/.test(x);},[]);}refresh();});
}
function setadm(b){return ADM=b&&b.byteLength===P.n?new Uint8Array(b):null;}  // a file of another size names other records
function key(){return MF?MF.write(S).join('&'):PEND||'';}
function wkey(){return META.files.admin1?[key(),'prov='+(PROV>=0?encodeURIComponent(META.admin1[PROV]):'')].filter(Boolean).join('&'):key();}  // the Where map's: the province too, empty for none
function idsOf(){var out=[];for(var i=0;i<P.n;i++)if(SEL[i])out.push(P.id[i]);return out;}
function inbox(){
  addEventListener('message',function(e){
    var d=e.data;if(e.origin!==location.origin||e.source!==parent||!d)return;
    if(d.type==='wtid-area'&&typeof d.area==='string'){AREA=d.area;again();}
    else if(d.type==='wtid-view'&&typeof d.area==='string'){if(d.area!==VIEW){VIEW=d.area;soon();}}  // '' is no cut
    else if(d.type==='wtid-keep'&&(d.ids===null||d.ids instanceof Uint32Array)){KEEPIDS=d.ids&&d.ids.slice().sort();again();}
    else if(d.type==='wtid-projects'){PIDS=d.ids instanceof Uint32Array?d.ids:null;again();}  // the map's projects
    else if(d.type==='wtid-prov'&&typeof d.prov==='string'){MPROV=d.prov;if(MF&&META.files.admin1)PROV=META.admin1.indexOf(MPROV);again();}  // the map's province, by name, '' for none
    else if(d.type==='wtid-record'){if(CMP)CMP.pick(d.id);else RING=d.id;}  // the map's or the photo space's pick; one made before the records landed is ringed once they have
    else if(d.type==='wtid-subset'&&(d.ids===null||Array.isArray(d.ids))){SUBIDS=d.ids&&Uint32Array.from(d.ids).sort();again();}  // the photo search's hits
  });
  SYNC=MapFilter.sync({key:key,apply:function(str){if(MF){clearTimeout(TK);TK=setTimeout(function(){take(str,false);},60);}else{PEND=str;again();}},hash:false});
  addEventListener('hashchange',function(){if(GP)GP.reread();if(WW)WW.sync();if(MF)take(location.hash.slice(1),true);else again();});  // a new address (Clear filters, back) sets every filter
}
async function load(){
  status('Reading the map data…');
  MapGroups.watch();var mp=L.fetchMapMeta(MAP,fetch).then(MapGroups),drawn_=new Promise(function(ok){if(!CFG.first)return ok();setTimeout(ok,2000);  // the bulk files wait for the first cards' paint (2 s at most), then their first row's photos
    // the other first lists after the cold default's paint, at once (and the paint waits) for a selection only they hold
    var fm=null;function more(){return fm||(fm=mp.then(function(m){var f=m.files.first_more;return f&&get(new URL(f,MAP));}));}
    if(sel())more().catch(function(){});
    Promise.all([get(new URL(CFG.first,MAP)),mp]).then(function(b){if(!MF)firstOf(JSON.parse(new TextDecoder().decode(b[0])));
      var m=more().then(function(b){if(b&&FIRST&&!BYID)firstOf(JSON.parse(new TextDecoder().decode(b)));}).catch(function(){});if(!FIRST||!FIRST.s[sel()])return m;}).catch(function(){}).then(ok);});  // optional
  META=await mp;
  WW=IdentifyWWW({value:META.value,place:META.place_id,invasive:META.invasive,taxa:function(){return TAXA;},look:function(i){return looksOf(i)||(P.tax[i]<TAXA.length&&TAXA[P.tax[i]]?TAXA[P.tax[i]][0]:null);},why:whyOf,redraw:function(){if(P)redraw();}});  // the suggestion, else the record's own taxon
  function file(k){var f=META.files[k];return f?get(new URL(f,MAP)):Promise.reject(new Error('the map lists no '+k+' file'));}
  await drawn_;await CARD.row(2e4);
  var taxa=Promise.all([get(new URL(META.taxa,MAP)),I18N.lang==='fr'&&META.files.taxa_fr?file('taxa_fr').catch(function(){return null;}):null]).then(function(r){return I18N.taxa(JSON.parse(new TextDecoder().decode(r[0])),r[1]&&JSON.parse(new TextDecoder().decode(r[1])));});
  var shards=Promise.all(META.shards.map(function(s){return get(new URL(s.file,MAP)).then(function(b){var d=L.decodeShard(b,s.n,META.taxon_bytes);MapGroups.grp(META,d.grp);return d;});}));
  var lev=file('levels'),lkp=null,rkp=null,pcp=null,rg=file('range').catch(function(){return null;}),ftp=META.files.fit?file('fit').catch(function(){return null;}):null;  // optional: no range maps without it; ftp: level 3's fits-the-suggestion bits
  function lk(){return lkp||(lkp=file('looks').catch(function(){return null;}));}function rk(){return rkp||(rkp=file('rank').catch(function(){return null;}));}  // optional: level 3 by score bucket without it
  // the farthest-first order file, read with the records: the default order weighs variety on level 3 (optional: newest first and no variety without it)
  var VR=null,vrp=META.files.varied?file('varied').catch(function(){return null;}):null;
  var RR=null,rrp=META.files.rare?file('rare').catch(function(){return null;}):null;  // optional: the rarity weight needs it
  var admp=null;ADMF=function(){return admp||(admp=file('admin1').catch(function(){admp=null;return null;}));};  // optional, read when a province is picked (the address's at once): no province filter without it
  function rank(b){var r=D.rank(b,KIND);if(r){RK=r[0];N3=r[1];}return !!r;}
  if(!FIRST)status('Downloading the records…');
  var d=await Promise.all([shards,taxa,lev,IdentifyList.saved(CFG.levels)===3?rk():null,vrp,rrp,/(?:^|&)prov=/.test(location.hash.slice(1))?ADMF():null]);  // level 3 opens on its rank
  P=L.pool(d[0],META.bbox);BYID=D.byId(P);setadm(d[6]);TAXA=d[1];LOOKS=null;LKS=false;
  var raw=new Uint8Array(d[2]);
  if(raw.length!==P.n)throw new Error('the levels file holds '+raw.length+' records, the map '+P.n);
  LEVEL=new Uint8Array(P.n);KIND=new Uint8Array(P.n);SUB=new Uint8Array(P.n);Q=new Uint8Array(P.n);
  for(var j=0;j<P.n;j++){var v=raw[j],g=v&15;LEVEL[j]=TAB[g]||g;KIND[j]=g;SUB[j]=SUBK[g]||0;Q[j]=v>>4;}
  rank(d[3]);VR=D.varied(d[4],P.n);RR=D.rare(d[5],P.n);var ftd=ftp?ftp.then(function(b){FT=D.fit(b,KIND);}):Promise.resolve();
  GP=IdentifyGaps({P:P,groups:META.groups,keep:function(i){return LEVEL[i]>0;},band:function(i){return IdentifyNarrow.band(RK[i],N3);},
    pct:function(i){return RK?(RK[i]+1)/N3:PC?PC[i]/100:null;},hasRank:function(){return !!RK;},
    conf:function(i,lv){return RK&&lv===3?3-IdentifyNarrow.band(RK[i],N3):Q[i]*3/(STEPS-1);},
    cont:function(i,lv){return RK&&lv===3?1-RK[i]/N3:Q[i]/(STEPS-1);},
    fine:function(i,lv){return RK&&lv===3?-RK[i]:Q[i];},
    flag:function(i,inv){return LKS&&WW?WW.flag(i,inv):0;},risk:function(i){return LKS&&WW?WW.score(i):0;},hasOut:function(){return !!R;},out:function(i){return R?R.outside()[i]:0;},
    mayVary:function(){return !!META.files.varied;},hasVaried:function(){return !!VR;},varied:function(){return VR;},hasRare:function(){return !!RR;},rare:function(){return RR;},
    redraw:redraw});  // a failed or missing checklist leaves every gap at 0
  X=IdentifyUnconfirmed({P:P,taxa:TAXA,ranks:META.ranks,area:function(){return AREA;},redraw:redraw});
  // Not yet identified by me asks iNaturalist within the pool's extent: Identify has no map viewport of its own
  var b=META.bbox;UF=userFilter({S:S,meta:META,get:function(f){return get(new URL(f,MAP));},taxa:function(){return TAXA;},changed:user,
    bounds:function(){return {w:b[0],s:b[1],e:b[2],n:b[3]};}});
  CMP=IdentifyCompare({inat:IN,place:META.place_id,taxa:TAXA,tax:P.tax,look:looksOf,why:whyOf,obs:function(id){return CACHE.get(id);},range:function(){return R;},more:function(){shown+=LIMIT;more();},lend:CARD.lend,explain:explain});
  MF=MapFilter(META);Object.assign(S,MF.read(new URLSearchParams()));  // the defaults, until the address is read
  OX=IdentifyOnly({META:META,mf:MF,P:function(){return P;},taxa:function(){return TAXA;},range:function(){return R;},rewrite:rewrite,changed:refresh,embedded:SPLIT,get:function(f){return get(new URL(f,MAP));}});
  BAR=IdentifyBar({record:openRec,rewrite:rewrite,S:S,META:META,mf:MF,nf:nf,taxa:function(){return TAXA;},P:function(){return P;},tf:function(){return TF;},mask:atLevel,all:kept,tab:function(){var l=CFG.levels.filter(function(x){return x[0]===LV;})[0];return {name:l?l[1]:'',has:function(i){return LV===6||(LV?LEVEL[i]===LV:LEVEL[i]>0);}};},changed:put,blocked:function(){return !!(PROV>=0||AREA||VIEW||KEEPIDS||SUBIDS||PIDS||UF.active());},
    where:where,prov:prov,admin1:function(){return META.files.admin1?META.admin1:null;},get:function(u){return get(new URL(u,MAP));},map:MAP,key:wkey,user:function(){var u=IN.user();return u?u.login:IdentifyProgress.login();},signin:IN.on?function(){IN.start();}:null,leave:function(){if(BT)choose(LV);},embedded:SPLIT,
    prio:{w:function(){return GP.weights();},gap:function(){return GP.tiers();},out:function(){return R&&R.outside();}}});
  RKF=function(){if(RK||rkp)return;LKF();Promise.all([rk(),lk()]).then(function(d){var ok=rank(d[0]);RKW=false;ok&&LV===3?redraw(true):(rebuild(),counts());});};  // the count waits until the rank is read, not just fetched
  PCF=function(){if(RK||rkp||PC||pcp)return;if(!META.files.pct)return RKF();if(!ftp)LKF();pcp=file('pct').catch(function(){return null;});Promise.all([pcp,ftd]).then(function(d){if(!(PC=D.pct(d[0],KIND)))return RKF();return FT?0:(LKF(),lk());}).then(function(){if(PC){RKW=false;rebuild();counts();}});};  // the count needs the percentiles, not the rank, so the rank waits for level 3
  var lkd=false;LKF=function(){if(lkd)return;lkd=true;lk().then(function(b){LKS=true;if(!b){if(LV===3&&WW){STAY=true;redraw();}return;}LOOKS=D.looks(b,0,KIND);retitle();
    var cs=[].slice.call($('grid').querySelectorAll('.card'));CMP.fill(cs);cs.forEach(CARD.paint);CMP.again();if(BT)paint();
    if(LV===3){STAY=true;redraw();}else rebuild();});};  // level 3's cap reads the suggestions; LKS: at-risk ranks only once they settle, so the order does not jump when they land, and falls back to each record's own taxon when there are none
  var co=CMP.open;CMP.open=function(){LKF();return co.apply(this,arguments);};if(WW.active())LKF();
  STAY=!!SHOWN;take(location.hash.slice(1),AREA==='');
  if(PEND!==null){take(PEND,false);PEND=null;}
  var wl=WANT&&document.querySelector('.card[data-id="'+WANT+'"]');if(wl){CMP.open(wl);WANT=null;}
  if(RING!==null){CMP.pick(RING);RING=null;}  // a first card opened before the records landed, if the records kept it; else the range path below puts it first
  function retitle(){[].forEach.call($('grid').children,function(li){var t=li.querySelector('.title');if(t&&li.dataset.i){t.replaceWith(title(+li.dataset.i,+li.dataset.lv));CARD.face(li);}});}
  WHYF=function(){WHYF=null;  // the runner-up file is large and only level 3 shows it: fetched once its first cards are drawn
    Promise.all([lk(),file('why').catch(function(){return null;})]).then(function(b){if(b[0]&&b[1]){WHY=D.looks(b[1],1,KIND);if(LV===3){retitle();if(GP.risk()){STAY=true;redraw();}}}});};
  if(LV===3&&!BT)setTimeout(WHYF,0);rg.then(PCF,PCF);  // the percentiles and look-alikes follow the records in the background: level 3's count reads both
  Promise.all([rg,ftd]).then(function(d){var b=d[0];  // Canada has no range file: a record's link opens without it
    if(b)R=IdentifyRanges(b,{P:P,sdm:META.sdm,name:function(i){return P.tax[i]<TAXA.length&&TAXA[P.tax[i]]?TAXA[P.tax[i]][0]:null;},look:looksOf,code:lookCode,fit:function(i){return LOOKS||!FT?null:FT[i];},ver:function(){return LOOKS||FT;},redraw:redraw});
    // #record=<id> (a shared link, the map's token): its level, its card first, its panel open
    var rec=/(?:^|&)record=(\d+)(?:&|$)/.exec(location.hash.slice(1))||(WANT&&[0,WANT]);WANT=null;  // or a preview card clicked before the records landed: the preview is replaced, so it comes first as a link's would
    for(var i=0;rec&&i<P.n;i++)if(P.id[i]===+rec[1]){REC=i;break;}
    if(REC>=0)LV=LEVEL[REC]||6;
    if(R)R.level(LV,true);if(R||REC>=0){redraw(true);CMP.again();}if(R&&S.only.range)refresh();
    // once the checklist has settled: its redraw closes the popover
    GP.ready.then(function(){var li=REC>=0&&document.querySelector('.card[data-id="'+P.id[REC]+'"]');
      if(li&&CMP)CMP.open(li);});});
  window.__identify={ids:idsOf,view:function(){return view.map(function(r){return r&&Array.from(r.map(function(i){return P.id[i];}));});},
    total:function(){return S.total;},levelled:function(){var n=0;for(var i=0;i<P.n;i++)if(SEL[i]&&LEVEL[i])n++;return n;},level:function(){return LV;},gap:function(id){var i=find(id);return GP&&i>=0?GP.tier(i):0;},kind:function(){return KF;},kinds:function(){return KC.slice();},user:function(){return UF.active()||UF.ranked();},mine:function(){return MINE[LV];},ranges:function(){return !!R;},looked:function(){return LKS;},refresh:function(){var t=performance.now();select();build();return performance.now()-t;}};
}
var KD=/(?:^|&)kind=(\d)/.exec(location.hash.slice(1));KF=KD&&TAB[+KD[1]]?+KD[1]:0;
function start(){
  tabs();inbox();IdentifyProgress($('prog'),$('today'));IdentifyFlow.keys({level:function(){return BT?0:LV;},more:function(){shown+=LIMIT;more();}});
  signin();
  var rec=/(?:^|&)record=(\d+)(?:&|$)/.exec(location.hash.slice(1));
  if(CFG.study){
    // Batches only when the link names them (#lvl=b), never as the default
    if(!CFG.map||/(?:^|&)lvl=b(?:&|$)/.test(location.hash.slice(1))){mode(true);paint();}
  }
  if(!CFG.map)document.body.classList.add('nomap');
  if(BT||!CFG.map){
    // Batches never read the pool (68 MB for Canada): the panel compares with the taxon iNaturalist gives the record; #record=<id> (a shared link) opens on its card
    CMP=IdentifyCompare({inat:IN,place:CFG.place,taxa:[],tax:[],look:function(){return null;},obs:function(id){return CACHE.get(id);},lend:CARD.lend});if(rec)WANT=+rec[1];
    // the replies to the viewer's IDs, counted in the sign in line; its rows need the pool, so only the person is handed over
    IdentifySuggest({S:{},META:{},user:function(){var u=IN.user();return u?u.login:'';}});document.dispatchEvent(new Event('wtid-person'));
    status(CFG.study?'':'No records to show yet.');return;}
  $('grid').setAttribute('aria-busy','true');load().catch(function(e){$('grid').removeAttribute('aria-busy');status('Could not load the records: '+e.message,1);});  // busy until the first cards, the empty state or an error: the count says Loading
}
if(IN.on&&/[?&](code|error)=/.test(location.search))IN.finish().then(function(left){if(!left)start();});else start();
})();
