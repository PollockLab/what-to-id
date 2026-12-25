// Which list the Identify page shows: the kept tab (hash and localStorage) and the national page's default order. Pure functions, no page state.
var IdentifyList=(function(){
'use strict';
var LS='wtid-identify-tab';
// The chosen level is kept in the hash (under a key the selection does not use) and in localStorage.
function keep(k,v){
  var t=location.hash.slice(1).split('&').filter(function(x){return x&&x.indexOf(k+'=')!==0;});if(v)t.push(k+'='+v);
  history.replaceState(null,'','#'+t.join('&'));  // no hashchange, so no refresh
}
function level(lv){try{localStorage.setItem(LS,lv);}catch(e){}keep('lvl',lv===6?'all':lv);}
// the kept tab: a level number, all for All needing ID, or b for Batches
function stored(){
  var m=/(?:^|&)lvl=(all|\w)/.exec(location.hash.slice(1)),v=m?m[1]:'';
  try{v=v||localStorage.getItem(LS)||'';}catch(e){}
  return v;
}
function saved(levels){var v=stored();v=v==='all'?6:+v;return levels.some(function(l){return l[0]===v;})?v:0;}
// With no saved level: Easy confirms, else Might be wrong, else the first level that has records (All needing ID when it is the only tab).
function first(levels,total){return (levels.filter(function(l){return l[0]<6&&total[l[0]];})[0]||levels[1]||levels[0])[0];}  // levels[0]: All needing ID alone, before any level
// The national page's default list takes one record in turn from each 6 degree cell (the newest cell first), newest first inside a cell, so the first cards
// span the country, not the province that uploads most. Cells stand in for provinces: the pool holds no province. lonlat: the pool's P.lonlat.
function spread(rows,L){
  var n=rows.length,ids=new Map(),tab=new Int32Array(8192).fill(-1),src=new Int32Array(n),cell=new Int32Array(n),cnt=[],i=0,k,c,m,st,pos,flat,act,w,a,j,o=0,out=[];
  rows.forEach(function(r){k=Math.floor(L[2*r]/6)*64+Math.floor(L[2*r+1]/6);if(k>=-4096&&k<4096){c=tab[k+4096];if(c<0){c=tab[k+4096]=cnt.length;cnt.push(0);}}else{c=ids.get(k);if(c===undefined){c=cnt.length;ids.set(k,c);cnt.push(0);}}src[i]=r;cell[i++]=c;cnt[c]++;});  // a cell's id is its first-seen place; the usual keys index a table, the rest (NaN for no coordinates, which is one cell) a Map
  m=cnt.length;st=new Int32Array(m+1);act=new Int32Array(m);for(c=0;c<m;c++){st[c+1]=st[c]+cnt[c];act[c]=c;}
  pos=st.slice(0,m);flat=new Int32Array(n);for(i=0;i<n;i++)flat[pos[cell[i]]++]=src[i];  // counting sort: a cell's rows stay in input order
  for(j=0;o<n;j++){for(w=a=0;a<m;a++){c=act[a];if(st[c]+j<st[c+1]){out.push(flat[st[c]+j]);o++;act[w++]=c;}}m=w;}  // rounds over the cells still holding rows
  return out;
}
// Whether the address and the kept login leave every record in the national default list the first file holds (a plain state: no area, province, project, Who, At risk or Introduced).
function plain(h){var u=null;try{u=localStorage.getItem('wtid.user');}catch(e){}return !u&&!/(^|&)(area|park|bcpark|projects|prov|out|rg|risk|inv|look)=/.test(h);}
// The first list an address's province asks for ('prov=Ontario': its state, and after 'first_' its file in META.files), '' with no province, '!' (no list)
// when a filter the selection does not hold (a park, a project, At risk, Introduced, a look-alike) cuts the province further.
function prov(h){var p=new URLSearchParams(h).get('prov');return p===null?'':/(^|&)(park|bcpark|projects|risk|inv|look)=/.test(h)?'!':'prov='+encodeURIComponent(p);}
// Whether two addresses differ at most in the open record: Back from the compare panel leaves the cards as they are.
function same(a,b){function cut(u){return u.replace(/#record=\d+&?/,'#').replace(/&record=\d+/,'').replace(/#$/,'');}return cut(a)===cut(b);}
return {same:same,keep:keep,level:level,saved:saved,first:first,spread:spread,plain:plain,prov:prov,stored:stored};
})();
