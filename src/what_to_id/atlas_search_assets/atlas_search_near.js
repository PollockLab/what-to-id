// The scientific name a misspelled one was meant to be: "salix proxila" -> "salix prolixa".
(function(root,factory){
  var api=factory();
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.AtlasSearchNear=api;
})(typeof globalThis!=='undefined'?globalThis:this,function(){
'use strict';

// Letters to insert, drop, replace or swap with their neighbour between two words; most+1 once it is sure to be over.
function edits(a,b,most){
  var before=[],last=[],i,j;
  for(j=0;j<=b.length;j++)last[j]=j;
  for(i=1;i<=a.length;i++){
    var row=[i],low=i;
    for(j=1;j<=b.length;j++){
      row[j]=Math.min(last[j]+1,row[j-1]+1,last[j-1]+(a[i-1]===b[j-1]?0:1));
      if(i>1&&j>1&&a[i-1]===b[j-2]&&a[i-2]===b[j-1])row[j]=Math.min(row[j],before[j-2]+1);
      low=Math.min(low,row[j]);
    }
    if(low>most)return most+1;
    before=last;last=row;
  }
  return last[b.length];
}
// The one listed species a shortened genus can stand for: "u. arctos" -> "ursus arctos", null when two fit.
function shortName(rows,letter,epithet){
  var name=null,n=0;
  for(var k of rows.keys()){
    if(n++>=rows.own)break;
    if(k[0]!==letter||k.slice(k.indexOf(' ')+1)!==epithet||k.indexOf(' ')<0)continue;
    if(name)return null;
    name=k;
  }
  return name;
}
// The nearest listed scientific name of two or more words, else null: one edit away from 6 letters, two from 10,
// the same first letter, and no answer on a tie. Common names and single words stay out: with them
// "black snake" reads as "black scale". `rows` is nameRows' map, whose first `own` keys are the scientific names.
function nearName(rows,key){
  var short=/^([a-z])\. ?([a-z-]{3,})$/.exec(key);
  if(rows&&short)return shortName(rows,short[1],short[2]);
  var most=key.length<6?0:key.length<10?1:2;
  if(!rows||!most||key.indexOf(' ')<0)return null;
  var best=most+1,name=null,n=0;
  for(var k of rows.keys()){
    if(n++>=rows.own)break;
    var cap=Math.min(best,most);
    if(k[0]!==key[0]||Math.abs(k.length-key.length)>cap||k.indexOf(' ')<0)continue;
    var d=edits(key,k,cap);
    if(d<best){best=d;name=k;}else if(d===best)name=null;
  }
  return name;
}
return {edits:edits,nearName:nearName};
});
