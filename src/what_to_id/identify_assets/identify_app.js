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
// framed by another site (openbiodiversity.ca/#identify): open Explore in a new tab instead of nesting it in the frame
if(parent!==window&&!SPLIT)['xspace','xtree','xmap'].forEach(function(k){var a=document.getElementById(k);if(a){a.target='_blank';a.rel='noopener';}});
// one record opens its own page at the ID form; iNat's Identify grid would need a click on the tile first
function one(id){return OBS+id+'#comment-id-tabs';}
var CARD=IdentifyCard({ref:function(n){return CMP?CMP.ref(n):Promise.resolve(null);}}),TAB=[],SUBK=[],NK=1,KIND=null,SUB=null,KF=0,KC=[],UF=null,UON=false,MINE=[],CMP=null,BT=false,ST=null,SK='',IN=IdentifyInat(CFG.oauth);
// CFG.merge: the kinds (levels) a tab shows, in order; SUBK a kind's place in its tab
Object.keys(CFG.merge).forEach(function(t){CFG.merge[t].forEach(function(k,j){TAB[k]=+t;SUBK[k]=j;});NK=Math.max(NK,CFG.merge[t].length);});
var SP=null,META=null,SYNC=null,MORE=new Map(),TAXA=null,P=null,BYID=null,LEVEL=null,Q=null,LOOKS=null,LKS=false,WHY=null,WHYF=null,RK=null,PC=null,FT=null,N3=0,GP=null,R=null,MF=null,TF=null,PEND=null,WANT=null,RING=null,OX=null,PIDS=null,REC=-1,S={},KEEPIDS=null,SUBIDS=null,AREA='',VIEW='',ADM=null,ADMF=null,PROV=-1,MPROV=null,SEL=null,view=[],shown=0,drawn=0,SW=0,LV=0,FROM=0,CACHE=new Map(),KEPT=[],PT=0,GO=false,FIRST=null,SHOWN,STAY=false,X=null,WW=null,BAR=null,SPMISS='',SPJUMP=false;
var RKF=function(){},LKF=RKF,PCF=RKF,RKW=true,HOLD=false;  // fetch rank (level 3 only) / look-alikes (levels 2, 3, 5, Batches, Compare) once; level 3's count waits for the percentiles (the rank when the map lists none) under Best x%
// a card's Agree row and the Batches account line (identify_agree.js), its observation (identify_photos.js), the batch links (identify_batch.js)
var AG=IdentifyAgree({inat:IN,taxa:function(){return TAXA;},pair:function(i){return CMP&&CMP.pair(i);},track:track,study:CFG.study}),signin=AG.signin,
  PH=IdentifyPhotos({cache:CACHE,card:CARD,inat:IN,acts:AG.acts,signal:function(){return AB&&AB.signal;},cmp:function(){return CMP;},looks:function(){return LOOKS;},bt:function(){return BT;},x:function(){return X;},swap:swap,drop:drop,recount:recount,status:status}),photos=PH.photos,fill=PH.fill,
  NAV=IdentifyBatch({rows:function(){return view[LV]||[];},lv:function(){return LV;},id:function(i){return P.id[i];},per:PER_SPECIES,run:RUN,one:one,turn:turn,
    line3:function(t){return !GP&&S.b3===null?'':IdentifyNarrow.line(t,S.total[3],[GP&&RK&&GP.cut(),GP&&GP.gaplabel(),R&&R.label(3)],RUN()?'all':'up to '+PER_SPECIES);}});
