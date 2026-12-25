// One-tap suggestions at the top of each What, When, Where and Who panel on Identify, above the full filters. Each applies
// filters that already exist (the same address keys), so a suggestion can be undone with the filter it set. Hidden in Batches.
// IdentifySuggest(o), o {S, META, mf, nf, P(), taxa(), allc() (records per group), placed() (a Where filter is set), short(g), tm (MapTime), changed(), rewrite(drop, add),
// prio {w() Prioritize's weights by key, gap() each record's survey gap tier and out() 1 per record far outside its range, each null until loaded},
// area(rings, hash, label) (the area changed, the map reloads), get(url), user() (the viewer's login: the iNaturalist sign in, else the progress box's, else ''), show() (opens the Who panel), embedded}. Returns update(), after every change.
// where() starts the park list's fetch, called when Where opens; who() fetches the top identifiers and shows Your IDs (the viewer's IDs that others replied to) when their folds under the login are open. Your IDs is also fetched once in the background when a person is known, kept 10 minutes in sessionStorage, and the replies not yet seen are counted in #rep (and in a wtid-replies event for the sign in line); it listens for wtid-person (a sign out, or a new login in the progress box). Needs group_icons.js, identify_unconfirmed.js (the area's box), map_area.js (the park list's address and MapArea.encode) and the panels' #sgwhat, #sgwhen, #sgwhere, #sgwho.
var IdentifySuggest=(function(){
'use strict';
// Every English string, in one place for the translation file to take over; {n} and {d} are filled in.
var T={
  picks:'Quick picks',recent:'Recently used',toId:'{n} to identify',
  gap:'{n} in a survey gap',risk:'{n} at risk',inv:'{n} introduced',out:'{n} out of range',visit:'Since your last visit',visitSub:'From {d}',allSub:'Every record',rangeSub:'{a} to {b}',
  near:'Near me',nearSub:'Within 50 km of where you are',nearWait:'Finding where you are…',
  denied:'Location is blocked for this site. Allow it in the browser, or draw an area below.',
  unavailable:'Your location is not available. Draw an area below instead.',outside:'You seem to be outside this map’s area.',
  places:'Suggested places',placesSub:'Up to {n} to identify',placesLv:'Up to {n} in a level',placesLoad:'Loading parks…',placesFail:'The park list did not load.',
  who:'Your progress',opened:'{n} opened today',improving:'{n} of 10 improving IDs in 30 days',none:'Nothing opened yet today.',
  mine:'Not yet by me',mineSub:'Leave out what you identified',mineNeed:'Type your iNaturalist login below first.',
  mineExcl:'Untick “my observations” below first.',nobody:'Nobody has looked',nobodySub:'No one but the observer has identified it',
  second:'Needs a second opinion',secondSub:'One ID, and nobody agrees yet',
  ids:'Tap a name to see their genera',idsNone:'None found for these filters.',onInat:'{u} on iNaturalist',newTab:' (opens in a new tab)',
  yoursNone:'No replies to your IDs yet.',yoursNeed:'Type your iNaturalist login above to see replies to your IDs.',yoursFail:'Your IDs did not load.',signIn:'Sign in with iNaturalist',
  unknown:'Unknown',obsOn:'Observation {n} on iNaturalist',suggests:'suggests',commented:'commented:',fresh:'New',rep1:'1 new reply to your IDs',repN:'{n} new replies to your IDs',useMe:'Use my login:'
};
var NS='http://www.w3.org/2000/svg',R=50,PTS=64,KM=111.195,STORE={topn:'wtid-topn',recent:'wtid-recent',visit:'wtid-lastvisit',opened:'wtid-opened',improving:'wtid-improving',replies:'wtid-replies',seen:'wtid-yours-seen'},
  ICON={
    near:'<circle cx="12" cy="12" r="3"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/>',
    park:'<path d="M12 21v-6M12 3l5 7h-3l4 6H6l4-6H7z"/>',clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    cal:'<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
    eye:'<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    two:'<circle cx="9" cy="9" r="3"/><circle cx="16" cy="10" r="2.4"/><path d="M3 19c0-3 3-5 6-5s6 2 6 5M16 14c3 0 5 2 5 5"/>',
    user:'<circle cx="12" cy="8" r="3.5"/><path d="M5 20c0-4 3-6 7-6s7 2 7 6"/>',leaf:'<path d="M5 19c0-9 5-14 14-14 0 9-5 14-14 14zM5 19l7-7"/>',
    warn:'<path d="M12 3l10 18H2zM12 10v5M12 18v.5"/>'
  };
// The newest reply someone else made to the viewer's current ID on a record, else null: {at, who, to (the taxon a disagreeing ID suggests) or body
// (a comment's first 80 characters)}. A reply counts after the later of that ID and the viewer's own latest comment there. Times are compared as dates,
// as the offsets differ; me is a lower-case login or a user number. A different branch (neither lineage holds the other's taxon) disagrees without the flag.
function same(u,me){return !!u&&(String(u.id)===me||String(u.login).toLowerCase()===me);}
function replies(ob,me){
  var ids=ob.identifications||[],mi=ids.filter(function(i){return i.current&&same(i.user,me);})[0];
  if(same(ob.user,me)||!mi)return null;
  var cs=ob.comments||[],a=mi.taxon,t=Math.max.apply(null,[Date.parse(mi.created_at)].concat(cs.filter(function(c){return same(c.user,me);}).map(function(c){return Date.parse(c.created_at);}))),
    r=[];
  ids.forEach(function(i){var b=i.taxon;
    if(i.current&&!same(i.user,me)&&Date.parse(i.created_at)>t&&(i.disagreement===true||
      !!(a&&b&&a.id!==b.id&&(a.ancestor_ids||[]).indexOf(b.id)<0&&(b.ancestor_ids||[]).indexOf(a.id)<0)))r.push({at:Date.parse(i.created_at),who:i.user.login,to:b});});
  cs.forEach(function(c){if(!same(c.user,me)&&Date.parse(c.created_at)>t)r.push({at:Date.parse(c.created_at),who:c.user.login,body:String(c.body||'').replace(/\s+/g,' ').trim().slice(0,80)});});
  return r.sort(function(x,y){return y.at-x.at;})[0]||null;
}
var FIELDS='(id:!t,user:(id:!t,login:!t),taxon:(id:!t,name:!t,preferred_common_name:!t),identifications:(created_at:!t,current:!t,disagreement:!t,user:(id:!t,login:!t),taxon:(id:!t,name:!t,preferred_common_name:!t,ancestor_ids:!t)),comments:(created_at:!t,body:!t,user:(id:!t,login:!t)))';
function fmt(s,v){return s.replace(/\{(\w+)\}/g,function(m,k){return v[k]!=null?v[k]:m;});}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function get(k,s){try{return JSON.parse((s?sessionStorage:localStorage).getItem(k));}catch(e){return null;}}
function put(k,v,s){try{(s?sessionStorage:localStorage).setItem(k,JSON.stringify(v));}catch(e){}}
function svg(inner,fill){var v=document.createElementNS(NS,'svg');v.setAttribute('viewBox',fill?'0 0 512 512':'0 0 24 24');v.setAttribute('aria-hidden','true');
  v.innerHTML=inner;return v;}
// the 50 km circle round a point as one ring of flat [lon, lat, ...]
function circle(lon,lat){
  var dl=R/KM,dn=dl/Math.cos(lat*Math.PI/180),r=[],i,a;
  for(i=0;i<PTS;i++){a=2*Math.PI*i/PTS;r.push(lon+dn*Math.cos(a),lat+dl*Math.sin(a));}
  return r;
}
var ON=null;  // the listeners of the instance in charge: the search bar's takes over from the landing's
return function(o){
if(ON)ON.abort();ON=new AbortController();var on={signal:ON.signal};
var S=o.S,META=o.META,MF=o.mf,G=META.groups,box={},bt=function(){return document.body.classList.contains('bt');},
  rows={what:[],when:[],where:[],who:[]},msg={where:'',who:''},PN=null,PS=0,IDS={},CNT={},seen=null,prev=null,LV=null;
['what','when','where','who'].forEach(function(k){box[k]=document.getElementById('sg'+k);});
var TOP=document.getElementById('topids'),TN=document.getElementById('topn'),MY=document.getElementById('myids'),REP=document.getElementById('rep'),MINE={},LOOK={};
if(TOP){TN.value=get(STORE.topn)||'5';if(!TN.value)TN.value='5';TOP.addEventListener('toggle',who,on);TN.onchange=function(){put(STORE.topn,TN.value);who();};}
if(MY){MY.addEventListener('toggle',yours,on);document.addEventListener('wtid-person',yours,on);
  document.addEventListener('wtid-replies-seen',function(){var s=get(STORE.seen)||{},me=person();s[me]=Date.now();put(STORE.seen,s);drawCount(me);},on);  // opened from Batches
  REP.querySelector('button').onclick=function(){if(o.show()===false)return;MY.open=true;MY.scrollIntoView({block:'nearest'});};}

// Recently used: the last groups and taxa picked, newest first, kept on this device
function recent(){var r=get(STORE.recent);return Array.isArray(r)?r:[];}
function note(){
  var inc=Object.keys(S.groups).filter(function(g){return S.groups[g]==='inc';}),ids=S.picks.filter(function(p){return !p.not;}).map(function(p){return p.id;}),
    now=inc.map(function(g){return 'g:'+g;}).concat(ids.map(function(i){return 't:'+i;}));
  if(seen){
    var fresh=now.filter(function(k){return seen.indexOf(k)<0;});
    if(fresh.length){
      var r=recent().filter(function(x){return fresh.indexOf(x.g?'g:'+x.g:'t:'+x.t)<0;});
      fresh.forEach(function(k){r.unshift(k[0]==='g'?{g:k.slice(2)}:{t:+k.slice(2)});});
      put(STORE.recent,r.slice(0,10));
    }
  }
  seen=now;
}
function groupOn(g){return S.groups[g]==='inc'&&Object.keys(S.groups).length===1;}
function pickGroup(g){var on=groupOn(g);S.groups={};if(!on)S.groups[g]='inc';o.changed();}
function pickTaxon(id){var on=S.picks.length===1&&S.picks[0].id===id&&!S.picks[0].not;S.picks=on?[]:[{id:id,not:false}];o.changed();}
// What: one row per group, the three biggest backlogs and the groups used recently, by records to identify, then the taxa used recently.
// Each group's line is its records to identify and those the heaviest Prioritize weight that a record has or not picks out (Survey gap,
// At risk, Introduced or Out of range), in that slider's words; Level order and Newest pick out none. Both count every record, so a Where
// filter (a province, an area, a project) leaves the line empty.
function lead(){
  var w=o.prio.w();
  return ['gap','risk','inv','out'].filter(function(k){return w[k]>0;}).sort(function(a,b){return w[b]-w[a];})[0]||null;
}
// the records per group that prioritizer k picks out, null while its data is missing; kept until that data changes
function facts(k){
  var P=o.P(),F={risk:['threatened',2],inv:['introduced',1]}[k],a=k==='gap'?o.prio.gap():k==='out'?o.prio.out():
    META.flags.indexOf(F[0])>=0?P.flags:null,c,i;
  if(!a||P.all&&!F)return null;  // without the shards, only the flags are counted over every record
  if(P.all)return P.all.flags[F[1]];
  if(CNT[k]&&CNT[k][0]===a)return CNT[k][1];
  c=new Uint32Array(G.length);
  for(i=0;i<P.n;i++)if(F?a[i]&F[1]:a[i])c[P.grp[i]]++;
  CNT[k]=[a,c];return c;
}
function top(c,n){
  return G.map(function(g,k){return k;}).filter(function(k){return c[k]>0&&!/^(Animalia|Unknown)$/.test(G[k]);})
    .sort(function(a,b){return c[b]-c[a]||a-b;}).slice(0,n);
}
function whatRows(){
  var ac=o.allc(),tx=o.taxa(),k=lead(),c=k&&facts(k),rc=recent().slice(0,3),
    gs=rc.filter(function(x){return x.g&&G.indexOf(x.g)>=0;}).map(function(x){return G.indexOf(x.g);}),ids=META.group_ids||{};
  if(!ac)return [];
  top(ac,3).forEach(function(j){if(gs.indexOf(j)<0)gs.push(j);});
  var out=gs.sort(function(a,b){return ac[b]-ac[a]||a-b;}).map(function(j){var g=G[j];
    return {k:'g:'+g,g:g,j:j,t:o.short(g),tag:rc.some(function(x){return x.g===g;})?T.recent:'',
      s:o.placed()?[]:[fmt(T.toId,{n:o.nf.format(ac[j])})].concat(c?[' · ',fmt(T[k],{n:o.nf.format(c[j])})]:[]),on:groupOn(g),fn:function(){pickGroup(g);}};});
  rc.forEach(function(x){
    // a taxon that is a listed group's own (Plantae with Plants) is that group's row
    if(!x.t||gs.some(function(j){return ids[G[j]]===x.t;}))return;
    var r=tx.filter(function(t){return t[2]===x.t;})[0];
    if(r)out.push({k:'t:'+x.t,i:'leaf',t:r[1]||r[0],tag:T.recent,s:r[1]?r[0]:'',on:S.picks.length===1&&S.picks[0].id===x.t&&!S.picks[0].not,fn:function(){pickTaxon(x.t);}});
  });
  return [{h:T.picks,rows:out}];
}

// When: the presets (the existing buttons do the work) and the days since the last visit
function visit(){
  var l=get(STORE.visit),d=new Date().toLocaleDateString('en-CA');
  if(prev===null){
    var s=get('wtid-prevvisit',true);
    prev=typeof s==='string'?s:typeof l==='string'?l:'';put('wtid-prevvisit',prev,true);
  }
  put(STORE.visit,d);
}
function whenRows(){
  var r=o.tm.presets.map(function(p){
    var b=p.range(),all=b[0]===0;
    return {k:'w:'+p.el.textContent,i:all?'cal':'clock',t:p.el.textContent,s:all?T.allSub:fmt(T.rangeSub,{a:MF.iso(b[0]),b:MF.iso(b[1])}),
      on:b[0]===S.lo&&b[1]===S.hi,fn:function(){p.el.click();}};
  }).filter(function(x){return !/12 months/.test(x.t);});
  var d=prev?MF.dayOf(prev):null;
  if(d!=null&&d<=MF.LAST)r.unshift({k:'w:visit',i:'eye',t:T.visit,s:fmt(T.visitSub,{d:prev}),on:S.lo===MF.clamp(d)&&S.hi===MF.LAST,
    fn:function(){S.lo=MF.clamp(d);S.hi=MF.LAST;o.changed();}});
  return [{h:T.picks,rows:r}];
}

// Where: Near me on tap, and the two parks with the most records to identify, under the map. A park's boundary comes from the map, which reloads.
function near(){
  if(bt())return;
  var g=navigator.geolocation;
  if(!g){msg.where=T.unavailable;return draw();}
  msg.where=T.nearWait;draw();
  g.getCurrentPosition(function(p){
    var lon=p.coords.longitude,lat=p.coords.latitude,b=META.bbox,m=0.45;
    if(b&&(lon<b[0]-m||lon>b[2]+m||lat<b[1]-m||lat>b[3]+m)){msg.where=T.outside;return draw();}
    var e=MapArea.encode([circle(lon,lat)]);msg.where='';o.area(e,'area='+e,'Near me');draw();
  },function(e){msg.where=e&&e.code===1?T.denied:T.unavailable;draw();},{timeout:12000,maximumAge:60000});
}
function parks(){
  if(PS||o.embedded||!IDENTIFY_CONFIG.bc)return;  // the park list is BC's
  PS=1;var Q=o.P();
  Promise.all([o.get(META.parks),Q&&Q.wait&&Q.place()]).then(function(b){
    var j=JSON.parse(new TextDecoder().decode(b[0])),P=o.P(),i,c={},cell={},n=P.n;
    // shortcut: a record counts for every park whose box holds it, an upper bound (most parks have no polygon in the list); upgrade by testing polygons
    var list=j.parks.filter(function(r){return r[0].indexOf('-')<0&&r[4];});
    list.forEach(function(r){var b=r[4],x,y;
      for(x=Math.floor(b[0]*4);x<=Math.floor(b[2]*4);x++)for(y=Math.floor(b[1]*4);y<=Math.floor(b[3]*4);y++)(cell[x+','+y]=cell[x+','+y]||[]).push(r);});
    for(i=0;i<n;i++){
      var lo=P.lonlat[2*i],la=P.lonlat[2*i+1],cs=cell[Math.floor(lo*4)+','+Math.floor(la*4)]||[];
      cs.forEach(function(r){var b=r[4];if(lo>=b[0]&&lo<=b[2]&&la>=b[1]&&la<=b[3])c[r[0]]=(c[r[0]]||0)+1;});
    }
    PN=list.filter(function(r){return c[r[0]]>0;}).sort(function(a,b){return c[b[0]]-c[a[0]]||(a[1]<b[1]?-1:1);}).slice(0,2)
      .map(function(r){return {key:r[0],name:r[1],n:c[r[0]]};});
    PS=2;draw();
  }).catch(function(){PS=3;draw();});
}
function whereRows(){
  var h=location.hash,k=/(?:^|&)bcpark=([^&]*)/.exec(h);
  return [{h:T.places,rows:[{k:'n:near',i:'near',t:T.near,s:T.nearSub,on:false,fn:near}].concat((PN||[]).map(function(p){
    return {k:'p:'+p.key,i:'park',t:p.name,s:fmt(o.P().all?T.placesLv:T.placesSub,{n:o.nf.format(p.n)}),on:!!k&&decodeURIComponent(k[1])===p.key,
      fn:function(){o.area('','bcpark='+encodeURIComponent(p.key),p.name);}};}))}];
}

// Who: the progress so far and the three chips. The top identifiers sit folded under the login, for the current What, When and
// drawn-area filters (the area as its bounding box; a park is not sent). Read-only, one fetch per set of filters a session.
function idsQuery(){
  var q='place_id='+META.place_id,inc=Object.keys(S.groups).filter(function(g){return S.groups[g]==='inc';}),yes=[],no=[],
    a=/(?:^|&)area=([^&]*)/.exec(location.hash.slice(1)),b=a&&IdentifyUnconfirmed.box(decodeURIComponent(a[1])),d=S.up?'created_d':'d';
  S.picks.forEach(function(p){(p.not?no:yes).push(p.id);});
  if(yes.length)q+='&taxon_id='+yes.join(',');
  if(no.length)q+='&without_taxon_id='+no.join(',');
  if(inc.length)q+='&iconic_taxa='+inc.map(function(g){return g==='Unknown'?'unknown':g;}).join(',');
  if(S.lo>0||S.hi<MF.LAST)q+='&'+d+'1='+MF.iso(S.lo)+'&'+d+'2='+MF.iso(S.hi);
  if(b)q+='&swlat='+b[0]+'&swlng='+b[1]+'&nelat='+b[2]+'&nelng='+b[3];
  return q+'&per_page='+TN.value;
}
function drawIds(q){
  var w=TOP.querySelector('ul'),st=TOP.querySelector('[role=status]'),r=IDS[q];
  w.textContent='';st.textContent=r&&!r.length?T.idsNone:'';TOP.querySelector('.sgh').hidden=!(r&&r.length);
  (r||[]).forEach(function(x){var l=x.user.login,li=el('li'),n=el('button','sga',l+' ('+o.nf.format(x.count)+')'),a=el('a','sgp'),t=fmt(T.onInat,{u:l});
    n.type='button';n.dataset.k='i:'+l;n.onclick=function(){strengths(l);};
    a.href='https://www.inaturalist.org/people/'+encodeURIComponent(l);a.target='_blank';a.rel='noopener';
    a.setAttribute('aria-label',t);a.title=t+T.newTab;a.appendChild(svg('<path d="M14 4h6v6M20 4l-9 9M18 14v6H4V6h6"/>'));
    li.append(n,a);w.append(li);});
}
function who(){
  if(!TOP||!TOP.open||bt())return;
  var q=idsQuery();
  if(q in IDS)return drawIds(q);
  IDS[q]=null;drawIds(q);
  fetch('https://api.inaturalist.org/v1/observations/identifiers?'+q)
    .then(function(r){if(!r.ok)throw 0;return r.json();})
    .then(function(j){IDS[q]=j.results.filter(function(x){return x.user&&x.user.login;});}).catch(function(){IDS[q]=[];})
    .then(function(){if(q===idsQuery())drawIds(q);});
}
// Your IDs: the records the viewer identified that others replied to, newest reply first, up to 20; the person is the iNaturalist sign in, else the progress box's login, else the User box's (replies to anyone's IDs are public); only the first two get the new-reply count.
// A person's replies are fetched once (background, from update(), which first runs after the first cards and the pool are loaded) and kept 10 minutes in
// sessionStorage. The time the fold last drew them is kept per person in localStorage: later replies are New in the list and counted in #rep.
// shortcut: only the 200 most recently updated records are checked, so an older reply can be missed; page further if people report misses.
function person(){return String(o.user()||S.user||'').toLowerCase();}
function unseen(me){var r=MINE[me],t=(get(STORE.seen)||{})[me]||0;return r?r.filter(function(x){return x.at>t;}).length:0;}
function drawCount(me){
  var n=unseen(me);
  REP.hidden=!n;REP.querySelector('button').textContent=n===1?T.rep1:fmt(T.repN,{n:n});
  document.dispatchEvent(new CustomEvent('wtid-replies',{detail:n?REP.querySelector('button').textContent:''}));
}
function drawYours(me){
  var w=MY.querySelector('ul'),st=MY.querySelector('[role=status]'),r=MINE[me],seen=get(STORE.seen)||{};
  w.textContent='';st.textContent=!me?'':r===false?T.yoursFail:r&&!r.length?T.yoursNone:'';
  if(!me){
    var f=el('button','lnk',T.yoursNeed);f.type='button';st.append(f);
    f.onclick=function(){var b=document.getElementById('usrbox'),i=document.getElementById('usrname');if(b)b.open=true;if(i)i.focus();};
    if(o.signin){var s=el('button','lnk',T.signIn);s.type='button';s.onclick=o.signin;st.append(' ',s);}
  }
  if(!(me in LOOK))LOOK[me]=seen[me]||0;
  (r||[]).forEach(function(x){var li=el('li'),n=el('span','sgx'),s=el('span','sgs'),a=el('a','sgp'),t=fmt(T.obsOn,{n:x.oid}),t2=el('span','sgt2');
    if(x.at>LOOK[me])t2.append(el('b',null,T.fresh),' ');
    t2.append(x.taxon?I18N.nm(x.taxon.name,x.taxon.preferred_common_name):T.unknown);
    s.append(x.who,' ');
    if(x.body!=null)s.append(T.commented,' ',x.body);else s.append(T.suggests,' ',x.to?I18N.nm(x.to.name,x.to.preferred_common_name):T.unknown);
    n.append(t2,s);a.href='https://www.inaturalist.org/observations/'+x.oid;a.target='_blank';a.rel='noopener';
    a.setAttribute('aria-label',t);a.title=t+T.newTab;a.appendChild(svg('<path d="M14 4h6v6M20 4l-9 9M18 14v6H4V6h6"/>'));
    li.append(n,a);w.append(li);});
  if(r){seen[me]=Date.now();put(STORE.seen,seen);}
}
function load(me){
  var c=get(STORE.replies,true);
  if(c&&c.u===me&&Date.now()-c.at<6e5){MINE[me]=c.rows;return;}
  MINE[me]=null;
  fetch(I18N.api('https://api.inaturalist.org/v2/observations?ident_user_id='+encodeURIComponent(me)+'&not_user_id='+encodeURIComponent(me)+'&order_by=updated_at&order=desc&per_page=200&fields='+encodeURIComponent(FIELDS)))
    .then(function(r){if(!r.ok)throw 0;return r.json();})
    .then(function(j){
      MINE[me]=j.results.map(function(ob){var r=replies(ob,me);return r&&Object.assign(r,{oid:ob.id,taxon:ob.taxon});}).filter(Boolean)
        .sort(function(x,y){return y.at-x.at;}).slice(0,20);
      put(STORE.replies,{u:me,at:Date.now(),rows:MINE[me]},true);})
    .catch(function(){MINE[me]=false;}).then(yours);
}
// the person's known: fetch their replies if not yet; the count and (when open) the list follow
function yours(){
  if(!MY)return;
  var me=person();
  if(me&&!(me in MINE))load(me);
  if(MY.open&&MY.offsetParent)drawYours(me);  // seen only when the fold shows
  var v=String(o.user()||'').toLowerCase();drawCount(v);offer(v);
}
// One tap puts the viewer's own login in an empty User box; nothing is filled or ticked unasked
function offer(me){
  var h=document.getElementById('usrhint'),b=document.getElementById('usrme');if(!h)return;
  if(!b){b=el('button','lnk');b.type='button';b.id='usrme';h.after(' ',b);
    b.onclick=function(){var i=document.getElementById('usrname');i.value=b.dataset.me;i.dispatchEvent(new Event('change'));};}
  b.dataset.me=me;b.textContent=T.useMe+' '+me;b.hidden=!me||!!S.user;
}
// Tapping an identifier fills the User box and ticks "Only the user's genera", as if typed and ticked
function strengths(l){
  var i=document.getElementById('usrname'),c=document.getElementById('usrtaxa');if(!i||!c)return;
  i.value=l;c.checked=true;c.dispatchEvent(new Event('change'));
}
function look(){var m=/(?:^|&)look=(nobody|second)(?:&|$)/.exec(location.hash.slice(1));return m&&m[1];}
function setLook(v){
  o.rewrite(function(x){return /^look=/.test(x);},look()===v?[]:['look='+v]);o.changed();
}
function mine(){
  var c=document.getElementById('usrunid'),on=/(^|,)unid(,|$)/.test(S.umode||''),why=!S.user?T.mineNeed:/(^|,)observer(,|$)/.test(S.umode||'')?T.mineExcl:'';
  return {k:'y:mine',i:'user',t:T.mine,s:T.mineSub,on:on,dis:!on&&(!!why||!c),why:why,fn:function(){if(c)c.click();}};
}
function progress(){
  var o1=get(STORE.opened),d=new Date().toLocaleDateString('en-CA'),im=get(STORE.improving),a=[];
  a.push(o1&&o1.d===d&&o1.ids&&o1.ids.length?fmt(T.opened,{n:o1.ids.length}):T.none);
  if(im&&typeof im.n==='number'&&im.d===d)a.push(fmt(T.improving,{n:im.n}));
  return a.join(' · ');
}
function whoRows(){
  var r=[mine()];
  if(!o.embedded)r.push({k:'y:nobody',i:'eye',t:T.nobody,s:T.nobodySub,on:look()==='nobody',fn:function(){setLook('nobody');}},
    {k:'y:second',i:'two',t:T.second,s:T.secondSub,on:look()==='second',fn:function(){setLook('second');}});
  return [{h:T.who,line:progress(),rows:r}];
}

// Drawing: the rows are rebuilt and the focused one found again by its key
function row(r){
  var li=el('li'),b=el('button','sgr'),t=el('span','sgi'),x=el('span','sgx'),s=el('span','sgs');
  b.type='button';b.dataset.k=r.k;s.append.apply(s,[].concat(r.s));  // parts are text nodes, so each is translated on its own
  if(r.g){t.appendChild(svg('<path d="'+(GROUP_ICONS[r.g]||GROUP_ICONS.Unknown)+'" transform="translate(0 480) scale(1 -1)"/>',true));
    t.style.setProperty('--c','rgb('+MapFilter.color(r.g,r.j).join(',')+')');t.classList.add('grp');}
  else t.appendChild(svg(ICON[r.i||'leaf']));
  var t2=el('span','sgt2',r.t);if(r.tag)t2.append(' ',el('span','sgtag',r.tag));
  x.append(t2,s);b.append(t,x);
  if(r.on!=null)b.setAttribute('aria-pressed',String(!!r.on));
  if(r.dis){b.setAttribute('aria-disabled','true');b.title=r.why;
    var hint=el('span','vh',' '+r.why);x.appendChild(hint);b.onclick=function(){msg.who=r.why;draw();};}
  else b.onclick=function(){if(!bt())r.fn();};
  li.appendChild(b);return li;
}
function section(secs,k){
  var b=box[k],f=document.activeElement,fk=f&&b.contains(f)?f.dataset.k:null,id;
  b.textContent='';
  secs.forEach(function(s,j){
    var u=el('ul','sgl'),head=el('p','sgh',s.h);
    id='sgh-'+k+j;head.id=id;u.setAttribute('aria-labelledby',id);u.setAttribute('role','list');
    s.rows.forEach(function(r){u.appendChild(row(r));});
    b.append(head);if(s.line)b.append(el('p','sgn muted',s.line));
    b.append(u);
  });
  if(msg[k]){var m=el('p','sgm',msg[k]);m.setAttribute('role','status');b.append(m);}
  else if(k==='where'){var q=el('p','sgm muted',PS===3?T.placesFail:PS!==1?'':T.placesLoad);q.setAttribute('role','status');b.append(q);}
  if(fk){var n=b.querySelector('[data-k="'+fk.replace(/"/g,'\\"')+'"]');if(n)n.focus();}
}
function draw(){
  if(!o.P().n)return;
  section(whatRows(),'what');section(whenRows(),'when');section(whereRows(),'where');section(whoRows(),'who');
}
function update(){
  if(!o.P().n)return;
  if(LV===null){visit();LV=true;}
  msg.who='';note();draw();who();yours();
}
return {update:update,what:function(){if(o.P().n)section(whatRows(),'what');},where:parks,who:function(){who();yours();}};
};
})();
