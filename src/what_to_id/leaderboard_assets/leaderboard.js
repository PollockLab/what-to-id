// Leaderboard: BC's identifiers ranked by improving IDs on other people's observations, live from iNaturalist's
// identifications/identifiers (one tally per user). Agreeing and maverick counts are joined by user id from their own
// lists; a person a cut-off list does not reach gets a dash, never a guess. Answers are kept in sessionStorage for TTL.
var LB=(function(){
'use strict';
var C=LEADERBOARD_CONFIG,API='https://api.inaturalist.org/v1/identifications',KEY='wtid-lb:',TTL=300000,TOP=50,MARK=10,
  PER=[['30','Last 30 days','in the last 30 days'],['year','This year','this year'],['all','All time','in all time']],
  S={p:'30',g:''},N=0,LAST=0,NF=new Intl.NumberFormat('en-CA'),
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
function qs(cat){var d=since();return 'place_id='+C.place+'&own_observation=false&category='+cat+(d?'&d1='+d:'')+(S.g?'&taxon_id='+S.g:'');}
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
    j={total:j.total_results||0,rows:(j.results||[]).map(function(r){var u=r.user||{};
      return {id:u.id||r.user_id,login:u.login||String(r.user_id),icon:/^https:\/\//.test(u.icon||'')?u.icon:'',count:r.count};})};
    sput(k,{t:Date.now(),j:j});return j;
  });
}
function name(){var g=C.groups.filter(function(x){return String(x[1])===S.g;})[0];return g?g[0]:'';}
function when(){return PER.filter(function(p){return p[0]===S.p;})[0][2];}
// a joined column's cell: the count, 0 when the list is whole and lacks the user, else a dash; null list: still loading
function cell(list,id){return !list?'…':list.m[id]!=null?NF.format(list.m[id]):list.full?'0':'–';}
function draw(rows,x){
  var me=IN&&IN.user(),tb=$('rows'),rk=0,prev=-1;
  tb.replaceChildren.apply(tb,rows.map(function(r,i){
    var tr=el('tr',me&&me.id===r.id?'me':''),a=el('a'),u=el('td','u'),k=el('td','rk');
    if(r.count!==prev)rk=i+1;prev=r.count;r.rk=rk;k.textContent=rk;
    a.href='https://www.inaturalist.org/people/'+encodeURIComponent(r.login);a.target='_blank';a.rel='noopener';
    if(r.icon){var im=el('img');im.src=r.icon;im.alt='';im.loading='lazy';a.append(im);}else a.append(el('i'));
    a.append(el('span',null,r.login));if(tr.className){a.append(el('b','you','You'));}
    u.append(a);
    tr.append(k,u,el('td','n top',NF.format(r.count)),el('td','n',cell(x.supporting,r.id)),el('td','n',cell(x.maverick,r.id)));
    return tr;}));
}
// the signed-in visitor's own line: their rank when they are on the board, else their own tally
function say(n,rk){
  var s='You: '+(rk?'#'+rk+' with ':'')+NF.format(n)+' improving ID'+(n===1?'':'s')+' '+when()+(rk?'':' (outside the top '+TOP+')')+'.';
  if(S.p==='30'&&!S.g)s+=n>=MARK?' That meets the '+MARK+' in 30 days mark.':' '+(MARK-n)+' more for the '+MARK+' in 30 days mark.';
  $('me').textContent=s;
}
function mine(rows,id,fresh){
  var u=IN&&IN.user(),r;
  if(!u)return Promise.resolve();
  r=rows.filter(function(x){return x.id===u.id;})[0];
  if(r){say(r.count,r.rk);return Promise.resolve();}
  return load('?'+qs('improving')+'&user_id='+u.id+'&per_page=0',fresh).then(function(j){if(id===N)say(j.total,0);},
    function(){if(id===N)$('me').textContent='Your own count is not available right now.';});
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
  load('/identifiers?'+qs('improving')+'&per_page='+TOP,fresh).then(function(j){
    var rows=j.rows.slice().sort(function(a,b){return b.count-a.count;});
    if(id!==N)return;
    s.textContent=rows.length?'':'No improving IDs in this period.';
    $('cap').textContent='Top '+TOP+' identifiers in British Columbia, '+when()+(S.g?', '+name():'')+', by improving IDs';
    $('tw').hidden=!rows.length;draw(rows,x);
    return ['supporting','maverick'].reduce(function(p,c){return p.then(function(){
      if(id!==N)return;
      return load('/identifiers?'+qs(c)+'&per_page=500',fresh).then(function(e){
        var m={};e.rows.forEach(function(r){m[r.id]=r.count;});x[c]={m:m,full:e.rows.length>=e.total};
      },function(){x[c]={m:{},full:false};}).then(function(){if(id===N)draw(rows,x);});});},mine(rows,id,fresh));
  }).catch(function(e){fail(e,id);});
}
function init(){
  var p=$('period'),g=$('grp');
  PER.forEach(function(q){var b=el('button',null,q[1]);b.type='button';b.dataset.p=q[0];b.setAttribute('aria-pressed',String(q[0]===S.p));
    b.onclick=function(){S.p=q[0];p.querySelectorAll('button').forEach(function(o){o.setAttribute('aria-pressed',String(o===b));});show();};p.append(b);});
  g.append(new Option('All groups',''));C.groups.forEach(function(q){g.append(new Option(q[0],q[1]));});
  g.onchange=function(){S.g=g.value;show();};
  if(IN){IN.account($('acct'));document.addEventListener('wtid-account',function(){show();});}
  show();
}
init();
})();
