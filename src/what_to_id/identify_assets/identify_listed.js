// The pool's rows that have a level, from pool-listed.bin (format in pool_listed.py): what every tab but All needing ID shows, a third of the shards'
// bytes. pool() gives EmbeddingsLayout.pool's arrays at full length, so the files that line up with the pool still do; a row without a level stays empty
// (id 0, no taxon, no place) and only counts in all, the totals over every record.
var IdentifyListed=(function(){
'use strict';
var L=EmbeddingsLayout;
// The levels all but the last tab need: not for the split view, a shared record (it may have no level) or a map without the file.
function serves(META,lv){return !!META.files.listed&&lv!==6&&!/(?:^|&)record=/.test(location.hash.slice(1));}
// buf: the file; raw: the levels file's bytes; byId: IdentifyDecode's
function pool(buf,raw,META,byId){
  var size=new DataView(buf).getUint32(0,true),h=JSON.parse(new TextDecoder().decode(new Uint8Array(buf,4,size))),w=META.taxon_bytes===4?4:2,
    m=h.n,o=4+size,end=o+(15+w)*m,lv=new Uint8Array(raw),n=lv.length,at=new Uint32Array(m),start=[0],k=0,i=0,own=new Float64Array(h.taxa);
  if(buf.byteLength!==end+4*h.taxa)throw new Error('the listed file holds '+buf.byteLength+' bytes, expected '+(end+4*h.taxa));
  META.shards.forEach(function(s){for(var e=i+s.n;i<e;i++)if(lv[i]&15)at[k++]=i;start.push(k);});
  if(k!==m||i!==n)throw new Error('the listed file holds '+m+' records, the levels '+k);
  var d=L.decodeShard(buf.slice(o,end),m,w),c=L.pool([d],META.bbox),P={n:n,start:[0]},u=new Uint8Array(buf,end);
  META.shards.forEach(function(s,j){P.start.push(P.start[j]+s.n);});
  MapGroups.grp(META,c.grp);
  ['id','grp','tax','obs','up','ids','flags'].forEach(function(f){var a=P[f]=new c[f].constructor(n),b=c[f];if(f==='tax')a.fill(w===4?4294967295:65535);for(k=0;k<m;k++)a[at[k]]=b[k];});
  P.lonlat=new Float32Array(2*n).fill(NaN);
  for(k=0;k<m;k++){P.lonlat[2*at[k]]=c.lonlat[2*k];P.lonlat[2*at[k]+1]=c.lonlat[2*k+1];}
  for(k=0;k<h.taxa;k++)own[k]=u[k]+256*(u[h.taxa+k]+256*(u[2*h.taxa+k]+256*u[3*h.taxa+k]));
  c.start=start;P.byId=byId(c).map(function(r){return at[r];});
  function groups(a){var to=MapGroups.grp(META,Uint8Array.from(a,function(x,j){return j;})),g=new Uint32Array(META.groups.length);a.forEach(function(x,j){if(x)g[to[j]]+=x;});return g;}
  P.all={taxa:own,groups:groups(h.groups),flags:{1:groups(h.flags[1]),2:groups(h.flags[2])}};
  return P;
}
// Every record the groups that pass (ok, one per group) hold; null when the address filters by more than groups, which only the shards can count.
function total(P,ok){
  var h=location.hash.slice(1);
  if(!IdentifyList.plain(h)||!h.split('&').every(function(t){return !t||/^(groups|lvl|kind|mix|lang|conf|gap|pri|base|sort|record|run)=/.test(t);}))return null;
  return P.all.groups.reduce(function(x,c,j){return x+(ok[j]?c:0);},0);
}
// All needing ID shows every record: the page starts over with the shards, the address keeping the filters but not an open card, which would open its own level.
function whole(){IdentifyList.level(6);IdentifyList.keep('record');location.reload();}
return {whole:whole,serves:serves,pool:pool,total:total};
})();
