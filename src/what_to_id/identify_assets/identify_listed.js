// The pool's rows that have a level, from pool-rows.bin and pool-places.bin (formats in pool_listed.py): what every tab but All needing ID shows, a third
// of the shards' bytes. pool() gives EmbeddingsLayout.pool's arrays at full length, so the files that line up with the pool still do; a row without a level
// stays empty (id 0, no taxon, no place) and only counts in all, the totals over every record. The coordinates come later: until then P.lonlat is NaN and
// P.wait true, and P.place() reads them once (again after a failure) and resolves when they are in. P.gap: {days by record, 65535 without; lit; layer by group}, null when the file has none.
var IdentifyListed=(function(){
'use strict';
var L=EmbeddingsLayout;
// The levels all but the last tab need: not for the split view, a shared record (it may have no level) or a map without the file.
function serves(META,lv){return !!(META.files.rows&&META.files.places)&&lv!==6&&!/(?:^|&)record=/.test(location.hash.slice(1));}
// buf: the rows file; raw: the levels file's bytes; byId: IdentifyDecode's; get: reads the places file; places: its bytes when the first list needs them
function pool(buf,raw,META,byId,get,places){
  var size=new DataView(buf).getUint32(0,true),h=JSON.parse(new TextDecoder().decode(new Uint8Array(buf,4,size))),w=META.taxon_bytes===4?4:2,
    m=h.n,o=4+size,g=h.gap,gd=o+(11+w)*m,end=gd+(g?m:0),lv=new Uint8Array(raw),n=lv.length,at=new Uint32Array(m),start=[0],k=0,i=0,own=new Float64Array(h.taxa);
  if(buf.byteLength!==end+4*h.taxa)throw new Error('the rows file holds '+buf.byteLength+' bytes, expected '+(end+4*h.taxa));
  META.shards.forEach(function(s){for(var e=i+s.n;i<e;i++)if(lv[i]&15)at[k++]=i;start.push(k);});
  if(k!==m||i!==n)throw new Error('the rows file holds '+m+' records, the levels '+k);
  var full=new Uint8Array((15+w)*m),src=new Uint8Array(buf,o,(11+w)*m);full.set(src.subarray(0,4*m));full.set(src.subarray(4*m),8*m);  // a shard's columns, the places still 0
  var d=L.decodeShard(full.buffer,m,w),c=L.pool([d],META.bbox),P={n:n,start:[0],prov:h.prov},u=new Uint8Array(buf,end);
  META.shards.forEach(function(s,j){P.start.push(P.start[j]+s.n);});
  MapGroups.grp(META,c.grp);
  ['id','grp','tax','obs','up','ids','flags'].forEach(function(f){var a=P[f]=new c[f].constructor(n),b=c[f];if(f==='tax')a.fill(w===4?4294967295:65535);for(k=0;k<m;k++)a[at[k]]=b[k];});
  P.lonlat=new Float32Array(2*n).fill(NaN);
  function put(b){
    if(b.byteLength!==4*m)throw new Error('the places file holds '+b.byteLength+' bytes, expected '+4*m);
    var q=new Uint8Array(b),x=META.bbox[0],y=META.bbox[1],tx=(META.bbox[2]-x||1)/65535,ty=(META.bbox[3]-y||1)/65535;  // as EmbeddingsLayout.pool
    for(var r=0;r<m;r++){P.lonlat[2*at[r]]=x+(q[r]|q[m+r]<<8)*tx;P.lonlat[2*at[r]+1]=y+(q[2*m+r]|q[3*m+r]<<8)*ty;}
    P.wait=false;
  }
  var asked=null;P.wait=true;P.place=function(){return asked||(asked=get().then(put).catch(function(e){asked=null;throw e;}));};
  if(places)put(places);
  P.gap=null;if(g){var gv=new Uint8Array(buf,gd,m);P.gap={days:new Uint16Array(n).fill(65535),lit:g.lit,layer:g.layer};for(k=0;k<m;k++){i=gv[k];if(i<255)P.gap.days[at[k]]=i;}}
  for(k=0;k<h.taxa;k++)own[k]=u[k]+256*(u[h.taxa+k]+256*(u[2*h.taxa+k]+256*u[3*h.taxa+k]));
  c.start=start;P.byId=byId(c).map(function(r){return at[r];});
  function groups(a){var to=MapGroups.grp(META,Uint8Array.from(a,function(x,j){return j;})),g=new Uint32Array(META.groups.length);a.forEach(function(x,j){if(x)g[to[j]]+=x;});return g;}
  P.all={taxa:own,groups:groups(h.groups),flags:{1:groups(h.flags[1]),2:groups(h.flags[2])}};
  return P;
}
// Every record the groups that pass (ok, one per group) hold; null when the address filters by more than groups, which only the shards can count.
// A province alone (pv, its index in adm, the province of every record) counts its records: one without a level has no group here, so not with a group.
function total(P,ok,adm,pv){
  var h=location.hash.slice(1),one=adm&&pv>=0,n=0;if(one)h=h.replace(/(^|&)prov=[^&]*/,'');
  if(!IdentifyList.plain(h)||!h.split('&').every(function(t){return !t||/^(groups|lvl|kind|mix|lang|conf|gap|pri|base|sort|record|run)=/.test(t);}))return null;
  if(one){if(ok.indexOf(false)>=0)return null;if(P.prov)return P.prov.all;adm.forEach(function(a){if(a===pv)n++;});return n;}
  return P.all.groups.reduce(function(x,c,j){return x+(ok[j]?c:0);},0);
}
// All needing ID shows every record: the page starts over with the shards, the address keeping the filters but not an open card, which would open its own level.
function whole(){IdentifyList.level(6);IdentifyList.keep('record');location.reload();}
// A pool read from one province's files (P.prov, pool_prov.py) holds no other record: the page starts over, as whole() does, when the province asked for (name,
// none without one) is another. The address picks the files, so it names the province first; an open card would ask for the whole pool.
function to(name){try{sessionStorage.setItem('wtid-where',1);}catch(e){}IdentifyList.keep('record');IdentifyList.keep('prov',name&&encodeURIComponent(name));location.reload();}
function left(P,name){if(!P.prov||P.prov.name===name)return false;to(name);return true;}
return {whole:whole,serves:serves,pool:pool,total:total,left:left,to:to};
})();
