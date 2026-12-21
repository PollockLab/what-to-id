// "Identify these N on iNaturalist" opens the current batch; with more than one, "Batch 2 of 50" and the arrows
// beside it pick which, and the grid shows that batch's cards from its first (turn). Batches follow the card order.
// IdentifyBatch(ctx), ctx {rows() the shown level's list, lv() that level, id(i) a record's observation id, line3(t) level 3's caption for its t cards,
// per (PER_SPECIES), run() level 3 lists whole runs, one(id) a record's ID form, turn() draws the grid from the chosen batch's first card}.
// Returns {batch() the list's batches from the first, redo() the same keeping the chosen one, step(d), at() the cards before the chosen batch}.
var IdentifyBatch=(function(){
'use strict';
function $(id){return document.getElementById(id);}
return function(ctx){
  var LINKS=[],BI=0,ONE='',nf=I18N.nf;
  function batch(){
    var all=ctx.rows(),LV=ctx.lv(),t=all.n||all.length,rows=all.slice(0,IdentifyLinks.MAX_IDS),capped=rows.length<t;  // n: a first list's full length
    LINKS=rows.length?IdentifyLinks.batches(rows.map(function(i){return ctx.id(i);}),true):[];BI=0;
    $('batch').hidden=!rows.length;
    ONE=capped?'Identify the first '+nf.format(rows.length)+' on iNaturalist':null;
    $('cap').textContent=LV===3?ctx.line3(t):
      nf.format(t)+' cards'+(LV===6?'':' (up to '+ctx.per+' per species)')+' · '+(capped?'first '+nf.format(rows.length):'all')+
      ' in '+LINKS.length+(LINKS.length===1?' batch':' batches')+' of '+IdentifyLinks.BATCH+', in the order shown';
    $('go').title=LV===6?'':(LV===3&&ctx.run()?'All':'Up to '+ctx.per)+(LV===3?' per suggested species':' per species');
    step(0);
  }
  function at(){return LINKS.slice(0,BI).reduce(function(n,b){return n+b.n;},0);}  // the cards before the chosen batch
  function step(d){
    var was=BI;BI=Math.max(0,Math.min(LINKS.length-1,BI+d));
    var b=LINKS[BI];
    if(b){$('go').href=b.n===1?ctx.one(b.lo):b.url;$('go').textContent=ONE&&LINKS.length<2?ONE:b.n===1?'Identify this record on iNaturalist':'Identify these '+nf.format(b.n)+' on iNaturalist';}
    $('bn').textContent=LINKS.length>1?'Batch '+(BI+1)+' of '+LINKS.length:'';
    $('br').textContent=LINKS.length>1?'cards '+nf.format(at()+1)+'–'+nf.format(at()+b.n):'';  // what a batch is: these cards of the list
    $('prev').hidden=$('next').hidden=LINKS.length<2;
    $('prev').disabled=BI===0;$('next').disabled=BI>=LINKS.length-1;
    if(d&&BI!==was){ctx.turn();if($(d>0?'next':'prev').disabled)$(d>0?'prev':'next').focus();}  // a disabled arrow drops the focus: the other one takes it
  }
  return {batch:batch,redo:function(){var bi=BI;batch();BI=bi;step(0);},step:step,at:at};
};
})();
