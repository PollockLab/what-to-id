// Leaderboard: BC's identifiers ranked by improving IDs on other people's observations, live from iNaturalist's
// identifications/identifiers (one tally per user). Agreeing counts are joined by user id from their own list; a person
// a cut-off list does not reach gets a dash, never a guess. A top row opens to the observers that person identified
// (observations/observers) and a signed-in visitor can open who helped them and whom they helped. Answers are kept in
// sessionStorage for TTL. Maverick counts show only on the visitor's own line.
var LB=(function(){
'use strict';
var C=LEADERBOARD_CONFIG,API='https://api.inaturalist.org/v1/',KEY='wtid-lb:',TTL=300000,TOP=50,DEEP=500,MARK=10,HELP=10,WAIT=30,
  PER=[['30','Last 30 days','in the last 30 days'],['year','This year','this year'],['all','All time','to date']],
  S={p:'30',g:'',b:false,f:null,v:''},N=0,LAST=0,TYPE=0,Q=0,NF=I18N.nf,
  IN=typeof IdentifyInat!=='undefined'&&C.oauth?IdentifyInat(C.oauth):null;
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
function sget(k){try{return JSON.parse(sessionStorage.getItem(k));}catch(e){return null;}}
function sput(k,v){try{sessionStorage.setItem(k,JSON.stringify(v));}catch(e){}}
// the period's first day (the API's d1), none for all time
function day(d){return d.toISOString().slice(0,10);}
function since(){
  var d=new Date();if(S.p==='all')return '';
  if(S.p==='year')return d.getUTCFullYear()+'-01-01';
  d.setUTCDate(d.getUTCDate()-30);return day(d);
}
// [d1, d2] of the period, or with `back` of the one before it: the 30 days before, or this year so far a year ago
function span(back){
  var d=since(),a,b;if(!d||!back)return [d,''];
  a=new Date(d);b=new Date();
  if(S.p==='year'){a.setUTCFullYear(a.getUTCFullYear()-1);b.setUTCFullYear(b.getUTCFullYear()-1);}
  else{b=new Date(d);b.setUTCDate(b.getUTCDate()-1);a.setUTCDate(a.getUTCDate()-30);}
  return [day(a),day(b)];
}
// the filters every tally shares; a backlog board counts only IDs on observations made WAIT days or more before the period
function base(back){
  var t=span(back),d=t[0],w;
  if(d&&S.b){w=new Date(d);w.setUTCDate(w.getUTCDate()-WAIT);w=day(w);}
  return 'place_id='+pid()+(d?'&d1='+d:'')+(t[1]?'&d2='+t[1]:'')+(S.g?'&taxon_id='+S.g:'')+(w?'&observation_created_d2='+w:'');
}
function qs(cat){return base()+'&own_observation=false&category='+cat;}
// observation side: observations made in the period (the observers and identifiers lists filter observations, not IDs)
function oq(){var d=since();return 'place_id='+pid()+(d?'&created_d1='+d:'')+(S.g?'&taxon_id='+S.g:'');}
// the national board's province or territory (C.provs, [name, place id]; none for the whole build's place), kept
// in the address as prov=<name> like Identify's
function prov(n){return (C.provs||[]).filter(function(x){return x[0]===n;})[0];}
function pid(){var p=prov(S.v);return p?p[1]:C.place;}
function rgn(){return prov(S.v)?S.v:'__REGION_LONG__';}
function hash(){var h=location.hash.slice(1).split('&').filter(function(t){return t&&!/^prov=/.test(t);});
  if(S.v)h.push('prov='+encodeURIComponent(S.v));history.replaceState(null,'',location.pathname+location.search+(h.length?'#'+h.join('&'):''));}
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
      return {id:u.id||r.user_id,login:u.login||String(r.user_id),icon:/^https:\/\//.test(u.icon||'')?u.icon:'',count:r.count!=null?r.count:r.observation_count,cat:r.category,tx:tax(r.taxon)};})};
    sput(k,{t:Date.now(),j:j});return j;
  });
}
// a species_counts taxon, cut to what the page shows
function tax(t){if(!t)return null;var p=t.default_photo&&t.default_photo.square_url;
  return {id:t.id,name:t.name,rl:t.rank_level,common:t.preferred_common_name||'',photo:/^https:\/\//.test(p||'')?p:''};}
function name(){var g=C.groups.filter(function(x){return String(x[1])===S.g;})[0];return g?g[0]:'';}
function when(){return PER.filter(function(p){return p[0]===S.p;})[0][2];}
// a joined column's cell: the count, 0 when the list is whole and lacks the user, else a dash; null list: still loading
function cell(list,id){return !list?'…':list.m[id]!=null?NF.format(list.m[id]):list.full?'0':'–';}
// a short list of people with counts, the viewer's own entry left out
function plist(rows,me){
  var ul=el('ul','pl');
  rows.filter(function(r){return r.id!==me;}).slice(0,8).forEach(function(r){
    var li=el('li'),a=el('a',null,r.login);a.dataset.raw='';a.href=prof(r.login);a.target='_blank';a.rel='noopener';li.append(a,' '+NF.format(r.count));ul.append(li);});
  if(!ul.firstChild)ul.append(el('li',null,'No one in this period.'));
  return ul;
}
// a titled list that fills in when its request answers; a failed one shows a dash
function sec(h,note,req,me){
  var d=el('div'),l=el('p','mh');l.append(el('b',null,h+' '),note);d.append(l,el('p',null,'Loading…'));
  req.then(function(j){d.lastChild.replaceWith(plist(j.rows,me));},function(){d.lastChild.textContent='–';});
  return d;
}
// the taxa a person's improving IDs on others' observations named most, period and filters as the board: what
// they are the one to ask about (iNaturalist's Year in Review shows IDs by taxon; this keeps it to the board's terms)
function tlist(rows){
  var ul=el('ul','tl');
  rows.filter(function(r){return r.tx;}).slice(0,8).forEach(function(r){
    var li=el('li'),a=el('a'),t=r.tx,im;a.href='https://www.inaturalist.org/taxa/'+t.id;a.target='_blank';a.rel='noopener';
    if(t.photo){im=el('img');im.src=t.photo;im.alt='';im.loading='lazy';a.append(im);}else a.append(el('i'));
    // a scientific name at genus or below is italic, as iNaturalist sets it
    a.append(el('span',!t.common&&t.rl<=20?'sci':null,t.common||t.name));a.title=t.name;a.dataset.raw='';
    // the same taxon's records still needing ID, on this site's own Identify page
    var n=el('a','nid','Needs ID');n.href='identify.html#taxa='+t.id;n.setAttribute('aria-label',(t.common||t.name)+' records that need ID');
    li.append(a,' '+NF.format(r.count),n);ul.append(li);});
  if(!ul.firstChild)ul.append(el('li',null,'No improving IDs to list in this period.'));
  return ul;
}
function go(h,uid,who){
  var d=el('div'),l=el('p','mh');l.append(el('b',null,h+' '),'Taxa '+who+' improving IDs named most, on others’ observations.');d.append(l,el('p',null,'Loading…'));
  load('identifications/species_counts?user_id='+uid+'&'+qs('improving')+'&per_page=8').then(function(j){d.lastChild.replaceWith(tlist(j.rows));},function(){d.lastChild.textContent='–';});
  return d;
}
function made(){return 'observations made '+when();}
// a row's second row: the observers that person identified and their go-to taxa; a pinned footer row unpins when it opens, so bring it to where it now sits
function more(r,tr,b){
  var m=tr.nextSibling,pin=tr.parentNode.tagName==='TFOOT';
  if(pin)requestAnimationFrame(function(){if(b.getAttribute('aria-expanded')==='true')tr.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});});
  if(m&&m.className==='more'){var o=!m.hidden;m.hidden=o;b.setAttribute('aria-expanded',String(!o));return;}
  m=el('tr','more');m.id='mo'+r.id;b.setAttribute('aria-controls',m.id);var td=el('td');td.colSpan=5;
  td.append(sec('Helped','People whose observations they identified, and how many. Counts any kind of ID on '+made()+', not their own.',
    load('observations/observers?ident_user_id='+r.id+'&'+oq()+'&per_page=10'),r.id),go('Go-to taxa',r.id,'their'));
  m.append(td);tr.after(m);b.setAttribute('aria-expanded','true');
}
// one table row; a top row ends in a button that opens who that person helped and their go-to taxa, and a click
// anywhere on the row but its profile link does the same
function row(r,cls,help){
  var tr=el('tr',cls),a=el('a'),u=el('td','u'),k=el('td','rk',r.rk||'–'),x=el('td','x');
  if(help){var b=el('button','dt');b.type='button';b.innerHTML='<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M4 6l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';b.setAttribute('aria-expanded','false');
    b.setAttribute('aria-label','Details for '+r.login);b.onclick=function(e){e.stopPropagation();more(r,tr,b);};x.append(b);
    tr.classList.add('op');tr.onclick=function(e){if(!e.target.closest('a'))more(r,tr,b);};}
  a.href=prof(r.login);a.target='_blank';a.rel='noopener';
  if(r.icon){var im=el('img');im.src=r.icon;im.alt='';im.loading='lazy';a.append(im);}else a.append(el('i'));
  a.append(el('span',null,r.login));a.lastChild.dataset.raw='';if(cls==='me'){a.append(el('b','you','You'));}
  u.append(a);r.sc=el('td','n');
  tr.append(k,u,el('td','n top',NF.format(r.count)),r.sc,x);r.tr=tr;
  return tr;
}
// tied counts share a rank
function rank(rows){var rk=0,prev=-1;rows.forEach(function(r,i){if(r.count!==prev)rk=i+1;prev=r.count;r.rk=rk;});return rows;}
function build(rows){
  var me=IN&&IN.user(),f=S.f,tb=$('rows');
  tb.replaceChildren.apply(tb,rank(rows).map(function(r,i){return row(r,me&&me.id===r.id?'me':f&&f.id===r.id?'hit':'',i<HELP||!!f&&f.id===r.id);}));
}
// the agreeing column; a looked-up person the cut-off list does not reach shows their own tally in place of the dash
function fill(rows,x){rows.forEach(function(r){var t=cell(x.supporting,r.id);r.sc.textContent=t==='–'&&x.f&&x.f.id===r.id?NF.format(x.f.n):t;});}
// the signed-in visitor's own line: their rank when they are on the board, else their own tally; maverick shows here only
function cnt(n,rk){return (rk?'#'+rk+' with ':'')+NF.format(n)+' improving ID'+(n===1?'':'s')+' '+when();}
// the person's improving IDs in the period before, as the Year in Review compares years: none for all time or on failure
function before(uid,fresh){
  if(S.p==='all')return Promise.resolve(null);
  return load('identifications/categories?user_id='+uid+'&own_observation=false&current=true&'+base(true),fresh).then(function(j){
    var n=0;j.rows.forEach(function(x){if(x.cat==='improving')n=x.count;});return n;},function(){return null;});
}
function was(n){return n==null?'':' '+NF.format(n)+' improving ID'+(n===1?'':'s')+(S.p==='year'?' by this date last year.':' in the 30 days before.');}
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
    if(id!==N)return;say(r?r.count:c.improving||0,r?r.rk:0,c.maverick||0);
    return before(u.id,fresh).then(function(n){if(id===N)$('me').textContent+=was(n);});
  },function(){if(id!==N)return;if(r)say(r.count,r.rk);else $('me').textContent='Your own count is not available right now.';});
}
// the looked-up person: on the board their row is marked, off it they get a row of their own under the table, ranked
// from the longer list when it reaches them. Either way one line by the box says where they stand.
function seek(rows,id,fresh,x){
  var f=S.f,o=$('found'),ft=$('foot'),cut=rows.length>=TOP?rows[TOP-1]:null,r;
  ft.replaceChildren();
  if(!f)return;
  r=rows.filter(function(v){return v.id===f.id;})[0];
  if(r)r.tr.scrollIntoView({block:'center'});
  o.textContent='Looking up '+f.login+'…';o.removeAttribute('aria-busy');
  load('identifications/categories?user_id='+f.id+'&own_observation=false&current=true&'+base(),fresh).then(function(j){
    var c={},p,far,prev=null;j.rows.forEach(function(v){c[v.cat]=v.count;});
    if(id!==N)return;
    x.f={id:f.id,n:c.supporting||0};fill(rows,x);
    p=r||{id:f.id,login:f.login,icon:f.icon,count:c.improving||0,rk:0};
    // a count level with the last row shown shares its rank; iNaturalist's list just cut the tie there
    if(!r&&cut&&p.count===cut.count)p.rk=cut.rk;
    function tell(){
      o.textContent=f.login+': '+cnt(p.count,p.rk)+', '+NF.format(x.f.n)+' agreeing.'+(far?' Outside the top '+DEEP+'.':'')+
        (r||!cut||p.count>cut.count?'':p.count===cut.count?' Tied with the last place shown.':' The top '+TOP+' starts at '+NF.format(cut.count)+'.')+was(prev);
      // their own row opens like a top one; it is drawn once and updated, so an open row stays open as the rank lands
      if(!r&&!p.tr){ft.replaceChildren(row(p,'hit',true));p.sc.textContent=NF.format(x.f.n);}
      else if(!r){p.tr.cells[0].textContent=p.rk||'–';p.tr.cells[2].textContent=NF.format(p.count);}
    }
    // screen readers hear the line once, when the comparison and the deeper rank have both settled
    o.setAttribute('aria-busy','true');
    tell();
    Promise.allSettled([before(f.id,fresh).then(function(n){if(id===N&&n!=null){prev=n;tell();}}),
    // the longer list can only rank someone with a count below the board's; no improving IDs means no place in it
      !r&&cut&&p.count&&p.count<cut.count&&load('identifications/identifiers?'+qs('improving')+'&per_page='+DEEP,fresh).then(function(d){
      var all,m,end;
      if(id!==N)return;
      all=rank(d.rows.slice().sort(function(a,b){return b.count-a.count;}));m=all.filter(function(v){return v.id===f.id;})[0];end=all[all.length-1];
      if(m){p.count=m.count;p.rk=m.rk;}else if(end&&p.count===end.count)p.rk=end.rk;else far=!!end&&p.count<end.count&&all.length<d.total;
      tell();
    })]).then(function(){if(id===N)o.removeAttribute('aria-busy');});
  },function(){if(id===N)o.textContent=r?f.login+': '+cnt(r.count,r.rk)+'.':'The count for '+f.login+' is not available right now.';});
}
function auto(q){return 'users/autocomplete?q='+encodeURIComponent(q)+'&per_page=30';}
// a typed login becomes an iNaturalist user (the exact login, any case) and the board redraws around them; near misses
// are offered as buttons and an empty box clears the lookup. The address keeps ?user= so a lookup can be shared.
function find(q){
  var o=$('found'),id=++Q;
  clearTimeout(TYPE);q=q.trim().replace(/^@/,'');$('who').value=q;S.f=null;o.removeAttribute('aria-busy');o.textContent=q?'Looking up '+q+'…':'';
  history.replaceState(null,'',(q?'?user='+encodeURIComponent(q):location.pathname)+location.hash);
  if(!q)return show();
  load(auto(q)).then(function(j){
    if(id!==Q)return;
    S.f=j.rows.filter(function(r){return r.login.toLowerCase()===q.toLowerCase();})[0]||null;
    if(S.f)return;
    o.textContent='No iNaturalist login “'+q+'”.'+(j.rows.length?' Did you mean one of these?':'');
    j.rows.slice(0,5).forEach(function(r){var b=el('button',null,r.login);b.dataset.raw='';b.type='button';b.onclick=function(){$('who').focus();find(r.login);};o.append(b);});
  },function(e){o.textContent=e.message;}).then(function(){if(id===Q)show();});
}
// the visitor's two lists, drawn when the box is open
function net(){
  var u=IN&&IN.user(),b=$('netb');
  if(!u||!$('net').open)return;
  b.replaceChildren(
    sec('Who helped you','IDs by others on your '+made()+', any kind of ID.',load('observations/identifiers?user_id='+u.id+'&'+oq()+'&per_page=10'),u.id),
    sec('Whom you helped','People whose observations you identified, and how many. Counts any kind of ID on '+made()+'.',load('observations/observers?ident_user_id='+u.id+'&'+oq()+'&per_page=10'),u.id),go('Your go-to taxa',u.id,'your'));
}
function fail(e,id){
  var s=$('status'),b=el('button',null,'Retry');
  if(id!==N)return;
  if(S.f){$('found').textContent='';$('found').removeAttribute('aria-busy');}
  b.type='button';b.onclick=function(){show(true);};
  s.className='err';s.setAttribute('role','alert');s.textContent=e.message+' ';s.append(b);$('tw').hidden=true;
}
function show(fresh){
  var id=++N,s=$('status'),x={};
  document.querySelectorAll('.rgn').forEach(function(e){e.textContent=rgn();});
  s.className='';s.removeAttribute('role');s.textContent='Loading…';$('tw').hidden=true;$('me').textContent='';
  load('identifications/identifiers?'+qs('improving')+'&per_page='+TOP,fresh).then(function(j){
    var rows=j.rows.slice().sort(function(a,b){return b.count-a.count;});
    if(id!==N)return;
    s.textContent=rows.length?'':'No improving IDs in this period.';
    $('cap').textContent='Top '+TOP+(j.total>rows.length?' of '+NF.format(j.total):'')+' identifiers in '+rgn()+', '+when()+(S.g?', '+name():'')+(S.b?', on records that waited '+WAIT+' days or more':'')+', by improving IDs';
    if(rows.length)$('cap').append(el('span','hint','Open a top '+HELP+' row, or look anyone up, for who they helped and the taxa they know best.'));
    $('tw').hidden=!rows.length;build(rows);fill(rows,x);net();seek(rows,id,fresh,x);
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
  var v=$('prov'),h=new URLSearchParams(location.hash.slice(1)).get('prov');
  if(v){C.provs.forEach(function(q){v.append(new Option(q[0],q[0]));});if(prov(h))v.value=S.v=h;
    v.onchange=function(){S.v=v.value;hash();show();};}
  bl.onchange=function(){S.b=bl.checked;show();};
  $('net').ontoggle=net;if(IN&&IN.user())$('net').hidden=false;
  if(IN){IN.account($('acct'));document.addEventListener('wtid-account',function(){show();});}
  // logins are suggested as they are typed: one request per pause, the same request the lookup then reuses
  $('who').oninput=function(){var v=this.value.trim().replace(/^@/,'');clearTimeout(TYPE);if(v.length<3)return;TYPE=setTimeout(function(){
    load(auto(v)).then(function(j){var d=$('logins');d.replaceChildren.apply(d,j.rows.slice(0,8).map(function(r){return new Option(r.login,r.login);}));},function(){});},350);};
  $('find').onsubmit=function(e){e.preventDefault();find($('who').value);};
  if(q)find(q);else show();
}
init();
})();
