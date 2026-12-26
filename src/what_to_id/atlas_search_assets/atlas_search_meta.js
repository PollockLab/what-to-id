// Live iNaturalist metadata for search hits: input parsing, observation cards, taxon filter.
(function(root,factory){
  var api=factory();
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.AtlasSearchMeta=api;
})(typeof globalThis!=='undefined'?globalThis:this,function(){
'use strict';
var API='https://api.inaturalist.org/v1/';
var BATCH=200;

// "123", "#123", or an iNaturalist observation URL -> {kind:'id',id}; anything else is a text query.
function parseInput(raw){
  var t=String(raw||'').trim();
  if(!t)return null;
  var m=/^#?(\d{1,10})$/.exec(t)||/^https?:\/\/(?:[\w-]+\.)?inaturalist\.(?:org|ca)\/observations\/(\d{1,10})(?:[/?#]|$)/i.exec(t);
  if(m&&+m[1]>0&&+m[1]<=4294967295)return {kind:'id',id:+m[1]};
  return {kind:'text',text:t};
}
// Hash <-> state: #q=<text> or #id=<obs>, plus the taxon filter as keep=<id>:<name> and drop=<id>:<name>,
// one param per taxon, so a shared link carries the filter and its chips; prov=<name> (the province,
// spelled as Identify's address spells it) and, for a text query, depth=<ranked photos asked for>.
function parseTaxa(vals){
  return vals.map(function(v){var m=/^(\d+)(?::(.*))?$/.exec(v);return m&&+m[1]>0?{id:+m[1],name:m[2]||('taxon '+m[1])}:null;})
    .filter(Boolean);
}
function parseHash(hash){
  var p=new URLSearchParams(String(hash||'').replace(/^#/,'')),id=p.get('id'),q=p.get('q');
  var f={include:parseTaxa(p.getAll('keep')),exclude:parseTaxa(p.getAll('drop'))};
  if(id&&/^\d+$/.test(id)&&+id>0){
    var s={kind:'id',id:+id,include:f.include,exclude:f.exclude};
    if(p.get('prov'))s.prov=p.get('prov');
    if(p.get('show')==='confirmed')s.show='confirmed';  // land on the look-alike strip
    return s;
  }
  if(!q||!q.trim())return null;
  var t={kind:'text',text:q.trim(),include:f.include,exclude:f.exclude},depth=p.get('depth');
  if(p.get('prov'))t.prov=p.get('prov');
  if(/^\d{1,6}$/.test(depth||'')&&+depth>0)t.depth=+depth;
  return t;
}
function enc(text){return encodeURIComponent(text).replace(/%20/g,'+');}
function toHash(state){
  if(!state)return '';
  var h=state.kind==='id'?'#id='+state.id:'#q='+enc(state.text);
  [['keep',state.include],['drop',state.exclude]].forEach(function(p){
    (p[1]||[]).forEach(function(t){h+='&'+p[0]+'='+t.id+':'+enc(t.name);});
  });
  if(state.prov)h+='&prov='+encodeURIComponent(state.prov);
  if(state.kind!=='id'&&state.depth)h+='&depth='+state.depth;
  return h;
}
// has(id) over a province's observation ids as atlas_search_page packs them: sorted, each the step from
// the one before, every step's low byte first, then the next bytes (four planes).
function idSet(b){
  var n=b.length>>2,ids=new Uint32Array(n),at=0;
  for(var i=0;i<n;i++){at+=b[i]+b[n+i]*256+b[2*n+i]*65536+b[3*n+i]*16777216;ids[i]=at;}
  return function(id){
    var lo=0,hi=n;
    while(lo<hi){var m=(lo+hi)>>1;if(ids[m]<id)lo=m+1;else hi=m;}
    return lo<n&&ids[lo]===id;
  };
}
function smallPhoto(url){return url?String(url).replace(/\/square(\.\w+)/,'/small$1'):'';}

// Sequential, polite fetch of up to 200 ids per request; ``cache`` maps id -> observation.
// iNaturalist escapes some place names for HTML (L&#039;Anse), which text would show as is
var ENT={amp:'&',lt:'<',gt:'>',quot:'"','#39':"'",'#039':"'"};
function unescape_(s){return s.replace(/&(amp|lt|gt|quot|#0?39);/g,function(m,k){return ENT[k];});}
// and spells some Canadian places in codes: "Mount Robson, CA-BC-FF, CA-BC, CA" is "Mount Robson, BC, CA"
function place(s){return unescape_(s).replace(/, CA-[A-Z]{2}-[A-Z]{2}(?=,|$)/g,'').replace(/, CA-([A-Z]{2})(?=,|$)/g,', $1');}
async function fetchObservations(ids,fetchFn,cache){
  var need=ids.filter(function(id){return !cache.has(id);});
  for(var i=0;i<need.length;i+=BATCH){
    var chunk=need.slice(i,i+BATCH);
    var res=await fetchFn(API+'observations?id='+chunk.join(',')+'&per_page='+BATCH);
    if(!res.ok)throw new Error('iNaturalist returned '+res.status+' while loading the photos.');
    var data=await res.json();
    chunk.forEach(function(id){cache.set(id,null);});
    (data.results||[]).forEach(function(o){if(o.place_guess)o.place_guess=place(o.place_guess);cache.set(o.id,o);});
  }
}
function card(o,hit){
  var t=o.taxon||{},ph=o.photos&&o.photos[0];
  return {
    id:o.id,score:hit.score,tag:hit.tag,grade:o.quality_grade,
    photo:ph?smallPhoto(ph.url):'',
    name:t.name||'',common:t.preferred_common_name||'',rank:t.rank||'',
    date:o.observed_on||'',place:o.place_guess||'',
    taxon:t.id,ancestors:t.ancestor_ids||[]
  };
}
// The species that at least a quarter of the cards (and 10) already carry, subspecies included: {id,name,n}, else null.
function mostNamed(cards){
  var best=null,seen=new Set();
  cards.forEach(function(c){
    if(c.rank!=='species'||seen.has(c.taxon))return;
    seen.add(c.taxon);
    var n=cards.filter(function(o){return o.taxon===c.taxon||o.ancestors.indexOf(c.taxon)>=0;}).length;
    if(n>=10&&n*4>=cards.length&&(!best||n>best.n))best={id:c.taxon,name:c.name,n:n};
  });
  return best;
}
function taxonOk(c,include,exclude){
  var inAny=function(ids){return ids.some(function(id){return c.ancestors.indexOf(id)>=0;});};
  if(exclude.length&&inAny(exclude))return false;
  return !include.length||inAny(include);
}
// Hits in rank order -> cards, dropping observations that left Needs ID, vanished, or miss the taxon filter.
function build(hits,cache,filter){
  var inc=(filter&&filter.include)||[],exc=(filter&&filter.exclude)||[];
  var out={cards:[],notNeedsId:0,missing:0,filtered:0};
  hits.forEach(function(h){
    var o=cache.get(h.id);
    if(!o){out.missing++;return;}
    if(o.quality_grade!=='needs_id'){out.notNeedsId++;return;}
    var c=card(o,h);
    if(!taxonOk(c,inc,exc)){out.filtered++;return;}
    out.cards.push(c);
  });
  return out;
}
async function autocomplete(q,fetchFn){
  var res=await fetchFn(API+'taxa/autocomplete?per_page=8&q='+encodeURIComponent(q));
  if(!res.ok)throw new Error('iNaturalist returned '+res.status+' for the taxon search.');
  var data=await res.json();
  return (data.results||[]).map(function(t){
    return {id:t.id,name:t.name,common:t.preferred_common_name||'',rank:t.rank||''};
  });
}
// Field terms the text tower rarely saw. INQUIRE measured a 13-point AP gap for queries with such lingo, so
// each term is swapped for its plain gloss: "frogs in amplexus" -> "frogs in mating with the male clasping the
// female's back". Measured live: swapping puts 7 of the top 8 on frogs, keeping the term and appending the gloss
// left bacteria and a basket star on top.
var PLAIN=[
  ['amplexus','mating with the male clasping the female\'s back'],
  ['brood parasit(?:ism|e|es)','an egg or chick of another species in the nest'],
  ['eclos(?:ion|ing|ed)','emerging from its pupa or egg'],
  ['teneral','freshly emerged, soft and pale'],
  ['instars?','larval stage'],
  ['gravid','pregnant, swollen with eggs'],
  ['leucis(?:m|tic)','pale with white patches, lacking pigment'],
  ['melanis(?:m|tic)','unusually dark, black'],
  ['oviposit(?:ing|ion|s)?','laying eggs'],
  ['nuptial pads?','dark rough thumb pads of a breeding male frog'],
  ['ocelli','eye spots'],
  ['exuviae?','shed skin'],
  ['galls?','a swelling growth caused by an insect or mite'],
  ['frass','insect droppings'],
  ['lek(?:king|s)?','males displaying together to attract females'],
  ['mo[u]lt(?:ing|s)?','shedding old feathers or skin, patchy and scruffy'],
  ['roost(?:ing|s)?','resting, perched for the night'],
  ['basking','lying still in the sun'],
  ['carrion','a dead animal'],
  ['(?:sexually )?dimorphi(?:c|sm)','the male and female look different'],
  ['ectoparasites?','a tick, mite or louse attached to the skin'],
  ['cryp(?:sis|tic colou?ration)','blending into the background'],
  ['aposematic','bright warning colours'],
  ['fasciat(?:ion|ed)','a flattened, ribbon-like crested stem'],
  ['chloro(?:sis|tic)','yellowing leaves'],
  ['necro(?:sis|tic)','dead brown patches of tissue'],
  ['mycelium|hyphae','white thread-like fungal growth'],
].map(function(e){return [new RegExp('\\b(?:'+e[0]+')\\b','gi'),e[1]];});
function plain(text){
  return PLAIN.reduce(function(t,e){return t.replace(e[0],e[1]);},String(text||''));
}
// CLIP text towers score a sentence much like its bag of words, so "a bird eating a frog" ranks lone
// frogs and lone birds high. Connectives that put a second organism or object in frame split the query
// into subjects the page searches separately and fuses with min: every subject must be in the photo.
// "with" and "and" stay whole: "a bird with a red head" and "black and white" describe one subject.
var LINK=/\b(?:eating|eats|preying on|catching|carrying|holding|feeding (?:on|at|from)|pollinating|visiting|perched on|sitting on|resting on|growing on|covered (?:in|with)|infected (?:by|with)|parasiti[sz]ed by|attacked by|on)\b/i;
function subjects(text){
  var raw=String(text||'').trim().replace(/^(?:an? )?(?:photo|picture|image) of /i,'');
  var parts=raw.split(LINK).map(function(p){return p.trim().replace(/[,;.!?]+$/,'');}).filter(function(p){return p.length>2;});
  return parts.length>1?parts:[raw];
}
// Min-fuse ranked lists of {id,score}, the first being the whole query's: an id missing from a list
// takes that list's lowest score, the tightest bound the list gives. Highest fused score first, then
// the whole query's score (ids outside one subject's list share its floor), then lower id.
function fuse(lists,k){
  var floors=lists.map(function(l){return l.length?l[l.length-1].score:-1;});
  var maps=lists.map(function(l){var m=new Map();l.forEach(function(h){m.set(h.id,h.score);});return m;});
  var out=[],seen=new Set();
  lists.forEach(function(l){
    l.forEach(function(h){
      if(seen.has(h.id))return;
      seen.add(h.id);
      var s=Infinity;
      maps.forEach(function(m,i){s=Math.min(s,m.has(h.id)?m.get(h.id):floors[i]);});
      out.push({id:h.id,score:s,tag:h.tag,whole:maps[0].has(h.id)?maps[0].get(h.id):floors[0]});
    });
  });
  out.sort(function(a,b){return b.score-a.score||b.whole-a.whole||a.id-b.id;});
  return out.slice(0,k).map(function(h){return {id:h.id,score:h.score,tag:h.tag};});
}
// Reference rows in rank order -> [{taxon,name,n,uuids}], most rows first, ties in rank order.
function bySpecies(rows){
  var groups=new Map();
  rows.forEach(function(r){
    if(!groups.has(r.taxon))groups.set(r.taxon,{taxon:r.taxon,name:r.name||'taxon '+r.taxon,n:0,uuids:[]});
    var g=groups.get(r.taxon);g.n++;g.uuids.push(r.uuid);
  });
  return Array.from(groups.values()).sort(function(a,b){return b.n-a.n;});
}
return {BATCH:BATCH,bySpecies:bySpecies,mostNamed:mostNamed,parseInput:parseInput,parseHash:parseHash,toHash:toHash,smallPhoto:smallPhoto,
  idSet:idSet,fetchObservations:fetchObservations,build:build,autocomplete:autocomplete,subjects:subjects,fuse:fuse,plain:plain,place:place};
});
