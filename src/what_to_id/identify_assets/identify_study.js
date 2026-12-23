// The Batches tab: the study's batches (study.json, page_rotation.py), served in turn as Identify cards.
// Each press of Next batch takes the list this browser has been dealt least, over all groups and builds, ties
// broken by a turn order drawn once at random, so every list gets the same share of the browser's batches; inside
// a list and group the browser starts at its own random batch and wraps around. The page knows lists only by letter. The pure functions come first, for node.
var IdentifyStudy=(function(){
'use strict';
// keys: '' on BC, '-ca' on the Canada page, so two pages on one origin keep their own place and trace
var KS=typeof IDENTIFY_CONFIG!=='undefined'&&IDENTIFY_CONFIG.keys||'',SKEY='what-to-id-rotation'+KS,GKEY='what-to-id-rotation-group'+KS,LOG='wtid-study-log'+KS,KEEP=2000;
// Built batches cut into pieces of at most size records, each inside one built batch, in the built order.
function cut(lists,size){
  var out={};
  Object.keys(lists).forEach(function(l){out[l]={};Object.keys(lists[l]).forEach(function(g){
    var to=out[l][g]=[];
    lists[l][g].forEach(function(b){for(var i=0;i<b.length;i+=size)to.push(b.slice(i,i+size));});});});
  return out;
}
// state {perm, dealt[label], progress[group] {pointers, served}, offsets[label][group], build, cur[group] {label, index}}
function nextBatch(state,data,group){
  var progress=state.progress||{},dealt=Object.assign({},state.dealt);
  var prev=progress[group]||{pointers:{},served:0},pointers=Object.assign({},prev.pointers);
  var foundLabel=null,foundIdx=-1;
  state.perm.forEach(function(label){  // least dealt overall, then least in this group, then the turn order
    var idx=pointers[label]||0,d=(dealt[label]||0)-(dealt[foundLabel]||0);
    if(idx>=((data[label]&&data[label][group])||[]).length)return;
    if(foundLabel===null||d<0||(d===0&&idx<foundIdx)){foundLabel=label;foundIdx=idx;}
  });
  if(foundLabel===null)return {state:state,index:null,label:null,done:true,batchNumber:prev.served};
  var next=Object.assign({},progress);
  pointers[foundLabel]=foundIdx+1;dealt[foundLabel]=(dealt[foundLabel]||0)+1;
  var n=data[foundLabel][group].length,offset=((state.offsets||{})[foundLabel]||{})[group]||0,served=prev.served+1;
  next[group]={pointers:pointers,served:served};
  return {state:Object.assign({},state,{progress:next,dealt:dealt}),index:(offset+foundIdx)%n,label:foundLabel,done:false,batchNumber:served};
}
function leftInGroup(data,state,group){
  var pointers=((state.progress||{})[group]||{}).pointers||{},left=0;
  Object.keys(data).forEach(function(label){
    var list=(data[label]&&data[label][group])||[];
    left+=Math.max(0,list.length-(pointers[label]||0));
  });
  return left;
}
// Counts batches over all lists together, so it says nothing about any one list.
function groupProgress(state,data,group){
  var total=0;
  Object.keys(data).forEach(function(label){total+=((data[label]&&data[label][group])||[]).length;});
  var left=leftInGroup(data,state,group);
  return {opened:total-left,left:left,total:total};
}
// Puts one group's batches back; the turn order, the start batches and the count per list stay.
function startOver(state,group){
  var progress=Object.assign({},state.progress||{}),cur=Object.assign({},state.cur||{});
  delete progress[group];delete cur[group];
  return Object.assign({},state,{progress:progress,cur:cur});
}
// The browser's state for this build: a turn order once, kept across builds with the count per list; a new build re-cuts every list, so
// its places and start batches start afresh. renewed: a returning browser had batches to lose.
function fresh(state,data,build,rand){
  var labels=Object.keys(data).sort(),s=state,renewed=false;
  if(!s||!Array.isArray(s.perm)||s.perm.length!==labels.length||s.perm.some(function(l){return !data[l];})){
    var a=labels.slice();
    for(var i=a.length-1;i>0;i--){var j=Math.floor(rand()*(i+1)),t=a[i];a[i]=a[j];a[j]=t;}
    s={perm:a,progress:{}};
  }
  if(s.build!==build){renewed=Object.keys(s.progress||{}).length>0;s={perm:s.perm,dealt:s.dealt||{},progress:{},build:build};}
  if(!s.offsets){
    s=Object.assign({},s,{offsets:{}});
    labels.forEach(function(l){s.offsets[l]={};Object.keys(data[l]).forEach(function(g){
      s.offsets[l][g]=Math.floor(rand()*data[l][g].length);});});
  }
  return {state:s,renewed:renewed};
}
function load(k,d){try{var v=localStorage.getItem(k);return v==null?d:JSON.parse(v);}catch(e){return d;}}
function save(k,v){try{localStorage.setItem(k,JSON.stringify(v));}catch(e){}}
// The trace of served batches in this browser: only here, until the viewer downloads it.
function served(){var l=load(LOG,[]);return Array.isArray(l)?l:[];}
function logServed(entry){save(LOG,served().concat([entry]).slice(-KEEP));}  // shortcut: keeps the last KEEP batches, raise it if people serve more
function posted(id,taxon,user){
  var l=served();
  for(var k=l.length-1;k>=0;k--)if(l[k].ids&&l[k].ids.indexOf(id)>=0){
    (l[k].posts=l[k].posts||[]).push({id:id,taxon:taxon,user:user&&user.id,at:new Date().toISOString()});save(LOG,l);return;}
}
function withdrawn(id,taxon){
  var l=served();
  for(var k=l.length-1;k>=0;k--)for(var p=l[k].posts||[],n=p.length-1;n>=0;n--)if(p[n].id===id&&p[n].taxon===taxon&&!p[n].withdrawn){
    p[n].withdrawn=new Date().toISOString();save(LOG,l);return;}
}
// study.json read and its tab drawn. A failure says so with Retry, and the promise waits for the read that works.
// ctx: tab()'s without data, plus url and status(text, error)
function open(ctx,again){
  ctx.status('Loading batches…');
  return fetch(ctx.url).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();}).then(function(d){
    ctx.status('');var t=tab(Object.assign({data:d},ctx));if(again&&ctx.active()){t.show();t.focus();}return t;
  },function(e){
    console.warn('study.json: '+e.message);ctx.status('Could not load the batches.',1);
    var b=document.createElement('button');b.type='button';b.className='lnk';b.textContent='Retry';
    document.getElementById('serr').append(' ',b);if(again)b.focus();
    return new Promise(function(done){b.onclick=function(){done(open(ctx,true));};});
  });
}
// ctx {data: study.json less its methods, size: records per batch, draw(ids), count(text), active(), track(name), close(): shuts the compare panel}
function tab(ctx){
  var D=ctx.data,L=cut(D.lists,ctx.size),groups=[];
  Object.keys(L).forEach(function(l){Object.keys(L[l]).forEach(function(g){if(groups.indexOf(g)<0)groups.push(g);});});
  function name(g){return D.names[g]||g;}
  groups.sort(function(a,b){return name(a).localeCompare(name(b));});
  var f=fresh(load(SKEY,null),L,D.build+'/'+ctx.size,Math.random),st=f.state,renewed=f.renewed,group=null,past=0;  // past: how many batches back the one on screen is
  try{group=localStorage.getItem(GKEY);}catch(e){}
  if(groups.indexOf(group)<0)group=null;
  function $(id){return document.getElementById(id);}
  // before a group is picked, every group is a button; the select takes over once a batch is on screen
  function tile(g){
    var b=document.createElement('button'),s=document.createElement('span');b.type='button';b.className='gpick';b.dataset.g=g;
    b.innerHTML='<svg viewBox="0 0 512 512" aria-hidden="true"><path transform="translate(0 480) scale(1 -1)" d="'+(GROUP_ICONS[g]||GROUP_ICONS.Unknown)+'"/></svg>';
    s.textContent=name(g);b.append(s);b.onclick=function(){sel.value=g;sel.onchange();focus();};return b;
  }
  var sel=$('sgroup'),next=$('snext'),prev=$('sprev'),prog=$('sprog'),all=$('sall'),done=$('sdone');
  $('study').classList.add('ok');sel.add(new Option('Pick a group',''));
  groups.forEach(function(g){sel.add(new Option(name(g),g));$('spick').append(tile(g));});
  function keep(){save(SKEY,st);try{if(group)localStorage.setItem(GKEY,group);}catch(e){}}
  function current(){var c=(st.cur||{})[group];return c&&L[c.label]&&(L[c.label][group]||[])[c.index]||null;}
  // this group's batches in the order this browser was served them, newest first, from its own log: looking back deals and logs nothing
  function back(){
    var c=(st.cur||{})[group],h=served().filter(function(e){return e.group===group&&e.build===D.build&&e.size===ctx.size;}),e;
    while((e=h[h.length-1])&&!(c&&e.label===c.label&&e.index===c.index))h.pop();
    return h.slice(-groupProgress(st,L,group).opened).reverse();
  }
  // the control just used may be gone, so the focus goes to the first card, else the first group; a list scrolled down starts at its top
  function focus(){
    var s=$('study'),to=document.querySelector(group?'#sgrid .card':'#spick .gpick');
    if(s.getBoundingClientRect().top<0)s.scrollIntoView();
    if(to)to.focus({preventScroll:true});
  }
  function serve(){
    var r=nextBatch(st,L,group);st=r.state;
    if(!r.done){
      var cur=Object.assign({},st.cur);cur[group]={label:r.label,index:r.index};st=Object.assign({},st,{cur:cur});
      logServed({day:D.day,build:D.build,label:r.label,group:group,index:r.index,size:ctx.size,ids:L[r.label][group][r.index],at:new Date().toISOString()});
      ctx.track('serve');
    }
    keep();show();
  }
  function show(){
    $('study').classList.remove('bend');sel.value=group||'';$('sctl').hidden=!group;$('spick').hidden=!!group;
    if(!group){prog.textContent='';next.disabled=prev.hidden=true;all.hidden=done.hidden=true;ctx.count('');ctx.draw([]);return;}
    var p=groupProgress(st,L,group),h=back(),ids=past&&h[past]?h[past].ids:current();
    if(!ids&&p.left){serve();return;}  // a group starts with a batch on screen
    next.disabled=!p.left&&!past;done.hidden=!!p.left||!!past;prev.hidden=!h[past+1];all.hidden=!ids;
    prog.textContent=(renewed?'New batches today. ':'')+(ids?'Batch '+(p.opened-past):'');
    if(ids){var b=IdentifyLinks.batches(ids,true)[0];all.href=b.url;all.textContent='Open these '+b.n+' on iNaturalist';}
    ctx.count(String(p.total));ctx.draw(ids||[]);
  }
  sel.onchange=function(){group=sel.value||null;past=0;renewed=false;ctx.close();keep();show();if(!group)focus();};
  next.onclick=function(){renewed=false;ctx.close();if(past){past--;show();}else serve();focus();};
  prev.onclick=function(){renewed=false;ctx.close();past++;show();focus();};
  $('sover').onclick=function(){ctx.close();st=startOver(st,group);keep();show();focus();};
  $('sother').onclick=function(){sel.value='';sel.onchange();};
  // the file leaves out which list a batch came from; its record ids lead back to it
  $('sexport').onclick=function(){
    var a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([JSON.stringify(served(),function(k,v){return k==='label'?undefined:v;},1)],{type:'application/json'}));
    a.download='what-to-id-batches.json';document.body.appendChild(a);a.click();a.remove();
    setTimeout(function(){URL.revokeObjectURL(a.href);},0);
  };
  // N takes the next batch. Held keys do not repeat, so one press is one batch.
  document.addEventListener('keydown',function(e){
    if((e.key!=='n'&&e.key!=='N')||e.repeat||e.ctrlKey||e.metaKey||e.altKey)return;
    if(/^(INPUT|TEXTAREA|SELECT)$/.test((e.target||{}).tagName||'')||!ctx.active()||next.disabled)return;
    e.preventDefault();next.click();
  });
  // the panel went past the last card: say so where Next batch is
  function end(){$('study').classList.toggle('bend',!next.disabled);prog.textContent='End of batch '+(groupProgress(st,L,group).opened-past);(next.disabled?$('sover'):next).focus();}
  return {show:show,focus:focus,end:end,state:function(){return st;}};
}
return {cut:cut,nextBatch:nextBatch,leftInGroup:leftInGroup,groupProgress:groupProgress,startOver:startOver,fresh:fresh,
  served:served,posted:posted,withdrawn:withdrawn,open:open,tab:tab};
})();
if(typeof module!=='undefined'&&module.exports)module.exports=IdentifyStudy;
