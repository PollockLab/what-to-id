// The evidence search of the Food web page: shows the most promising BC observations for the question ten at a time, each with the
// pair it may show and why it was drawn, and the reader answers one question with four options (keys 1-4: not this predator, not eating,
// can't tell, eating), saved as the three checks (predator, prey, eating) the export has. Annotations,
// the annotations live in localStorage (one key, read defensively); model-study answers also go to the study's Sheet; a signed-in reader can agree with a needs-ID observation's taxon on iNaturalist.
// The next ten come when the last card is answered, or on More photos.
// Rank = the pair's p in the metaweb x the evidence: 4 the field names the pair, 3 it names a coarse ancestor of one animal, 2 the
// description, tags or field text mention a candidate (common or Latin name), 1 they only talk about food (a text hit then names no prey) or the field is empty.
// A Visited flower of record (k visit, pollination page) whose plant is named is an insect card, no question: above species it lists the likely visitors of that plant inside
// the animal's taxon (narrow), a species at needs ID shows what GloBI has on the pair (confirm), a research-grade species is read-only evidence once a question names a side (seen).
// FoodLoop.init(E, onChange); FoodLoop.ask({x, y}) when the question changes; FoodLoop.state(pred, prey) is 'before', 'new' or ''.
var FoodLoop=(function(){
'use strict';
// the predator classes the filter offers: [iNaturalist class, button]; '' is all
var CLASSES=[['','All classes'],['Mammalia','Mammals'],['Aves','Birds'],['Reptilia','Reptiles'],['Amphibia','Amphibians'],['Insecta','Insects']],ANS=['yes','no','unsure'],
  // FOOD: the words foodweb_obs.SEARCHES looked for; the four options of a card's question and the three checks each one saves; only eating shows it (and asks which animal when the field did not name it)
  OPTS=[['Not this predator',['no','unsure','unsure']],['Not eating',['yes','yes','no']],['Can’t tell',['unsure','unsure','unsure']],['Eating',['yes','yes','yes']]],
  // a model-study card's blind six options [label, definition, the three checks, saved label, short button text], [P] the predator's name; the button shows the short text, its title the label and definition; only eating prey asks which animal
  STUDY=[['no [P] in the photo','or the animal shown is a different species, or you cannot tell whether it is a [P]',['no','unsure','unsure'],'no_predator','Predator not here'],['[P] is not eating','it is there, but resting, hunting, feeding on plants, or near other animals without contact',['yes','yes','no'],'not_eating','Not eating'],
    ['cannot tell','[P] is there, but the photo cannot show whether it is eating prey: too far, blurred, cropped or hidden, or the prey is only inferred (a bulge, a bloody mouth)',['unsure','unsure','unsure'],'cannot_tell','Cannot tell'],['[P] is eating prey','holding, carrying, killing or swallowing an animal, alive or dead, or eating eggs; then name the animal',['yes','yes','yes'],'eating_prey','Eating']],
  // SHEET: the study's Apps Script web app (foodweb-sheet.gs), one row per model-study answer; a GET returns only which photos are done or want another answer
  SHEET='https://script.google.com/macros/s/AKfycbx2YiInLT6cz0ja4k5KZxaq091f-AuaQbODLMmVfV02xA61o2KkvQ-QXP16ekD-OVrPGQ/exec',
  KEY='wtid-loop',SHARED=10,COMMON=50,FOOD=['eating','eats','ate','feeding','prey','caught','predation'],WEAK=['prey','caught'],OBS='https://www.inaturalist.org/observations/',API='https://api.inaturalist.org/v1/',TEN=10,W=(typeof EATING_CONFIG!=='undefined'&&EATING_CONFIG.words)||{},CAND=W.cand||'candidate observation',SHOW=8,$=function(id){return document.getElementById(id);};
// #record=<id> (a shared card): read before the page rewrites its hash, drawn first once it fits the question
var WANT=+((/(?:^|&)record=(\d+)(?:&|$)/.exec(location.hash.slice(1))||[])[1]||0);
// #part=i/n (one link per annotator, 1-based): this reader only draws observations with id % n = i-1, so no photo goes to two of them; kept in localStorage
var PART=/(?:^|&)part=(\d+)\/(\d+)(?:&|$)/.exec(location.hash.slice(1));
// the model study is the default source: Burak's set
// who: a random id per browser, the Sheet's annotator column; name: what the annotator typed. QD: the Sheet's {done, more}
var S={ann:{},cls:'',grp:'',sp:'',src:'study',part:null,who:'',name:''},QD={done:new Set(),more:new Set()},H=null,E=null,Q={x:null,y:null},ITEMS=[],deck=[],cur=-1,change=function(){},TOK=new Map(),ready=false;
function load(){
  try{var v=JSON.parse(localStorage.getItem(KEY));
    if(v&&typeof v==='object'){S.ann=v.ann&&typeof v.ann==='object'&&!Array.isArray(v.ann)?v.ann:{};
    S.by=v.by&&typeof v.by==='object'?v.by:{};var c=S.by[location.pathname];S.cls=CLASSES.some(function(k){return k[0]===c;})?c:'';S.part=v.part;
    if(/^[0-9a-f]{8}$/.test(v.who))S.who=v.who;S.name=typeof v.name==='string'?v.name.slice(0,80):'';}}catch(e){}
  if(!S.who)S.who=(Math.random()*4294967296>>>0).toString(16).padStart(8,'0');
  if(PART)S.part=[+PART[1],+PART[2]];
  if(!(Array.isArray(S.part)&&S.part[0]>=1&&S.part[0]<=S.part[1]))S.part=null;
}
// ST: the study's photo list (foodweb-study.json); with it a study card is one photo of the manifest, keyed by photo id, o.obs its observation
var ST=null,SP=[];
function source(r){return (ST?r.st:H&&H.obs[r.o.id])?'study':r.o.k==='text'?'text':'field';}
function study(c){return !!H&&c.r.o.k!=='visit';}
// a fixed scramble of an observation id: the same for every reader and reload
function mix(id,salt){var n=id^salt;n=Math.imul(n^n>>>16,0x85ebca6b);n=Math.imul(n^n>>>13,0xc2b2ae35);return (n^n>>>16)>>>0;}
// one photo in SHARED also goes to a second annotator, so their agreement can be measured at a tenth more work; every photo keeps its id % n owner
function shared(id){return !!S.part&&S.part[1]>1&&mix(id,7)%SHARED===0;}
// the common set: COMMON model-study photos every annotator answers first, to compare each one with all the others on the same photos
var CS=null;
function common(id){
  if(!H||S.part&&S.part[1]<2)return false;
  // with the study's photo list, from the first predator only, so the shared set also counts toward finishing it
  if(!CS)CS=new Set(Object.keys(H.obs).filter(function(k){return !ST||ST.photos[k].r===1;}).map(Number).sort(function(a,b){return mix(a,17)-mix(b,17)||a-b;}).slice(0,COMMON));
  return CS.has(id);
}
// the export's overlap column: all for the common set, 1 for a photo shared with one other annotator
function overlap(id){return common(id)?'all':shared(id)?1:'';}
function mine(id){if(!S.part||common(id))return true;var n=S.part[1],k=id%n,i=S.part[0]-1;return k===i||shared(id)&&(k+1+mix(id,11)%(n-1))%n===i;}
// food web and pollination share the marks, but each page keeps its own class filter
var LOST=false;  // the last save failed: the marks live in this tab only
function save(){S.by=S.by||{};S.by[location.pathname]=S.cls;try{localStorage.setItem(KEY,JSON.stringify({ann:S.ann,part:S.part,by:S.by,who:S.who,name:S.name}));LOST=false;}catch(e){LOST=true;}}
// a second tab (the other page, or this one twice) holds its own copy of the marks: take what it just wrote, so this tab's next save does not undo it; a mark this tab is sending right now stays its own, or send() would not see it land
addEventListener('storage',function(e){if(e.key!==KEY)return;try{var v=JSON.parse(e.newValue);if(!v||typeof v!=='object')return;
  if(v.ann&&typeof v.ann==='object'&&!Array.isArray(v.ann))Object.keys(v.ann).forEach(function(k){if(!SENDING.has(+k))S.ann[k]=v.ann[k];});if(v.by&&typeof v.by==='object')S.by=Object.assign({},S.by,v.by);}catch(x){}});
// the shared queue (no part link): skip photos the Sheet says are done, except the common set; failures keep the last known state
function queue(){
  return fetch(SHEET).then(function(r){return r.json();}).then(function(d){
    if(d&&Array.isArray(d.done)&&Array.isArray(d.more))QD={done:new Set(d.done.map(Number)),more:new Set(d.more.map(Number))};
    if(d&&Array.isArray(d.board))board(d.board);
  },function(){});
}
// the mini leaderboard from the Sheet's GET: [name, photos answered], top 10; one line (top 3 and your place), opens to all 10; textContent only, the names are typed by anyone
function board(l){
  var ol=$('boardl');if(!ol)return;ol.textContent='';
  l=l.slice(0,10).map(function(x){return [String(x[0]).slice(0,80),+x[1]||0];});
  l.forEach(function(x){var li=document.createElement('li');li.textContent=x[0]+': '+x[1]+' photos';ol.appendChild(li);});
  var me=l.findIndex(function(x){return S.name&&lc(x[0])===lc(S.name.trim());});
  $('boardt').textContent='Food web top annotators: '+l.slice(0,3).map(function(x){return x[0]+' '+x[1];}).join(', ')+(me>=0?' · you: #'+(me+1):'');
  $('board').hidden=!l.length;
}
function retired(id){return !S.part&&QD.done.has(id)&&!common(id);}
function lc(s){return String(s||'').toLowerCase();}
// the words that name a prey in a text: its Latin and common name, and the common name's last word ("vole")
function tokens(n){
  if(!TOK.has(n)){var t=[lc(n)],c=lc(E.label(n));if(c!==t[0]){t.push(c);var w=c.split(/[ -]/).pop();if(w.length>=4&&t.indexOf(w)<0)t.push(w);}TOK.set(n,t);}
  return TOK.get(n);
}
function sg(w){return w.length<4?w:/ies$/.test(w)?w.slice(0,-3)+'y':/(ss|us|is)$/.test(w)?w:/(x|ch|sh|ss)es$/.test(w)?w.slice(0,-2):/s$/.test(w)?w.slice(0,-1):w;}  // tiny plural normalizer: s, es, ies to y
function word(text,tok){for(var i=text.indexOf(tok);i>=0;i=text.indexOf(tok,i+1))if((i===0||!/[a-z]/.test(text[i-1]))&&/^(e?s)?([^a-z]|$)/.test(text.slice(i+tok.length)))return true;return false;}  // a plural may end the word ("voles"), not "shrewd"
function mention(text,tok){var s=sg(tok);return word(text,tok)||word(text,s)||/y$/.test(s)&&word(text,s.slice(0,-1)+'ies');}  // "moths" in the metaweb, "a moth" in the text
// the observer's credit is not predation: "caught by @user", "photo by Sam", "caught on trail camera", and what follows an @user in its sentence
function credit(t){return t.replace(/\bcaught on (?:\w+ )?(?:cam\w*|video|film)\b/g,' ').replace(/\b(?:caught|photo(?:graph(?:ed)?)?|picture|image|taken|credit)\s+by\b(?:\s+@\w[\w.]*[^.!?\n]*|\s+\w+)?/g,' ').replace(/@\w[\w.]*[^.!?\n]*/g,' ');}
// group words to a clade name in the metaweb's parent table (hand-curated): named only when the predator has prey under that clade
var GROUP={shrimp:'Caridea',crab:'Brachyura',crayfish:'Astacidea',fish:'Actinopterygii',prickleback:'Stichaeidae',sculpin:'Cottidae',salmon:'Salmonidae',herring:'Clupeidae',insect:'Insecta',moth:'Lepidoptera',butterfly:'Lepidoptera',caterpillar:'Lepidoptera',dragonfly:'Odonata',beetle:'Coleoptera',fly:'Diptera',bee:'Anthophila',grasshopper:'Orthoptera',spider:'Araneae',snail:'Gastropoda',slug:'Gastropoda',clam:'Bivalvia',mussel:'Bivalvia',frog:'Anura',snake:'Serpentes',bird:'Aves',duck:'Anatidae',squirrel:'Sciuridae',rabbit:'Leporidae',damselfly:'Zygoptera','damsel fly':'Zygoptera',ladybug:'Coccinellidae',swallowtail:'Lepidoptera',meadowhawk:'Sympetrum',midge:'Diptera',stickleback:'Gasterosteidae','honey bee':'Apis mellifera'};
// the verbs of eating and killing: what follows the first one is the prey ("Damsel fly eating a moth"), unless it is the predator itself ("kills the darner")
var VERB=/\b(?:eat\w*|ate|feed\w*|fed|devour\w*|prey\w*|caught|catch\w*|captur\w*|kill\w*)\b/;
// what names no prey of the animal: "bird of prey", and its own predator ("caught by a bald eagle")
// a negated or failed catch ("could not see if it caught anything", "didn't catch", "missed") runs to its clause's end, and "no prey" names none
// a bee fly, robber fly, bee-eater or beewolf is no bee or fly prey; a parenthetical meal after another animal's name ("looking for ducks (eating dead salmon)") is that animal's
var NEG=/\b(?:\w+n['’]t|(?:could|did|does|do|was|were|is|are)nt|cannot|not|never|unable to|failed to|miss(?:ed|es)?|without)\b[^.!?\n,;]*|\bno (?:\w+ )?prey\b/g,
  COMPOUND=/\b(?:bee|robber)[ -]fl(?:y|ies)\b|\bbee[ -]?(?:eater|wolf)s?\b/g,
  OTHER=new RegExp('\\b(?:'+Object.keys(GROUP).join('|')+')s?\\b[^.!?\\n(]*\\((?:eating|feeding|eats)[^)]*\\)','g');
function quiet(t){return t.replace(NEG,' ').replace(COMPOUND,' ').replace(OTHER,' ').replace(/\bbirds? of prey\b/g,' ').replace(/[^.!?\n]*\b(?:mobb\w*|harass\w*|dive-?bomb\w*|diving at)\b[^.!?\n]*/g,' ').replace(/\b(?:caught|killed|eaten) by (?:an?|the) [^.!?\n]*/g,' ');}
// "X kills the <this animal>" after the verb: the animal is the victim
function victim(n,post){return tokens(n).some(function(t){return new RegExp('\\b(?:the|an?|this|that) '+t.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'(?![a-z])').test(post);});}
// the first verb that names a prey: "caught" only before a determiner ("caught a shrimp", not "caught in a web", "caught my eye")
function verb(t){var re=new RegExp(VERB.source,'g'),m;while((m=re.exec(t))&&m[0]==='caught'&&!/^\s+(?:an?|the|some|its|his|her|their|this|that|one|two|three|several|another|\d+)\b/.test(t.slice(m.index+6)));return m;}
// every known animal's Latin and full common name (not its last word: "bee" is not a honey bee), for a prey the predator's metaweb row lacks
var EXT=null,EXTA=null;
function pool(){
  var a=E.all();
  if(EXTA!==a){EXTA=a;EXT=[];a.forEach(function(_,n){[lc(n),lc(E.label(n))].filter(function(t,i,l){return t.length>=4&&l.indexOf(t)===i;}).forEach(function(t){EXT.push([t,n,sg(t).replace(/y$/,"")]);});});}
  return EXT;
}
// the pairs one record may show, each with its evidence tier and the reason, as [{pred, prey, tier, why}]
function entries(r){
  if(r.o.k==='visit')return visiting(r);
  var o=r.o,eat=o.k!=='by',known=eat?r.pred:r.prey,named=eat?r.prey:r.pred,out=[];
  if(!known||known.indexOf(' ')<0)return out;
  var all=(eat?E.preys(known):E.preds(known)).map(function(q){return q[eat?1:0];}).filter(function(n,i,a){return a.indexOf(n)===i;}); // subspecies pairs repeat a partner
  function add(n,tier,why){out.push(eat?{pred:known,prey:n,tier:tier,why:why}:{pred:n,prey:known,tier:tier,why:why});}
  if(named&&!E.open(r,eat?'prey':'pred')){add(named,4,'The field names the pair');return out;}
  if(named){all.filter(function(n){return E.within(n,named);}).forEach(function(n){add(n,3,'The field names '+E.label(named)+', not a species');});return out;}
  // the description links the observer's own record of the prey: its taxon is the prey
  // not when it is the predator ("prey of", "killed by", "feeding on the <this animal>"), a chick fed, a flock, or a duplicate of the same genus
  // an animal on scat feeds on scat (not "on the dung fly"): what else the text names (the flies on it, the coyote that left it) is not its prey
  if(o.k==='text'&&/\bon\b[^.!?\n]{0,30}\b(?:scat|dung|droppings)\b(?! fl)/.test(lc(o.d)))return out;
  if(o.lk&&eat){var d=quiet(credit(lc(o.d))),m=verb(d);
    if(!/\bprey (?:of|to)\b|\b(?:killed|eaten|caught) by\b|\bfeeding (?:an?|the|its) (?!\w+ on\b)|\bflock|\baggregation/.test(lc(o.d))&&!(m&&victim(known,d.slice(m.index)))&&o.lk[0].split(' ')[0]!==known.split(' ')[0]){
      add(o.lk[0],3,'The description links the prey’s observation');return out;}}
  var src=[['Description',o.d],['Tags',(o.g||[]).join(' ')],['The field text',o.x]].filter(function(s){return s[1];});
  // a text hit whose only food word was the observer's credit ("caught by me") or the mobbers' sentence names no prey
  function fed(t){return VERB.test(t)||FOOD.some(function(w){return mention(t,w);});}
  var none=o.k==='text'&&src.some(function(s){return fed(lc(s[1]));})&&!src.some(function(s){return fed(credit(quiet(lc(s[1]))));});
  if(!none)src.forEach(function(s){var low=quiet(lc(s[1])),cl=credit(low),m=verb(cl),post=m?cl.slice(m.index+m[0].length):VERB.test(cl)?'':cl,how=s[0]+(s[0]==='Tags'?' mention ':' mentions ');
    // "X kills the <this animal>": the animal in the photo is the victim, so the text names no prey for it
    if(eat&&victim(known,post))return;
    all.forEach(function(n){var t=tokens(n).filter(function(k){return mention(low,k);})[0];
      if(t)add(n,2,how+'“'+t+'”');});
    if(!eat||out.length)return;
    // a prey the metaweb has no pair for: named all the same, it joins the network only once confirmed
    pool().forEach(function(x){if(post.indexOf(x[2])>=0&&mention(post,x[0])&&x[1]!==known&&!E.within(known,x[1])&&!out.some(function(e){return e.prey===x[1];}))add(x[1],2,how+'“'+x[0]+'”');});
    var g=Object.keys(GROUP).filter(function(w){return mention(post,w);});
    g.filter(function(w){return !g.some(function(v){return v!==w&&v.indexOf(w)>=0;});}).forEach(function(w){var c=GROUP[w];if(c!==known&&!out.some(function(e){return e.prey===c;}))add(c,2,how+'“'+w+'”');});});
  if(out.length)return out;
  // only a food word (the text search's): no prey is named, so the card asks about any prey, not the metaweb's likeliest
  // "caught" and "prey" alone name the victim as often ("caught in a web"): such a hit is no card
  if(o.k==='text'){var f=null,weak=false;src.forEach(function(s){var low=credit(quiet(lc(s[1])));FOOD.forEach(function(w){if(!f&&WEAK.indexOf(w)<0&&mention(low,w))f=s[0]+(s[0]==='Tags'?' mention ':' mentions ')+'“'+w+'”';});weak=weak||WEAK.some(function(w){return mention(lc(s[1]),w);});});
    if(!f&&weak)return out;add('',1,f||'Description or tags mention food');return out;}
  // the model's own guess (a taxon, else a group word) is the card's prey; with neither, it asks about any prey, not the metaweb's likeliest
  if(o.k==='model'){var h=H&&H.obs[o.id],l=h?[h.name].concat((h.prey||[]).map(function(q){return q[0];})):[],why='A vision model flagged feeding';
    var g=l.map(function(n){return String(n||'').replace(/ \(.*$/,'');}).filter(function(n){return E.all().has(n);})[0];
    if(!g)l.some(function(n){return Object.keys(GROUP).some(function(w){var c=GROUP[w];return mention(lc(n),w)&&all.some(function(m){return E.within(m,c);})&&(g=c);});});
    add(g||'',1,why);return out;}
  all.forEach(function(n){add(n,1,o.k==='text'?'Description or tags mention food':o.k==='model'?'A vision model flagged feeding':'The '+(o.fn||(eat?'Eating':'Eaten by'))+' field '+(o.x?'has text, no taxon':'is empty'));});
  return out;
}
// an insect card's one pair; a species already confirmed, or a record with no plant named, has none
function visiting(r){
  var o=r.o,kind=r.pred.indexOf(' ')<0?'narrow':o.q==='needs_id'?'confirm':o.q==='research'?'seen':'';
  return r.prey&&kind?[{pred:r.pred,prey:r.prey,tier:4,why:'The field names the plant',kind:kind}]:[];
}
var KINDS=['narrow','confirm','seen'];
// the species GloBI has on the plant (a genus or species) inside the animal's taxon, most records first; records on several plants of a genus add up (1-0.5^n)
function likely(pred,plant){
  var m=new Map();
  E.preds(plant).forEach(function(q){if(q[0].indexOf(' ')>0&&E.within(q[0],pred))m.set(q[0],1-(1-(m.get(q[0])||0))*(1-q[2]));});
  return Array.from(m.keys()).sort(function(a,b){return m.get(b)-m.get(a)||(a<b?-1:1);}).map(function(n){return [n,m.get(n)];});
}
function taxon(n){var i=E.taxonId(n);return 'https://www.inaturalist.org/taxa/'+(i?i+'':'search?q='+encodeURIComponent(n));}
var QUALITY={needs_id:'Needs ID',research:'Research grade',casual:'Casual'};
// a signed-in viewer posts an ID from a card, as Identify's Agree does (identify_inat.js); no oauth config or no client: links only
var IN=typeof IdentifyInat!=='undefined'&&EATING_CONFIG.oauth?IdentifyInat(EATING_CONFIG.oauth):null;
// the taxon's iNaturalist id: from the data, else its exact name in /v1/taxa (the metaweb carries no ids);
// a name two active taxa share (a plant and an insect genus) posts nothing rather than guess
function taxonOf(n){if(typeof n==='number')return Promise.resolve(n);var i=E.taxonId(n);return i?Promise.resolve(+i):fetch(API+'taxa?is_active=true&q='+encodeURIComponent(n)).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();})
  .then(function(j){var t=(j.results||[]).filter(function(x){return x.name===n;});if(t.length!==1)throw new Error(t.length?'Shared name':'No taxon');return t[0].id;});}
if(IN)IN.account(document.getElementById('acct'));  // the header's sign in; cards carry only what posts
var DONE=new Map();  // observation:name -> Posting… or the taxon id posted this visit, so a redrawn card does not post twice
function mark(k,s,off){[].forEach.call(document.querySelectorAll('.post'),function(x){if(x.dataset.k===k){x.textContent=s||x.dataset.t;x.disabled=off;}});}
function post(text,obs,n,label){
  var b=E.el('button','post',text),k=obs+':'+(typeof n==='number'?n:+E.taxonId(n)||n);  // by taxon id where known: an ID posted in the Add ID box settles it
  b.type='button';b.dataset.k=k;b.dataset.t=text;b.setAttribute('aria-label',label);
  if(DONE.has(k)){b.disabled=true;b.textContent=DONE.get(k)===0?'Posting…':'Posted';}
  // two clicks, as Identify asks for a record opened and then Agree: the first arms, leaving the button disarms
  b.onblur=function(){if(b.dataset.arm){delete b.dataset.arm;b.textContent=text;b.setAttribute('aria-label',label);}};
  b.onclick=function(){
    if(!b.dataset.arm){b.dataset.arm=1;setTimeout(b.onblur,6000);b.textContent='Confirm: post to iNaturalist';b.setAttribute('aria-label','Confirm: '+label);return;}
    delete b.dataset.arm;b.setAttribute('aria-label',label);DONE.set(k,0);mark(k,'Posting…',true);
    taxonOf(n).then(function(t){return IN.identify(obs,t).then(function(j){DONE.set(k,t);mark(k,'Posted',true);if(!j||!j.id||!b.isConnected)return;
      // iNaturalist's Withdraw: the ID stays on the observation, struck through, as on Identify
      var w=E.el('button','lnk','Withdraw');w.type='button';
      w.onclick=function(){w.disabled=true;IN.withdraw(j.id).then(function(){w.remove();DONE.delete(k);mark(k,'Withdrawn',true);},function(){w.disabled=false;w.textContent='Not withdrawn. Retry';});};
      b.after(w);});})
      .catch(function(){DONE.delete(k);mark(k,IN.user()?'Not posted. Use iNaturalist':'Signed out. Sign in at the top right',false);});};
  return b;
}
// an ID posted in the Add ID box settles the card's button for the same taxon; one withdrawn there frees it
if(IN)document.addEventListener('wtid-posted',function(e){var d=e.detail,dk=d.obs+':'+d.taxon;if(d.on){DONE.set(dk,d.taxon);mark(dk,'Posted',true);}else DONE.forEach(function(t,k){if(t===d.taxon&&k.indexOf(d.obs+':')===0){DONE.delete(k);mark(k,'',false);}});});
// the insect card's body: the likely visitors, each linking to its iNaturalist taxon page
function insect(c,li,f,d){
  var o=c.r.o,e=c.e,me=IN&&IN.on&&IN.user(),l=e.kind==='narrow'?likely(e.pred,e.prey):[],coarse=e.pred.indexOf(' ')<0,ol=E.el('ol','lk'),g=E.preds(e.prey).filter(function(q){return q[0]===e.pred;})[0];
  l.slice(0,SHOW).forEach(function(x){
    var i=E.el('li'),a=E.el('a',null,E.label(x[0]));a.href=taxon(x[0]);a.target='_blank';a.rel='noopener';
    i.append(a,E.el('em',null,(E.label(x[0])===x[0]?'':x[0]+' · ')+E.words(x[1])));if(me)i.append(post('Post ID',o.id,x[0],'Identify as '+E.label(x[0])+' on iNaturalist'));ol.append(i);});
  d.append(E.el('p','pair',E.label(e.pred)+' on '+E.label(e.prey)),
    E.el('p','evl',(QUALITY[o.q]||o.q)+' · '+E.pl(o.np||1,'photo')+(o.c?' · '+E.pl(o.c,'comment'):'')+' · '+(o.on||'Date unknown')+' · '+(o.at||'Place unknown')),
    e.kind==='seen'?E.el('p','ask','Already identified.'):e.kind==='confirm'?E.el('p','ask',g?'GloBI has '+E.words(g[2])+' of this species on '+E.label(e.prey)+', '+(g[3]||'visits')+'.':'GloBI has no record of this species on '+E.label(e.prey)+'.'):
    E.el('p','ask','Likely visitors of '+E.label(e.prey)+(coarse?', '+E.label(e.pred)+' only':'')+(l.length?' (most GloBI records first):':': none recorded in GloBI.')),ol);
  if(l.length>SHOW)d.append(E.el('p','evl','and '+(l.length-SHOW)+' more'));
  li.classList.toggle('done',e.kind==='seen');
  if(me&&e.kind==='confirm')d.append(post('Agree',o.id,e.pred,'Agree with '+E.label(e.pred)+' on iNaturalist'));
  if(me&&e.kind!=='seen')d.append(IN.picker(o.id));
  var go=E.el('a','open','Open on iNaturalist'),sh=E.el('button');go.href=OBS+o.id;go.target='_blank';go.rel='noopener';WtidCarry.share(sh,function(){return ['record='+o.id];});
  d.append(go,sh);li.append(f,d);li.onclick=function(){if(cur!==deck.indexOf(c))focus(deck.indexOf(c));};
  return li;
}
// the model's P(feeding) for the observation scales the rank (0.5, the neutral, when it has no hint)
function score(e,id){var h=H&&!ST&&H.obs[id];return Math.max(E.p(e.pred,e.prey),0.1)*e.tier*(h?Math.max(h.p,0.1):0.5);}
function ok(e){return (e.kind!=='seen'||Q.x||Q.y)&&(!Q.x||E.hit(e.pred,Q.x))&&(!Q.y||E.hit(e.prey,Q.y))&&(!S.cls||E.inClass(e.pred,S.cls))&&(!S.grp||E.inClass(e.pred,S.grp))&&(!S.sp||e.pred===S.sp);}
// the records for the question not yet drawn or answered, best first, each with its best pair
function ranked(){
  var seen=new Set(deck.map(function(c){return c.r.o.id;}).concat(Object.keys(S.ann).map(Number))),out=[];
  ITEMS.forEach(function(it){
    if(seen.has(it.r.o.id)||!mine(it.r.o.id)||retired(it.r.o.id)||H&&S.src&&source(it.r)!==S.src)return;
    var b=null;it.es.forEach(function(e){if(ok(e)&&(!b||score(e,it.r.o.id)>score(b,it.r.o.id)))b=e;});
    if(b)out.push({r:it.r,e:b,s:score(b,it.r.o.id)});});
  var one=new Set();  // an observation with both fields is two records: its best one only
  // with the model's file: a pair the field already names comes last (iNaturalist has it), the model study's observations before the text search's
  // insect cards: narrow, then confirm, then the already identified
  var late=function(c){return H?{field:0,study:1,text:2}[source(c.r)]:0;};
  // the model study alone is drawn in a fixed scrambled order: best first would show the model's confidence through the order
  // the common set first, then one full pass over the unanswered photos, then in the shared queue the photos wanting another answer; the queue's order differs per annotator so people starting together do not overlap
  if(H)out.forEach(function(c){if(source(c.r)!=='study')return;var id=c.r.o.id;c.s=(S.part?mix(id,3):(mix(id,3)^parseInt(S.who,16))>>>0)+(common(id)?2*4294967296:!S.part&&QD.more.has(id)?0:4294967296);
    if(c.r.st)c.s+=(common(id)?64:16-c.r.st.r)*17179869184;});  // the manifest's predators one at a time, in its order, so stopping early leaves whole predators
  return out.sort(function(a,b){return late(a)-late(b)||KINDS.indexOf(a.e.kind)-KINDS.indexOf(b.e.kind)||b.s-a.s||(a.r.o.on===b.r.o.on?a.r.o.id-b.r.o.id:b.r.o.on>a.r.o.on?1:-1);}).filter(function(c){return !one.has(c.r.o.id)&&one.add(c.r.o.id);});
}
function state(pred,prey){
  if(E.seen(pred,prey))return 'before';
  return Object.keys(S.ann).some(function(i){var a=S.ann[i];return a&&a.v==='yes'&&a.pred&&a.prey&&E.hit(a.pred,pred)&&E.hit(a.prey,prey);})?'new':'';
}
// the pairs the reader confirmed in this browser
function pairs(){var m=new Map();Object.keys(S.ann).forEach(function(i){var a=S.ann[i];if(a&&a.v==='yes'&&a.pred&&a.prey)m.set(a.pred+'|'+a.prey,[a.pred,a.prey]);});return Array.from(m.values());}
function photo(o,a){
  var img=E.el('img');img.src=o.ph;img.alt='Photo of '+E.label(o.t[0]);img.loading='lazy';if(o.sd)inzoom(img,a);
  img.onerror=function(){a.replaceChildren(E.el('span','nophoto',o.sd||!ST&&source({o:o})==='study'?'Photo did not load. Reload the page before you answer it.':'Photo not shown here'));};
  return img;
}
// zoom inside the card: a click zooms where it lands (the wheel goes from 1.5x to 8x, the pointer pans), loading the original photo;
// another click, or Escape, puts it back. The card's photo link only opens iNaturalist when not zoomed.
function inzoom(img,a){
  var z=1;img.classList.add('zable');img.title='Click to zoom in, scroll to zoom further';
  function at(e){var r=a.getBoundingClientRect();img.style.transformOrigin=(100*(e.clientX-r.left)/r.width)+'% '+(100*(e.clientY-r.top)/r.height)+'%';}
  function esc(e){if(e.key==='Escape'){e.stopPropagation();set(1);}}
  function set(v){z=v;a.classList.toggle('zin',z>1);img.style.transform=z>1?'scale('+z+')':'';document[z>1?'addEventListener':'removeEventListener']('keydown',esc,true);}  // on the document: a clicked photo has no focus
  img.addEventListener('click',function(e){e.preventDefault();e.stopPropagation();
    if(z>1){set(1);return;}
    if(!img.dataset.big){img.dataset.big=1;var o=img.src,b=o.replace(/\/(medium|large|small)\./,'/original.');if(b!==o){var t=new Image();a.classList.add('zld');t.onerror=function(){a.classList.remove('zld');};t.onload=function(){t.onerror();if(img.src===o)img.src=b;};t.src=b;}}
    at(e);set(3);document.body.classList.add('zk');});
  img.addEventListener('pointermove',function(e){if(z>1)at(e);});  // a finger drags it too: touch-action is off while zoomed
  img.addEventListener('wheel',function(e){if(z<=1)return;e.preventDefault();at(e);set(Math.min(8,Math.max(1.5,z*(e.deltaY<0?1.2:1/1.2))));},{passive:false});
  img.unzoom=function(){if(z>1)set(1);};
}
// an observation's photos (medium), fetched from iNaturalist on the first flip or zoom only; the card's one photo if that fails
function pics(c){
  var o=c.r.o;if(c.r.st)return Promise.resolve([o.ph]);  // a study card is judged on its one photo
  if(!c.pics)c.pics=fetch(API+'observations/'+o.id).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();})
    .then(function(j){var l=((j.results||[])[0]||{}).photos||[];return l.length?l.map(function(p){return p.url.replace('/square.','/medium.');}):[o.ph];})
    .catch(function(){c.pics=null;return [o.ph];});
  return c.pics;
}
// photo i of the card (wraps), in the card and in the zoom view when it shows this card; the model's box is for the first photo only
function flip(c,i){
  return pics(c).then(function(l){
    c.pi=(i+l.length)%l.length;var f=c.li.querySelector('.ph'),a=f.querySelector('a'),img=a.querySelector('img')||a.appendChild(photo(c.r.o,a));
    img.src=l[c.pi];f.querySelector('.pn').textContent=(c.pi+1)+' / '+l.length;
    var b=a.querySelector('.pbox');if(b)b.hidden=c.pi>0;
    if(Z.c===c)Z.img.src=l[c.pi].replace('/medium.','/large.');
  });
}
// the zoom view: one modal dialog for the page (Escape closes it), the photo fit to the screen, a click or Enter shows it at full size
var Z={};
function zoom(c){
  if(!Z.d){
    Z.d=E.el('dialog','zoom');Z.img=E.el('img');Z.img.alt='';Z.img.tabIndex=0;var x=E.el('button','zx','Close'),p=E.el('button',null,'‹'),n=E.el('button',null,'›');
    x.type=p.type=n.type='button';p.setAttribute('aria-label','Previous photo');n.setAttribute('aria-label','Next photo');
    Z.img.title='Click for full size';Z.img.onclick=function(){Z.d.classList.toggle('full');};
    x.onclick=function(){Z.d.close();};p.onclick=function(){flip(Z.c,Z.c.pi-1);};n.onclick=function(){flip(Z.c,Z.c.pi+1);};
    Z.d.onclose=function(){var f=Z.c&&Z.c.li.querySelector('.zb');Z.c=null;if(f)f.focus();};
    Z.d.onkeydown=function(e){
      if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();flip(Z.c,Z.c.pi+(e.key==='ArrowLeft'?-1:1));}
      else if(e.key==='Enter'&&e.target===Z.img){e.preventDefault();Z.img.click();}};
    var bar=E.el('div','zbar');bar.append(p,n,x);Z.d.append(bar,Z.img);document.body.append(Z.d);
  }
  Z.c=c;Z.d.classList.remove('full');Z.img.alt='Photo of '+E.label(c.r.o.t[0])+', larger';Z.img.src=c.r.o.ph.replace('/medium.','/large.');var zo=c.r.o.ph.replace(/\/(medium|large|small)\./,'/original.'),zt=new Image();zt.onload=function(){if(Z.c===c)Z.img.src=zo;};zt.src=zo;
  Z.d.querySelectorAll('.zbar button:not(.zx)').forEach(function(b){b.hidden=!c.li.querySelector('.pv');});  // one photo: no arrows, as on the card
  Z.d.showModal();Z.img.focus();flip(c,c.pi||0);
}
// the vision-model hint of an observation (foodweb-vlm.json, absent is fine): the card's first line with a P(feeding) bar, and the prey box over the photo (0-1000 coords)
// its prey guess only when the model is the card's one source of prey (tier 1): the text or field's prey wins
function hint(o,a,d,own){
  var h=H&&H.obs[o.id];if(!h)return;
  var g=own?null:h.name||(h.prey[0]&&h.prey[0][0]),b=h.box;
  var l=E.el('p','evl vlm',(h.p>=0.9?'Very likely':h.p>=0.5?'Likely':'Unlikely')+' feeding'+(g?' · prey guess: '+E.label(g):'')),m=E.el('span','vbar'),f=E.el('i');
  l.title='Model P(feeding) '+h.p.toFixed(2);f.style.width=Math.round(h.p*100)+'%';m.append(f);l.prepend(m);d.append(l);
  if(b){var x=E.el('span','pbox');x.style.cssText='left:'+b[0]/10+'%;top:'+b[1]/10+'%;width:'+(b[2]-b[0])/10+'%;height:'+(b[3]-b[1])/10+'%';a.append(x);}
}
// the predator (in the chosen class and source) or, given one, its prey with the most photos left: a blank slot never opens on a question with none
function best(x,side){var q=Q,c={},r;side=side||(x?'prey':'pred');Q={x:x};r=ranked();Q=q;r.forEach(function(k){var n=k.e[side];if(n)c[n]=(c[n]||0)+1;});return Object.keys(c).sort(function(a,b){return c[b]-c[a]||(a<b?-1:1);})[0];}
// the model study photos of this reader's share already answered
function done(){return Object.keys(S.ann).filter(function(i){return H.obs[i]&&mine(+i);}).length;}
function pairText(e){return E.label(e.pred)+(e.tier===4?' eats ':' may be eating ')+(e.prey?E.label(e.prey):'something');}
// photos per predator class for the chosen source and question, not counting answered or retired ones (as ranked() does), one per observation
function counts(){
  var m={},seen={};CLASSES.forEach(function(k){m[k[0]]=0;});
  ITEMS.forEach(function(it){var id=it.r.o.id;if(seen[id]||S.ann[id]||!mine(id)||retired(id)||H&&S.src&&source(it.r)!==S.src)return;
    var es=it.es.filter(function(e){return (e.kind!=='seen'||Q.x||Q.y)&&(!Q.x||E.hit(e.pred,Q.x))&&(!Q.y||E.hit(e.prey,Q.y));});if(!es.length)return;seen[id]=1;m['']++;
    CLASSES.forEach(function(k){if(k[0]&&es.some(function(e){return E.inClass(e.pred,k[0]);}))m[k[0]]++;});});
  return m;
}
// photos per order within the chosen class (or per group within clade c), one per observation, for the second row of chips
function groups(c){
  var m={},seen={};c=c||S.cls;if(!c)return m;
  ITEMS.forEach(function(it){var id=it.r.o.id;if(seen[id]||S.ann[id]||!mine(id)||retired(id)||H&&S.src&&source(it.r)!==S.src)return;
    var es=it.es.filter(function(e){return (e.kind!=='seen'||Q.x||Q.y)&&(!Q.x||E.hit(e.pred,Q.x))&&(!Q.y||E.hit(e.prey,Q.y))&&E.inClass(e.pred,c);});if(!es.length)return;seen[id]=1;
    var o={};es.forEach(function(e){var g=E.below(e.pred,c);if(g)o[g]=1;});Object.keys(o).forEach(function(g){m[g]=(m[g]||0)+1;});});
  return m;
}
function gtally(){
  var box=$('groups');if(!box)return;var m=groups(),ks=Object.keys(m);
  for(var d=0;ks.length===1&&d<3;d++){var m2=groups(ks[0]),k2=Object.keys(m2),rk=E.M().rank||{};if(!k2.length||!rk[k2[0]]||k2.some(function(g){return rk[g]!==rk[k2[0]];}))break;m=m2;ks=k2;}  // one order (all reptiles are lizards and snakes, say): its groups instead, when they share one rank
  if(S.grp&&!m[S.grp])S.grp='';  // a chosen group with no photo left falls back to the whole class
  ks.sort(function(a,b){return m[b]-m[a]||E.label(a).localeCompare(E.label(b));});
  box.hidden=!S.cls||!ks.length;if(box.hidden){box.replaceChildren();return;}
  var all=CLASSES.filter(function(k){return k[0]===S.cls;})[0][1];
  var had=box.contains(document.activeElement);  // a rebuilt row must not drop the keyboard's place
  box.replaceChildren();E.seg(box,[['','All '+all.toLowerCase(),'All '+all.toLowerCase()]].concat(ks.map(function(g){var l=E.label(g),t=(l===g?g:l+' ('+g+')')+' ('+m[g].toLocaleString('en-US')+')';return [g,t,t];})),setGroup,function(){return '#';});
  E.ticked(box,S.grp);if(had)box.querySelector('[aria-checked=true]').focus();
}
// the study's predators by class, one tap each, in place of the grid (which names no study prey) and the class and order rows.
// Each counts this reader's share of its photos and fills a bar with the share answered, so a team sees which predator still needs hands
function ptally(){
  var box=$('preds');if(!box)return;var n={},d={},c={},seen={};
  ITEMS.forEach(function(it){var id=it.r.o.id,p=it.r.pred;if(seen[id]||!it.r.st||SP.indexOf(p)<0||!mine(id)||H&&S.src&&source(it.r)!==S.src)return;
    seen[id]=1;n[p]=(n[p]||0)+1;if(S.ann[id]||retired(id))d[p]=(d[p]||0)+1;c[p]=c[p]||it.r.st.c||'';});
  var ks=Object.keys(n);box.hidden=!ks.length;if(box.hidden){box.replaceChildren();return;}
  if(S.sp&&!n[S.sp])S.sp='';
  var had=box.contains(document.activeElement),pp=function(k){return k.toLocaleString('en-US')+' photo'+(k===1?'':'s');},
    sum=function(a,m){return a.reduce(function(t,p){return t+(m[p]||0);},0);};
  var chip=function(q,name,k,done){var a=E.el('a','pc'+(k&&done===k?' done':''));a.href='#';a.dataset.q=q;a.setAttribute('role','radio');
    var t=name+', '+pp(k)+', '+done.toLocaleString('en-US')+' answered';a.setAttribute('aria-label',t);a.title=t;
    var b=E.el('i');b.style.width=(k?100*done/k:0)+'%';a.append(E.el('span',null,name),E.el('span','n',k.toLocaleString('en-US')),b);return a;};
  var all=chip('','All '+ks.length+' predators',sum(ks,n),sum(ks,d)),rows=[all],g=E.el('div','pgs');
  CLASSES.concat([['','Other']]).forEach(function(k,ix){var ps=ks.filter(function(p){return ix<CLASSES.length?k[0]&&c[p]===k[0]:!CLASSES.some(function(x){return x[0]&&x[0]===c[p];});});if(!ps.length)return;
    ps.sort(function(a,b){return n[b]-n[a]||E.label(a).localeCompare(E.label(b));});
    var row=E.el('div','pg'),h=E.el('b',null,k[1]),cs=E.el('div','pcs');h.append(E.el('small',null,E.pl(ps.length,'predator')));
    ps.forEach(function(p){var a=chip(p,E.label(p),n[p],d[p]||0);cs.append(a);rows.push(a);});row.append(h,cs);g.append(row);});
  var now=E.el('p','pnow');now.hidden=!S.sp;
  if(S.sp){var bk=E.el('button','btn quiet','All predators');bk.type='button';bk.onclick=function(){setSp('');rows[0].focus();};
    now.append(E.el('span',null,'Labelling '+E.label(S.sp)+': '+pp(n[S.sp])+', '+(d[S.sp]||0).toLocaleString('en-US')+' answered'),bk);}
  var grp=E.el('div','pick');grp.setAttribute('role','radiogroup');grp.setAttribute('aria-label','Whose photos to label');grp.append(all,g);
  rows.forEach(function(a,i){a.setAttribute('aria-checked',String(a.dataset.q===S.sp));a.tabIndex=a.dataset.q===S.sp?0:-1;
    a.onclick=function(e){if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;e.preventDefault();setSp(a.dataset.q);};
    a.onkeydown=function(e){if(e.key===' '){e.preventDefault();a.click();}var j=e.key==='ArrowRight'||e.key==='ArrowDown'?1:e.key==='ArrowLeft'||e.key==='ArrowUp'?-1:0;
      if(j){e.preventDefault();var o=rows[(i+j+rows.length)%rows.length];o.focus();o.click();}};});
  box.replaceChildren(E.el('h3',null,'Whose photos?'),grp,now);
  if(had)box.querySelector('[aria-checked=true]').focus();
}
// the visible name carries its count; the long accessible name (set by seg) must say it too
function tally(){
  gtally();ptally();var box=$('classes');if(!box||!ITEMS.length)return;var m=counts();
  [].forEach.call(box.children,function(b){var k=CLASSES.filter(function(c){return c[0]===b.dataset.q;})[0];if(!k)return;
    b.dataset.l=k[1];b.textContent=k[1]+' ('+m[k[0]].toLocaleString('en-US')+')';b.setAttribute('aria-label',b.title+', '+E.pl(m[k[0]],'photo'));b.hidden=!!k[0]&&!m[k[0]]&&S.cls!==k[0];});
}
function meter(){
  tally();
  var r=ranked(),n=r.length,k=function(x){return r.filter(function(c){return c.e.kind===x;}).length;},m=n-k('confirm')-k('seen'),
    // the pollination page counts its insect cards apart: to narrow, to confirm, already identified
    got=[m||!k('confirm')&&!k('seen')?E.pl(m,CAND)+(k('narrow')?' to narrow':''):'',k('confirm')?k('confirm')+' to confirm':'',k('seen')?k('seen')+' already identified':''].filter(Boolean).join(', ');
  // no view waits for a click: the first photos come on their own, the rest after each answer or on More photos
  if(ready&&n&&!deck.length)setTimeout(function(){if(!deck.length)draw(true);},0);
  var shown=deck.filter(function(c){return !c.ans;}).length;  // shown and not yet answered: still left
  $('draw').hidden=!n||!ready;  // the first photos come on their own, so the button only ever offers more
  $('cand').textContent=(S.part&&S.part[1]>1?'Your share: part '+S.part[0]+' of '+S.part[1]+'. ':'')+(H&&ready?(n||deck.some(function(c){return !c.ans;})?(S.cls||S.sp||Q.x||Q.y?E.pl(n+deck.filter(function(c){return !c.ans;}).length,'photo')+' left'+(S.sp||S.grp||S.cls?' for '+(S.sp||S.grp?E.label(S.sp||S.grp):CLASSES.filter(function(k){return k[0]===S.cls;})[0][1]):' here')+'.':done()+' of '+(done()+n+deck.filter(function(c){return !c.ans;}).length)+' photos answered.'):S.cls||S.sp||Q.x||Q.y?(S.cls?'No photos to answer in this class. Pick All classes to widen it.':'No photos left for this pick. Go back to the full list.'):'All photos answered. Thank you.')+(LATE.size?' '+E.pl(LATE.size,'answer')+' not sent yet. '+(LOST?'Not kept in this browser, so keep this tab open.':'Kept in this browser and sent again later.'):''):!ready?E.pl(n,CAND)+' so far. Searching descriptions and tags.':n?got+(Q.x||Q.y?' for this question.':' across the whole web.'):deck.length?(deck.length>1?'All '+E.pl(deck.length,'card')+' for this question are shown.':'The one card for this question is shown.'):Q.x&&Q.y&&!S.cls?W.nophoto||'No photo of this pair yet. Ask X eats or eats Y to see what there is.':W.noquestion||'No photo for this question yet. Try another class or source.');
  $('cand').classList.toggle('err',!!(H&&LATE.size));  // an answer that did not reach the sheet must not pass for a count
}
// the three answers of a mark: a saved single mark (yes, no, unsure) is the same answer to all three
function steps(a){var t=a&&a.st;return Array.isArray(t)&&t.length===3&&t.every(function(x){return ANS.indexOf(x)>=0;})?t:a&&ANS.indexOf(a.v)>=0?[a.v,a.v,a.v]:[];}
// Shows it only when the animals are eating and neither photo-check said no; else Not visible if any said no, else Can't tell
function verdict(t){return t[2]==='yes'&&t[0]!=='no'&&t[1]!=='no'?'yes':t.indexOf('no')>=0?'no':'unsure';}
var STEPS=['Predator','Prey','Eating'],SAY={yes:'yes',no:'no',unsure:'can’t tell'};
function question(c){return study(c)?'Is '+E.label(c.e.pred)+' ('+c.e.pred+') eating something?':'Is '+E.label(c.e.pred)+' eating '+(c.e.prey?E.label(c.e.prey):'anything')+'?';}
// a study answer reads as its button does: Predator not here and Not eating are both a no, and after a reload this line is all that tells them apart
function said(lab){var x=STUDY.filter(function(y){return y[3]===lab;})[0];return x&&x[4];}
function status(c){
  var a=S.ann[c.r.o.id],li=c.li,s=li.querySelector('.res'),busy=!li.querySelector('.which').hidden,got=busy?c.ans:steps(a);
  li.querySelector('.ask').textContent=a&&!busy?'':question(c);
  li.querySelector('.sum').textContent=got.map(function(x,i){return STEPS[i]+': '+SAY[x];}).join(' · ')+(!a||busy?'':a.out?' · Not sent yet, retried on your next visit':a.sent?' · Sent':'');
  s.textContent=!a||busy?'':a.v==='yes'?'Shows it'+(a.pred&&a.prey?': '+pairText({pred:a.pred,prey:a.prey,tier:4}).replace(' eats ',' eating '):''):said(a.lab)||(a.v==='no'?'Not visible':'Can’t tell');
  li.classList.toggle('done',!!a);
  [].forEach.call(li.querySelectorAll('.mk button'),function(k,i){k.setAttribute('aria-pressed',(!!a||busy)&&i===c.pick);});  // the answer just given stays marked; shortcut: not restored after a reload, the .res line carries it then
  var h=li.querySelector('.hand'),y=!!a&&!busy&&!study(c)&&a.v==='yes'&&!!a.pred&&!!a.prey,bl=study(c)&&!a,pa=li.querySelector('.ph a');h.hidden=!y;li.querySelector('a.open').hidden=y||bl;var pre=li.querySelector('.pre');if(pre)pre.hidden=!bl;c.sh.style.display=bl?'none':'';  // one link to the observation: the hand-off, else the plain one; a study card shows none until answered (the observation page shows the prey)
  if(!bl&&!pa.href){pa.href=OBS+(c.r.o.obs||c.r.o.id);pa.target='_blank';pa.rel='noopener';}
  if(y){var by=c.r.o.k==='by',n=E.label(by?a.pred:a.prey),f=by?'Eaten by':'Eating';h.dataset.name=n;
    h.querySelector('a').textContent='Add '+f+' = '+n+' on iNaturalist';h.querySelector('.hint').textContent='On the observation, open Observation fields, pick '+f+', enter '+(by?'the predator':'the prey')+'. GloBI reads that field as “'+(by?'eaten by':'eats')+'”, so the pair joins the open record.';h.querySelector('.cp').textContent='Copy';
    // the field already names the confirmed pair: nothing to add, say where it is recorded
    var o=c.r.o,has=!study(c)&&!!o.fn&&!!o.f&&o.f[0]===(by?a.pred:a.prey);h.querySelector('.cp').hidden=has;
    if(has){h.querySelector('a').textContent='Recorded on iNaturalist: '+o.fn+' = '+n;h.querySelector('.hint').textContent=E.ro(o.fn)?'GloBI reads this field as “'+E.ro(o.fn)+'”. Nothing to add.':'Nothing to add.';}}
}
function next(){for(var k=1;k<=deck.length;k++){var i=(cur+k)%deck.length;if(!S.ann[deck[i].r.o.id]){focus(i);return;}}draw();}
function focus(i,quiet){
  cur=i;deck.forEach(function(c,j){c.li.classList.toggle('cur',j===i);var zi=j!==i&&c.li.querySelector('.ph img');if(zi&&zi.unzoom)zi.unzoom();});if($('pos'))$('pos').textContent=deck[i]?'Photo '+(i+1):'';if(deck[i])deck[i].t0=deck[i].t0||Date.now();
  if($('prev'))$('prev').disabled=i<1;  // nothing before the first photo; the k and left-arrow keys stop there too
  var nx=deck.slice(i+1).filter(function(c){return !S.ann[c.r.o.id];})[0],im=nx&&nx.li.querySelector('.ph img');if(im)im.loading='eager';  // the next photo loads now, not when Next shows it
  if(deck[i]&&!quiet)deck[i].li.scrollIntoView({block:study(deck[i])?'start':'nearest',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});
}
function put(c,t,pred,prey){
  var a={v:verdict(t),st:t.slice(),on:new Date().toISOString().slice(0,10),ask:[c.e.pred,c.e.prey]};if(c.lab)a.lab=c.lab;if(pred){a.pred=pred;a.prey=prey;}
  var id=c.r.o.id;
  var st=c.r.st,ps=st?st.s.filter(function(x){return x[0]==='draw';}):[];
  if(study(c))a.out={observation_id:c.r.o.obs||id,photo_id:st?id:'',photo_position:st?st.i:'',in_index:st?st.x:'',slice:st?st.s.map(function(x){return x[0];}).filter(function(x,i,l){return l.indexOf(x)===i;}).join('+'):'',
    weight:st?Math.max.apply(null,st.s.map(function(x){return x[0]==='draw'?1:x[1];})):'',  // the pool weight (census 1, sample its inverse inclusion probability); search photos are 1
    pairs:ps.map(function(x){return x[4]+'@'+x[2]+'.'+x[3];}).join('; '),manifest:ST?ST.version:'',part:S.part?S.part.join('/'):'',shared:overlap(id),answer:a.v,is_predator:t[0],is_prey:t[1],is_eating:t[2],label:a.lab||'',
    predator:a.pred||'',prey:a.prey||'',seconds:c.t0?Math.round((Date.now()-c.t0)/1000):'',saved_at:new Date().toISOString(),version:document.lastModified,annotator:S.who,name:S.name};
  S.ann[id]=a;save();status(c);change();next();meter();send(id);
}
// posts a study answer's row to the Sheet; it stays in a.out (localStorage) until the post goes through, and is sent again on the next visit
// no-cors: the reply is unreadable, so a reached network counts as sent
var SENDING=new Set(),LATE=new Set();  // answers whose post failed on this visit: the study card hides its own Not sent line, so the status line counts them
function send(id){
  id=+id;var a=S.ann[id];if(!a||!a.out||SENDING.has(id))return;SENDING.add(id);
  fetch(SHEET,{method:'POST',mode:'no-cors',body:JSON.stringify(a.out)}).then(function(){
    SENDING.delete(id);var l=Array.from(LATE);LATE.clear();l.forEach(function(i){if(i!==id)send(i);});  // the network is back: the failed ones go again now
    if(S.ann[id]!==a)return send(id);delete a.out;a.sent=1;save();deck.forEach(function(c){if(c.r.o.id===+id)status(c);});meter();
  },function(){SENDING.delete(id);LATE.add(id);meter();});
}
function copy(t,cs){(navigator.clipboard?navigator.clipboard.writeText(t):Promise.reject()).then(function(){cs.textContent='Copied';},function(){cs.textContent='Copy failed';});}
// the model's best prey guess for an observation among the names, or a species within the card's prey (its Latin name, "Latin (common)" read as Latin)
function guess(c,names){
  var h=H&&H.obs[c.r.o.id],l=h?[h.name].concat((h.prey||[]).map(function(q){return q[0];})):[];
  return l.map(function(n){return String(n||'').replace(/ \(.*$/,'');}).filter(function(n){return E.all().has(n)&&(names.indexOf(n)>=0||E.hit(n,c.e.prey));})[0]||null;
}
// Shows it on a card whose field does not name the pair: which animal, from the candidates (or any in the metaweb)
function which(c){
  var li=c.li,o=c.r.o,eat=o.k!=='by',known=eat?c.e.pred:c.e.prey,M=E.M(),box=li.querySelector('.which'),pick=null;
  if(!box.hidden)return;
  box.hidden=false;
  // Escape closes the list first; with the list closed it leaves the prey step, so the number keys answer again (capture: read the list before the picker closes it)
  box.esc||box.addEventListener('keydown',box.esc=function(e){var i=box.querySelector('.pk input');if(e.key!=='Escape'||(i&&i.getAttribute('aria-expanded')==='true'))return;box.hidden=true;document.activeElement.blur();status(c);},true);
  function fill(names){
    var g=eat&&!study(c)?guess(c,names):null,v=study(c)?null:g||(eat?c.e.prey:c.e.pred)||null,h=box.querySelector('.pk');if(g&&names.indexOf(g)<0)names=names.concat(g);
    h.replaceChildren(EatingPicker.create({id:'w'+o.id,ph:'Which '+(eat?'prey':'predator')+'?',value:v,names:names,obs:[],parent:M.parent,rank:M.rank,groups:M.groups,label:E.label,more:more,
      onPick:function(n){pick=n;value(n);box.querySelector('.ok').focus();}}));  // Enter picks, Enter again confirms
    h.querySelector('input').setAttribute('aria-label','Which '+(eat?'prey':'predator')+' does the photo show?');pick=v;value(v);
  }
  // the iNaturalist field value for the animal picked, to copy before Confirm
  function value(n){box.querySelector('.ev').textContent=(eat?'Eating':'Eaten by')+' = '+E.label(n);box.querySelector('.cs').textContent='';compare(n);}
  // research-grade photos of the animal picked, within 50 km of this photo when it has a place, to compare look-alikes
  // and, by species, of its relatives there (the parent in the taxon table, else a binomial's genus): the other squirrels beside the one picked
  function compare(n){var as=box.querySelectorAll('.cmp'),ll=o.ll,up=n&&(M.parent&&M.parent[n]||(n.indexOf(' ')>0?n.split(' ')[0]:''));
    function to(a,t,txt,sp){a.hidden=!t;if(!t)return;a.textContent=txt+(ll?' near here':'');
      a.href='https://www.inaturalist.org/observations?photos=true&quality_grade=research&taxon_name='+encodeURIComponent(t)+(sp?'&view=species':'')+(ll?'&lat='+ll[0]+'&lng='+ll[1]+'&radius=50':'');}
    to(as[0],n,'Compare photos of '+E.label(n),n&&n.indexOf(' ')<0);to(as[1],up,'Its relatives ('+E.label(up)+')',1);}
  box.querySelector('.cp').onclick=function(){copy(E.label(pick),box.querySelector('.cs'));};
  function uniq(l){return Array.from(new Set(l));}
  fill(uniq((eat?E.preys(known):E.preds(known)).map(function(q){return q[eat?1:0];})));
  box.querySelector('.all').onclick=function(){fill(uniq(M.pairs.map(function(q){return q[eat?1:0];})));};
  box.querySelector('.ok').onclick=function(){if(pick){box.hidden=true;put(c,c.ans,eat?known:pick,eat?pick:known);}else box.querySelector('.pk input').focus();};  // nothing picked: the list opens, not silence
  (pick?box.querySelector('.ok'):box.querySelector('.pk input')).focus();  // nothing chosen yet: Enter on Confirm would do nothing
}
// any taxon, for an animal the metaweb lacks: iNaturalist's taxon search, the Latin name picked as the metaweb's are
function more(q){
  return fetch(API+'taxa/autocomplete?per_page=10&q='+encodeURIComponent(q)).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();})
    .then(function(j){
      // iNaturalist also matches names the list does not show: a row that shows the typed text goes first, so Enter picks what was typed
      function off(t){return ((t.preferred_common_name||'')+' '+t.name).toLowerCase().indexOf(q.toLowerCase())<0;}
      return (j.results||[]).filter(function(t){return t.name;}).sort(function(a,b){return off(a)-off(b);}).map(function(t){E.add(t.name,t.preferred_common_name,t.id);return t.name;});
    });
}
// option i (0-3, a study card 0-5) of the card's question finishes the mark; Eating on a card whose field does not name the pair (a study card always) asks which animal
function answer(c,i){
  if(study(c)&&!S.name){$('whon').hidden=false;$('who').focus();return;}  // a study answer nobody can be told apart by is not taken
  if(study(c)&&c.li.querySelector('.nophoto'))return;  // its photo failed: the card asks for a reload first
  var sd=study(c),t=sd?STUDY[i][2]:OPTS[i][1],y=verdict(t)==='yes';c.ans=t;c.pick=i;c.lab=sd?STUDY[i][3]:null;c.li.querySelector('.which').hidden=true;
  if(y&&(sd||c.e.tier!==4))return which(c),status(c);
  put(c,t,y?c.e.pred:undefined,c.e.prey);
}
function card(c){
  var o=c.r.o,li=E.el('li'),f=E.el('figure','ph'),a=E.el('a'),d=E.el('div'),b=E.el('p','mk');c.li=li;
  a.dataset.id=o.id;if(!study(c)){a.href=OBS+o.id;a.target='_blank';a.rel='noopener';}a.append(photo(o,a));f.append(a);
  // flip through the observation's photos and zoom in, to tell the prey
  var zb=E.el('button','zb','Zoom');zb.type='button';zb.setAttribute('aria-label','Zoom photo');zb.onclick=function(){zoom(c);};
  var pn=E.el('span','pn');f.append(zb,pn);
  if((o.np||1)>1){pn.textContent='1 / '+o.np;[['‹','Previous photo',-1],['›','Next photo',1]].forEach(function(x){
    var k=E.el('button','pv',x[0]);k.type='button';k.setAttribute('aria-label',x[1]);k.onclick=function(){flip(c,(c.pi||0)+x[2]);};f.append(k);});}
  if(o.k==='visit')return insect(c,li,f,d);
  var sd=study(c),P=E.label(c.e.pred);if(sd)b.classList.add('six');  // a study card is blind: no hint, pair or why
  if(!sd)hint(o,a,d,c.e.tier>1);
  var meta=E.el('p','evl',E.pl(o.np||1,'photo')+(o.c?' · '+E.pl(o.c,'comment'):'')+' · '+(o.on||'Date unknown')+' · '+(o.at||'Place unknown'));
  if(sd){var hd0=E.el('p','who0');hd0.append(E.el('b',null,P),E.el('i',null,c.e.pred),E.el('span',null,o.on||'Date unknown'));meta.textContent=E.pl(o.np||1,'photo')+(o.c?' · '+E.pl(o.c,'comment'):'')+' · '+(o.at||'Place unknown');d.append(hd0,meta);}
  else d.append(E.el('p','pair',pairText(c.e)),E.el('p','evl','Why: '+c.e.why+'.'),meta);
  if(!sd&&o.fn)d.append(E.el('p','evl fld','Field: '+o.fn+(E.ro(o.fn)?' · GloBI reads it as “'+E.ro(o.fn)+'”':'')));
  (sd?STUDY:OPTS).forEach(function(x,i){
    var k=E.el('button',null,sd?'':x[0]+' ');k.type='button';
    if(sd){var df=x[0].replace(/\[P\]/g,P)+': '+x[1].replace(/\[P\]/g,P);k.title=df;k.setAttribute('aria-description',df);k.append(E.el('kbd',null,i+1),' ',E.el('b',null,x[4].replace(/\[P\]/g,P)));}else k.append(E.el('kbd',null,i+1));k.onclick=function(){k.blur();focus(deck.indexOf(c));answer(c,i);};b.append(k);});
  var w=E.el('div','which'),pk=E.el('div','pk'),all=E.el('button','lnk all','Not in this list'),ok=E.el('button','ok','Confirm');
  w.hidden=true;all.type=ok.type='button';
  var cmp=E.el('span','cmps');[0,1].forEach(function(){var a=E.el('a','cmp');a.target='_blank';a.rel='noopener';a.hidden=true;cmp.append(a);});
  w.append(E.el('span','lab','Which '+(o.k==='by'?'predator':'prey')+'?'),pk,E.el('span','ev'),E.el('button','cp','Copy'),E.el('span','cs'),ok,all,cmp);
  w.querySelector('.cp').type='button';w.querySelector('.cs').setAttribute('aria-live','polite');
  // the hand-off: the page never writes to iNaturalist, so a confirmed mark sends the reader to add the field there
  var hd=E.el('div','hand'),ha=E.el('a'),cp=E.el('button','cp','Copy'),cs=E.el('span','cs');
  hd.hidden=true;ha.href=OBS+(o.obs||o.id);ha.target='_blank';ha.rel='noopener';cp.type='button';cs.setAttribute('aria-live','polite');
  cp.onclick=function(){copy(hd.dataset.name,cs);};
  hd.append(ha,cp,cs,E.el('p','hint evl'));
  var go=E.el('a','open','Open on iNaturalist');go.href=OBS+(o.obs||o.id);go.target='_blank';go.rel='noopener';
  var sh=c.sh=E.el('button');WtidCarry.share(sh,function(){return ['record='+o.id];});
  // a needs-ID observation's own taxon, to agree with; a study card is blind, so none there
  var me=IN&&IN.on&&IN.user(),ag=!sd&&o.q==='needs_id'&&o.t&&o.t[1]?(me?post('Agree: '+E.label(o.t[0]),o.id,+o.t[1],'Agree with '+E.label(o.t[0])+' on iNaturalist'):null):null;
  d.append(E.el('p','ask'),b,w,E.el('p','res'),E.el('p','sum evl'),hd);if(ag)d.append(ag);if(me&&!sd)d.append(IN.picker(o.id));d.append(go,sh);if(sd)d.append(E.el('span','pre','The link to this observation on iNaturalist appears once you answer.'));li.append(f,d);
  // an answer button moves on by itself: taking the card back here made the next key overwrite the answer just given
  li.onclick=function(e){if(!e.target.closest('.mk,.which')&&cur!==deck.indexOf(c))focus(deck.indexOf(c));};
  status(c);return li;
}
function draw(auto){
  if(!S.part&&H)queue();  // fresher retirements for the next draw
  var r=ranked(),w=WANT?r.findIndex(function(c){return c.r.o.id===WANT;}):-1;if(w>0)r.unshift(r.splice(w,1)[0]);if(w>=0)WANT=0;
  var got=r.slice(0,TEN),ul=$('cards'),first=deck.length;
  got.forEach(function(c){deck.push(c);ul.append(card(c));});
  save();meter();if(got.length)focus(first,auto===true);
  // a returning annotator (name given) starts on the photo when its answers are below the fold; a first visit keeps the name box in view
  if(auto===true&&!first&&got.length&&S.name&&study(deck[0])&&deck[0].li.querySelector('.mk').getBoundingClientRect().bottom>innerHeight)deck[0].li.scrollIntoView({block:'start'});
}
// asking starts over: the first ten are drawn for every question, the survey too, once the food-word file has settled
function ask(q){Q=q;deck=[];cur=-1;$('cards').replaceChildren();meter();if(ready)draw(true);}
// what the network export needs: every mark (yes carries its pair, any mark the pair its card asked about), the pairs drawn, the photos shown
function marks(){return Object.keys(S.ann).filter(function(i){return S.ann[i];}).map(function(i){var a=S.ann[i];return {id:i,v:a.v,pred:a.pred,prey:a.prey,ask:a.ask};});}
function searched(pred,prey){
  var m=function(p){return p&&p[0]===pred&&p[1]===prey;};
  return deck.some(function(c){return c.e.pred===pred&&c.e.prey===prey;})||marks().some(function(a){return m(a.ask);});
}
function setClass(c){if(CLASSES.some(function(k){return k[0]===c;})){S.cls=c;S.grp=S.sp='';save();if(E)ask(Q);}}
function setGroup(g){S.grp=g||'';S.sp='';if(E)ask(Q);}
function setSp(p){S.sp=p||'';if(E)ask(Q);}
function shown(){return deck.length;}
function csv(){
  var q=function(v){return '"'+String(v==null?'':v).replace(/"/g,'""')+'"';};
  return ['observation_id,url,predator,prey,answer,date,is_predator,is_prey,is_eating,label,model_p,shared'].concat(Object.keys(S.ann).map(function(i){var a=S.ann[i]||{};
    return [i,OBS+i,a.pred,a.prey,a.v,a.on].concat(steps(a).length?steps(a):['','',''],a.lab,H&&H.obs[i]?H.obs[i].p:'',overlap(+i)).map(q).join(',');})).join('\n')+'\n';
}
function exportCsv(){
  var u=URL.createObjectURL(new Blob([csv()],{type:'text/csv'})),a=E.el('a');a.href=u;a.download='food-web-annotations'+(S.part?'-part-'+S.part[0]+'-of-'+S.part[1]:'')+'.csv';document.body.append(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(u);},1000);
}
// the manifest's class and order for a study predator, in the metaweb's parent table where it has none, so inClass, below and within place it
function seed(pred,cls,ord){var M=E.M(),P=M.parent=M.parent||{},R=M.rank=M.rank||{};if(!pred||!cls||!ord)return;
  if(!P[pred])P[pred]=ord;if(!P[ord])P[ord]=cls;if(!R[ord])R[ord]='order';E.all().set(ord,1).set(cls,1);}  // and pickable
function reload(){
  var ids=new Set(E.R.all.map(function(r){return r.o.id;})),mod=new Map(E.R.all.filter(function(r){return r.o.k==='model';}).map(function(r){return [r.o.id,r];})),
    fld=new Set(E.R.all.filter(function(r){return r.o.k!=='model';}).map(function(r){return r.o.id;}));
  // a field record also found by the text search is one card, the field's. A model record also found by it is one card too: the model's
  // (its P(feeding), its rank), but a prey the description names wins over the model's guess
  var merged=new Map();
  E.R.text.forEach(function(r){var l=r.o.lk;if(l)E.add(l[0],l[2],l[1]);});
  E.R.text.forEach(function(r){var m=mod.get(r.o.id);if(m&&!fld.has(r.o.id)){var es=entries(r).filter(function(e){return e.prey;});if(es.length)merged.set(m,es);}});
  var base=E.R.all;
  if(ST){H={obs:{}};base=E.R.all.filter(function(r){return r.o.k!=='model';});
    Object.keys(ST.photos).forEach(function(pid){var p=ST.photos[pid],m=mod.get(p.o);if(!m)return;  // an observation iNaturalist no longer returns has no card
      H.obs[pid]={p:1};seed(m.pred,p.c,p.od);base.push(Object.assign({},m,{st:p,o:Object.assign({},m.o,{id:+pid,obs:m.o.id,ph:p.u,np:1,sd:1})}));});}
  ITEMS=base.concat(E.R.text.filter(function(r){return !ids.has(r.o.id);})).map(function(r){return {r:r,es:merged.get(r)||entries(r)};}).filter(function(it){return it.es.length;});
  var rk={};ITEMS.forEach(function(it){var p=it.r.pred,k=it.r.st&&it.r.st.r;if(k!=null)rk[p]=p in rk?Math.min(rk[p],k):k;});
  SP=Object.keys(rk).sort(function(a,b){return rk[a]-rk[b];});
  if(SP.length)S.cls=S.grp='';  // the picker replaces the class and order rows: a class kept from an earlier visit must not narrow it unseen
  document.body.classList.toggle('preds',!!SP.length);  // the study's own predators stand in for a grid whose metaweb knows few of them, and name no prey to the annotator
}
// the six answers in full, once above the photos: each card keeps only its number and short label
function legend(){
  var box=$('legend');if(!box||W.cards===false)return;var ol=E.el('ol');
  STUDY.forEach(function(x,i){var g=function(t){return t.replace(/^no \[P\]/,'no predator').replace(/a \[P\]/g,'that predator').replace(/\[P\]/g,'the predator');},li=E.el('li');
    li.append(E.el('kbd',null,i+1),E.el('b',null,g(x[0])),E.el('span',null,g(x[1])));ol.append(li);});
  box.append(ol);box.open=!matchMedia('(max-width:700px)').matches&&!Object.keys(S.ann).length;box.hidden=false;  // open on a wide screen for a first visit; closed on a phone, or once this browser holds an answer, so the photo is not below the fold; set once, the reader's toggle wins
}
function init(core,onChange){
  E=core;change=onChange;load();legend();
  reload();Object.keys(S.ann).forEach(send);
  var nm=$('who');if(nm){
    // signed in: the iNaturalist login is the name, the box is not shown, and a later signed-out visit finds it filled in
    var box=function(){var u=IN&&IN.on&&IN.user();if(u&&S.name!==u.login){S.name=u.login;save();}nm.parentNode.hidden=!H||!!u;nm.value=S.name;};box();document.addEventListener('wtid-account',box);
    nm.onchange=function(){S.name=nm.value.trim().slice(0,80);save();if(S.name)$('whon').hidden=true;};
    nm.onkeydown=function(e){if(e.key==='Enter')nm.blur();};  // back to the number keys
  }
  $('draw').onclick=function(){draw();};
  if($('prev'))$('prev').onclick=function(){if(deck.length)focus(Math.max(0,cur-1));};
  if($('nextb'))$('nextb').onclick=function(){if(cur>=deck.length-1)draw();else focus(cur+1);};$('export').onclick=exportCsv;
  document.addEventListener('keydown',function(e){
    var t=e.target;if(e.ctrlKey||e.metaKey||e.altKey||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)||!deck.length||Z.c)return;
    var d=e.key==='j'||e.key==='ArrowRight'?1:e.key==='k'||e.key==='ArrowLeft'?-1:0;  // an arrow the option links took is theirs
    if(d&&!e.defaultPrevented){e.preventDefault();focus(Math.max(0,Math.min(deck.length-1,(cur<0?0:cur)+d)));return;}
    var v=['1','2','3','4'].indexOf(e.key);if(v>=0&&!e.repeat&&cur>=0&&deck[cur].r.o.k!=='visit'){e.preventDefault();answer(deck[cur],v);}
  });
}
// the first draw waits for the queue's state (or its failure) so a done photo is not shown first
function go(){if(S.part){ready=true;queue();}else return queue().then(function(){ready=true;});}
function hints(v){H=v&&v.obs?v:null;}
function setPhotos(v){ST=v&&v.photos?v:null;}
load();  // the stored source and class, before the data: the page lays itself out for them
// the study's predators, in the manifest's order: the grid shows them, not the metaweb's most recorded
function studyPreds(){return SP;}
return {likely:likely,hints:hints,photos:setPhotos,studyPreds:studyPreds,init:init,reload:reload,go:go,ask:ask,state:state,pairs:pairs,marks:marks,searched:searched,shown:shown,csv:csv,best:best,left:function(){return ranked().map(function(c){return c.r.o.id;});},CLASSES:CLASSES,cls:function(){return S.cls;},setClass:setClass,steps:steps,verdict:verdict,entries:entries,S:S};
})();
