// Photo search page: query -> index search or precomputed neighbours -> live iNaturalist cards -> Identify.
(function(){
'use strict';
var CFG=ATLAS_SEARCH_CONFIG,Meta=AtlasSearchMeta,Enc=AtlasEncoder;
var K=200,REF_K=12,DUP=0.995,WHOLE=4<<20;  // parts up to 4 MB load whole: one request, not 32 ranges
var DEEP=2000,GAP=1000;  // a search ranks DEEP; Show more lays them out K at a time; ms between a deep link's requests
// provinces the build wrote an id file for: [name, French name, file]; none on the BC site
var PROV=CFG.prov||[];
var FR=typeof I18N!=='undefined'&&I18N.lang==='fr';  // the national page in French (atlas_search_fr.js); its data elements are marked data-raw
function L(en,fr){return FR?fr:en;}
function ask(u){return fetch(FR?I18N.api(u):u);}  // iNaturalist, with French common names on a French page
function num(n){return n.toLocaleString(FR?'fr-CA':'en-CA');}
var qs=new URLSearchParams(location.search);
var DATA=new URL(CFG.dataUrl,location.href).href.replace(/\/*$/,'/');
var S={index:null,encoder:null,cache:new Map(),prov:'',keeps:{},hits:[],parts:[],state:null,run:0,include:[],exclude:[],qvec:null,picks:new Set(),picked:0,lim:0,busy:false};
var EXAMPLES=FR?['nudibranches','colibris','tortue serpentine','colourful mushrooms on moss']:
  ['a nudibranch','a hummingbird feeding at a flower','colourful mushrooms on moss','a jellyfish'];

function $(id){return document.getElementById(id);}
function el(tag,attrs,kids){
  var e=document.createElement(tag);
  Object.keys(attrs||{}).forEach(function(k){if(attrs[k]!==null&&attrs[k]!==undefined)e.setAttribute(k,attrs[k]);});
  (kids||[]).forEach(function(c){e.appendChild(typeof c==='string'?document.createTextNode(c):c);});
  return e;
}
function status(text){$('status').textContent=text;}
function getIndex(){
  if(!S.index)S.index=AtlasSearchIndex.open(DATA,{whole:WHOLE});
  return S.index;
}
// CLIP text towers match captions best, so a bare query gets the caption template the search test used.
function caption(text){text=Meta.plain(text);return /^(an? )?(photo|picture|image)\b/i.test(text)?text:'a photo of '+text;}
function obsUrl(id){return 'https://www.inaturalist.ca/observations/'+id;}
function taxonId(t){return t.id;}
function provOf(name){return PROV.filter(function(p){return p[0]===name;})[0];}
function same(a,b){return a&&b&&a.kind===b.kind&&provOf(a.prov)===provOf(b.prov)&&(a.kind==='id'?a.id===b.id:a.text===b.text);}
function hashProv(){return (provOf(new URLSearchParams(location.hash.slice(1)).get('prov'))||[''])[0];}
// the province is this page's only filter, and only one it can apply: any other is held for the other views
function own(){return S.prov||hashProv()?['prov']:[];}
// has(id) for a province: its observation ids, one file read once when the province is first searched
function keepFor(name){
  if(!S.keeps[name]){
    S.keeps[name]=fetchOnce(new URL(provOf(name)[2],location.href)).then(function(buf){
      var u=new Uint8Array(buf);
      if(u.length>=2&&u[0]===31&&u[1]===139)return new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
      return buf;
    },function(e){
      if(/^\d+$/.test(e.message))throw new Error('The province list returned '+e.message+'. Reload the page.');
      throw e;
    }).then(function(buf){return Meta.idSet(new Uint8Array(buf));});
    S.keeps[name].catch(function(){delete S.keeps[name];});
  }
  return S.keeps[name];
}
// Lists read per search, the manifest's by default. The Northwest Territories' few records lie spread over more of them:
// 0.84 of the exact first 200 at 96 lists, 0.91 at 192. Every other province is at 0.92 or more.
function probes(){return +qs.get('nprobe')||(S.prov==='Northwest Territories'?192:undefined);}
// How many of the ranked hits are laid out: K, or the depth the address asks for.
function shown(){return Math.min(S.hits.length,S.lim||Math.max(K,(S.state&&S.state.depth)||0));}
function load(from){
  return Meta.fetchObservations(S.hits.slice(from||0,shown()).map(function(h){return h.id;}),ask,S.cache);
}
// The cards the address asks for, K at a time: one iNaturalist request each, GAP apart, drawn as each lands. One that
// fails past the first K keeps the cards drawn and leaves Show more to try again. false: a newer search took over.
async function show(run,first){
  S.lim=0;
  var want=shown();
  for(var a=0;a<want||!a;a+=K){
    S.lim=a+K;  // shown() while the rest is on its way
    try{
      if(a&&S.hits.slice(a,shown()).some(function(h){return !S.cache.has(h.id);}))await new Promise(function(r){setTimeout(r,GAP);});
      if(run===S.run)await load(a);
    }catch(e){
      if(run!==S.run)return false;
      S.lim=0;
      if(!a)throw e;
      S.state.depth=a>K?a:0;
      history.replaceState(null,'',hashOf(full(S.state)));
      render('Something went wrong: '+e.message,true);
      return true;
    }
    if(run!==S.run)return false;
    render(null,a>0);
    if(a+K<want)$('morebtn').disabled=true;
    if(!a&&first)first();
  }
  S.lim=0;
  return true;
}

// The encoder is a test fake, an already loaded model, or the real ONNX model after the user agrees to the download.
async function encoderFor(state,confirmed){
  if(window.AtlasEncoderOverride)return window.AtlasEncoderOverride;
  if(S.encoder)return S.encoder;
  var mf=(await getIndex()).manifest,spec=mf.text_encoder;
  if(!spec)throw new Error('This index has no text search model yet. Use "More like this" on a photo instead.');
  var mb=Enc.megabytes(spec);
  if(!confirmed&&!await Enc.isCached(new URL(spec.onnx,DATA).href)){
    S.pending=state;
    $('gatetext').textContent='Text search needs a search model. Downloading search model, about '+mb+
      ' MB, once, best on Wi-Fi. It is stored in this browser afterwards. A full species name or an observation link needs no download.';
    $('gate').hidden=false;$('gobtn').focus();
    $('results').hidden=true;  // the last query's cards would sit under a prompt about the new one
    status('');
    return null;
  }
  $('gate').hidden=true;
  var bar=$('progress');bar.hidden=false;bar.value=0;
  status('Downloading search model, about '+mb+' MB, once...');
  try{
    S.encoder=await Enc.load(mf,DATA,{onProgress:function(f){bar.value=f;}});
  }finally{bar.hidden=true;}
  return S.encoder;
}

// The daily update renames files it replaces, so a 404 means the manifest is stale: reload it once.
async function hitsFor(state,confirmed){
  try{return await hitsFrom(state,confirmed);}
  catch(e){
    if(!e.stale)throw e;
    S.index=null;
    return hitsFrom(state,confirmed);
  }
}
async function hitsFrom(state,confirmed){
  var idx=await getIndex();
  if(state.kind==='id'){
    var nb=await idx.neighbors(state.id);
    if(!nb)return {error:'Observation '+state.id+' is not in the index. It may be new, or no longer need an ID.'};
    return {hits:nb};
  }
  // nprobe and shortlist default to the manifest's; a picked province is kept before the cut, not after
  var opts={k:K,deep:DEEP,keep:S.prov?await keepFor(S.prov):undefined,nprobe:probes()};
  var q=await idx.taxonVector(state.text,FR);  // a taxon name has a precomputed vector: no model, no download
  // so has the listed name nearest to a misspelled one, unless the visitor asked for the text as typed
  var near=q||S.typed===state.text?null:AtlasSearchNear.nearName(await idx.names.taxa,AtlasSearchIndex.normName(state.text));
  if(near)q=await idx.taxonVector(near,FR);
  if(q){S.qvec=q;return {hits:await idx.search(q,opts),near:near&&near.charAt(0).toUpperCase()+near.slice(1)};}
  var enc=await encoderFor(state,confirmed);
  if(!enc)return {gated:true};
  status('Searching...');
  var parts=Meta.subjects(state.text);
  if(parts.length===1){S.qvec=await enc.encode(caption(state.text));return {hits:await idx.search(S.qvec,opts)};}
  // every subject (and the whole sentence) is searched on its own, then min-fused: deeper lists so
  // the fused top K has candidates scored in all of them
  var texts=[state.text].concat(parts),deep={k:K*3,keep:opts.keep,nprobe:opts.nprobe};
  var lists=await Promise.all(texts.map(async function(t,i){
    var v=(await idx.taxonVector(t,FR))||(await enc.encode(caption(t)));
    if(i===0)S.qvec=v;
    return idx.search(v,deep);
  }));
  return {hits:Meta.fuse(lists,K),parts:parts};
}

// The taxon filter lives in the hash with the query, so a shared link carries it; chips mirror it.
function setFilters(state){S.include=state.include||[];S.exclude=state.exclude||[];chips();}
async function start(state,confirmed){
  var run=++S.run;
  S.busy=!!state;  // until this search's first cards are drawn, or it ends without any
  S.state=state;S.parts=[];S.near=null;S.qvec=null;S.picks.clear();S.picked=0;$('gate').hidden=true;$('confirmed').hidden=true;
  S.prov=hashProv();
  if($('prov'))$('prov').value=S.prov;
  if(!state){render();return;}
  setFilters(state);
  $('q').value=state.kind==='id'?String(state.id):state.text;
  status('Searching...');
  try{
    var r=await hitsFor(state,confirmed);
    if(run!==S.run)return;
    if(r.gated||r.error)S.busy=false;
    if(r.gated)return;
    if(r.error){S.hits=[];render(r.error);return;}
    status('Loading photo details from iNaturalist...');
    S.hits=r.hits;S.parts=r.parts||[];S.near=r.near;
    if(await show(run,function(){S.busy=false;$('rh').focus();})&&state.kind==='id')lookalikes(state,run);
  }catch(e){
    if(run!==S.run)return;
    S.busy=false;S.hits=[];render();
    status('Something went wrong: '+e.message);
  }
}

// Confirmed look-alikes: an observation query also searches the reference index of research-grade records
// with its own vector (rebuilt from its codes), when the manifest names one; without it nothing is fetched.
async function lookalikes(state,run){
  var idx=await getIndex(),spec=idx.manifest.reference;
  if(!spec||run!==S.run)return;
  var note=$('cnote'),ul=$('cgroups'),url=new URL(spec.dir,DATA).href.replace(/\/*$/,'/');
  ul.textContent='';note.textContent='Looking for confirmed look-alikes...';$('confirmed').hidden=false;
  try{
    if(!S.ref||S.ref.url!==url)S.ref={url:url,index:AtlasSearchIndex.open(url,{whole:WHOLE})};
    var ref=await S.ref.index,tag=await idx.tagOf(state.id);
    if(tag===null){if(run===S.run)$('confirmed').hidden=true;return;}
    var q=await idx.vector(tag);
    await Meta.fetchObservations([state.id],ask,S.cache);
    var o=S.cache.get(state.id),me=o&&o.user&&o.user.id,rows;
    // the observer's own records can fill any fixed overfetch, so widen until 12 others or the index runs out
    for(var k=REF_K*2;;k*=2){
      var hits=await ref.search(q,{k:k});
      // cos > DUP is the same photo re-uploaded by another account (the offline evaluation drops it too); scores are refined, approximate cosines
      var kept=hits.filter(function(h){return h.score<=DUP;});
      rows=(await ref.rows(kept.map(function(h){return h.id;}))).filter(function(r){return !me||r.observer!==me;});
      if(rows.length>=REF_K||hits.length<k||k>=REF_K*64)break;
    }
    rows=rows.slice(0,REF_K);
    if(run!==S.run)return;
    if(ref.manifest.count)$('cn').textContent=(ref.manifest.count/1e6).toFixed(2)+' million';
    note.textContent=rows.length?'':'No confirmed look-alikes found.';
    // order: votes/sqrt(depth), a nearest species with 1 record leads (it can never win a vote), ties by nearest rank; depth counts the viewer's own records too
    var gs=Meta.bySpecies(rows);
    if(rows.length&&rows[0].depth!==undefined){
      var rank=new Map(),d=new Map();
      rows.forEach(function(r,i){if(!rank.has(r.taxon)){rank.set(r.taxon,i);d.set(r.taxon,r.depth);}});
      var key=function(g){return g.n/Math.sqrt(d.get(g.taxon))+(rank.get(g.taxon)===0&&d.get(g.taxon)===1?1e9:0);};
      gs.sort(function(a,b){return key(b)-key(a)||rank.get(a.taxon)-rank.get(b.taxon);});
    }
    gs.forEach(function(g){
      var links=g.uuids.slice(0,3).map(function(u,i){  // 3 examples keep each species on one line
        return el('a',{'class':'btn',href:obsUrl(u),target:'_blank',rel:'noopener',
          'aria-label':'Example '+(i+1)+' identified as '+g.name},['Example '+(i+1)]);
      });
      ul.appendChild(el('li',{},[el('span',{'class':'count'},[g.n+' of '+rows.length+' identified as ',el('i',{},[g.name])])].concat(links)));
    });
    if(state.show==='confirmed'){  // #id=<obs>&show=confirmed: land on the strip once it is drawn
      var h=$('ch');h.tabIndex=-1;
      h.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
      h.focus({preventScroll:true});
    }
  }catch(e){
    if(run===S.run)note.textContent='Could not load confirmed look-alikes: '+e.message;
  }
}

// Rocchio relevance feedback: the query moves toward the mean of the picked photos' vectors
// (reconstructed from their index codes) and the search runs again. Not in the link.
async function refine(){
  var run=++S.run,idx=(S.busy=true,await getIndex()),ids=Array.from(S.picks);
  status('Searching again with '+ids.length+' picked photo'+(ids.length>1?'s':'')+'...');
  try{
    var tags=S.hits.filter(function(h){return S.picks.has(h.id);}).map(function(h){return h.tag;});
    var vs=await Promise.all(tags.map(function(t){return idx.vector(t);})),q=new Float32Array(S.qvec.length),n=0;
    for(var i=0;i<q.length;i++){var s=S.qvec[i];for(var j=0;j<vs.length;j++)s+=vs[j][i]/vs.length;q[i]=s;n+=s*s;}
    n=Math.sqrt(n);
    for(i=0;i<q.length;i++)q[i]/=n;
    var hits=await idx.search(q,{k:K,deep:DEEP,keep:S.prov?await keepFor(S.prov):undefined,nprobe:probes()});
    if(run!==S.run)return;
    S.qvec=q;S.hits=hits;S.parts=[];S.picked=ids.length;S.picks.clear();
    status('Loading photo details from iNaturalist...');
    await show(run,function(){S.busy=false;$('rh').focus();});
  }catch(e){
    if(run!==S.run)return;
    S.busy=false;
    status('Something went wrong: '+e.message);
  }
}
// Show more: the next K of the ranked hits, under the cards already there. Only their details are fetched.
async function more(){
  var run=S.run,st=S.state,was=st.depth;
  // the button is disabled under the keyboard: focus still there (or fallen to the page) when the load ends is moved on
  var lost=function(){var f=document.activeElement;return !f||f===document.body||f===$('morebtn');};
  $('morebtn').disabled=true;
  st.depth=Math.min(shown()+K,S.hits.length);
  try{
    await load();
    if(run!==S.run)return;
    history.replaceState(null,'',hashOf(full(st)));
    var grid=$('grid'),from=grid.children.length,move=lost();
    render(null,true);
    // to the first new card, or what is left when none was added
    var to=grid.children[from]||($('morebtn').hidden?grid.lastElementChild:null);
    if(move)(to?to.querySelector('a'):$('morebtn')).focus();
  }catch(e){
    if(run!==S.run)return;
    var back=lost();
    st.depth=was;$('morebtn').disabled=false;
    if(back)$('morebtn').focus();
    status('Something went wrong: '+e.message);
  }
}

// append: the cards already drawn stay as they are and only the ones after them are added
function render(message,append){
  var n=shown(),res=Meta.build(S.hits.slice(0,n),S.cache,{include:S.include.map(taxonId),exclude:S.exclude.map(taxonId)}),grid=$('grid');
  if(!append)grid.textContent='';
  $('results').hidden=!S.state;
  if(!S.state)return;
  var st=S.state;
  var head=st.kind==='id'?'Photos like observation '+st.id:'Photos matching "'+(S.near||st.text)+'"';
  if(S.picked)head+=' and '+S.picked+' picked photo'+(S.picked>1?'s':'');
  $('rh').textContent=head+' ('+res.cards.length+')';
  var bits=[];
  if(res.notNeedsId)bits.push(res.notNeedsId+' no longer need an ID');
  if(res.missing)bits.push(res.missing+' no longer returned by iNaturalist');
  if(res.filtered)bits.push(res.filtered+' outside the taxon filter');
  $('dropped').textContent=bits.length?'Left out: '+bits.join(', ')+'.':'';
  var named=Meta.mostNamed(res.cards);$('named').textContent='';
  if(named&&!S.include.some(function(x){return x.id===named.id;})){  // photos of it without the name lie behind these: the taxon filter drops them, and the next K are laid out
    var hide=el('button',{type:'button','class':'btn',id:'unnamed'},[L('Leave out the '+named.n+' already named '+named.name,'Retirer les '+named.n+' déjà nommées '+named.name)]);
    hide.addEventListener('click',function(){
      S.exclude.push({id:named.id,name:named.name});chips();$('filter').open=true;$('rh').focus();  // its chip there takes it back
      go(Object.assign({},S.state,{depth:Math.min(shown()+K,S.hits.length)}));
    });
    $('named').append(hide);
  }
  var parts=(st.kind==='text'&&S.parts)||[];
  $('how').textContent=parts.length>1?L('Each photo matches all of: '+parts.join(', ')+'. The search sees what is in the photo, not who does what to whom. Similarity is the weaker subject\'s.',
    'Chaque photo correspond à tous ces éléments : '+parts.join(', ')+'. La recherche voit ce qui est sur la photo, pas qui fait quoi à qui. La similarité est celle de l\u2019élément le moins ressemblant.'):'';
  if(S.near){
    var typed=el('button',{type:'button','class':'btn',id:'typed'},[L('Search for "'+st.text+'" instead','Chercher plutôt « '+st.text+' »')]);
    typed.addEventListener('click',function(){S.typed=st.text;start(st);});
    $('how').append(L('"'+st.text+'" is not a listed name, so this is the closest one. ','« '+st.text+' » n\u2019est pas un nom de la liste, voici donc le plus proche. '),typed);
  }
  var none=res.filtered&&!res.cards.length?'None of the best '+n+' matches are inside your taxon filter. Name the taxon in your words instead.':'No matching photos.';
  status(message||(res.cards.length?'':none));
  var from=grid.children.length,total=S.hits.length,name=provOf(S.prov);
  res.cards.forEach(function(c,i){if(i>=from)grid.appendChild(cardEl(c,i));});
  $('more').hidden=total<=K;
  var line=L('the closest '+num(n)+' photos. The list stops at '+num(total)+'.','les '+num(n)+' photos les plus proches. La liste s\u2019arrête à '+num(total)+'.');
  $('count').textContent=name?L(name[0]+': ',name[1]+' : ')+line:line.charAt(0).toUpperCase()+line.slice(1);
  $('morebtn').hidden=n>=total;$('morebtn').disabled=false;
  $('morebtn').textContent=L('Show '+Math.min(K,total-n)+' more','Afficher '+Math.min(K,total-n)+' de plus');
  var actions=$('actions');actions.textContent='';
  if(!res.cards.length)return;
  if(S.qvec){
    var n=S.picks.size,again=el('button',{type:'button','class':'btn',id:'again',disabled:n?null:''},
      [n?'Search again with '+n+' picked photo'+(n>1?'s':''):'Tick photos that match, then search again']);
    again.addEventListener('click',refine);
    actions.appendChild(again);
  }
  var batches=IdentifyLinks.prepare(res.cards.map(function(c){return c.id;})).batches;
  batches.forEach(function(b){
    var label=batches.length>1?'Identify '+b.n+' (IDs '+b.lo+' to '+b.hi+')':'Open in iNaturalist Identify ('+b.n+')';
    actions.appendChild(el('a',{'class':'btn primary',href:b.url,target:'_blank',rel:'noopener'},[label]));
  });
}

function cardEl(c,i){
  var title=c.common||c.name||'Unidentified',alt=title+(c.common&&c.name?' ('+c.name+')':'');
  var img=c.photo?el('img',{src:c.photo,alt:alt,loading:'lazy','data-raw':alt==='Unidentified'?null:''}):el('span',{'class':'muted'},['No photo']);
  if(c.photo)img.addEventListener('error',function(){img.replaceWith(el('span',{'class':'muted'},['Photo unavailable']));});
  var more=el('button',{type:'button'},['More like this']);
  more.setAttribute('aria-label','More photos like observation '+c.id);
  more.addEventListener('click',function(){go({kind:'id',id:c.id});});
  var body=el('div',{'class':'body'},[
    el('a',{'class':'name',href:obsUrl(c.id),target:'_blank',rel:'noopener','data-raw':c.name?'':null},[c.name||'Unidentified']),
    el('span',{'class':'common','data-raw':''},[c.common]),
    el('span',{},[c.date||'Date unknown']),
    el('span',{'class':'muted','data-raw':c.place?'':null},[c.place||'Place unknown']),
    el('span',{'class':'muted',title:'How close the photo is to the query, 0 to 1. Compare within this list only: a sentence scores lower than a photo-to-photo search.'},
      ['#'+(i+1)+(c.score===undefined?'':L(' · Similarity '+c.score.toFixed(3),' · Similarité '+c.score.toFixed(3).replace('.',',')))]),  // none past the re-scored shortlist
    el('div',{'class':'links'},[more,pick(c),
      el('a',{'class':'btn',href:CFG.mapUrl+'#record='+c.id,target:'_blank',rel:'noopener'},['Show on map']),
      WtidCarry.share(el('button',{}),function(){return ['id='+c.id];},true)])
  ]);
  return el('li',{'class':'card'},[
    el('a',{'class':'photo',href:obsUrl(c.id),target:'_blank',rel:'noopener','data-raw':alt==='Unidentified'?null:alt,
      'aria-label':'Open observation '+c.id+' on iNaturalist: '+alt},[img]),body]);
}

// A "Matches" tick on a text-search card; the button under the grid counts the ticks.
function pick(c){
  if(!S.qvec||c.tag===undefined)return el('span');
  var box=el('input',{type:'checkbox','aria-label':'Observation '+c.id+' matches'});
  box.checked=S.picks.has(c.id);
  box.addEventListener('change',function(){
    if(box.checked)S.picks.add(c.id);else S.picks.delete(c.id);
    var n=S.picks.size,b=$('again');
    if(!b)return;
    b.disabled=!n;
    b.textContent=n?'Search again with '+n+' picked photo'+(n>1?'s':''):'Tick photos that match, then search again';
  });
  return el('label',{'class':'pick'},[box,' Matches']);
}
// Setting the hash is the navigation: back/forward and shared links all arrive through start().
function full(state){return state&&Object.assign({},state,{include:S.include,exclude:S.exclude,prov:S.prov});}
function hashOf(state){
  var mine=state?Meta.toHash(state).slice(1):S.prov&&'prov='+encodeURIComponent(S.prov);
  var h=[mine].concat(WtidCarry.held(own())).filter(Boolean).join('&');  // the filters ride along, held
  return h&&'#'+h;
}
function go(state){
  state=full(state);
  var h=hashOf(state);
  if(h===location.hash||(!h&&!location.hash))start(state);else location.hash=h;
}

function chips(){
  var ul=$('chips');ul.textContent='';
  [['include',S.include],['exclude',S.exclude]].forEach(function(p){
    p[1].forEach(function(t,i){
      var rm=el('button',{type:'button','aria-label':'Remove '+t.name+' filter'},['×']);
      rm.addEventListener('click',function(){p[1].splice(i,1);filtersChanged();});
      ul.appendChild(el('li',{'class':'chip'+(p[0]==='exclude'?' not':''),'data-raw':t.name},[
        (p[0]==='exclude'?'Not ':'')+t.name,rm]));
    });
  });
}
function addTaxon(list,t){
  if(S.include.concat(S.exclude).some(function(x){return x.id===t.id;}))return;
  list.push(t);filtersChanged();
}
function filtersChanged(){chips();if(S.state)go(S.state);else render();}
var timer=0;
function suggest(){
  var q=$('tq').value.trim(),ul=$('sugg');
  clearTimeout(timer);
  if(q.length<2){ul.textContent='';return;}
  timer=setTimeout(async function(){
    try{
      var found=await Meta.autocomplete(q,ask);
      if($('tq').value.trim()!==q)return;  // a slower reply for an older prefix must not win
      ul.textContent='';
      found.forEach(function(t){
        var label=t.name+(t.common?' ('+t.common+')':''),rank=t.rank?', '+t.rank:'';
        var keep=el('button',{type:'button','aria-label':'Keep only '+label},['Keep']);
        var drop=el('button',{type:'button','aria-label':'Leave out '+label},['Leave out']);
        keep.addEventListener('click',function(){addTaxon(S.include,t);});
        drop.addEventListener('click',function(){addTaxon(S.exclude,t);});
        ul.appendChild(el('li',{'data-raw':label},[el('span',{'class':'muted'},[label+rank+' ']),keep,drop]));
      });
      if(!found.length)ul.appendChild(el('li',{'class':'muted'},['No taxa found.']));
    }catch(e){ul.textContent='';status('Taxon search failed: '+e.message);}
  },300);
}

$('form').addEventListener('submit',function(ev){
  ev.preventDefault();
  go(Meta.parseInput($('q').value));
});
$('gobtn').addEventListener('click',function(){if(S.pending)start(S.pending,true);});
$('tq').addEventListener('input',suggest);
EXAMPLES.forEach(function(t){
  var b=el('button',{type:'button','data-raw':''},[t]);
  b.addEventListener('click',function(){$('q').value=t;go({kind:'text',text:t});});
  $('examples').appendChild(b);
});
window.addEventListener('hashchange',function(){
  var s=Meta.parseHash(location.hash);
  if(!same(s,S.state))start(s);else{
    setFilters(s);
    // only the filters changed: redraw, as ever. A depth typed into the address is laid out when nothing is on its way.
    if(S.busy||S.lim||(s.depth||0)===(S.state.depth||0)){render();$('morebtn').disabled=!!S.lim;}
    else{S.state=s;show(++S.run).catch(function(e){status('Something went wrong: '+e.message);});}
  }
});
$('morebtn').addEventListener('click',more);
if(PROV.length){
  var sel=el('select',{id:'prov'},[el('option',{value:''},[L('All of Canada','Tout le Canada')])].concat(
    PROV.map(function(p){return el('option',{value:p[0]},[L(p[0],p[1])]);})));
  sel.addEventListener('change',function(){S.prov=sel.value;go(S.state&&Object.assign({},S.state,{depth:0}));});
  $('filter').before(el('div',{'class':'srow',id:'prow'},[
    el('label',{'for':'prov'},[L('Province or territory','Province ou territoire')]),sel,
    el('span',{'class':'hint'},[L('For a search by words or by name, not for "More like this".',
      'Pour une recherche par mots ou par nom, pas pour « Plus de photos semblables ».')])]));
}
// a photo search applies the province only: the other filters are held for the other views
WtidCarry.own(own);
start(Meta.parseHash(location.hash));
})();
