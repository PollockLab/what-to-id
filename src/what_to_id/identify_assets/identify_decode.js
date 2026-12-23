// The Identify page's optional binary files (formats in pool_levels.py), decoded to one entry per pool record. Pure functions of the bytes, the pool (P)
// and KIND (each record's kind, 0 for none); a file of the wrong size gives null, as a missing one does (levels throws, and looks: the page reads it once the records show).
var IdentifyDecode=(function(){
'use strict';
// Rows in ascending id: each shard's rows are id-sorted, so a merge of the shards.
function byId(P){
  var s=P.start,k=s.length-1,pos=s.slice(0,k),out=new Uint32Array(P.n),t,j,b;
  for(t=0;t<P.n;t++){b=-1;for(j=0;j<k;j++)if(pos[j]<s[j+1]&&(b<0||P.id[pos[j]]<P.id[pos[b]]))b=j;out[t]=pos[b]++;}
  return out;
}
// the levels file, a byte per record: its kind (low 4 bits) and score step; TAB the tab a kind shows in, SUBK its place there
function levels(buf,n,TAB,SUBK){
  var raw=new Uint8Array(buf),o={level:new Uint8Array(n),kind:new Uint8Array(n),sub:new Uint8Array(n),q:new Uint8Array(n)},j,g;
  if(raw.length!==n)throw new Error('the levels file holds '+raw.length+' records, the map '+n);
  for(j=0;j<n;j++){g=raw[j]&15;o.level[j]=TAB[g]||g;o.kind[j]=g;o.sub[j]=SUBK[g]||0;o.q[j]=raw[j]>>4;}
  return o;
}
// the look-alike file (planes of one entry per level 2, 3, 5 record, expanded to all n by KIND), or (why) the runner-up file (planes of n)
function looks(buf,why,KIND){
  var dv=new DataView(buf),size=dv.getUint32(0,true),n=KIND.length,m=n,j,k=0,h,lo,hi,o=4+size,w=function(j){return KIND[j]===2||KIND[j]===3||KIND[j]===5;};if(!why){m=0;for(j=0;j<n;j++)if(w(j))m++;}
  if(buf.byteLength!==o+2*m)throw new Error('the '+(why?'runner-up':'look-alike')+' file holds '+buf.byteLength+' bytes, expected '+(o+2*m));
  h=JSON.parse(new TextDecoder().decode(new Uint8Array(buf,4,size)));lo=new Uint8Array(buf,o,m);hi=new Uint8Array(buf,o+m,m);if(!why){var l=new Uint8Array(n).fill(255),u=new Uint8Array(n).fill(255);for(j=0;j<n;j++)if(w(j)){l[j]=lo[k];u[j]=hi[k++];}lo=l;hi=u;}
  return {names:h.names,runners:h.runners,lo:lo,hi:hi};
}
function rare(b,n){b=b&&new Uint8Array(b);return b&&b.length===n?b:null;}
function varied(b,n){var j,v;b=b&&new Uint8Array(b);if(!b||b.length!==2*n)return null;v=new Uint16Array(n);for(j=0;j<n;j++)v[j]=b[j]|b[n+j]<<8;return v;}
function rank(b,KIND){var n=KIND.length,m=0,j,k=0,r;for(j=0;j<n;j++)if(KIND[j]===3)m++;if(!b||b.byteLength!==4*m)return null;b=new Uint8Array(b);r=new Uint32Array(n);for(j=0;j<n;j++)if(KIND[j]===3){r[j]=(b[k]|b[m+k]<<8|b[2*m+k]<<16|b[3*m+k]<<24)>>>0;k++;}return [r,m];}  // byte planes of the level-3 records only; [rank, how many level-3 records]
function pct(b,KIND){var n=KIND.length,m=0,j,k=0,c;for(j=0;j<n;j++)if(KIND[j]===3)m++;if(!b||b.byteLength!==m)return null;b=new Uint8Array(b);c=new Uint8Array(n);for(j=0;j<n;j++)if(KIND[j]===3)c[j]=b[k++];return c;}  // one percentile (1 to 100) per level-3 record
function fit(b,KIND){var n=KIND.length,m=0,j,k=0,f;for(j=0;j<n;j++)if(KIND[j]===3)m++;if(!b||b.byteLength!==m+7>>3)return null;b=new Uint8Array(b);f=new Uint8Array(n);for(j=0;j<n;j++)if(KIND[j]===3){f[j]=b[k>>3]>>(k&7)&1;k++;}return f;}  // one bit per level-3 record, 1 when the suggestion's range holds its cell
return {byId:byId,levels:levels,looks:looks,rare:rare,varied:varied,rank:rank,pct:pct,fit:fit};
})();
