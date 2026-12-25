// An area filter for the map: the viewer draws a polygon or loads one from a GeoJSON file, and the
// map then keeps only the records inside it. map.js calls MapArea once with its map and state, and
// folds mask() into the status category's kept bit, so a new area costs one CPU pass and one upload
// of the categories, as a new taxon search does.
//
// An area is a list of rings, each a flat [lon, lat, lon, lat, ...] array on a 0.0001 degree grid,
// tested with the even-odd rule over all rings: holes and several polygons need no special case, and
// a self-intersecting drawing still has an inside. The URL hash carries the same rings, so a shared
// link restores the same area and the same count. Each ring is coded as zigzag varint steps from
// the previous corner, 5 bits to a base64url character, rings joined by '.'.
//
// A park is an area too. The park picker lists BC's parks, reserves, protected areas and
// conservancies (page_map.py ships the list next to the page), and the hash carries bcpark=<ORCS number>.
// A park that matches an iNaturalist place takes that place's own boundary, fetched when picked.
// The map tests public points; Identify uses native place_id membership, which can differ with
// obscuration and location uncertainty: https://help.inaturalist.org/en/support/solutions/articles/151000169942
// A park without a place takes its BC Parks boundary from the list and an Identify link as a drawn
// area gets. park=<place id> from older links still loads. The national site's list adds the rest of
// Canada's parks (scripts/ca_parks.py): none has a place, its key is ca<number>, its tag its province.
var MapArea=(function(){
'use strict';
var Q=MapRings.Q,MAXV=1500,MAXMB=50,BATCH=IdentifyLinks.BATCH,MAXB=50,BOXQ={per_page:BATCH,reviewed:'false'},MAXROWS=200,
  API='https://api.inaturalist.org/v1/places/';
var encode=MapRings.encode,decode=MapRings.decode,clean=MapRings.clean,corners=MapRings.corners,simplify=MapRings.simplify,
  fromGeoJSON=MapRings.fromGeoJSON,index=MapRings.index,inside=MapRings.inside;


// Shared exact-ID links retain the map's existing ordering and batch contract.
var order=IdentifyLinks.order,batches=IdentifyLinks.batches;
// The area's bounding box bb cut to the view v (the whole box when they do not meet), and how many
// of the records P that pass ok(i) fall inside it: what one Identify link for the box opens. Not
// exact, as the box also holds records outside the shape.
function boxed(v,bb,P,ok){
  var w=Math.max(v.w,bb[0]),s=Math.max(v.s,bb[1]),e=Math.min(v.e,bb[2]),n=Math.min(v.n,bb[3]),m=0,i;
  if(!(w<e&&s<n)){w=bb[0];s=bb[1];e=bb[2];n=bb[3];}
  for(i=0;i<P.n;i++){var x=P.pos[2*i],y=P.pos[2*i+1];if(x>=w&&x<=e&&y>=s&&y<=n&&ok(i))m++;}
  return {box:{w:w,s:s,e:e,n:n},m:m};
}
// The park picker's search. Names fold to lower case without accents or punctuation, and the query
// drops the designation words, so "Garibaldi Park" and "garibaldi" find the same parks.
var DESIG=/\b(provincial|national|park|ecological reserve|reserve|protected area|conservancy|recreation area)\b/g,
  TAG={Park:'PP','Ecological reserve':'ER','Protected area':'PA','Recreation area':'RA',Conservancy:'Conservancy','National park':'NP'},
  SMALL=/^(de|du|des|d|la|le|les|l|of|the|canada)$/;
function fold(s){return String(s||'').normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();}
// s folded, and for each of its characters the index in s it came from, to bold a match in place
function folded(s){var f='',at=[],i,j,c;
  for(i=0;i<s.length;i++){c=s[i].normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/[^a-z0-9]/g,' ');
    for(j=0;j<c.length;j++)if(c[j]!==' '||f&&f[f.length-1]!==' '){f+=c[j];at.push(i);}}
  if(f[f.length-1]===' '){f=f.slice(0,-1);at.pop();}
  return {s:f,at:at};}
// A row of the park list ([key, name, kind, place, bbox, rings, other names]) as the picker uses it.
// ca: the national list, where a row's tag is its province and its kind names it too. A park the list
// holds part of says so in its name (scripts/ca_parks.py PART), in French for a French reader.
function french(){return /^fr/i.test(typeof I18N!=='undefined'?I18N.lang:(function(){try{return localStorage.getItem('wtid-lang');}catch(e){}})()||navigator.language||'');}
function entry(r,kinds,ca){var k=kinds[r[2]],nm=ca&&french()?r[1].replace(' (protected zones only)',' (zones protégées seulement)'):r[1];if(ca&&TAG[k])k+=', BC';
  return {key:r[0],name:nm,kind:k,tag:ca?k.replace(/^.*, /,''):TAG[k]||k,place:r[3],bb:r[4],
  rings:r[5],n:folded(nm),alt:fold(r[6]),ca:!!ca};}
// On the national list, parks of one name in one province show their type too.
function tagged(parks){var by={};
  parks.forEach(function(p){(by[p.n.s+'|'+p.tag]=by[p.n.s+'|'+p.tag]||[]).push(p);});
  Object.keys(by).forEach(function(k){if(by[k].length>1)by[k].forEach(function(p){p.tag=p.kind;});});
  return parks;}
// How a park matches the text t: rank 0 at the start of a word of its name, 1 elsewhere in it, 2 in
// its other names, with a and b the name's matched characters; null for no match. On the national
// list the other name is the French one: it is searched with its "national" too, and a text whose
// words (bar the small ones) each start a word of either name matches, in any order.
function match(p,t){var w=fold(t),c=w.replace(DESIG,' ').replace(/ +/g,' ').trim()||w,i;
  if(!c)return {rank:0};
  i=(' '+p.n.s).indexOf(' '+c);if(i<0)i=p.n.s.indexOf(c);
  if(i>=0)return {rank:p.n.s[i-1]===' '||!i?0:1,a:p.n.at[i],b:p.n.at[i+c.length-1]+1};
  if(p.alt.indexOf(c)>=0)return {rank:2};
  if(!p.ca)return null;
  var hay=' '+p.n.s+' '+p.alt,ws=w.split(' ').filter(function(x){return !SMALL.test(x);});
  return p.alt.indexOf(w)>=0||ws.length&&ws.every(function(x){return hay.indexOf(' '+x)>=0;})?{rank:2}:null;}
// The national list's sources, under its rows in the reader's language: the statement both licences ask for.
function credit(){
  var a=function(u,t){return '<a href="'+u+'" target="_blank" rel="noopener">'+t+'</a>';},
    B='https://www2.gov.bc.ca/gov/content/data/policy-standards/data-policies/open-data/open-government-licence-bc';
  return french()?'Parcs : <abbr title="Base de données canadienne sur les aires protégées et de conservation">BDCAPC</abbr>, Environnement et Changement climatique Canada ; '+
    'Province de la Colombie-Britannique ; Ressources naturelles Canada. Contient de l\u2019information visée par la '+
    a('https://ouvert.canada.ca/fr/licence-du-gouvernement-ouvert-canada','Licence du gouvernement ouvert – Canada')+' et la '+
    a(B,'Licence du gouvernement ouvert – Colombie-Britannique')+'.':
    'Parks: <abbr title="Canadian Protected and Conserved Areas Database">CPCAD</abbr>, Environment and Climate Change Canada; '+
    'Province of British Columbia; Natural Resources Canada. Contains information licensed under the '+
    a('https://open.canada.ca/en/open-government-licence-canada','Open Government Licence – Canada')+' and the '+
    a(B,'Open Government Licence – British Columbia')+'.';}
// The picker's rows, in groups: with no text, the selected parks, then those in view, then the rest,
// each by name; with text, the matches by rank, then name. parks is in name order. At most MAXROWS
// rows; n counts them all, more those left out.
function listing(parks,t,sel,view){var g=[],n=0,left=MAXROWS;
  function put(label,rows){n+=rows.length;rows=rows.slice(0,left);left-=rows.length;
    if(rows.length)g.push({label:label,rows:rows});}
  if(!fold(t)){var s=[],v=[],o=[];parks.forEach(function(p){(sel(p)?s:view(p)?v:o).push({p:p});});
    put('Selected',s);put('In view',v);put('All parks',o);}
  else{var h=[];parks.forEach(function(p){var m=match(p,t);if(m){m.p=p;h.push(m);}});
    h.sort(function(x,y){return x.rank-y.rank;});put('',h);}
  return {groups:g,n:n,more:n-MAXROWS+left};}

// ctx: map, S, LAST, P() and keep() (the current records and kept flags), change() to refilter,
// hash, park and bcpark (the area, place ids and parks from the URL, ids comma-separated), fit (no
// view in the URL, so fit the map to the parks from it), place (the region's iNaturalist place id),
// parks (the park list's file), get(url) (an ArrayBuffer promise, gunzipped), sel() (the selection
// as text) and step (the Identify button, an IdStep).
//
// The area is one drawn or loaded shape, or one or more parks, which combine with OR: a record
// inside any of them is kept. Picking a park replaces a shape, and a shape replaces the parks.
function MapArea(ctx){
  // AREAS: {key (BC park, '' for none), place (iNaturalist place id, 0 for none), label, drawn,
  // rings, idx (null until restored), error and rawPlace for an invalid shared place token.
  var map=ctx.map,AREAS=[],VER=0,MASK=null,NOTE='',INVALID='',LINK='',LINKS=[],BOX=null,CAP=0,EVERY=false,INITIAL=true,CHIPS='',UID='apark'+(++MapArea.n),
    BCP=ctx.place===7085,  // BC's list; else the national one, whose parks outside BC bring their own boundaries
    mode=false,ended=0,pts=[],cursor=null,ready=false,color=getComputedStyle(document.documentElement)
      .getPropertyValue('--share').trim()||'#c2410c',nf=new Intl.NumberFormat((typeof I18N!=='undefined'?I18N.loc:'en-CA'));
  // The control's own words in French on the national map inside Identify's French Où panel (bare=1): the map's own page is
  // English. Its notes stay English.
  var FR={Where:'Où',Draw:'Tracer','Upload area':'Téléverser une zone',Finish:'Terminer',Cancel:'Annuler','Clear area':'Effacer la zone',
    'Clear invalid area':'Effacer la zone invalide','Clear unresolved areas':'Effacer les zones non résolues','Find parks':'Trouver des parcs',
    'Parks and protected areas':'Parcs et aires protégées','Show the parks':'Afficher les parcs','Clear all':'Tout effacer',Parks:'Parcs',
    Selected:'Sélectionnés','In view':'Dans la vue','All parks':'Tous les parcs'};
  var fr=!BCP&&/[?&]bare=1/.test(location.search)&&french();
  function T(s){return fr&&FR[s]||s;}
  var box=document.createElement('div');box.className='maplibregl-ctrl area';
  box.innerHTML='<button type="button" class="atoggle" aria-expanded="false">'+T('Where')+'</button>'+
    '<div class="abtns"><button type="button" data-a="draw">'+T('Draw')+'</button>'+
    '<label class="afile">'+T('Upload area')+'<input type="file" accept=".geojson,.json,application/geo+json,'+
    'application/json"></label><button type="button" data-a="finish" hidden>'+T('Finish')+'</button>'+
    '<button type="button" data-a="cancel" hidden>'+T('Cancel')+'</button><button type="button" data-a="clear" '+
    'hidden>'+T('Clear area')+'</button></div><div class="apark"><div class="acombo"><input type="text" '+
    'role="combobox" aria-expanded="false" aria-autocomplete="list" aria-controls="'+UID+'" placeholder='+
    '"'+T('Find parks')+'" aria-label="'+(BCP?'BC parks and protected areas':T('Parks and protected areas'))+'" autocomplete="off" spellcheck="false">'+
    '<button type="button" class="atog" tabindex="-1" aria-label="'+T('Show the parks')+'" aria-controls="'+UID+'">'+
    '▾</button></div><div class="apanel" hidden><div class="ahdr"><span></span><button type="button">'+
    T('Clear all')+'</button></div><div class="alist" id="'+UID+'" role="listbox" aria-multiselectable="true" '+
    'aria-label="'+(BCP?'BC parks':T('Parks'))+'"></div><p class="amore" hidden></p>'+(BCP?'':'<details class="acredit"><summary>'+(french()?'Données des parcs et licences':'Park data and licences')+'</summary>'+credit()+'</details>')+'</div></div><div class="achips" hidden></div>'+
    '<p class="anote" aria-live="polite" hidden></p><a class="abox" target="_blank" rel="noopener" hidden></a>'+
    '<p class="alive" aria-live="polite"></p>';
  // a phone starts with the panel folded behind its toggle (map_area.css shows the toggle only there)
  box.classList.add('acol');
  box.querySelector('.atoggle').onclick=function(){this.setAttribute('aria-expanded',String(box.classList.toggle('acol')===false));};
  function el(a){return box.querySelector('[data-a="'+a+'"]');}
  var note=box.querySelector('.anote'),file=box.querySelector('.afile input'),q=box.querySelector('.acombo input'),
    tog=box.querySelector('.atog'),panel=box.querySelector('.apanel'),hdr=box.querySelector('.ahdr'),
    list=box.querySelector('.alist'),more=box.querySelector('.amore'),live=box.querySelector('.alive'),
    chips=box.querySelector('.achips'),abox=box.querySelector('.abox');
  map.addControl({onAdd:function(){return box;},onRemove:function(){}},'top-left');
  function loaded(){return AREAS.filter(function(a){return a.idx;});}
  // Loaded boundaries may be browsed, but every intended member is required for the handoff.
  function unresolved(){return !!INVALID||AREAS.some(function(a){return !a.idx;});}
  function stopUnresolved(e){if(unresolved()){e.preventDefault();e.stopImmediatePropagation();}}
  abox.addEventListener('click',stopUnresolved,true);abox.addEventListener('auxclick',stopUnresolved,true);
  abox.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' ')stopUnresolved(e);},true);
  function drawn(){return AREAS.length&&AREAS[0].drawn;}
  function names(a){var l=a.map(function(x){return x.label||'Park '+x.place;});
    return l.length<2?l.join(''):l.slice(0,-1).join(', ')+' and '+l[l.length-1];}
  function ui(){
    el('draw').hidden=mode;box.querySelector('.afile').hidden=mode;box.querySelector('.apark').hidden=mode;el('finish').hidden=!mode;
    if(mode)close();
    el('cancel').hidden=!mode;el('clear').hidden=mode||(!AREAS.length&&!INVALID);
    el('clear').textContent=T(INVALID?'Clear invalid area':unresolved()?'Clear unresolved areas':'Clear area');el('finish').disabled=pts.length<3;
    var pending=AREAS.filter(function(a){return !a.idx&&!a.error;}),failed=AREAS.filter(function(a){return a.error;}),
      status=(pending.length?'Loading '+names(pending)+'. ':'')+(failed.length?'Could not restore '+names(failed)+'. ':'');
    if(status)status+='Identify is unavailable until every selected area is restored or explicitly removed. ';
    if(unresolved()){BOX=null;abox.removeAttribute('href');}
    var own=AREAS.filter(function(a){return a.key&&!a.place&&a.idx;}),
      t=mode?(pts.length<3?'Click or tap to add corners, or drag to draw the area freehand.':'Double-click, tap the first corner '+
      'or press Finish to close the area.')+' Esc cancels.':(NOTE+' '+status+(own.length?(BCP?'iNaturalist has no place for '+
      names(own)+', so the map uses '+(own.length>1?'their BC Parks boundaries. ':'its BC Parks boundary. '):
      'No iNaturalist place is matched to '+names(own)+', so the map uses '+(own.length>1?'their boundaries':'its boundary')+
      ' from the park list. '):'')+LINK).trim();
    note.textContent=t;note.hidden=!t;abox.hidden=mode||!BOX;
    if(BOX){abox.href=BOX.url;abox.textContent='Or open the box around '+(drawn()?'the shape':names(loaded()))+
      ' in one link, about '+nf.format(BOX.m)+' records';}
    sync();var ps=drawn()?[]:AREAS,sig=ps.map(function(a){return a.key+' '+a.place+' '+!!a.idx+' '+a.label;}).join('|');
    chips.hidden=mode||!ps.length;if(sig===CHIPS)return;CHIPS=sig;chips.innerHTML='';
    ps.forEach(function(a){var c=document.createElement('span'),x=document.createElement('button');
      c.className='achip'+(a.idx?'':' aload');c.textContent=a.label||'Park '+a.place;
      x.type='button';x.textContent='×';x.setAttribute('aria-label','Remove '+names([a]));
      x.onclick=function(){remove(a);};c.appendChild(x);chips.appendChild(c);});
  }
  function paint(){
    if(!ready)return;var f=[];
    loaded().forEach(function(a){a.rings.forEach(function(r){var c=[];for(var i=0;i<r.length;i+=2)c.push([r[i],r[i+1]]);
      c.push(c[0]);f.push({type:'Feature',properties:{},geometry:{type:'LineString',coordinates:c}});});});
    if(mode&&pts.length){f.push({type:'Feature',properties:{},geometry:{type:'LineString',
      coordinates:cursor?pts.concat([cursor]):pts}});
      pts.forEach(function(p,i){f.push({type:'Feature',properties:{first:i===0},
        geometry:{type:'Point',coordinates:p}});});}
    map.getSource('area').setData({type:'FeatureCollection',features:f});
  }
  map.on('load',function(){
    map.addSource('area',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
    map.addLayer({id:'area-line',type:'line',source:'area',filter:['==',['geometry-type'],'LineString'],
      paint:{'line-color':color,'line-width':2.5}});
    map.addLayer({id:'area-pt',type:'circle',source:'area',filter:['==',['geometry-type'],'Point'],
      paint:{'circle-color':'#fff','circle-stroke-color':color,'circle-stroke-width':2,
        'circle-radius':['case',['get','first'],7,4]}});
    ready=true;paint();});
  // The areas changed: a new mask, and a refilter unless quiet.
  function refresh(quiet){VER++;MASK=null;performance.mark('area');paint();ui();if(!quiet&&!INITIAL)ctx.change();
    // the split view's photo space keeps the same area: the drawn shape and the resolved parks as one ring list
    if(parent!==window)parent.postMessage({type:'wtid-area',area:ringlist(),hash:hash(),label:(term()||{}).label||''},location.origin);}
  function ringlist(){return encode(loaded().reduce(function(r,a){return r.concat(a.rings);},[]));}
  // Sets a drawn or loaded shape in place of any area, or clears the area with null.
  function set(rings,msg,quiet,name){NOTE=msg||'';INVALID='';
    AREAS=rings&&rings.length?[{key:'',place:0,label:name||'',drawn:true,rings:rings,idx:index(rings)}]:[];
    refresh(quiet);
  }
  function prepare(rings){
    var raw=corners(rings),r=simplify(clean(rings),MAXV),n=corners(r);
    if(!r.length)throw new Error('The area has no ring with three distinct corners.');
    return {rings:r,msg:raw>MAXV?'Simplified from '+nf.format(raw)+' to '+nf.format(n)+' corners. ':''};
  }
  function start(){mode=true;pts=[];cursor=null;map.doubleClickZoom.disable();map.dragPan.disable();
    map.getCanvas().style.cursor='crosshair';paint();ui();}
  function stop(){mode=false;ended=performance.now();pts=[];cursor=null;drag=null;map.doubleClickZoom.enable();map.dragPan.enable();
    map.getCanvas().style.cursor='';paint();ui();}
  function finish(){if(pts.length<3)return;
    var r=[];pts.forEach(function(p){r.push(p[0],p[1]);});stop();
    try{var p=prepare([r]);set(p.rings,p.msg);}catch(e){NOTE=e.message;ui();}}
  function near(p,pt,px){var q=map.project(p);return Math.hypot(q.x-pt.x,q.y-pt.y)<=px;}
  map.on('click',function(e){if(!mode)return;
    if(pts.length>=3&&near(pts[0],e.point,14)){finish();return;}
    if(pts.length&&near(pts[pts.length-1],e.point,6))return;
    pts.push([e.lngLat.lng,e.lngLat.lat]);paint();ui();});
  map.on('dblclick',function(e){if(mode){e.preventDefault();finish();}});
  map.on('mousemove',function(e){if(mode&&pts.length&&!(drag&&drag.on)){cursor=[e.lngLat.lng,e.lngLat.lat];paint();}});
  // A drag draws freehand, as the photo space's lasso does: started with no corners it closes the area on
  // release, after corners it adds to them. A press that moves under 4px stays a click.
  var drag=null;
  function down(e){if(mode&&!(e.points&&e.points.length>1))drag={on:false,at:e.point,ll:[e.lngLat.lng,e.lngLat.lat],fresh:!pts.length};}
  function move(e){if(!drag||(e.points&&e.points.length>1))return;
    if(!drag.on){if(Math.hypot(e.point.x-drag.at.x,e.point.y-drag.at.y)<4)return;drag.on=true;cursor=null;pts.push(drag.ll);}
    if(!near(pts[pts.length-1],e.point,3)){pts.push([e.lngLat.lng,e.lngLat.lat]);paint();}}
  function up(){var d=drag;drag=null;if(d&&d.on){if(d.fresh)finish();else ui();}}
  map.on('mousedown',down);map.on('touchstart',down);map.on('mousemove',move);map.on('touchmove',move);
  map.on('touchend',up);addEventListener('mouseup',up);
  addEventListener('keydown',function(e){if(e.key==='Escape'&&mode)stop();});
  el('draw').onclick=start;el('cancel').onclick=stop;el('finish').onclick=finish;
  el('clear').onclick=function(){set(null);};
  // A file from Upload area or dropped on the map: its name is the area's chip. A refusal opens the panel to say why.
  function take(f){if(!f)return;function fault(m){NOTE=m;box.classList.remove('acol');ui();}
    if(f.size>MAXMB*1048576){fault('This file is over '+MAXMB+' MB.');return;}
    f.text().then(function(t){var p=prepare(fromGeoJSON(JSON.parse(t)));set(p.rings,p.msg,false,f.name);fit(bbox());})
      .catch(function(e){fault('Could not use '+f.name+': '+(e instanceof SyntaxError?'it is not JSON.':e.message));});}
  file.onchange=function(){var f=file.files[0];file.value='';take(f);};
  var dz=map.getContainer&&map.getContainer();  // Identify's stand-in map has no container to drop on
  if(dz)['dragover','dragleave','drop'].forEach(function(t){dz.addEventListener(t,function(e){
    e.preventDefault();dz.classList.toggle('adrop',t==='dragover');if(t==='drop')take(e.dataTransfer.files[0]);});});
  // iNaturalist answers a busy moment with an error that carries no CORS header, so try twice more
  function get(u,n){return fetch(u).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();})
    .catch(function(e){if(!n)throw e;return new Promise(function(ok){setTimeout(ok,1500);})
      .then(function(){return get(u,n-1);});});}
  function bbox(){var bb=[Infinity,Infinity,-Infinity,-Infinity];
    loaded().forEach(function(a){var b=a.idx.bb;bb=[Math.min(bb[0],b[0]),Math.min(bb[1],b[1]),
      Math.max(bb[2],b[2]),Math.max(bb[3],b[3])];});return bb;}
  function fit(b){map.fitBounds([[b[0],b[1]],[b[2],b[3]]],{padding:40,maxZoom:14});}
  // Adds a park to the area: b is a park from the list, or {place, name} for another iNaturalist
  // place. A park that matches a place takes its boundary, fetched now, for the public-point mask;
  // Identify uses native place membership as described above. Zoom fits the map to the parks.
  function add(b,zoom){if(drawn())AREAS=[];
    if(AREAS.some(function(a){return b.key?a.key===b.key:!a.key&&a.place===b.place;}))return;
    var a={key:b.key||'',place:b.place||0,label:b.name||'',drawn:false,rings:null,idx:null,
      replaceInvalid:!!INVALID};AREAS.push(a);NOTE='';load(a,b,zoom);}
  function fail(a,message){if(AREAS.indexOf(a)<0)return;a.error=message;refresh();}
  function complete(a,rings,label,zoom){if(AREAS.indexOf(a)<0)return;
    var r=prepare(rings),idx=index(r.rings);a.rings=r.rings;a.idx=idx;a.error='';a.label=a.label||label;
    if(a.replaceInvalid)INVALID='';refresh();if(zoom)fit(bbox());}
  function load(a,b,zoom){if(AREAS.indexOf(a)<0)return;
    a.key=b.key||a.key;a.place=b.place||0;a.label=b.name||a.label;a.error='';
    if(!a.place){try{complete(a,decode(b.rings),'',zoom);}catch(e){fail(a,e.message);}return;}
    refresh();
    get(API+a.place,2).then(function(j){if(AREAS.indexOf(a)<0)return;
      var pl=j.results&&j.results[0];if(!pl||!pl.geometry_geojson)throw new Error('no boundary');
      complete(a,fromGeoJSON(pl.geometry_geojson),pl.name,zoom);})
      .catch(function(e){fail(a,e.message);});}
  function remove(a){var i=AREAS.indexOf(a);if(i<0)return;AREAS.splice(i,1);NOTE='';refresh();}
  // The park list, fetched once, when first needed, in name order.
  var PARKS=null,PARKP=null,ROWS=[],ACT=-1,OPEN=false,LT=0,coll=new Intl.Collator('en');
  function parks(){if(!PARKP)PARKP=ctx.get(ctx.parks).then(function(buf){
      var j=JSON.parse(new TextDecoder().decode(buf));
      PARKS=j.parks.map(function(r){return entry(r,j.kinds,!BCP);}).sort(function(a,b){return coll.compare(a.name,b.name);});
      if(!BCP)tagged(PARKS);
      return PARKS;})
      .catch(function(e){PARKP=null;throw e;});
    return PARKP;}
  function find(key){var k=String(key).trim(),b=PARKS.filter(function(p){return p.key===k;})[0];
    if(!b&&/^\d{1,3}$/.test(k))return find(('000'+k).slice(-4));return b;}
  // The park picker: a combobox over the park list. Focus stays in the box, the highlighted row is
  // its aria-activedescendant. Enter, Space or a click ticks or unticks a park and keeps the list
  // open; a park ticked after typing selects the text, so typing again starts a new search.
  function picked(p){return AREAS.some(function(a){return !a.drawn&&a.key===p.key;});}
  function parked(){return AREAS.filter(function(a){return !a.drawn;});}
  function inView(p){var v=map.getBounds(),b=p.bb;
    return b[0]<=v.getEast()&&b[2]>=v.getWest()&&b[1]<=v.getNorth()&&b[3]>=v.getSouth();}
  function say(t){live.textContent='';setTimeout(function(){live.textContent=t;},50);}
  function parksN(n){return n===1?'1 park':nf.format(n)+' parks';}
  function span(cls,text){var e=document.createElement('span');e.className=cls;e.textContent=text;return e;}
  function option(r){var li=document.createElement('div'),p=r.p,nm=span('anm','');li.id=UID+'-'+ROWS.length;
    li.setAttribute('role','option');li.appendChild(span('acheck',''));
    if(r.b){nm.appendChild(document.createTextNode(p.name.slice(0,r.a)));
      nm.appendChild(document.createElement('b')).textContent=p.name.slice(r.a,r.b);
      nm.appendChild(document.createTextNode(p.name.slice(r.b)));}else nm.textContent=p.name;
    li.appendChild(nm);var k=li.appendChild(span('akind',p.tag));k.title=p.kind;
    if(!p.place){k=li.appendChild(span('adrawn','drawn'));k.title=BCP?'iNaturalist has no place for this park; '+
      'the map uses its BC Parks boundary':'No iNaturalist place is matched to this park; the map uses its boundary from the park list';}
    li.onclick=function(){ACT=ROWS.indexOf(r);active();toggle(p);};ROWS.push(r);r.li=li;return li;}
  function render(){var o=listing(PARKS,q.value,picked,inView);ROWS=[];list.textContent='';
    o.groups.forEach(function(g,i){var to=list;
      if(g.label){to=list.appendChild(document.createElement('div'));var h=to.appendChild(span('ahead',T(g.label)));
        h.id=UID+'g'+i;h.setAttribute('role','presentation');to.setAttribute('role','group');
        to.setAttribute('aria-labelledby',h.id);}
      g.rows.forEach(function(r){to.appendChild(option(r));});});
    more.textContent=o.n?'Keep typing to narrow: '+parksN(o.more)+' more.':'No park matches.';
    more.hidden=o.n&&!o.more;ACT=-1;active();sync();return o;}
  function sync(){if(!OPEN)return;var n=parked().length;
    ROWS.forEach(function(r){r.li.setAttribute('aria-selected',picked(r.p));});
    hdr.firstChild.textContent=nf.format(n)+(fr?n>1?' sélectionnés':' sélectionné':' selected')+(n?' · ':'');hdr.lastChild.hidden=!n;}
  function active(){ROWS.forEach(function(r,i){r.li.classList.toggle('aact',i===ACT);});
    if(ACT<0){q.removeAttribute('aria-activedescendant');return;}
    q.setAttribute('aria-activedescendant',ROWS[ACT].li.id);ROWS[ACT].li.scrollIntoView({block:'nearest'});}
  function toggle(p){var a=AREAS.filter(function(x){return !x.drawn&&x.key===p.key;})[0];
    if(a)remove(a);else add(p,true);if(q.value)q.select();
    say(p.name+(a?' removed':' selected')+', '+parksN(parked().length)+' selected.');}
  // Below 480px the list is a full-width panel just under the box.
  function open(){if(OPEN||mode)return;OPEN=true;panel.hidden=false;q.setAttribute('aria-expanded','true');
    var top=matchMedia('(max-width:479px)').matches&&q.getBoundingClientRect().bottom+4;
    panel.style.top=top?top+'px':'';
    // a phone's list ends on the screen; the national list, with its credit below, ends inside the map
    panel.style.maxHeight=top?'min(50vh,'+(innerHeight-top-8)+'px)':
      !BCP&&dz?dz.getBoundingClientRect().bottom-panel.getBoundingClientRect().top-8+'px':'';
    if(PARKS){render();return;}
    list.textContent='';more.textContent='Loading the list of parks.';more.hidden=false;
    parks().then(function(){if(OPEN)render();})
      .catch(function(){more.textContent='Could not load the list of parks.';});}
  function close(){if(!OPEN)return;OPEN=false;panel.hidden=true;q.setAttribute('aria-expanded','false');
    ACT=-1;q.removeAttribute('aria-activedescendant');}
  q.onfocus=open;q.onclick=open;
  q.oninput=function(){if(!OPEN)open();else if(PARKS)render();clearTimeout(LT);
    LT=setTimeout(function(){if(OPEN&&PARKS){var o=listing(PARKS,q.value,picked,inView);
      say(o.n?parksN(o.n)+(q.value.trim()?' match.':'.'):'No park matches.');}},600);};
  q.onkeydown=function(e){var k=e.key,n=ROWS.length,ps;
    if(k==='ArrowDown'||k==='ArrowUp'){e.preventDefault();if(!OPEN){open();return;}
      if(n){ACT=k==='ArrowDown'?Math.min(ACT+1,n-1):Math.max(ACT-1,0);active();}}
    else if((k==='Home'||k==='End')&&OPEN&&n){e.preventDefault();ACT=k==='Home'?0:n-1;active();}
    else if(k==='Enter'){e.preventDefault();if(!OPEN){open();return;}
      if(ACT<0&&q.value.trim()&&n)ACT=0;if(ACT>=0){active();toggle(ROWS[ACT].p);}}
    else if(k===' '&&OPEN&&ACT>=0){e.preventDefault();toggle(ROWS[ACT].p);}
    else if(k==='Escape'&&OPEN){e.preventDefault();close();}
    else if(k==='Backspace'&&!q.value&&(ps=parked()).length){e.preventDefault();remove(ps[ps.length-1]);
      say(ps[ps.length-1].label+' removed, '+parksN(ps.length-1)+' selected.');}
    // Tab goes to the credit's summary, the way to it and its links without a pointer; leaving the box closes the list
    else if(k==='Tab'){var c=OPEN&&!e.shiftKey&&panel.querySelector('.acredit summary');
      if(c){e.preventDefault();c.focus();}else close();}};
  box.addEventListener('focusout',function(e){if(e.relatedTarget&&!box.contains(e.relatedTarget))close();});
  // clicks in the list and on the toggle keep the focus in the box
  [panel,tog].forEach(function(e){e.onmousedown=function(ev){ev.preventDefault();};});
  tog.onclick=function(){if(OPEN)close();else{q.focus();open();}};
  hdr.lastChild.onclick=function(){set(null);say('No parks selected.');};
  document.addEventListener('pointerdown',function(e){if(!box.contains(e.target))close();});
  function ids(s){return String(s||'').split(',').map(function(x){return x.trim();}).filter(Boolean);}
  var keys=ids(ctx.bcpark),places=String(ctx.park||'').split(',').filter(function(x){return x.trim();});
  if(keys.length||places.length){
    places.forEach(function(token){var id=Number(token);
      if(Number.isSafeInteger(id)&&id>0)add({place:id},ctx.fit);
      else{AREAS.push({key:'',place:0,rawPlace:token,label:'Park '+token+' (invalid ID)',drawn:false,
        rings:null,idx:null,error:'A park ID must be a positive safe integer.'});refresh(true);}});
    if(keys.length){var requested=keys.filter(function(k,i){return keys.indexOf(k)===i;}).map(function(k){
      var a={key:k,place:0,label:(BCP?'BC park ':'Park ')+k,drawn:false,rings:null,idx:null};AREAS.push(a);return a;});
      refresh(true);
      parks().then(function(){requested.forEach(function(a){if(AREAS.indexOf(a)<0)return;
        var b=find(a.key);if(b)load(a,b,ctx.fit);else fail(a,'Unknown '+(BCP?'BC park':'park')+' key '+a.key);});})
        .catch(function(e){requested.forEach(function(a){fail(a,e.message);});});}}
  else if(ctx.hash){try{set(decode(ctx.hash),'',true);}catch(e){INVALID=ctx.hash;
    NOTE='The area in this link could not be read. Clear or replace it before opening Identify.';ui();}}
  else ui();
  INITIAL=false;
  // the hash parameters: area=<rings>, or bcpark=<keys> and park=<place ids> for the parks; while
  // the park list loads, the parks the URL names
  function hash(){if(INVALID)return 'area='+encodeURIComponent(INVALID);
    if(drawn())return 'area='+encode(AREAS[0].rings);
    var k=[],p=[];AREAS.forEach(function(a){if(a.key)k.push(encodeURIComponent(a.key));
      else p.push(a.rawPlace!==undefined?encodeURIComponent(a.rawPlace):a.place);});
    return [k.length?'bcpark='+k.join(','):'',p.length?'park='+p.join(','):''].filter(Boolean).join('&');}
  // The area as a filter term: what it keeps, and what iNaturalist can say of it. iNaturalist takes
  // several place ids as OR, so parks that all match a place use its native filter directly.
  function term(){var a=AREAS;if(!a.length)return null;var exact=!unresolved()&&!drawn()&&a.every(function(x){return x.place;});
    return {dim:'area',kind:drawn()?'polygon':'parks',id:hash(),label:drawn()?AREAS[0].label||'Drawn area':names(a),n:a.length,
      exclude:false,mask:function(){return api.mask(ctx.P().n);},
      inat:function(){return exact?{params:{place_id:a.map(function(x){return x.place;}).join(',')},exact:true}:
        {params:{},exact:false};}};}
  var api={
    on:function(){return loaded().length>0;},
    invalid:unresolved,
    // true while drawing and briefly after, so the closing tap opens no record's tip
    busy:function(){return mode||performance.now()-ended<500;},
    ver:function(){return VER;},
    idx:function(){return loaded().map(function(a){return a.idx;});},
    hash:hash,area:ringlist,
    term:term,
    // Park matches for the split view's search box (the picker's matcher), and a pick that ticks one.
    suggest:function(t){if(fold(t).length<2)return Promise.resolve([]);
      var strip=function(x){return fold(x).replace(DESIG,' ').replace(/ +/g,' ').trim();};
      return parks().then(function(){return listing(PARKS,t,picked,inView).groups.reduce(function(a,g){return a.concat(g.rows);},[])
        .filter(function(r){return !picked(r.p);}).slice(0,5).map(function(r){
          return {key:r.p.key,label:r.p.name,sub:r.p.kind,exact:!!strip(t)&&strip(r.p.name)===strip(t)};});}).catch(function(){return [];});},
    pick:function(key){return parks().then(function(){var b=find(key);if(b&&!picked(b))add(b,true);});},
    clear:function(){if(mode)stop();close();if(AREAS.length||NOTE||INVALID)set(null);},
    // 1 for each record inside any of the areas, null without one; extended as shards arrive.
    mask:function(n){var I=loaded().map(function(a){return a.idx;});if(!I.length)return null;
      if(MASK&&MASK.length===n)return MASK;
      var pos=ctx.P().pos,m=new Uint8Array(n),i=0,j;if(MASK){m.set(MASK);i=MASK.length;}
      for(;i<n;i++)for(j=0;j<I.length;j++)if(inside(I[j],pos[2*i],pos[2*i+1])){m[i]=1;break;}
      MASK=m;return m;},
    // The Identify link, through ctx.step, which steps through the batches when there are several.
    link:function(v,url,match,need){var u=link(v,url,match,need);return ctx.step.set(ctx.sel(),LINKS,u);},
    // the records matched past the limit with a filter Identify cannot say, else 0; every(on) lists them all
    capped:function(){return CAP;},every:function(on){if(on!=null)EVERY=!!on;return EVERY;}
  };
  // What iNaturalist can filter (the parks' place_ids) goes into the link as is. Otherwise it lists
  // the records by id, in LINKS, batches of BATCH, and offers the areas' bounding box as one link
  // beside them. Past MAXB batches the note asks for a narrower selection, and until then the link
  // opens the box. url(box, params) builds the link; a null box leaves it out. With need, a filter
  // Identify cannot say, the records are listed by id even without an area (past the limit, the
  // first of them, or all with EVERY). ctx.order(), when it gives a function, reorders the records first.
  function link(v,url,match,need){var t=term();LINKS=[];BOX=null;CAP=0;
    if(unresolved()){LINK='';ui();return null;}
    if(!(t||need)||!ctx.P().n){LINK='';ui();return url(v);}
    var P=ctx.P(),keep=ctx.keep(),S=ctx.S,day=S.up?P.up:P.obs,full=S.lo===0&&S.hi===ctx.LAST,
      ids=[],n=0,i,d,q=t?t.inat():{},L=need&&EVERY?1/0:BATCH*MAXB;
    function dated(i){d=day[i];return d===65535?full:d>=S.lo&&d<=S.hi;}
    var o=ctx.order&&ctx.order();
    if(o){var ix=[];for(i=0;i<P.n;i++)if(keep[i]&&dated(i))ix.push(i);n=ix.length;ix=o(ix);
      for(i=0;i<n&&i<L;i++)ids.push(P.id[ix[i]]);}
    else for(i=0;i<P.n;i++){if(!keep[i]||!dated(i))continue;if(++n<=L)ids.push(P.id[i]);}
    if(q.exact){LINK='Identify uses the iNaturalist park filter for '+t.label+'. '+
      'The map uses public coordinates; obscuration and location uncertainty can make the sets differ.';ui();
      return url(null,q.params);}
    if(!n){LINK='No records inside this area match these filters.';ui();return url(v);}
    var q2=ctx.extra?ctx.extra():'';function listed(){return batches(ids,!!o).map(function(b){b.url+=q2;return b;});}
    if(need&&n>BATCH*MAXB)CAP=n;
    if(n<=L){LINKS=listed();var k=LINKS.length;
      LINK='Exact: '+(k>1?nf.format(n)+' records in '+k+' batches of up to '+BATCH:n===1?'this record by id':
        'these '+nf.format(n)+' records by id')+(n>1?', less any identified since or already reviewed by you.':'.');
      if(k>1&&t)BOX=boxlink(v,url,match,dated,true);ui();return LINKS[0].url;}
    // a filter Identify cannot say: the first records by id beat a link that opens records the map leaves out
    if(need){LINKS=listed();LINK='Exact: the first '+nf.format(ids.length)+' of '+nf.format(n)+' records in '+
      LINKS.length+' batches of up to '+BATCH+', less any identified since or already reviewed by you. Add filters to reach the rest.';ui();return LINKS[0].url;}
    if(!t){LINK='';ui();return url(v);}
    var o=boxlink(v,url,match,dated);
    LINK=nf.format(n)+' records: too many to open exactly (limit '+nf.format(BATCH*MAXB)+'). Make the '+
      'area smaller or add filters. Identify now opens the box around '+(drawn()?'the shape':t.label)+
      ', about '+nf.format(o.m)+' records.';ui();
    return o.url;}
  // One Identify link for the areas' box, with the batches' page size and review filter. side marks
  // the link offered beside the batches, so the button's own link is left alone.
  function boxlink(v,url,match,dated,side){
    var o=boxed(v,bbox(),ctx.P(),function(i){return dated(i)&&match(i);});
    return {url:url(o.box,BOXQ,side),m:o.m};}
  return api;
}
MapArea.encode=encode;MapArea.decode=decode;MapArea.fromGeoJSON=fromGeoJSON;MapArea.simplify=simplify;
MapArea.index=index;MapArea.inside=inside;MapArea.order=order;MapArea.batches=batches;
MapArea.boxed=boxed;MapArea.BOXQ=BOXQ;MapArea.fold=fold;MapArea.entry=entry;MapArea.match=match;
MapArea.listing=listing;MapArea.tagged=tagged;MapArea.credit=credit;MapArea.n=0;MapArea.Q=Q;
return MapArea;
})();