function $(id){return document.getElementById(id);}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function status(t,err){var s=$('status');s.textContent=t;s.classList.toggle('err',!!err);$('serr').textContent=err?t:'';$('retry').hidden=true;}  // Batches has no count line to show an error in
// A GoatCounter event when the page has its script (page_identify --goatcounter); never a login or record id.
function track(name){var g=window.goatcounter;if(g&&g.count&&!/[?&]code=/.test(location.search))try{g.count({path:'identify/'+name,title:name,event:true});}catch(e){}}
var POOL=IdentifyPool({url:function(f){return new URL(f,MAP);},get:get,sel:sel,first:function(F){if(!MF)firstOf(F);},shown:function(){return !!SHOWN;},panel:function(){return CMP&&CMP.shown();},say:say});
// what the status line says before the records are in
function say(){if(!MF)status(POOL.asked()?'Loading all the records…'+POOL.pct():SHOWN?nf.format(S.total[6])+' records':'Loading records…');}
function failed(e,again){console.error(e);status('Could not load the records. Check your connection, or retry in a few minutes.',1);$('retry').hidden=false;$('retry').onclick=again;}
// the compare panel over the first lists' columns, then over the pool's; embedded, once the records are in (the map beside it takes the pick until then)
function compare(){
  if(!CMP)CMP=IdentifyCompare({inat:IN,similar:CFG.similar,season:function(){return META&&META.files&&META.files.season||null;},obsMonth:function(i){return MF&&P&&P.obs&&P.obs[i]!=null&&P.obs[i]!==MF.NO?+MF.iso(P.obs[i]).slice(5,7)-1:-1;},place:META.place_id,taxa:TAXA,tax:P.tax,look:looksOf,why:whyOf,obs:function(id){return CACHE.get(id);},range:function(){return R;},maps:function(){return META&&!META.files.range?'none':!POOL.asked()?'ask':HOLD||!MF?'wait':'fail';},more:function(){shown+=LIMIT;more();},lend:CARD.lend,explain:explain,end:ended});
  else CMP.data(TAXA,P.tax);
}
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
  var I=SpaceMask.areaIndex(AREA),V=SpaceMask.areaIndex(VIEW),m=[I&&SpaceMask.area(I,P),V&&SpaceMask.area(V,P),KEEPIDS&&SpaceMask.ids(KEEPIDS,P),SUBIDS&&SpaceMask.ids(SUBIDS,P),P.all&&LEVEL];
  m.forEach(function(v){if(v)for(var j=0;j<n;j++)if(!v[j])out[j]=0;});if(ADM&&PROV>=0)for(i=0;i<n;i++)if(ADM[i]!==PROV)out[i]=0;  // Where's province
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
  var n=P.n,W=2*NK*STEPS,c=new Uint32Array(6*W+1),key=new Uint16Array(n),rk=UF.ranked(),i,k,lv,l,v,ts=0,run=RUN(),kf0=KF,out=[],total=[],kc=new Uint32Array(16),sel=SEL,lev=LEVEL,kd=KIND,lk=LOOKS,
    wm=WW&&WW.need()?new Int8Array(65536+TAXA.length+1).fill(-1):null;  // wm: At risk / Invasive's verdict per look-alike code (65536 + the taxon without one), asked once a build
  function wok(i){var v=lk?lk.lo[i]|lk.hi[i]<<8:NO_LOOK;if(v===NO_LOOK)v=65536+Math.min(P.tax[i],TAXA.length);if(wm[v]<0)wm[v]=WW.pass(i)?1:0;return wm[v]>0;}
  MINE=[];MORE.clear();if(R)R.prep();
  // a record is kept when every filter holds; u counts the level 3 records only the Best x% leaves out, and the filters apart from it still ask of them
  for(i=0;i<n;i++){
    if(!sel[i])continue;ts++;
    if(!(l=lev[i])||R&&!R.pass(i,l)||X&&!X.pass(i)||GP&&!GP.pass(i))continue;
    if(wm&&!wok(i))continue;
    if(kd[i]===3&&GP&&GP.past(i))continue;
    key[i]=l*W+(rk&&UF.mine(i)?NK*STEPS:0)+(NK-1-SUB[i])*STEPS;c[key[i]+1]++;kc[kd[i]]++;
  }
  KC=[];kc.forEach(function(x,k){if(x)KC[k]=x;});
  for(k=1;k<c.length;k++)c[k]+=c[k-1];
  var at=c.slice(),order=new Int32Array(c[c.length-1]);
  for(k=0;k<BYID.length;k++){i=BYID[k];if(key[i])order[at[key[i]]++]=i;}  // key[i] is 0 unless the first loop kept the record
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
  out[6]=[];total[6]=P.all?VIEW||KEEPIDS||SUBIDS?null:IdentifyListed.total(P,CH.groupPass(S.groups,META.groups,!!TF.inc),ADM,PROV):ts;if(LV===6)for(k=n-1;k>=0;k--)if(SEL[i=BYID[k]]&&(CFG.bc||!wm||wok(i)))out[6].push(i);  // At risk / Introduced reach this list on the national page only: BC's keeps its order for a given hash
  if(LV===6&&!CFG.bc){if(wm)total[6]=out[6].length;out[6]=IdentifyList.spread(out[6],P.lonlat);}  // the tab's count follows the toggles, as the level tabs' do
  if(LV===6&&REC>=0&&(k=out[6].indexOf(REC))>0)out[6].unshift(out[6].splice(k,1)[0]);  // the #record= card leads here too
  view=out;S.total=total;if(LV>0&&LV<6)out[LV];  // the shown level now
}
// the look-alike's index in LOOKS.names, -1 for none: a cheaper key than its name
function lookCode(i){var v=LOOKS?LOOKS.lo[i]|LOOKS.hi[i]<<8:NO_LOOK;return v===NO_LOOK?-1:v;}
function looksOf(i){var v=LOOKS?LOOKS.lo[i]|LOOKS.hi[i]<<8:NO_LOOK;return v===NO_LOOK?null:LOOKS.names[v];}
// level 3's runner-up: [name, margin in thousandths, 255 none], or null; its place is in its suggestion's list
function whyOf(i){
  var f=IdentifyNarrow.first(LOOKS,i);if(f)return f.why;var v=WHY&&LOOKS?LOOKS.lo[i]|LOOKS.hi[i]<<8:NO_LOOK,c=WHY?WHY.lo[i]:255,r=v===NO_LOOK||c===255?null:WHY.runners[v];
  return r&&r[c]!=null?[WHY.names[r[c]],WHY.hi[i]===255?255:WHY.hi[i]*5]:null;
}
// Under a card's photo: its names, and on level 3 its place among the suggestions with what weighs on it.
function title(i,lv){
  var t=P.tax[i]<TAXA.length&&TAXA[P.tax[i]],lk=looksOf(i),f=IdentifyNarrow.first(LOOKS,i),cf=f?f.conf:RK&&IdentifyNarrow.conf(RK[i],N3),on=lv===3&&lk&&!BT;
  return IdentifyNarrow.title(t,lk,lv,on&&[cf&&(GP?GP.confBadge(i,cf):el('span','conf',cf)),GP&&GP.badge(i),(f?f.risky:LKS&&WW.maybe(i,t&&t[2]))&&IdentifyNarrow.risky()],on&&whyOf(i));
}
// A card tells the map which record it is on (hover and focus) and which was picked (click); links are left alone.
function tell(type,id){if(SPLIT)parent.postMessage({type:type,id:id},location.origin);}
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
    if(MORE.has(i)){var mt=TAXA[P.tax[i]];det.appendChild(IdentifyNarrow.more(mt[1]||mt[0],MORE.get(i),function(){pick([{id:mt[2],not:false}]);}));}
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
function rebuild(){if(!SEL)return;
  var o=view[LV],g=!FROM?[].map.call($('grid').querySelectorAll('.card'),function(c){return +c.dataset.i;}):[];build();var r=view[LV];
  if(!Array.isArray(o)||g.some(function(i){return o.indexOf(i)<0||o.indexOf(i)>=g.length;}))g=[];  // only cards that head the list as drawn (refills may reorder them): a grid left over from another list is not kept
  if(g.length&&Array.isArray(r)&&!r.size&&!(MINE[LV]>=0)){
    var s=new Set(g),t=g.concat(r.filter(function(i){return !s.has(i);}));for(var k=0;k<t.length;k++)r[k]=t[k];}
}
// Show more: hidden at the list's end, but a first list holds only the head of its level, so near its end it asks for the records
function foot(){var r=view[LV]||[],b=$('more'),cut=!MF&&(r.n>r.length||!r.length),left=r.length-drawn;
  if(cut&&left<4*LIMIT)POOL.want();
  b.hidden=left<=0&&!cut;$('fin').hidden=!b.hidden||!drawn;b.textContent=left<=0&&cut?'Loading more cards…':'Show more ('+nf.format((cut?r.n:r.length)-drawn)+' left)';}
