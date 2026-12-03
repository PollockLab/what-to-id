// Leaderboard: BC's identifiers ranked by improving IDs on other people's observations, live from iNaturalist's
// identifications/identifiers (one tally per user). Agreeing counts are joined by user id from their own list; a person
// a cut-off list does not reach gets a dash, never a guess. A top row opens to the observers that person identified
// (observations/observers) and a signed-in visitor can open who helped them and whom they helped. Answers are kept in
// sessionStorage for TTL. Maverick counts show only on the visitor's own line.
var LB=(function(){
'use strict';
var C=LEADERBOARD_CONFIG,API='https://api.inaturalist.org/v1/',KEY='wtid-lb:',TTL=300000,TOP=50,MARK=10,HELP=10,WAIT=30,
  PER=[['30','Last 30 days','in the last 30 days'],['year','This year','this year'],['all','All time','in all time']],
  S={p:'30',g:'',b:false,f:null},N=0,LAST=0,NF=new Intl.NumberFormat('en-CA'),
  IN=typeof IdentifyInat!=='undefined'&&C.oauth?IdentifyInat(C.oauth):null;
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
function sget(k){try{return JSON.parse(sessionStorage.getItem(k));}catch(e){return null;}}
function sput(k,v){try{sessionStorage.setItem(k,JSON.stringify(v));}catch(e){}}
// the period's first day (the API's d1), none for all time
function since(){
  var d=new Date();if(S.p==='all')return '';
  if(S.p==='year')return d.getUTCFullYear()+'-01-01';
  d.setUTCDate(d.getUTCDate()-30);return d.toISOString().slice(0,10);
}
// the filters every tally shares; a backlog board counts only IDs on observations made WAIT days or more before the period
function base(){
  var d=since(),w;
  if(d&&S.b){w=new Date(d);w.setUTCDate(w.getUTCDate()-WAIT);w=w.toISOString().slice(0,10);}
  return 'place_id='+C.place+(d?'&d1='+d:'')+(S.g?'&taxon_id='+S.g:'')+(w?'&observation_created_d2='+w:'');
}
function qs(cat){return base()+'&own_observation=false&category='+cat;}
// observation side: observations made in the period (the observers and identifiers lists filter observations, not IDs)
function oq(){var d=since();return 'place_id='+C.place+(d?'&created_d1='+d:'')+(S.g?'&taxon_id='+S.g:'');}
function prof(login){return 'https://www.inaturalist.org/people/'+encodeURIComponent(login);}
// One GET, the tab's copy when it is under TTL old (unless `fresh`); real requests go C.gap ms apart. Resolves {total, rows}.
function load(path,fresh){
  var k=KEY+path,c=!fresh&&sget(k),wait;
  if(c&&Date.now()-c.t<TTL)return Promise.resolve(c.j);
  wait=Math.max(0,LAST+C.gap-Date.now());LAST=Date.now()+wait;
  return new Promise(function(r){setTimeout(r,wait);}).then(function(){return fetch(API+path);}).then(function(r){
    if(r.status===429)throw new Error('iNaturalist is busy. Try again in a minute.');
    if(!r.ok)throw new Error('iNaturalist answered '+r.status+'.');
    return r.json();
  },function(){throw new Error('Could not reach iNaturalist.');}).then(function(j){
    j={total:j.total_results||0,rows:(j.results||[]).map(function(r){var u=r.user||r;
      return {id:u.id||r.user_id,login:u.login||String(r.user_id),icon:/^https:\/\//.test(u.icon||'')?u.icon:'',count:r.count!=null?r.count:r.observation_count,cat:r.category};})};
    sput(k,{t:Date.now(),j:j});return j;
  });
}
function name(){var g=C.groups.filter(function(x){return String(x[1])===S.g;})[0];return g?g[0]:'';}
function when(){return PER.filter(function(p){return p[0]===S.p;})[0][2];}
// a joined column's cell: the count, 0 when the list is whole and lacks the user, else a dash; null list: still loading
function cell(list,id){return !list?'…':list.m[id]!=null?NF.format(list.m[id]):list.full?'0':'–';}
// a short list of people with counts, the viewer's own entry left out
function plist(rows,me){
  var ul=el('ul','pl');
  rows.filter(function(r){return r.id!==me;}).slice(0,8).forEach(function(r){
    var li=el('li'),a=el('a',null,r.login);a.href=prof(r.login);a.target='_blank';a.rel='noopener';li.append(a,' '+NF.format(r.count));ul.append(li);});
  if(!ul.firstChild)ul.append(el('li',null,'No one in this period.'));
  return ul;
}
// a titled list that fills in when its request answers; a failed one shows a dash
function sec(h,note,req,me){
  var d=el('div'),l=el('p','mh');l.append(el('b',null,h+' '),note);d.append(l,el('p',null,'Loading…'));
  req.then(function(j){d.lastChild.replaceWith(plist(j.rows,me));},function(){d.lastChild.textContent='–';});
  return d;
}
function made(){return 'observations made '+when();}
// a top row's second row: the observers that person identified
function more(r,tr,b){
  var m=tr.nextSibling;
  if(m&&m.className==='more'){var o=!m.hidden;m.hidden=o;b.setAttribute('aria-expanded',String(!o));return;}
  m=el('tr','more');m.id='mo'+r.id;var td=el('td');td.colSpan=4;
  td.append(sec('Helped','Observers whose '+made()+' they identified, any kind of ID, own left out.',
    load('observations/observers?ident_user_id='+r.id+'&'+oq()+'&per_page=10'),r.id));
  m.append(td);tr.after(m);b.setAttribute('aria-expanded','true');
}
function build(rows){
  var me=IN&&IN.user(),f=S.f,tb=$('rows'),rk=0,prev=-1;
  tb.replaceChildren.apply(tb,rows.map(function(r,i){
    var tr=el('tr',me&&me.id===r.id?'me':f&&f.id===r.id?'hit':''),a=el('a'),u=el('td','u'),k=el('td','rk');
    if(r.count!==prev)rk=i+1;prev=r.count;r.rk=rk;
    if(i<HELP){var b=el('button',null,rk);b.type='button';b.setAttribute('aria-expanded','false');b.setAttribute('aria-controls','mo'+r.id);
      b.setAttribute('aria-label','Rank '+rk+', who '+r.login+' helped');b.onclick=function(){more(r,tr,b);};k.append(b);}else k.textContent=rk;
    a.href=prof(r.login);a.target='_blank';a.rel='noopener';
    if(r.icon){var im=el('img');im.src=r.icon;im.alt='';im.loading='lazy';a.append(im);}else a.append(el('i'));
    a.append(el('span',null,r.login));if(tr.className==='me'){a.append(el('b','you','You'));}
    u.append(a);r.sc=el('td','n');
    tr.append(k,u,el('td','n top',NF.format(r.count)),r.sc);
    return tr;}));
}
function fill(rows,x){rows.forEach(function(r){r.sc.textContent=cell(x.supporting,r.id);});}
// the signed-in visitor's own line: their rank when they are on the board, else their own tally; maverick shows here only
function cnt(n,rk){return (rk?'#'+rk+' with ':'')+NF.format(n)+' improving ID'+(n===1?'':'s')+' '+when();}
function say(n,rk,mav){
  var s='You: '+cnt(n,rk)+(rk?'':' (outside the top '+TOP+')')+'.';
  if(S.p==='30'&&!S.g&&!S.b)s+=n>=MARK?' That meets the '+MARK+' in 30 days mark.':' '+(MARK-n)+' more for the '+MARK+' in 30 days mark.';
  if(mav!=null)s+=' Maverick IDs: '+NF.format(mav)+'.';
  $('me').textContent=s;
}
function mine(rows,id,fresh){
  var u=IN&&IN.user(),r;
  if(!u)return Promise.resolve();
  r=rows.filter(function(x){return x.id===u.id;})[0];
  return load('identifications/categories?user_id='+u.id+'&own_observation=false&current=true&'+base(),fresh).then(function(j){
    var c={};j.rows.forEach(function(x){c[x.cat]=x.count;});
    if(id===N)say(r?r.count:c.improving||0,r?r.rk:0,c.maverick||0);
  },function(){if(id!==N)return;if(r)say(r.count,r.rk);else $('me').textContent='Your own count is not available right now.';});
}
// the looked-up person's line: their rank when they are on the board, else their own tally and the count a full board starts at
function seek(rows,id,fresh){
  var f=S.f,o=$('found'),r,tr;
  if(!f)return;
  r=rows.filter(function(x){return x.id===f.id;})[0];tr=$('rows').querySelector('tr.hit');
  if(tr)tr.scrollIntoView({block:'center'});
  o.textContent='Looking up '+f.login+'…';
  load('identifications/categories?user_id='+f.id+'&own_observation=false&current=true&'+base(),fresh).then(function(j){
    var c={};j.rows.forEach(function(x){c[x.cat]=x.count;});
    if(id!==N)return;
    o.textContent=f.login+': '+cnt(r?r.count:c.improving||0,r?r.rk:0)+', '+NF.format(c.supporting||0)+' agreeing.'+
      (r||rows.length<TOP?'':' The top '+TOP+' starts at '+NF.format(rows[rows.length-1].count)+'.');
  },function(){if(id===N)o.textContent=r?f.login+': '+cnt(r.count,r.rk)+'.':'The count for '+f.login+' is not available right now.';});
}
// a typed login becomes an iNaturalist user (the exact login, any case) and the board redraws around them; near misses
// are offered as buttons and an empty box clears the lookup. The address keeps ?user= so a lookup can be shared.
function find(q){
  var o=$('found');
  q=q.trim().replace(/^@/,'');$('who').value=q;S.f=null;o.textContent=q?'Looking up '+q+'…':'';
  history.replaceState(null,'',q?'?user='+encodeURIComponent(q):location.pathname);
  if(!q)return show();
  load('users/autocomplete?q='+encodeURIComponent(q)+'&per_page=30').then(function(j){
    if($('who').value!==q)return;
    S.f=j.rows.filter(function(r){return r.login.toLowerCase()===q.toLowerCase();})[0]||null;
    if(S.f)return;
    o.textContent='No iNaturalist login “'+q+'”.'+(j.rows.length?' Did you mean':'');
    j.rows.slice(0,5).forEach(function(r){var b=el('button',null,r.login);b.type='button';b.onclick=function(){find(r.login);};o.append(b);});
  },function(e){o.textContent=e.message;}).then(function(){if($('who').value===q)show();});
}
// the visitor's two lists, drawn when the box is open
function net(){
  var u=IN&&IN.user(),b=$('netb');
  if(!u||!$('net').open)return;
  b.replaceChildren(
    sec('Who helped you','IDs by others on your '+made()+', any kind of ID.',load('observations/identifiers?user_id='+u.id+'&'+oq()+'&per_page=10'),u.id),
    sec('Whom you helped','Observers whose '+made()+' you identified, any kind of ID.',load('observations/observers?ident_user_id='+u.id+'&'+oq()+'&per_page=10'),u.id));
}
function fail(e,id){
  var s=$('status'),b=el('button',null,'Retry');
  if(id!==N)return;
  b.type='button';b.onclick=function(){show(true);};
  s.className='err';s.setAttribute('role','alert');s.textContent=e.message+' ';s.append(b);$('tw').hidden=true;
}
function show(fresh){
  var id=++N,s=$('status'),x={};
  s.className='';s.removeAttribute('role');s.textContent='Loading…';$('tw').hidden=true;$('me').textContent='';
  load('identifications/identifiers?'+qs('improving')+'&per_page='+TOP,fresh).then(function(j){
    var rows=j.rows.slice().sort(function(a,b){return b.count-a.count;});
    if(id!==N)return;
    s.textContent=rows.length?'':'No improving IDs in this period.';
    $('cap').textContent='Top '+TOP+(j.total>rows.length?' of '+NF.format(j.total):'')+' identifiers in British Columbia, '+when()+(S.g?', '+name():'')+(S.b?', on records that waited '+WAIT+' days or more':'')+', by improving IDs';
    $('tw').hidden=!rows.length;build(rows);fill(rows,x);net();seek(rows,id,fresh);
    return mine(rows,id,fresh).then(function(){
      if(id!==N)return;
      return load('identifications/identifiers?'+qs('supporting')+'&per_page=500',fresh).then(function(e){
        var m={};e.rows.forEach(function(r){m[r.id]=r.count;});x.supporting={m:m,full:e.rows.length>=e.total};
      },function(){x.supporting={m:{},full:false};}).then(function(){if(id===N)fill(rows,x);});});
  }).catch(function(e){fail(e,id);});
}
function init(){
  var p=$('period'),g=$('grp'),bl=$('bl'),q=new URLSearchParams(location.search).get('user');
  PER.forEach(function(q){var b=el('button',null,q[1]);b.type='button';b.dataset.p=q[0];b.setAttribute('aria-pressed',String(q[0]===S.p));
    b.onclick=function(){S.p=q[0];bl.disabled=q[0]==='all';if(bl.disabled)bl.checked=S.b=false;p.querySelectorAll('button').forEach(function(o){o.setAttribute('aria-pressed',String(o===b));});show();};p.append(b);});
  g.append(new Option('All groups',''));C.groups.forEach(function(q){g.append(new Option(q[0],q[1]));});
  g.onchange=function(){S.g=g.value;show();};
  bl.onchange=function(){S.b=bl.checked;show();};
  $('net').ontoggle=net;if(IN&&IN.user())$('net').hidden=false;
  if(IN){IN.account($('acct'));document.addEventListener('wtid-account',function(){show();});}
  $('find').onsubmit=function(e){e.preventDefault();find($('who').value);};
  if(q)find(q);else show();
}
init();
})();
