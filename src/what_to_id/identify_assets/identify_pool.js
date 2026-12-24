// When the pool loads, and the files it is made of. The first lists (pool-levels-first.bin) draw the landing on their own; the records (about 15 MB for
// Canada and 9 of coordinates after them, 72 with those that have no level) wait until something needs them: a filter or Prioritize pressed, the end of a first list, a level or selection the first lists do not hold (a province with another filter), a
// shared record, or the document event wtid-pool. The control pressed shows how far the download is, and is pressed again once the records are in.
// IdentifyPool(o), o {url(file), get(url) (its bytes), sel() (the selection), first(json) (a first list landed), shown() (a list is drawn), panel() (a record is
// open), say() (write the status)}. Needs fetch_once.js and identify_list.js.
var IdentifyPool=(function(){
'use strict';
var SH=document.getElementById('bsheet'),NEED='#bwhat,#bwhen,#bwhere,#bwho,.cat.more,#sortb';  // the controls that work on the records
function make(o){
  var asked=false,done=false,open=false,settled=false,go=null,at=null,shards=[],size={},pct=0,mb=0;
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
    done=true;document.body.dataset.pool=1;fetchOnce.on=null;busy(false);document.removeEventListener('click',press,true);
    var a=document.activeElement;if(at&&!o.panel()&&(SH.open||a===at||a===document.body))at.click();
    at=null;
  }
  SH.addEventListener('close',function(){if(!done&&at){busy(false);at=null;}});  // a sheet shut while the records load stays shut
  function press(e){var b=e.target.closest&&e.target.closest(NEED);if(!b||!open)return;
    e.preventDefault();e.stopPropagation();want(b);
    if(b.getAttribute('aria-controls')==='bsheet'&&!SH.open)SH.showModal();}  // a phone's filter sheet opens at once and says how far the download is
  // the controls take a press before the records are in
  function land(){
    if(open)return;open=true;document.addEventListener('click',press,true);
    [].forEach.call(document.querySelectorAll(NEED),function(b){b.disabled=false;});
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
    var t=location.hash.slice(1).split('&').filter(function(x){return x&&!/^prov=/.test(x);});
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
      function more(){return fm||(fm=mp.then(function(m){var f=m.files['first_'+pv]||m.files.first_more;return f&&o.get(o.url(f));}));}
      if(o.sel()||pv)more().catch(function(){});
      Promise.all([o.get(o.url(file)),mp]).then(function(b){if(!done)o.first(json(b[0]));
        var m=more().then(function(b){if(b&&!done)o.first(json(b));}).catch(function(){}).then(end);if(!o.shown())return m;}).catch(end).then(ok);
    });
  }
  // The pool's files by the map's names. file(k) rejects without one; opt(k) is read once and null without one; has(k) whether opt read it.
  function files(META){
    var memo={};
    function file(k){var f=META.files[k];return f?o.get(o.url(f)):Promise.reject(new Error('the map lists no '+k+' file'));}
    function json(b){return JSON.parse(new TextDecoder().decode(b));}
    return {file:file,has:function(k){return !!memo[k];},drop:function(k){delete memo[k];},
      opt:function(k){return memo[k]||(memo[k]=META.files[k]?file(k).catch(function(){return null;}):Promise.resolve(null));},
      taxa:function(){return Promise.all([o.get(o.url(META.taxa)),I18N.lang==='fr'&&META.files.taxa_fr?file('taxa_fr').catch(function(){return null;}):null])
        .then(function(r){return I18N.taxa(json(r[0]),r[1]&&json(r[1]));});},
      listed:function(){shards=[String(o.url(META.files.rows))];return file('rows');},
      shards:function(){shards=META.shards.map(function(s){return String(o.url(s.file));});return Promise.all(META.shards.map(function(s){return o.get(o.url(s.file)).then(function(b){
        var d=EmbeddingsLayout.decodeShard(b,s.n,META.taxon_bytes);MapGroups.grp(META,d.grp);return d;});}));}};
  }
  return {want:want,gate:gate,fail:fail,landed:landed,land:land,plain:plain,first:first,files:files,
    asked:function(){return asked;},settled:function(){return settled;},pct:function(){return pct?' '+pct+'% of '+mb+' MB':'';}};
}
// a first list's rows [id, taxon, look-alike, more of its species] onto pool-like columns; each level's rows become their places in them, n its cards in full
make.columns=function(F,id,tax,lk,more){
  Object.keys(F.s).forEach(function(k){var s=F.s[k];s.rows=s.rows.map(function(r,lv){
    var out=r.map(function(x){var i=id.length;id.push(x[0]);tax.push(x[1]);lk.push(x[2]);if(x[3])more.set(i,x[3]);return i;});
    out.n=s.n[lv];return out;});});
};
return make;
})();
