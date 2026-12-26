// When the pool loads, and the files it is made of. The first lists (pool-levels-first.bin) draw the landing on their own; the records (about 15 MB for
// Canada and 9 of coordinates after them, 72 with those that have no level) wait until something needs them: a filter or Prioritize pressed, the end of a first list, a level or selection the first lists do not hold (a province with another filter), a
// shared record, or the document event wtid-pool. The control pressed shows how far the download is, and is pressed again once the records are in.
// IdentifyPool(o), o {url(file), get(url) (its bytes), sel() (the selection), first(json) (a first list landed), shown() (a list is drawn), panel() (a record is
// open), say() (write the status)}. Needs fetch_once.js and identify_list.js.
var IdentifyPool=(function(){
'use strict';
var SH=document.getElementById('bsheet'),BW=document.getElementById('bwhere'),PW=document.getElementById('pwhere'),PV=document.getElementById('prov'),NEED='#bwhat,#bwhen,#bwhere,#bwho,.cat.more,#sortb,#showall,#wask';  // the controls that work on the records
function make(o){
  var asked=false,done=false,open=false,settled=false,go=null,at=null,shards=[],size={},pct=0,mb=0,AD=null,BACK=false;
  try{BACK=!!sessionStorage.getItem('wtid-where');sessionStorage.removeItem('wtid-where');}catch(e){}  // a province pick started the page over: Where takes the focus back
  // Where before the records are in (the national page): its panel opens at once with the provinces alone, which the map names (AD). A pick is that
  // province's address, read from the start. The map and the places wait for #wask, a control that needs the records like the others.
  function provs(){
    if(PV.length<2){AD.forEach(function(n,k){PV.add(new Option(n,k));});document.getElementById('prow').hidden=false;PV.onchange=function(){IdentifyListed.to(AD[PV.value]);};}
    PV.value=AD.indexOf(new URLSearchParams(location.hash.slice(1)).get('prov'));PW.classList.add('early');PW.hidden=false;
  }
  function where(on){
    if(!AD||done||SH.open||PW.hidden===!on)return;
    if(on)provs();else PW.hidden=true;
    var bar=BW.closest('.bar');BW.setAttribute('aria-expanded',String(on));BW.classList.toggle('on',on);bar.classList.toggle('open',on);
    if(on){PW.style.left=Math.max(0,Math.min(BW.getBoundingClientRect().left-bar.getBoundingClientRect().left,bar.offsetWidth-PW.offsetWidth))+'px';PV.focus();}  // placed as the bar places it
  }
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&AD&&!done&&!SH.open&&!PW.hidden){where(false);BW.focus();}});
  document.addEventListener('pointerdown',function(e){if(!e.target.closest('#bar'))where(false);});
  function busy(on){if(!at)return;at.classList.toggle('wait',on);if(on)at.setAttribute('aria-busy','true');else at.removeAttribute('aria-busy');}
  // asks for the records, once; b: the control pressed
  function want(b){
    if(done||asked&&!b)return;
    if(b){busy(false);at=b;busy(true);}
    if(!asked){asked=true;if(go)go();}
    o.say();
  }
  // resolves when the records are asked for; again after fail()
  function gate(){return asked?Promise.resolve():new Promise(function(ok){go=ok;});}
  function fail(){asked=false;shards=[];size={};pct=0;busy(false);at=null;if(SH.open)SH.close();}  // the next press tries again
  // the records are in: the control pressed last does its work, unless the visitor has moved on
  function landed(){
    var a=document.activeElement,w=!PW.hidden&&!SH.open;
    done=true;document.body.dataset.pool=1;fetchOnce.on=null;busy(false);document.removeEventListener('click',press,true);PW.classList.remove('early');
    if(w)BW.click();  // the bar takes the open Where over, with its map
    else if(at&&!at.hidden&&!o.panel()&&(SH.open||a===at||a===document.body))at.click();
    if(PW.contains(a)){if(SH.open)document.getElementById('ah2').click();PV.focus();}  // a phone's sheet opens with every part shut: Where stays, the visitor is in it
    at=null;
  }
  SH.addEventListener('close',function(){if(!done&&AD){BW.after(PW);PW.hidden=true;}if(!done&&at){busy(false);at=null;}});  // a sheet shut while the records load stays shut
  function press(e){var b=e.target.closest&&e.target.closest(NEED);if(!b||!open)return;
    var ad=AD&&IdentifyList.stored()!=='b';  // Batches is left as it is
    e.preventDefault();e.stopPropagation();if(b===BW&&ad)return where(PW.hidden);
    if(!PW.contains(b))where(false);want(b);
    if(b.getAttribute('aria-controls')==='bsheet'&&!SH.open){SH.showModal();if(ad){provs();SH.querySelector('.sbody').appendChild(PW);PV.focus();}}}  // a phone's filter sheet opens at once and says how far the download is
  // the controls take a press before the records are in
  function land(){
    if(open)return;open=true;document.addEventListener('click',press,true);
    [].forEach.call(document.querySelectorAll(NEED),function(b){b.disabled=false;});
    var f=BACK&&(BW.offsetParent?BW:document.querySelector('.cat.more'));if(f)f.focus();
  }
  fetchOnce.on=function(u,n,all){
    if(!shards.length)return;
    var a=0,b=0;size[u]=[n,all];
    if(!shards.every(function(f){return size[f]&&(a+=size[f][0],b+=size[f][1]);}))return;  // the whole is known once every shard has answered
    var p=Math.min(99,Math.max(pct,Math.floor(100*a/b))),step=Math.floor(p/10)>Math.floor(pct/10);pct=p;mb=Math.round(b/1e6);
    var css=document.documentElement.style;css.setProperty('--pool',p+'%');css.setProperty('--pooln','" '+p+'%"');
    css.setProperty('--poolb',JSON.stringify(I18N.tr(' '+p+'% of '+mb+' MB')));if(step)o.say();
  };
  document.addEventListener('wtid-pool',function(){want();});
  // A first list alone answers this address: no filter, one group or one province (its own file), the default order, no record, no login kept for the Who filter.
  function plain(){
    var t=location.hash.slice(1).split('&').filter(function(x){return x&&!/^prov=/.test(x)&&!(o.panel()&&/^record=/.test(x));});  // an open card is on the page already
    return IdentifyList.plain(t.join('&'))&&t.every(function(x){return /^(groups|lvl|kind|mix|lang)=/.test(x);});
  }
  // Reads the first lists: resolves once their cards are drawn, 2 s at most. The others (first_more) follow the cold default's paint, at once (and the
  // paint waits) for a selection only they hold. With no list to draw once both answered, the records are asked for.
  // An address with a province reads that province's file (pool_first_prov.py) in their place, when the map lists one.
  function first(file,mp){
    function end(){settled=true;if(!o.shown())want();}
    if(!file){end();return Promise.resolve();}
    return new Promise(function(ok){
      var fm=null,pv=IdentifyList.prov(location.hash.slice(1));setTimeout(ok,2000);
      function json(b){return JSON.parse(new TextDecoder().decode(b));}
      mp.then(function(m){if(!IDENTIFY_CONFIG.bc&&m.files.admin1)AD=m.admin1;}).catch(function(){});
      function more(){return fm||(fm=mp.then(function(m){var f=m.files['first_'+(pv=IdentifyList.prov(location.hash.slice(1)))]||m.files.first_more;return f&&o.get(o.url(f));}));}
      if(o.sel()||pv)more().catch(function(){});
      Promise.all([o.get(o.url(file)),mp]).then(function(b){if(!done)o.first(json(b[0]));
        var m=more().then(function(b){if(b&&!done)o.first(json(b));}).catch(function(){}).then(end);if(!o.shown())return m;}).catch(end).then(ok);
    });
  }
  // The pool's files by the map's names. file(k) rejects without one; opt(k) is read once and null without one; has(k) whether opt read it.
  // part (the listed rows serve the address) with a province the map lists files for (pool_prov.py): those stand in for the pool's, and hold that province's
  // records with a level alone. A file of every pool record (W: its planes) is spread to the pool's length, its rows at their places and the rest empty, after
  // the JSON all provinces share; the other files line up with the spread levels as they are. admin1, every record's province, is made here: each record held is in this one.
  function files(META,part){
    var memo={},pv=part?new URLSearchParams(location.hash.slice(1)).get('prov'):null,end=pv===null?'':'_prov='+encodeURIComponent(pv),own=null,
      n=META.shards.reduce(function(x,s){return x+s.n;},0),W={levels:1,admin1:1,varied:2,rare:1,why:2,range:2};
    if(!META.files['levels'+end])end='';
    function raw(k){var f=META.files[k];return f?o.get(o.url(f)):Promise.reject(new Error('the map lists no '+k+' file'));}
    // the province's levels file: its rows' places in the pool, as steps, then their levels
    function lev(){return own||(own=raw('levels'+end).then(function(b){var q=new Uint8Array(b),m=q.length/5,at=new Uint32Array(m),i=0,k;
      if(q.length%5)throw new Error('the province’s levels file holds '+q.length+' bytes, not five a record');
      for(k=0;k<m;k++)at[k]=i+=q[k]|q[m+k]<<8|q[2*m+k]<<16|q[3*m+k]<<24;return {at:at,lv:q.subarray(4*m)};}));}
    function file(k){
      var mine=k==='levels'||k==='admin1';if(!end||!mine&&!META.files[k+end])return raw(k);
      return Promise.all([lev(),mine?null:raw(k+end),META.files[k+'_head']?raw(k+'_head'):null]).then(function(d){
        var at=d[0].at,m=at.length,w=W[k],h=new Uint8Array(d[2]||0),b=k==='levels'?d[0].lv:mine?new Uint8Array(m).fill(META.admin1.indexOf(pv)):new Uint8Array(d[1]),out,p,j;
        if(!w&&!d[2])return d[1];
        if(w&&b.length!==w*m)throw new Error('the province’s '+k+' file holds '+b.length+' bytes, expected '+w*m);
        out=new Uint8Array(h.length+(w?w*n:b.length));out.set(h);
        if(!w)out.set(b,h.length);else{if(k!=='levels')out.fill(255,h.length);for(p=0;p<w;p++)for(j=0;j<m;j++)out[h.length+p*n+at[j]]=b[p*m+j];}
        return out.buffer;});
    }
    function json(b){return JSON.parse(new TextDecoder().decode(b));}
    return {file:file,has:function(k){return !!memo[k];},drop:function(k){delete memo[k];},
      opt:function(k){return memo[k]||(memo[k]=META.files[k]?file(k).catch(function(){return null;}):Promise.resolve(null));},
      taxa:function(){return Promise.all([o.get(o.url(META.taxa)),I18N.lang==='fr'&&META.files.taxa_fr?file('taxa_fr').catch(function(){return null;}):null])
        .then(function(r){return I18N.taxa(json(r[0]),r[1]&&json(r[1]));});},
      listed:function(){shards=[String(o.url(META.files['rows'+end]))];return file('rows');},
      shards:function(){shards=META.shards.map(function(s){return String(o.url(s.file));});return Promise.all(META.shards.map(function(s){return o.get(o.url(s.file)).then(function(b){
        var d=EmbeddingsLayout.decodeShard(b,s.n,META.taxon_bytes);MapGroups.grp(META,d.grp);return d;});}));}};
  }
  return {want:want,gate:gate,fail:fail,landed:landed,land:land,plain:plain,first:first,files:files,
    asked:function(){return asked;},settled:function(){return settled;},pct:function(){return pct?' '+pct+'% of '+mb+' MB':'';}};
}
// a first list's rows [id, taxon, look-alike, more of its species, level 3's card words (first() in identify_narrow.js)] onto pool-like columns; each level's rows become their places in them, n its cards in full
make.columns=function(F,id,tax,lk,more){
  Object.keys(F.s).forEach(function(k){var s=F.s[k];s.rows=s.rows.map(function(r,lv){
    var out=r.map(function(x){var i=id.length;id.push(x[0]);tax.push(x[1]);lk.push(x[2]);if(x[3])more.set(i,x[3]);if(x.length>4)(lk.words=lk.words||{})[i]=x.slice(4);return i;});
    out.n=s.n[lv];return out;});});
};
return make;
})();