// a removed card leaves the list, so the caption, Show more and the batches count only cards that can show
function drop(i){var r=view[LV],k=r&&Array.isArray(r)?r.indexOf(i):-1;if(k<0)return;r.splice(k,1);if(r.n)r.n--;if(k<drawn)drawn--;if(k<FROM)FROM--;recount();}
function recount(){foot();NAV.redo();var r=view[LV];
  if(FROM&&FROM>=r.length)turn();}  // the shown batch emptied: the last one left takes the grid
document.addEventListener('wtid-account',function(){signin();SK='';paint();document.dispatchEvent(new Event('wtid-person'));});  // signed out, or a token that expired
IN.account(document.getElementById('acct'));
// The Batches tab's cards: the batch newest first, each a pool card when the pool holds it; drawn again only when
// the batch or what a card can show (the pool, the look-alikes, the ranges, the sign in) changed.
function find(id){var lo=0,hi=BYID.length-1,m,v;while(lo<=hi){m=(lo+hi)>>1;v=P.id[BYID[m]];if(v===id)return BYID[m];if(v<id)lo=m+1;else hi=m-1;}return -1;}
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
function ended(){if(BT&&ST)ST.end();}function mode(b){BT=b;document.body.classList.toggle('bt',b);if(!b)SK='';}  // leaving aborts the batch's photos
// The next LIMIT cards of the chosen level; the button is the scroll sentinel and stays as the fallback.
function more(){
  var rows=view[LV]||[],ol=$('grid'),to=Math.min(rows.length,shown),lis=[],b=$('more'),nc=drawn>FROM?0:getComputedStyle(ol).gridTemplateColumns.split(' ').length;
  if(!drawn&&MINE[LV]>0)ol.appendChild(IdentifyNarrow.mine(MINE[LV],1));
  var skipped=0;
  for(var j=drawn;j<to;j++){
    if(!KEPT[j]&&!(MINE[LV]>=0)&&left(rows[j],LV===6&&LEVEL?LEVEL[rows[j]]:LV===6?0:LV)){rows.splice(j,1);if(rows.n)rows.n--;to=Math.min(rows.length,shown);j--;skipped=1;continue;}  // answered gone: never drawn
    if(j===MINE[LV])ol.appendChild(IdentifyNarrow.mine(j));
    if(rows.size&&CMP&&looksOf(rows[j])!==(j>FROM?looksOf(rows[j-1]):null))ol.appendChild(IdentifyNarrow.head(looksOf(rows[j]),rows.size.get(looksOf(rows[j])),CMP.ref));var li=card(rows[j],LV===6&&LEVEL?LEVEL[rows[j]]:LV===6?0:LV,0,KEPT[j]);if(j-FROM<nc)CARD.eager(li);if(!KEPT[j])ol.appendChild(li);lis.push(li);}
  drawn=to;KEPT=[];if(CMP)CMP.ring(lis);
  foot();if(skipped)recount();
  if(lis.length){photos(lis,rows.slice(to,to+Math.min(24,lis.length)).map(function(r){return P.id[r];}));if(CMP&&LOOKS){CMP.fill(lis);lis.forEach(CARD.paint);}}
  if(IO&&!b.hidden){IO.unobserve(b);IO.observe(b);}  // observe again: a tall pane may still show it
}
// the grid from the chosen batch's first card
function turn(){
  FROM=NAV.at();
  if(AB)AB.abort();AB=new AbortController();  // the photos still loading for cards that go
  $('grid').textContent='';drawn=FROM;shown=FROM+LIMIT;KEPT=[];more();
}
function study(){return SP=SP||IdentifyStudy.open({url:CFG.study,status:status,size:CFG.deal,draw:drawIds,count:function(){},active:function(){return BT;},
  close:function(){if(CMP)CMP.close();},track:function(n){track('study-'+n);}}).then(function(t){return ST=t;});}
