// The Identify search bar: What, When, Where and Who, each opening its own panel under its segment. The panels are the map's
// controls, shared: the taxon picker and groups list (What), the dates, months and histograms (When) and the area
// live map and its area tools (Where). A change writes S and calls changed(), so the cards follow at once. A phone (760px
// and under) has one Filters button in the life-form row, with how many are set: a full-screen sheet holds At risk and Introduced,
// then the four panels as accordion sections, one open at a time.
// Keys: Left and Right move between the segments, an open panel follows the focus, Tab walks from a segment into its
// panel, Esc closes it and returns to the segment, a click outside closes it.
// IdentifyBar(o), o {S, META, mf (MapFilter(META)), nf, taxa(), P(), tf() (the taxon filter), mask(st) (1 per record
// st keeps at the chosen level), all(st) (the same at every level), tab() ({name, has(i)}: the chosen
// level), changed() (S changed), rewrite(drop, add) (the address's tokens), where(rings, hash) (the area changed), get(url), user() (the viewer's login: the iNaturalist sign in, else the progress box's, else ''), leave() (out of Batches), record(id, shut) (a record clicked in the Where map: open it, calling shut() first when it can), map (the map
// page's address), key() (the selection as text), prio (Prioritize's, for the What suggestions: identify_suggest.js), embedded}.
// Returns update(), called after every selection and level change. Needs map_taxa.js, map_chips.js, map_area.js,
// group_list.js, map_hist.js, map_time.js, map_only.js, identify_where.js and identify_suggest.js.
var IdentifyBar=(function(){
'use strict';
var NAMES=['What','When','Where','Who'];
function $(id){return document.getElementById(id);}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function nm(META,g){return (META.names[g]||g).replace(/ \([^)]*\)$/,'');}
// The life-form row above the bar: All, then one tab per group, largest first and the catch-alls last, then Combine. A tab is the group's icon
// (iNaturalist's, group_icons.js) in its map colour, toned down; the strip under the row is every record on the page split
// by group in the same order and colours, whatever is filtered, and a group picked or pointed at takes its full colour in
// both. A tab or its segment shows its group alone and a second click clears it. Several groups, or leaving one out, are
// the What panel's: Combine opens it and names how many it picked, and the row lights every group picked, strikes those left out.
// IdentifyBar.row(META, allc (the records per group), nf, g0 (the one group picked, '' none)) draws it before the records land, from
// the first lists' totals (pool_levels.py), a tab calling pick(g) until the bar takes them (disabled without pick); the bar draws it itself without.
var PHONE=matchMedia('(max-width:760px)'),REST=/^(Animalia|Unknown)$/,NS='http://www.w3.org/2000/svg',ROW=null,
  SHORT={Tracheophyta:'Vascular',Fungi:'Fungi',Bryophytes:'Mosses',Arachnida:'Spiders',Algae:'Algae',Chromista:'Kelp'};  // a tab's word, its full name its accessible name
function cat(META,allc,g,j){
  var b=el('button','cat'),v=document.createElementNS(NS,'svg'),p=document.createElementNS(NS,'path');
  b.type='button';b.disabled=true;v.setAttribute('viewBox','0 0 512 512');v.setAttribute('aria-hidden','true');
  p.setAttribute('d',GROUP_ICONS[g||'All']||GROUP_ICONS.Unknown);p.setAttribute('transform','translate(0 480) scale(1 -1)');v.appendChild(p);
  if(g)b.style.setProperty('--c','rgb('+MapFilter.color(g,j).join(',')+')');
  b.append(v,el('span',null,g?SHORT[g]||nm(META,g):'All'));
  if(g&&SHORT[g])b.setAttribute('aria-label',nm(META,g));  // the tooltip, its full name and counts, comes with the records: cats()
  if(g){
    var s=el('i');s.style.flexGrow=allc[j];s.dataset.k=nm(META,g);s.style.setProperty('--c',b.style.getPropertyValue('--c'));
    $('mix').appendChild(s);
    s.onmouseenter=function(){b.classList.add('hot');};s.onmouseleave=function(){b.classList.remove('hot');};
    b.onmouseenter=b.onfocus=function(){s.classList.add('hot');};
    b.onmouseleave=b.onblur=function(){s.classList.remove('hot');};
  }
  $('cats').appendChild(b);return {g:g,j:j,b:b,s:s};
}
function row(META,allc,nf,g0,pick){
  var G=META.groups,m=el('button','cat more'),cs=[cat(META,allc,null,-1)].concat(G.map(function(g,k){return k;}).sort(function(a,b){return REST.test(G[a])-REST.test(G[b])||allc[b]-allc[a]||a-b;}).map(function(k){return cat(META,allc,G[k],k);}));
  cs.forEach(function(t){t.b.setAttribute('aria-pressed',String(t.g?t.g===g0:!g0));
    if(pick){t.b.disabled=false;t.b.onclick=function(){pick(t.g);};if(t.s)t.s.onclick=t.b.onclick;}});
  m.type='button';m.disabled=true;m.setAttribute('aria-controls',PHONE.matches?'bsheet':'pwhat');m.setAttribute('aria-pressed','false');
  m.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="2.4"/><circle cx="15" cy="17" r="2.4"/></svg><span></span><b class="fn" hidden></b>';m.children[1].textContent=PHONE.matches?'Filters':'Combine';
  $('cats').after(m);  // outside the scroller, always in reach
  $('mixn').textContent=nf.format(META.n)+' records to identify';
  // the row fades at the side it scrolls on to, so the tabs past the edge are seen to be there
  var c=$('cats'),edge=function(){var m=c.scrollWidth-c.clientWidth;c.classList.toggle('l',m>1&&c.scrollLeft>1);c.classList.toggle('r',m>1&&c.scrollLeft<m-1);};
  edge();addEventListener('resize',edge);c.addEventListener('scroll',edge,{passive:true});
  return (ROW={cats:cs,more:m});
}
function make(o){
var S=o.S,META=o.META,MF=o.mf,G=META.groups,LAST=MF.LAST,iso=MF.iso,bar=$('bar'),SH=$('bsheet'),phone=PHONE,
  SEG=NAMES.map(function(n){var b=$('b'+n.toLowerCase());return {b:b,p:$('p'+n.toLowerCase()),l:b.querySelector('b')};}),
  cur=-1,CUM=null,SUB=null,TC,TOT=null,GM=null,A=null,ACC=[];
SEG[2].b.hidden=o.embedded;  // the split view's map beside it holds the area
// Clear filters: the address without them, read back by the hashchange; the focus goes to What, or to Filters on a phone. Explore has its own.
var FC=$('fclear');if(o.embedded)FC.remove();else WtidCarry.clear(FC,function(t){location.hash=t.join('&');LBL=null;A.clear();if(W.live())W.reset();(SH.open?ACC[0].h:phone.matches?MORE:SEG[0].b).focus();},function(on){SET=on.length;badge();});
var SET=0;
function badge(){
  if(!MORE)return;
  var k=document.querySelector('.sbody>#kind:not([hidden]) .segb:first-child[aria-checked=false]'),n=phone.matches?SET+(k?1:0):0,b=MORE.lastChild;b.hidden=!n;b.textContent=n?' '+n:'';
  if(n)MORE.setAttribute('aria-label','Filters '+n+' set');else MORE.removeAttribute('aria-label');
}

// What: the taxon picker and its shortcuts, then the groups list with the groups filter left out of its counts, then the Show only
// chips and the location accuracy (the projects box is the app's, identify_only.js)
var PK=TX.picker({input:$('q'),list:$('sugg'),msg:$('qn'),get picks(){return S.picks;},ranks:META.ranks,nf:o.nf,taxa:o.taxa,
  counts:function(){var p=o.P();return TX.counts(o.taxa(),p.tax,p.n,p.all&&p.all.taxa);},onChange:o.changed});
var GL=GroupList({box:$('groups'),bar:$('gbar'),keep:$('gkeep'),mine:$('mine'),S:S,META:META,nf:o.nf,changed:o.changed,taxa:o.taxa,P:o.P,
  pass:function(){return GM;},inside:function(r){var f=o.tf();return !!f.inc&&f.inc[r]===1;},pk:function(){return PK;},quiet:true});
var CL=MapOnly.clades({S:S,box:$('clades'),wrap:$('cladebox'),pk:PK,presets:META.presets||[],refilter:o.changed}),
  OL=MapOnly({S:S,META:META,mf:MF,box:$('flagbox'),flags:$('flags'),acclbl:$('acclbl'),acc:$('acc'),accr:$('accr'),refilter:o.changed});
MapGroups.ui(META,$('gmode'));
$('gall').onclick=function(){S.groups={};GL.show();o.changed();};
function tally(){
  var P=o.P(),c=new Uint32Array(G.length),i;
  GM=o.mask(Object.assign({},S,{groups:{}}));
  for(i=0;i<P.n;i++)if(GM[i])c[P.grp[i]]++;
  if(!ALLC&&P.all)ALLC=P.all.groups;
  if(!ALLC){ALLC=new Uint32Array(G.length);for(i=0;i<P.n;i++)ALLC[P.grp[i]]++;}
  cats(c);return c;
}
function counts(){var c=tally();GL.set(c);scope(c);}
// The groups list counts the chosen tab's records before the tab's own cuts (Best x%, range, per species): its line names the tab,
// and the tab's count when that differs (blank while level 3 waits for its rank)
function scope(c){
  var t=o.tab(),n=0,j,b=[].filter.call(document.querySelectorAll('#tabs [data-lv]'),function(x){return I18N.raw(x.firstChild)===t.name;})[0],
    k=b?b.children[1].title.replace(/\D/g,''):'';  // the title holds the full count, the text a short one (1.05K)
  for(j=0;j<c.length;j++)n+=c[j];
  $('gscope').textContent=t.name?'In '+t.name+(k&&+k!==n?', before its own filters; the tab shows '+o.nf.format(+k):''):'';
}
// the life-form row (above): drawn early or here, then live
var CATS=null,MORE=null,ALLC=null;
function cats(c){
  var all=o.P().n||1;
  if(!CATS){
    var r=ROW||row(META,ALLC,o.nf,'');CATS=r.cats;MORE=r.more;MORE.disabled=false;MORE.onclick=function(){if(phone.matches)sheet(-1);else $('bwhat').click();};
    CATS.forEach(function(t){var g=t.g;t.b.disabled=false;
      t.b.onclick=function(){var only=g&&S.groups[g]==='inc'&&Object.keys(S.groups).length===1;S.groups={};if(g&&!only)S.groups[g]='inc';o.changed();};
      if(t.s)t.s.onclick=t.b.onclick;});
  }
  // Explore's framing once the map's totals file is in (one row per group over the map's months): the records to identify among every BC record with photos
  var t=TOT&&TOT.obs.reduce(function(a,r){return r.reduce(function(x,v){return x+v;},a);},0);
  $('mixn').textContent=o.nf.format(all)+(t?' of '+o.nf.format(Math.max(all,t))+' __REGION__ records with photos need an ID':' records to identify');
  var picked=Object.keys(S.groups),multi=picked.length>1||picked.some(function(g){return S.groups[g]==='not';});
  MORE.children[1].textContent=phone.matches?'Filters':multi?picked.length+' groups':'Combine';MORE.setAttribute('aria-controls',phone.matches?'bsheet':'pwhat');
  if(phone.matches)MORE.removeAttribute('aria-pressed');else MORE.setAttribute('aria-pressed',String(multi));
  badge();
  MORE.title=phone.matches?'':multi?'Picked in What: '+picked.map(function(g){return (S.groups[g]==='not'?'not ':'')+short(g);}).join(', '):'Pick several groups, or leave some out, in What';
  CATS.forEach(function(t){
    var n=t.g?c[t.j]:0;
    t.b.setAttribute('aria-pressed',String(t.g?S.groups[t.g]==='inc':!CH.any(S.groups)));
    if(!t.g)return;
    t.b.classList.toggle('z',!n);t.b.classList.toggle('x',S.groups[t.g]==='not');
    t.s.classList.toggle('on',S.groups[t.g]==='inc');t.s.classList.toggle('x',S.groups[t.g]==='not');
    t.b.title=(META.names[t.g]||t.g)+': '+o.nf.format(ALLC[t.j])+' of '+o.nf.format(all)+' records ('+
      (ALLC[t.j]/all*100).toFixed(1)+'%), '+o.nf.format(n)+' in view';});
}

// When: the presets, dates and months, and the histograms of the records per day, the dates left out of the selection
// One pass counts every record that still needs an ID (as the map does) and, in sub, those in the chosen tab
function cum(){
  if(CUM)return CUM;
  var P=o.P(),m=o.all(Object.assign({},S,{lo:0,hi:LAST})),day=S.up?P.up:P.obs,c=new Float64Array(META.days+1),
    t=new Float64Array(META.days+1),has=o.tab().has,i;
  for(i=0;i<P.n;i++)if(m[i]&&day[i]!==MF.NO){c[day[i]+1]++;if(has(i))t[day[i]+1]++;}
  for(i=0;i<META.days;i++){c[i+1]+=c[i];t[i+1]+=t[i];}
  SUB=t;return (CUM=c);
}
// The all-record counts (the map's totals file) load beside the records; the light bars wait for them
function tc(){
  if(o.P().all)return null;  // the share still to identify needs every record's day
  if(TC===undefined)TC=MapHist.tc(TOT,S,MF,CH.groupPass(S.groups,G,false),o.blocked());
  return TC;
}
if(META.files.totals)o.get(META.files.totals).then(function(b){TOT=MapGroups.totals(META,JSON.parse(new TextDecoder().decode(b)));update();}).catch(function(){});
var TM=MapTime({S:S,mf:MF,render:o.changed,refilter:o.changed,byObs:$('byObs'),byUp:$('byUp'),presets:$('presets'),from:$('from'),to:$('to'),
  months:$('months'),mclear:$('mclear')});
var SG=IdentifySuggest({S:S,META:META,mf:MF,nf:o.nf,P:o.P,taxa:o.taxa,allc:function(){return ALLC;},placed:o.placed,short:short,tm:TM,prio:o.prio,changed:o.changed,rewrite:o.rewrite,
  area:function(rings,h,l){LBL=l;o.where(rings,h);if(W)W.reset();},get:o.get,user:o.user,show:function(){o.leave();if(phone.matches)sheet(3);else open(3);},embedded:o.embedded});
var MH=MapHist({S:S,META:META,mf:MF,nf:o.nf,over:$('over'),hist:$('hist'),htip:$('htip'),unit:$('unit'),cum:cum,sub:{cum:function(){cum();return SUB;},name:function(){return o.tab().name;}},of:function(){return o.P().all?' in a level':'';},tc:tc,render:o.changed});

// Where: the live map (identify_where.js), loaded when the panel first opens. Until then, and for a shared link's area, a
// stand-in for the map (no controls of its own) restores the address's area; the map takes over once it is live.
var W=null,LBL=null,PV=$('prov'),AD=o.admin1();
// The province or territory list, when the pool names each record's (META.admin1)
if(AD){if(PV.length<2)AD.forEach(function(n,k){PV.add(new Option(n,k));});$('prow').hidden=false;PV.onchange=function(){o.prov(+PV.value);};}
if(!o.embedded){
  W=IdentifyWhere({box:$('wbox'),url:o.map,key:o.key,done:function(){if(SH.open)SH.close();else close(false);},
    record:function(id,shut){o.record(id,function(){shut();if(SH.open)SH.close();else close(false);});},leave:function(){if(!SH.open)close(true);},set:function(a,h,l){LBL=l;o.where(a,h);}});
  var h=new URLSearchParams(location.hash.slice(1)),world={getEast:function(){return 180;},getWest:function(){return -180;},
    getNorth:function(){return 90;},getSouth:function(){return -90;}};
  A=MapArea({map:{addControl:function(){},on:function(){},getBounds:function(){return world;}},S:S,LAST:LAST,
    hash:h.get('area')||'',park:h.get('park')||'',bcpark:h.get('bcpark')||'',fit:false,place:META.place_id,parks:META.parks,get:o.get,P:o.P,
    keep:function(){return null;},change:function(){if(!W.live())o.where(A.area(),A.hash());},sel:function(){return '';},step:null});
}

// The segments' words
function short(g){return nm(META,g);}
function many(a,n){return a.length===1?short(a[0]):a.length+' '+n;}
function taxon(p){var r=o.taxa().filter(function(t){return t[2]===p.id;})[0];return (p.not?'not ':'')+(r?r[1]||r[0]:'1 taxon');}
function what(){
  var inc=CH.picked(S.groups,G,'inc'),not=CH.picked(S.groups,G,'not'),t=[];
  if(inc.length)t.push(many(inc,'groups'));
  if(not.length)t.push('not '+many(not,'groups'));
  if(S.picks.length)t.push(S.picks.length===1?taxon(S.picks[0]):S.picks.length+' taxa');
  MF.ONLYDEF.forEach(function(d){if(S.only[d[0]])t.push((S.only[d[0]]==='not'?'not ':'')+d[1]);});
  if(S.acc)t.push(OL.label().toLowerCase()||S.acc);
  return t.join(', ')||'All groups';
}
function when(){
  var p=TM.presets.filter(function(x){var r=x.range();return r[0]===S.lo&&r[1]===S.hi;})[0],m=0,i;
  for(i=0;i<12;i++)m+=S.months>>i&1;
  return [S.up?'Uploaded':'',p&&S.lo===0?'Any time':p?p.el.textContent:iso(S.lo)+' to '+iso(S.hi),m?m+' months':''].filter(Boolean).join(' · ');
}
// the identifier the cards fit: Anyone, or @login and what is ticked
var TICKS={taxa:'my genera',unid:'not by me',observer:'my observations',first:'my genera first'};
var LOOKS={nobody:'Nobody has looked',second:'Needs a second opinion'};
function who(){
  var m=o.embedded?null:/(?:^|&)look=(nobody|second)(?:&|$)/.exec(location.hash.slice(1)),l=m?LOOKS[m[1]]:'';
  if(!S.user)return l||'Anyone';
  var t=(S.umode||'').split(',').filter(function(k){return TICKS[k];}).map(function(k){return TICKS[k];});
  return '@'+S.user+(t.length?' \u00b7 '+t.join(', '):'')+(l?' \u00b7 '+l:'');
}
function where(){var t=A&&A.term(),a=LBL!==null?LBL:t?t.label:'',p=AD&&AD[o.prov()];return [p,a].filter(Boolean).join(' · ')||'Anywhere';}

// The panels: the open one is raised under its segment, the rest of the bar greyed
function visible(k){return SEG[k].p.offsetParent!==null;}
// What's links to the full-screen photo space and taxonomy, and Where's to the map (explore.html); carry.js puts the filters on them
var XL=$('xlinks'),XM=$('xmap');  // probes the link's own address: the national page's points at the BC site's explore.html
if(XL&&!IDENTIFY_CONFIG.bc)$('xspace').remove();  // the photo space is BC's
if(XL&&XM&&!o.embedded)fetch(XM.getAttribute('href').split(/[?#]/)[0],{method:'HEAD'}).then(function(r){XL.hidden=XM.hidden=!r.ok;}).catch(function(){});
function fill(k){
  if(!visible(k))return;
  if(k===0){counts();SG.what();}  // Prioritize may have changed since
  else if(k===1)MH.draw();
  else if(k===2){if(W)W.show();SG.where();}
  else{SG.who();[].forEach.call(SEG[3].p.querySelectorAll('details details'),function(d){d.open=true;});}  // Who: the threshold sits in a closed Adjust
}
function place(k){
  var r=SEG[k].b.getBoundingClientRect(),b=bar.getBoundingClientRect(),p=SEG[k].p;
  p.style.left=Math.max(0,Math.min(r.left-b.left,b.width-p.offsetWidth))+'px';
}
function open(k){
  if(cur===k)return;
  close(false);cur=k;
  SEG[k].p.hidden=false;SEG[k].b.setAttribute('aria-expanded','true');SEG[k].b.classList.add('on');bar.classList.add('open');
  place(k);fill(k);
}
function close(back){
  if(cur<0)return;
  var s=SEG[cur];cur=-1;
  s.p.hidden=true;s.b.setAttribute('aria-expanded','false');s.b.classList.remove('on');bar.classList.remove('open');
  if(back)s.b.focus();
}
function shown(){return SEG.map(function(s,k){return k;}).filter(function(k){return !SEG[k].b.hidden;});}
var press=false;  // a press focuses the segment before its click: the click alone opens or closes
SEG.forEach(function(s,k){
  s.b.onclick=function(){press=false;if(phone.matches)sheet(k);else if(cur===k)close(false);else open(k);};
  s.b.addEventListener('pointerdown',function(){press=true;});
  s.b.addEventListener('focus',function(){if(cur>=0&&!press&&!phone.matches)open(k);});  // an open panel follows the focus
  s.b.addEventListener('keydown',function(e){
    var d={ArrowLeft:-1,ArrowRight:1}[e.key],v=shown(),to=d&&v[v.indexOf(k)+d];
    if(!d)return;e.preventDefault();if(to!=null)SEG[to].b.focus();});
});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&cur>=0&&!SH.open)close(true);});
document.addEventListener('pointerdown',function(e){if(cur>=0&&!e.target.closest('#bar'))close(false);});
addEventListener('resize',function(){if(cur>=0){place(cur);fill(cur);}});

// A phone: the panels move into the sheet's accordion sections and back
function openAcc(k){
  var was=ACC[k].h.getAttribute('aria-expanded')==='true';
  ACC.forEach(function(a){a.h.setAttribute('aria-expanded','false');a.b.hidden=true;});
  if(was)return;
  ACC[k].h.setAttribute('aria-expanded','true');ACC[k].b.hidden=false;fill(k);
}
function sheet(k){
  close(false);
  ACC.forEach(function(a,j){a.b.appendChild(SEG[j].p);SEG[j].p.hidden=false;});
  if(k<0){ACC.forEach(function(a){a.h.setAttribute('aria-expanded','false');a.b.hidden=true;});if(!SH.open)SH.showModal();return;}  // the Filters button: every section shut, each with its value
  ACC[k].h.setAttribute('aria-expanded','false');  // a pill always opens its section: the accordion's toggle would close the one left open
  SH.showModal();openAcc(k);
}
SEG.forEach(function(s,k){
  var sec=el('section','acc'),h=el('button','ahead'),b=el('div','abody');
  h.type='button';h.id='ah'+k;h.setAttribute('aria-expanded','false');h.setAttribute('aria-controls','ab'+k);
  h.append(el('span',null,NAMES[k]),el('b'));
  b.id='ab'+k;b.hidden=true;b.setAttribute('role','region');b.setAttribute('aria-labelledby',h.id);
  h.onclick=function(){openAcc(k);};
  sec.hidden=s.b.hidden;sec.append(el('h3',null),b);sec.firstChild.appendChild(h);
  SH.querySelector('.sbody').appendChild(sec);ACC[k]={h:h,b:b};
});
SH.addEventListener('close',function(){SEG.forEach(function(s){s.b.after(s.p);s.p.hidden=true;});});
phone.addEventListener('change',function(){if(SH.open)SH.close();close(false);cats(tally());});

SEG.forEach(function(s){s.b.disabled=false;});
// After every selection or level change: the words, the controls, and the open panel's numbers
function update(){
  CUM=null;TC=undefined;if(W)W.sync();PV.value=o.prov();
  var w=[what(),when(),where(),who()];
  SEG.forEach(function(s,k){s.l.textContent=w[k];ACC[k].h.lastChild.textContent=w[k];});
  GL.show();TM.update();OL.show();CL.show();SG.update();
  if(!visible(0))tally();  // the open What panel counts for itself (fill)
  SEG.forEach(function(s,k){if(!s.b.hidden)fill(k);});
}
return {update:update};
}
make.row=row;
// the row and What's words follow the selection's tokens (none or one group) until the bar takes them, Where's the province whose first list is shown (pv, 'prov=Ontario')
make.press=function(META,sel,pv){
  $('bwhere').querySelector('b').textContent=pv?decodeURIComponent(pv.slice(5)):'Anywhere';
  if(!ROW)return;
  var m=/^groups=([^&]*)$/.exec(sel),g=m&&decodeURIComponent(m[1]);
  ROW.cats.forEach(function(t){var on=t.g?t.g===g:!sel;t.b.setAttribute('aria-pressed',String(on));if(t.s)t.s.classList.toggle('on',on);});
  $('bwhat').querySelector('b').textContent=g&&META.groups.indexOf(g)>=0?nm(META,g):'All groups';
};
return make;
})();
