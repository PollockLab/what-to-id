// Identify's Where panel, the bare map (embed=1&bare=1, map_bare.css): Esc in this frame never reaches the page, so it tells
// the page, which shrinks an expanded map. Esc that ends a drawing, shuts the parks list or closes a record's card is theirs.
(function(){
'use strict';
if(!document.documentElement.classList.contains('bare'))return;
addEventListener('keydown',function(e){
  var cancel=document.querySelector('.area [data-a=cancel]'),card=document.getElementById('card');
  if(e.key!=='Escape'||cancel&&!cancel.hidden||card&&!card.hidden||e.target.closest&&e.target.closest('[aria-expanded=true]'))return;
  parent.postMessage({type:'wtid-bare',esc:true},location.origin);
},true);  // before the map's own Esc closes the card
})();