function mark(lv){[].forEach.call($('tabs').children,function(t){var on=BT?!t.dataset.lv:+t.dataset.lv===lv;t.setAttribute('aria-selected',on);t.tabIndex=on?0:-1;});}
// Draws the chosen level from its first card; STAY (the records replacing the first list) keeps the cards drawn and the scroll.
function paint(){
  if(BAR)BAR.update();mark(LV);
  if(BT){$('grid').removeAttribute('aria-busy');LKF();study().then(function(t){if(BT)t.show();});return;}
  if(SPMISS){$('grid').removeAttribute('aria-busy');empty();return;}
  var x=CFG.levels.filter(function(l){return l[0]===LV;})[0];
  if(GP)GP.draw(LV);else IdentifyGaps.all(LV===3&&!!META.files.rank);  // before any wait for photos: its panel may be open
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
  document.body.classList.toggle('l3',LV===3);  // shell.css holds level 3's late second lines
  if(LV===6)$('sortb').hidden=$('rg').hidden=true;  // its order is the base order, its filters the bar's
  IdentifyFlow.draw(LV);
  empty();
  more();if((LEVEL||$('grid').firstChild)&&!(AREA&&P&&P.wait))$('grid').removeAttribute('aria-busy');if(last)last.remove();NAV.batch();scrollTo(0,STAY?y:0);STAY=false;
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
function redraw(late){if(!SEL)return;if(late===true)STAY=true;build();counts();paint();}  // late: records that arrived, not a choice, keep the scroll. SEL is null while need() waits for a file: its refresh draws what landed meanwhile
function kindName(k){return (CFG.kinds.filter(function(x){return x[0]===k;})[0]||[0,''])[1];}
// the kind control over a tab that shows several kinds; hash kind=
function kinds(){
  IdentifyTabs.kinds($('kind'),(CFG.merge[LV]||[]).map(function(k){return [k,kindName(k),KC[k]||0];}),S.total[LV]||0,TAB[KF]===LV?KF:0,function(k){
    KF=k;IdentifyList.keep('kind',KF||'');track('kind-'+KF);if(MF)redraw();else{SHOWN=null;early();}});
}
function counts(){  // a count the range file or the percentiles will change waits for them (HOLD, set in load): the first list's level 3 number, the loaded default's (S.b3), stays while the address is the one it was drawn for
  if(MF&&!SEL)return;[].forEach.call($('tabs').querySelectorAll('[data-lv]'),function(t){var lv=+t.dataset.lv,e=lv===3&&!GP?S.b3:undefined,no=e===null||S.total[lv]===null,n=e!=null?e:S.total[lv]||0,L=lv===3&&(GP?GP.label():e!=null&&'Best 5%'),w=L&&GP&&RKW&&!RK&&!PC;if(w)PCF();if((HOLD||w&&S.b3!=null)&&S.at===location.hash&&(lv===1||lv===3))return;t.children[1].textContent=no?'':w?'…':I18N.cf.format(n);t.children[1].title=w||no?'':nf.format(n);t.lastChild.textContent=L&&(RK||PC||!GP)?' · '+L.toLowerCase():'';t.classList.toggle('zero',!n&&!w&&!no);});
}
// An empty level here points at the levels that do have records, rather than a dead end. Before the records land an
// empty list means not loaded yet, which the status line says, so the box stays shut.
function syncParentSdm(recIdx){
  if(!window.WtidParent)return;
  if(BT||!META||!META.sdm||!META.sdm.taxa||!TAXA){WtidParent.sdm(null);return;}
  if(recIdx>=0&&P&&P.tax&&P.tax[recIdx]<TAXA.length){
    var tx=P.tax[recIdx],sl=META.sdm.taxa[tx];
    if(sl){var ok=!P.wait&&P.lonlat;WtidParent.sdm(sl,TAXA[tx][0],ok?P.lonlat[2*recIdx+1]:null,ok?P.lonlat[2*recIdx]:null);return;}
  }
  if(S.picks&&S.picks.length===1&&!S.picks[0].not){
    var r=TAXA.findIndex(function(t){return t[2]===S.picks[0].id;}),s2=r>=0&&META.sdm.taxa[r];
    if(s2){WtidParent.sdm(s2,TAXA[r][0]);return;}
  }
  WtidParent.sdm(null);
}
function resolveSpecies(sp){
  var q=String(sp||'').trim().toLowerCase().replace(/-/g,' ');
  if(!q||!TAXA)return null;
  for(var i=0;i<TAXA.length;i++)if(TAXA[i][0].toLowerCase()===q)return {id:TAXA[i][2],not:false};
  for(var j=0;j<TAXA.length;j++)if(TAXA[j][1]&&TAXA[j][1].toLowerCase()===q)return {id:TAXA[j][2],not:false};
  return null;
}
function empty(){
  if(SPMISS){
    $('grid').textContent='';$('more').hidden=true;$('fin').hidden=true;
    var p=el('span',null,'No records needing ID in __REGION__ right now for '),
      nm=el('i',null,SPMISS),dot=document.createTextNode('. '),
      btn=el('button',null,'Show all species');
    nm.setAttribute('data-raw','');btn.type='button';
    btn.onclick=function(){SPMISS='';rewrite(function(x){return /^species=/.test(x);},[]);refresh();};
    $('none').replaceChildren(p,nm,dot,btn);$('none').hidden=false;return;
  }
  if(!LEVEL){$('none').hidden=true;return;}
  var others=CFG.levels.filter(function(l){return l[0]!==LV&&(S.total[l[0]]||S.total[l[0]]===null);}).map(function(l){return [l[0],l[1],S.total[l[0]]];});
  $('none').hidden=!!(view[LV]||[]).length;if($('none').hidden){$('none').textContent='';return;}
  // the map's advice (zoom out) does not fit an observer's empty list
  if(!others.some(function(l){return l[2];})&&UF&&UF.active()&&UF.flags().split(',').indexOf('observer')>=0)return IdentifyTabs.nobody($('none'),S.user,UF.first,!!P.all);
  IdentifyTabs.none($('none'),others,choose);
}
function choose(lv){
  LV=lv;mode(false);track('tab-'+lv);
  IdentifyList.level(lv);
  if(!MF){SHOWN=undefined;return early();}if(lv===6&&P.all)return IdentifyListed.whole();  // its first list
  if(R)R.level(lv);if(R||lv===6)redraw();else paint();  // All needing ID builds its list only while it shows
}
// The data of a card's "Why this card?" (identify_why.js): its level and rule, its place (level 3), the look-alike, the range words and what the weights and filters did.
function explain(i,lv){
  var l=lv===5?KIND?KIND[i]:KF||CFG.merge[5][0]:lv,lk=looksOf(i),k=IdentifyTabs.key(lv,l),lvl=CFG.levels.filter(function(x){return x[0]===lv;})[0],w=GP?GP.why(i,lv):[[],[]],
    r=R&&(lv===3?lk&&R.says(i,3):R.says(i,lv)),pc=lv===3?(RK?(RK[i]+1)/N3:PC&&PC[i]?PC[i]/100:null):null;
  return {rule:k&&lvl?[lv===5?kindName(l):lvl[1],k]:null,pct:pc,look:lk&&(lv===2||lv===3||lv===5)?[lv===3?'Looks most like':'Looks more like',lk]:null,
    range:r&&r!=='Range map'?[lv===3?'':'Label’s range',r]:null,by:w[0],kept:w[1]};
}
function tabs(){
  IdentifyTabs.tabs($('tabs'),CFG.levels,function(lv){if(MF||FIRST)choose(lv);});
  IO=window.IntersectionObserver&&new IntersectionObserver(function(es){
    if(es.some(function(x){return x.isIntersecting;})){shown+=LIMIT;more();}},{rootMargin:'480px'});
  $('more').onclick=function(){
    var prev=$('grid').children.length,had=document.activeElement===$('more');
    shown+=LIMIT;more();
    var first=$('grid').children[prev];
    if(first&&(had||$('more').hidden))first.focus();
  };
  $('unpick').onclick=function(){pick([]);};
  $('go').addEventListener('click',function(){track('batch-'+LV+(KF?'-'+KF:''));});
  $('prev').onclick=function(){NAV.step(-1);};$('next').onclick=function(){NAV.step(1);};
}
function refresh(){
  if(IdentifyListed.left(P,META.admin1&&META.admin1[PROV]))return;if(PROV>=0&&!ADM&&ADMF||AREA&&P.wait)return need();  // a province or an area is picked and its file not in: never draw the list without it
  LV=LV||IdentifyList.saved(CFG.levels);if(LV===6&&P.all)return IdentifyListed.whole();
  select();build();var kept=0,lev=0;
  for(var i=0;i<P.n;i++)if(SEL[i]){kept++;if(LEVEL[i])lev++;}
  S.kept=kept;
  // the leading number is the in-view count, which the split view's "to identify" reads
  status((P.all&&(kept=S.total[6]),kept==null?'':nf.format(kept)+(VIEW?' in view':' records')+' · ')+nf.format(lev)+' ');
  var why=el('a',null,'in a level');why.href='#about';why.onclick=function(e){e.preventDefault();$('about').open=true;$('about').scrollIntoView({block:'nearest'});};
  $('status').append(why,MORE.size?' · '+PER_SPECIES+' per species':'');
  counts();if(WW)WW.sync();$('unpick').hidden=SPLIT||!S.picks.length;
  if(SPJUMP){SPJUMP=false;if(!(view[LV]||[]).length){var f=IdentifyList.first(CFG.levels,S.total);if(f&&f!==LV){LV=f;IdentifyList.level(LV);}else if(S.total[6]&&LV!==6){LV=6;IdentifyList.level(6);if(P.all)return IdentifyListed.whole();else build();}}}
  if(!LV)LV=IdentifyList.first(CFG.levels,S.total);
  syncParentSdm(-1);
  if(SPMISS){empty();return;}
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
  var id=FIRST?FIRST.P.id:[],tax=FIRST?FIRST.P.tax:[],lk=FIRST?LOOKS.lo:[];IdentifyPool.columns(F,id,tax,lk,MORE);
  if(FIRST){FIRST.P.n=id.length;Object.assign(FIRST.s,F.s);TAXA=TAXA.concat(I18N.taxa(F.taxa,F.fr));
    LOOKS={names:LOOKS.names.concat(F.looks),lo:lk,hi:new Uint8Array(id.length)};if(CMP)CMP.data(TAXA,FIRST.P.tax);return early();}F.P={id:id,tax:tax,n:id.length};TAXA=I18N.taxa(F.taxa,F.fr);LOOKS={names:F.looks,lo:lk,hi:new Uint8Array(id.length)};  // lo holds the whole index
  // one group is a state the second file holds
  var g=/^groups=[^&]*$/.test(sel())?decodeURIComponent(sel().slice(7)):'';if(META.groups.indexOf(g)<0)g='';
  F.groups=MapGroups.sum(META,F.groups);FIRST=F;if(F.groups)IdentifyBar.row(META,F.groups,nf,g,SPLIT?null:only);
  if(!SPLIT){P=F.P;compare();$('sortb').hidden=false;$('sortb').dataset.name=IdentifyGaps.label();POOL.land();}
  early();  // the life-form row with the first cards; then the open card's panel, one not drawn joining them as in Batches
  if(CMP){CMP.reopen(WANT,function(id){var li=card(-1,0,id);$('grid').prepend(li);photos([li]);return li;});WANT=null;}
}
// a life form pressed before the records land: its first list, All's when it was the one shown
function only(g){
  var k=g?'groups='+encodeURIComponent(g):'',was=sel();PEND=null;
  rewrite(function(x){return /^groups=/.test(x);},k&&k!==was?[k]:[]);again();SYNC.send();
}
// The first list of the selection while the records load, when it is one built (no filter or one group) with no area, lasso,
// photo search or range toggle, and a map view that takes in every record: the split view's map posts its view on load,
// beside a phone it is hidden and posts ''. Any other selection waits for the records, but the address's province alone, which has its own file (IdentifyList.prov).
function early(){
  var h=location.hash.slice(1),b=FIRST.bbox,I=VIEW&&SpaceMask.areaIndex(VIEW),sv=IdentifyList.saved(CFG.levels),six=(sv||CFG.levels[0][0])===6,pv=MPROV===null?IdentifyList.prov(h):'',
    s=(!six||!CFG.bc&&!VIEW&&!PIDS&&IdentifyList.plain(h))&&!AREA&&!MPROV&&!KEEPIDS&&!SUBIDS&&!/(^|&)(area|out|rg|species)=/.test(h)&&(!VIEW||I&&[[0,1],[2,1],[2,3],[0,3]].every(function(c){
      return MapArea.inside(I,b[c[0]],b[c[1]]);}))&&FIRST.s[sel()+(pv&&sel()?'&':'')+pv]||null;
  if(six&&s&&!s.rows[6])s=null;  // All needing ID: the national default's list only, and only a first file that holds it
  if(!s&&POOL.settled()||s&&!POOL.plain())POOL.want();
  if(s===SHOWN)return;SHOWN=s;P=s&&FIRST.P;$('grid').setAttribute('aria-busy',String(!s));if(!SPLIT)IdentifyBar.press(META,sel(),s&&pv);
  if(!s){view=[];if(sv)mark(sv);$('grid').textContent='';$('none').hidden=$('fin').hidden=$('more').hidden=$('batch').hidden=true;
    [].forEach.call($('tabs').querySelectorAll('[data-lv] b'),function(t){t.textContent='';});say();return;}
  // a tab of several kinds starts as its first kind's list (or the chosen kind's), its count their sum
  view=s.rows.slice();S.total=s.total.slice();KC=s.total.slice();MINE=[];S.b3=IdentifyGaps.early(s.best);S.at=location.hash;
  Object.keys(CFG.merge).forEach(function(tb){var ks=CFG.merge[tb];
    S.total[tb]=ks.reduce(function(x,k){return x+(s.total[k]||0);},0);view[tb]=s.rows[KF&&TAB[KF]===+tb?KF:ks[0]];});
  view=view.map(function(r,lv){var v=r.slice(),ks=TAB[KF]!==lv&&CFG.merge[lv];if(lv<6)IdentifyGaps.lead(v,P.id,r.n);  // in the visitor's own order, as the records will be
    v.n=ks?ks.reduce(function(x,k){return x+(s.rows[k]?s.rows[k].n:0);},0):r.n;return v;});  // the tab's cards: the records bring its other kinds
  var g=/^groups=(.*)/.exec(sel());S.total[6]=g?(FIRST.groups||[])[META.groups.indexOf(decodeURIComponent(g[1]))]:pv?s.total[6]:META.shards.reduce(function(x,h){return x+h.n;},0);  // All needing ID: the pool, or its one group or province
  counts();
  if(!LV)LV=IdentifyList.saved(CFG.levels)||IdentifyList.first(CFG.levels,S.total);
  say();paint();$('sortb').hidden=LV===6||SPLIT;
}
// A selection: the dates, months, groups, show only, accuracy and taxa out of a hash string; the area only when asked.
function take(str,withArea){
  var qs=new URLSearchParams(str),r=MF.read(qs),sp=qs.get('species');
  ['up','lo','hi','months','groups','only','acc','picks','user','umode','umin'].forEach(function(k){S[k]=r[k];});
  if(sp&&!S.picks.length&&TAXA){
    var hit=resolveSpecies(sp);
    if(hit){S.picks=[hit];SPMISS='';SPJUMP=true;rewrite(function(x){return /^(species|taxa)=/.test(x);},['taxa='+hit.id]);}
    else{SPMISS=sp;}
  }else if(!sp){SPMISS='';}
  if(withArea){AREA=r.area;PROV=META.files.admin1?META.admin1.indexOf(MPROV!==null?MPROV:qs.get('prov')):-1;}
  TF=TX.filter(TAXA,S.picks);
  if(P)refresh();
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
function where(rings,h){AREA=rings;rewrite(function(x){return /^(area|park|bcpark)=/.test(x);},h?[h]:[]);refresh();}function prov(k){if(k!==undefined){PROV=k;rewrite(function(x){return /^prov=/.test(x);},k<0?[]:['prov='+encodeURIComponent(META.admin1[k])]);refresh();}return PROV;}  // the province picked (META.admin1's index, -1 none), in the address by name
// refresh() once the file it waits for is in: the records' places under an area, else the provinces (read on first need; a failed file drops the pick, as a missing one never offered it)
function need(){$('grid').setAttribute('aria-busy','true');
  if(AREA&&P.wait){status('Reading the places…');P.place().then(refresh,function(e){$('grid').removeAttribute('aria-busy');failed(e,refresh);});return;}
  status('Reading the provinces…');ADMF().then(function(b){if(!setadm(b)&&PROV>=0){PROV=-1;$('prov').value=-1;rewrite(function(x){return /^prov=/.test(x);},[]);}refresh();});
}
function setadm(b){return ADM=b&&b.byteLength===P.n?new Uint8Array(b):null;}  // a file of another size names other records
function key(){return MF?MF.write(S).join('&'):PEND||'';}
function wkey(){return META.files.admin1?[key(),'prov='+(PROV>=0?encodeURIComponent(META.admin1[PROV]):'')].filter(Boolean).join('&'):key();}  // the Where map's: the province too, empty for none
function idsOf(){var out=[];for(var i=0;SEL&&i<P.n;i++)if(SEL[i])out.push(P.id[i]);return out;}
function inbox(){
  addEventListener('message',function(e){
    var d=e.data;if(e.origin!==location.origin||e.source!==parent||!d)return;
    if(d.type==='wtid-area'&&typeof d.area==='string'){AREA=d.area;again();}
    else if(d.type==='wtid-view'&&typeof d.area==='string'){if(d.area!==VIEW){VIEW=d.area;soon();}}  // '' is no cut
    else if(d.type==='wtid-keep'&&(d.ids===null||d.ids instanceof Uint32Array)){KEEPIDS=d.ids&&d.ids.slice().sort();again();}
    else if(d.type==='wtid-projects'){PIDS=d.ids instanceof Uint32Array?d.ids:null;again();}  // the map's projects
    else if(d.type==='wtid-prov'&&typeof d.prov==='string'){MPROV=d.prov;if(MF&&META.files.admin1)PROV=META.admin1.indexOf(MPROV);again();}  // the map's province, by name, '' for none; null until it says, and the address's until then
    else if(d.type==='wtid-record'){if(CMP)CMP.pick(d.id);else RING=d.id;}  // the map's or the photo space's pick; one made before the records landed is ringed once they have
    else if(d.type==='wtid-subset'&&(d.ids===null||Array.isArray(d.ids))){SUBIDS=d.ids&&Uint32Array.from(d.ids).sort();again();}  // the photo search's hits
  });
  SYNC=MapFilter.sync({key:key,apply:function(str){if(MF){clearTimeout(TK);TK=setTimeout(function(){take(str,false);},60);}else{PEND=str;again();}},hash:false});
  addEventListener('hashchange',function(e){if(IdentifyList.same(e.oldURL,e.newURL))return;if(GP)GP.reread();if(WW)WW.sync();if(MF)take(location.hash.slice(1),true);else again();});  // a new address (Clear filters, back) sets every filter
}
async function load(){
  status('Reading the map data…');
  MapGroups.watch();var mp=L.fetchMapMeta(MAP,fetch).then(MapGroups).then(function(m){var p=new URLSearchParams(location.hash.slice(1)).get('prov');if(p!==null&&(m.admin1||[]).indexOf(p)<0)IdentifyList.keep('prov');return m;}),drawn_=POOL.first(CFG.first,mp);  // the bulk files wait for the first cards' paint, then their first row's photos, then a need for them; a province the map does not name leaves the address, which shows Canada
  META=await mp;
  WW=IdentifyWWW({value:META.value,place:META.place_id,invasive:META.invasive,taxa:function(){return TAXA;},look:function(i){return looksOf(i)||(P.tax[i]<TAXA.length&&TAXA[P.tax[i]]?TAXA[P.tax[i]][0]:null);},why:whyOf,redraw:function(){if(MF)redraw();else POOL.want();}});  // the suggestion, else the record's own taxon
  if(SPLIT)POOL.want();await drawn_;var F,d,part;  // the split view counts and filters every record from the start
  while(!d){
    await POOL.gate();await CARD.row(2e4);part=!SPLIT&&IdentifyListed.serves(META,LV||IdentifyList.saved(CFG.levels));F=POOL.files(META,part);
    // the varied file is the farthest-first order (level 3's default order weighs variety), rare the rarity weight's: both optional, and waited for only when this address orders by them; level 3 opens on its rank
    var h=location.hash,l3=IdentifyList.saved(CFG.levels)===3,w=l3&&SHOWN,rec=part?F.listed():F.shards(),no=function(){},T=Promise.all([rec,new Promise(function(r){setTimeout(r,3e3);})]).then(no,no),lt=function(k){return w&&META.files[k]?Promise.race([F.opt(k),T]):null;};try{d=await Promise.all([rec,F.taxa(),F.file('levels'),l3?F.opt('rank'):null,l3||/[#&]base=var/.test(h)?F.opt('varied'):null,/[#&]pri=[^&]*rare/.test(h)?F.opt('rare'):null,/[#&]prov=/.test(h)?F.opt('admin1'):null,part&&/[#&]area=/.test(h)?F.file('places'):null,lt('range'),lt('fit'),lt('looks'),lt('why')]);}  // lt: level 3's count reads its ranges, fits and suggestions (the cards per species), its cards say their runner-up, and drawn without them it moves: the first cards stay until they are in, 3 s at most, so a file that never answers holds nothing up
    catch(e){POOL.fail();$('grid').removeAttribute('aria-busy');failed(e,function(){POOL.want();});if(CMP)CMP.again();}  // the first cards stay, and Retry or the next press asks again
  }
  HOLD=!!META.files.range;var VR=null,RR=null,rg=F.opt('range'),ftp=META.files.fit?F.opt('fit'):null;  // no range maps without range; fit: level 3's fits-the-suggestion bits
  function lk(){return F.opt('looks');}function rk(){return F.opt('rank');}  // level 3 by score bucket without the rank
  ADMF=function(){return F.opt('admin1').then(function(b){if(!b)F.drop('admin1');return b;});};  // read when a province is picked (the address's at once): no province filter without it, asked again after a failure
  function ok(f){try{f();}catch(e){console.error(e);}}function rank(b){var r=D.rank(b,KIND);if(r){RK=r[0];N3=P.prov?P.prov.n3:r[1];}return !!r;}function rng(b){if(b&&!R)R=IdentifyRanges(b,{P:P,sdm:META.sdm,name:function(i){return P.tax[i]<TAXA.length&&TAXA[P.tax[i]]?TAXA[P.tax[i]][0]:null;},look:looksOf,code:lookCode,fit:function(i){return LOOKS&&!P.wait||!FT?null:FT[i];},ver:function(){return P.wait?FT:LOOKS||FT;},redraw:redraw});}
  P=part?IdentifyListed.pool(d[0],d[2],META,D.byId,function(){return F.file('places');},d[7]):L.pool(d[0],META.bbox);BYID=P.byId||D.byId(P);setadm(d[6]);TAXA=d[1];LOOKS=null;LKS=false;
  var lvs=D.levels(d[2],P.n,TAB,SUBK);LEVEL=lvs.level;KIND=lvs.kind;SUB=lvs.sub;Q=lvs.q;
  rank(d[3]);if(d[9])FT=D.fit(d[9],KIND);ok(function(){if(d[10]){LOOKS=D.looks(d[10],0,KIND);LKS=true;if(d[11])WHY=D.looks(d[11],1,KIND);}});VR=D.varied(d[4],P.n);RR=D.rare(d[5],P.n)||(F.has('rare')?0:null);var ftd=ftp?ftp.then(function(b){FT=D.fit(b,KIND);}):Promise.resolve();
  GP=IdentifyGaps({P:P,groups:META.groups,keep:function(i){return LEVEL[i]>0;},band:function(i){return IdentifyNarrow.band(RK[i],N3);},
    pct:function(i){return RK?(RK[i]+1)/N3:PC?PC[i]/100:null;},hasRank:function(){return !!RK;},
    conf:function(i,lv){return RK&&lv===3?3-IdentifyNarrow.band(RK[i],N3):Q[i]*3/(STEPS-1);},
    cont:function(i,lv){return RK&&lv===3?1-RK[i]/N3:Q[i]/(STEPS-1);},
    fine:function(i,lv){return RK&&lv===3?-RK[i]:Q[i];},
    flag:function(i,inv){return LKS&&WW?WW.flag(i,inv):0;},risk:function(i){return LKS&&WW?WW.score(i):0;},hasOut:function(){return !!R;},out:function(i){return R?R.outside()[i]:0;},
    mayVary:function(){return !!META.files.varied;},hasVaried:function(){return !!VR;},varied:function(){return VR;},hasRare:function(){return !!RR;},mayRare:function(){return !!META.files.rare;},needRare:rrf,rare:function(){return RR;},
    redraw:redraw});  // a failed or missing checklist leaves every gap at 0
  X=IdentifyUnconfirmed({P:P,taxa:TAXA,ranks:META.ranks,area:function(){return AREA;},redraw:redraw});
  // Not yet identified by me asks iNaturalist within the pool's extent: Identify has no map viewport of its own
  var b=META.bbox;UF=userFilter({S:S,meta:META,get:function(f){return get(new URL(f,MAP));},taxa:function(){return TAXA;},changed:user,
    bounds:function(){return {w:b[0],s:b[1],e:b[2],n:b[3]};}});
  compare();
  MF=MapFilter(META);Object.assign(S,MF.read(new URLSearchParams()));  // the defaults, until the address is read
  OX=IdentifyOnly({META:META,mf:MF,P:function(){return P;},taxa:function(){return TAXA;},range:function(){return R;},rewrite:rewrite,changed:function(late){var was=STAY;if(late)STAY=true;refresh();if(late)STAY=was;},embedded:SPLIT,get:function(f){return get(new URL(f,MAP));}});
  BAR=IdentifyBar({record:openRec,rewrite:rewrite,S:S,META:META,mf:MF,nf:nf,taxa:function(){return TAXA;},P:function(){return P;},tf:function(){return TF;},mask:atLevel,all:kept,tab:function(){var l=CFG.levels.filter(function(x){return x[0]===LV;})[0];return {name:l?l[1]:'',has:function(i){return LV===6||(LV?LEVEL[i]===LV:LEVEL[i]>0);}};},changed:put,blocked:function(){return !!(PROV>=0||AREA||VIEW||KEEPIDS||SUBIDS||PIDS||UF.active());},placed:function(){return !!(PROV>=0||AREA||PIDS||OX.on());},
    where:where,prov:prov,admin1:function(){return META.files.admin1?META.admin1:null;},get:function(u){return get(new URL(u,MAP));},map:MAP,key:wkey,user:function(){var u=IN.user();return u?u.login:IdentifyProgress.login();},signin:IN.on?function(){IN.start();}:null,leave:function(){if(BT)choose(LV);},embedded:SPLIT,
    prio:{w:function(){return GP.weights();},gap:function(){return GP.tiers();},out:function(){return R&&R.outside();}}});
  RKF=function(){if(RK||F.has('rank'))return;LKF();Promise.all([rk(),lk()]).then(function(d){var ok=rank(d[0]);RKW=false;ok&&LV===3?redraw(true):(rebuild(),counts());});};  // the count waits until the rank is read, not just fetched
  PCF=function(){if(RK||F.has('rank')||PC||F.has('pct'))return;if(!META.files.pct)return RKF();if(!ftp)LKF();Promise.all([F.opt('pct'),ftd]).then(function(d){if(!(PC=D.pct(d[0],KIND)))return RKF();return FT?0:(LKF(),lk());}).then(function(){if(PC){RKW=false;rebuild();counts();}});};  // the count needs the percentiles, not the rank, so the rank waits for level 3
  var lkd=false;LKF=function(){if(lkd)return;lkd=true;if(P.wait)P.place().then(function(){if(LV===3&&!FT)redraw(true);},function(){});lk().then(function(b){LKS=true;if(!b){if(LV===3&&WW){STAY=true;redraw();}return;}LOOKS=D.looks(b,0,KIND);retitle();
    var cs=[].slice.call($('grid').querySelectorAll('.card'));CMP.fill(cs);cs.forEach(CARD.paint);CMP.again();if(BT)paint();
    if(LV===3){STAY=true;redraw();}else rebuild();});};  // level 3's cap reads the suggestions; LKS: at-risk ranks only once they settle, so the order does not jump when they land, and falls back to each record's own taxon when there are none
  var co=CMP.open;CMP.open=function(li){LKF();if(li&&li.dataset&&li.dataset.i)syncParentSdm(+li.dataset.i);return co.apply(this,arguments);};if(WW.active()||CMP.shown())LKF();
  ok(function(){rng(d[8]);});if(R)R.level(LV||IdentifyList.saved(CFG.levels),true);STAY=!!SHOWN;take(location.hash.slice(1),AREA==='');
  F.opt('varied').then(function(b){if(!VR&&(VR=D.varied(b,P.n))&&(LV===3||/[#&]base=var/.test(location.hash)))redraw(true);});
  function rrf(){F.opt('rare').then(function(b){if(RR)return;RR=D.rare(b,P.n)||0;if(RR&&GP.weights().rare)redraw(true);else if(LV<6)GP.draw(LV);});}  // the rarity file waits for a rarity weight (RR: null not asked, 0 failed)
  if(PEND!==null){take(PEND,false);PEND=null;}// the places wait for a reader: the look-alikes (level 3's range fit by cell), an area, a range map, a suggested place; a failure is said, and asked again, only when an area needs them
  var wl=WANT&&document.querySelector('.card[data-id="'+WANT+'"]');if(wl){CMP.open(wl);WANT=null;}
  if(RING!==null){CMP.pick(RING);RING=null;}  // a first card opened before the records landed, if the records kept it; else the range path below puts it first
  function retitle(){[].forEach.call($('grid').children,function(li){var t=li.querySelector('.title');if(t&&li.dataset.i){t.replaceWith(title(+li.dataset.i,+li.dataset.lv));CARD.face(li);}});}
  WHYF=function(){WHYF=null;if(WHY)return;  // the runner-up file is large and only level 3 shows it: fetched once its first cards are drawn
    Promise.all([lk(),F.opt('why')]).then(function(b){if(b[0]&&b[1]){WHY=D.looks(b[1],1,KIND);if(LV===3){retitle();if(GP.risk()){STAY=true;redraw();}}}});};
  if(LV===3&&!BT)setTimeout(WHYF,0);rg.then(PCF,PCF);  // the percentiles and look-alikes follow the records in the background: level 3's count reads both
  Promise.all([rg,ftd]).then(function(d){var b=d[0];HOLD=false;if(!b)counts();  // Canada has no range file: a record's link opens without it
    rng(b);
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
  POOL.landed();
}
var KD=/(?:^|&)kind=(\d)/.exec(location.hash.slice(1));KF=KD&&TAB[+KD[1]]?+KD[1]:0;
function start(){
  tabs();inbox();IdentifyProgress($('prog'),$('today'));IdentifyFlow.keys({level:function(){return BT?0:LV;},more:function(){shown+=LIMIT;more();}});
  signin();WANT=IN.card();
  var rec=/(?:^|&)record=(\d+)(?:&|$)/.exec(location.hash.slice(1));
  if(CFG.study){
    // Batches only when the link names them (#lvl=b), never as the default; an address that goes in or out of them starts afresh
    var lots=function(){return !CFG.map||/(?:^|&)lvl=b(?:&|$)/.test(location.hash.slice(1));};if(lots()){mode(true);paint();}addEventListener('hashchange',function(){if(lots()!==BT)location.reload();});
  }
  if(!CFG.map)document.body.classList.add('nomap');
  if(BT||!CFG.map){
    // Batches never read the pool (68 MB for Canada): the panel compares with the taxon iNaturalist gives the record; #record=<id> (a shared link) opens on its card
    CMP=IdentifyCompare({inat:IN,similar:CFG.similar,place:CFG.place,taxa:[],tax:[],look:function(){return null;},obs:function(id){return CACHE.get(id);},lend:CARD.lend,end:ended});if(rec)WANT=+rec[1];
    // the replies to the viewer's IDs, counted in the sign in line; its rows need the pool, so only the person is handed over
    IdentifySuggest({S:{},META:{},user:function(){var u=IN.user();return u?u.login:'';}});document.dispatchEvent(new Event('wtid-person'));
    status(CFG.study?'':'No records to show yet.');return;}
  // the count of replies in the sign in line, until the search bar's own takes over
  if(!SPLIT){IdentifySuggest({S:{},META:{},user:function(){var u=IN.user();return u?u.login:'';},show:function(){POOL.want($('rep').querySelector('button'));return false;}});document.dispatchEvent(new Event('wtid-person'));}
  $('grid').setAttribute('aria-busy','true');load().catch(function(e){$('grid').removeAttribute('aria-busy');failed(e,function(){location.reload();});});  // busy until the first cards, the empty state or an error: the count says Loading
}
if(IN.on&&/[?&](code|error)=/.test(location.search))IN.finish().then(function(left){if(!left)start();});else start();
})();
