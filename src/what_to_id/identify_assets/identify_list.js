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
  var cells=new Map(),out=[],k,j;
  rows.forEach(function(r){k=Math.floor(L[2*r]/6)*64+Math.floor(L[2*r+1]/6);var c=cells.get(k);if(!c)cells.set(k,c=[]);c.push(r);});
  cells=Array.from(cells.values());
  for(j=0;out.length<rows.length;j++)cells.forEach(function(c){if(j<c.length)out.push(c[j]);});
  return out;
}
// Whether the address and the kept login leave every record in the national default list the first file holds (a plain state: no area, province, project, Who, At risk or Introduced).
function plain(h){var u=null;try{u=localStorage.getItem('wtid.user');}catch(e){}return !u&&!/(^|&)(area|park|bcpark|projects|prov|out|rg|risk|inv|look)=/.test(h);}
return {keep:keep,level:level,saved:saved,first:first,spread:spread,plain:plain};
})();
