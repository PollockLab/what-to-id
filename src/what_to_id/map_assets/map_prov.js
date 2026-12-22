// The national map's province or territory pick (META.admin1, which only the national pool has): it sets S.prov,
// which the map filters by and writes to the address as prov=, as Identify's Where does. sync() follows S.prov
// back when the chip's remove, Clear all or a link changes it.
function MapProv(o){
  var b=document.getElementById('provsec'),s=document.getElementById('prov');
  if(!b||!o.META.admin1)return {sync:function(){}};
  o.META.admin1.forEach(function(n){s.add(new Option(n,n));});b.hidden=false;
  s.onchange=function(){o.S.prov=s.value;o.changed();};
  function sync(){s.value=o.META.admin1.indexOf(o.S.prov)>=0?o.S.prov:'';}
  sync();return {sync:sync};
}
