// Sign in with iNaturalist (OAuth with PKCE, a public client) so a card can post an identification as the viewer.
// IdentifyInat(cfg), cfg {client, redirect} from page_identify (INAT_CLIENT_ID, INAT_REDIRECT); no client, no sign in.
// The redirect page (identify.html) trades the code for an access token, the token for an API token (a JWT), and keeps
// only the JWT and the user's id and login, in localStorage: every tab of the site shares it, until Sign out, a 401 or the JWT's exp (a day).
// With Keep me signed in ticked it also keeps the access token (key), which iNaturalist never expires, and the last visit (seen): the key gets
// the next JWT when one runs out. Sign out, or a visit after KEEP days away, forgets it here and revokes it there. Nothing here logs a token.
var IdentifyInat=(function(){
'use strict';
var WWW='https://www.inaturalist.org',API='https://api.inaturalist.org/v1/',KEY='wtid-inat',FLOW='wtid-inat-flow',NOTE='wtid-inat-note',CARD='wtid-inat-card',COUNT='wtid-inat-n',FILED='wtid-inat-filed',SKIP='wtid-inat-nofile',DRAFT='wtid-inat-draft',RECEIPTS='wtid-receipts',SWEPT='wtid-swept',DAY=864e5,KEEP=30,CLIENT;
function get(k){try{return JSON.parse(sessionStorage.getItem(k));}catch(e){return null;}}
function put(k,v){try{if(v==null)sessionStorage.removeItem(k);else sessionStorage.setItem(k,JSON.stringify(v));}catch(e){}}
function ls(k,v){try{if(v===undefined)return JSON.parse(localStorage.getItem(k));if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,JSON.stringify(v));}catch(e){return null;}}
// the sign in, or null: one past its days is removed on read; a JWT without a readable exp is left to the 401 path
function ended(s,ms){try{return JSON.parse(atob(s.jwt.split('.')[1].replace(/-/g,'+').replace(/_/g,'/'))).exp*1000<Date.now()+ms;}catch(e){return !s.jwt;}}
function sign(){
  var s=ls(KEY);
  if(s&&(s.key?!(Date.now()-s.seen<KEEP*DAY):ended(s,0))){forget().catch(function(){});return null;}
  return s;
}
// the sign in leaves this browser first, whatever iNaturalist answers; a kept key is then revoked there
function forget(){var s=ls(KEY);ls(KEY,null);return revoke(s);}
function revoke(s){return s&&s.key?fetch(WWW+'/oauth/revoke',{method:'POST',keepalive:true,body:new URLSearchParams({client_id:CLIENT,token:s.key})}).then(function(r){return r.ok?null:ok(r);}):Promise.resolve();}
function login(v){try{return JSON.parse(v).user.login;}catch(e){return null;}}
// the batch links opened here (identify_links.js): {t, ids}, kept 7 days
function receipts(){var n=Date.now(),l=ls(RECEIPTS)||[],k=l.filter(function(r){return n-r.t<7*DAY&&r.ids&&r.ids.length;});if(k.length!==l.length)ls(RECEIPTS,k);return k;}
function b64(bytes){return btoa(String.fromCharCode.apply(null,new Uint8Array(bytes))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');}
function random(){return b64(crypto.getRandomValues(new Uint8Array(32)));}
var N=0,POSTED=new Map(),LAST=0,Q=Promise.resolve(),BUSY=0,LATER=[],IDLE=0,HOLD=0,SWEEP=0,SWEEPING=false,AGAIN=0,FOLLOW=false;  // POSTED: observation:taxon -> the identification's id, this visit
function named(u){return typeof I18N==='undefined'?u:I18N.api(u);}  // common names in the page's language; only Identify has one
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
// the picker's look, once per page; both pages' tokens, with plain fallbacks
function style(){if(document.getElementById('idpick-css'))return;var s=el('style');s.id='idpick-css';s.textContent=
  '.idpick{position:relative;display:flex;flex-wrap:wrap;align-items:center;gap:4px;margin-top:4px}'+
  '.idpick input:not([type=radio]){flex:1 1 12em;min-width:0;min-height:36px;padding:2px 12px;font:inherit;border:1px solid var(--border,var(--line,#7d8c79));border-radius:6px;background:var(--panel,Canvas);color:inherit}'+
  '@media (pointer:coarse){.idpick input:not([type=radio]),.idgo{min-height:44px}.idno,.idx,.idv{display:inline-flex;align-items:center;justify-content:center;min-width:44px;min-height:44px}}.iddq input{accent-color:var(--on,auto)}'+
  '.idpick [hidden]{display:none}'+
  '.idh{flex:1 1 100%;font-size:.85em;font-weight:600;color:var(--muted,GrayText)}'+  // .idbar and .iddq set display, which would beat hidden
  '.idpick input:not([type=radio]):focus-visible{outline:3px solid var(--bar);outline-offset:1px}'+
  '.idpick ul{position:absolute;z-index:30;left:0;right:0;top:100%;margin:2px 0 0;padding:0;list-style:none;max-height:min(24em,60vh);overflow:auto;border:1px solid var(--line,#dce5d8);border-radius:12px;background:var(--panel,Canvas);box-shadow:var(--shadow,0 4px 16px rgba(20,40,17,.16))}'+
  '.idpick li{display:flex;align-items:center;gap:10px;padding:6px 10px;cursor:pointer;line-height:1.25}'+
  '.idpick li[aria-selected=true],.idpick li:not(.idhd):hover{background:var(--chip,rgba(127,127,127,.14))}'+
  '.idpick .idhd{cursor:default;padding:6px 10px;font-size:.85em;color:var(--muted,GrayText);background:var(--bg,rgba(127,127,127,.08))}'+
  '.idph{flex:0 0 44px;height:44px;border-radius:6px;overflow:hidden;background:var(--chip,var(--line,#f1f7f1))}.idph img{width:100%;height:100%;object-fit:cover;display:block}'+
  '.idtx{flex:1;min-width:0;display:flex;flex-direction:column}.idtx>*{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.idtx span{font-size:.9em;color:var(--muted,GrayText)}'+
  '.idtx .idwhy{color:var(--good,#4a8a2a);font-size:.82em}.idv{font-size:.9em;padding:4px}.idch{flex:1 1 100%;min-width:0}.idch .idtx>*{white-space:normal;overflow-wrap:anywhere}.idch li{gap:6px;padding:6px}.idch .idph{flex-basis:36px;height:36px}.idch li{list-style:none;border:1px solid var(--border,var(--line,#7d8c79));border-radius:6px;cursor:default}.idx{border:0;background:none;color:inherit;font-size:1.3em;line-height:1;padding:4px 8px;cursor:pointer}.idpick textarea{flex:1 1 100%;font:inherit;padding:6px 10px;border:1px solid var(--border,var(--line,#7d8c79));border-radius:6px;background:var(--panel,Canvas);color:inherit;resize:vertical}.idbar{display:flex;gap:10px;align-items:center}.idgo{font:inherit;font-weight:650;min-height:36px;padding:0 16px;border:0;border-radius:999px;background:var(--on,var(--good,#2f5d2a));color:var(--onink,#fff);cursor:pointer}.idgo:disabled{opacity:.6}.iddq{flex:1 1 100%;margin:0;padding:6px 10px;border:1px solid var(--border,var(--line,#7d8c79));border-radius:6px;display:flex;flex-direction:column;gap:4px}.iddq label{display:flex;gap:8px;align-items:baseline}.iddq legend{float:left;width:100%;padding:0;font-weight:600}.idno{font:inherit;border:0;background:none;color:inherit;text-decoration:underline;cursor:pointer;padding:4px}.idpm{font-size:.9em;color:var(--muted,GrayText)}';document.head.append(s);}
// iNaturalist's own words for a refused request (a 422's error), else the status
function ok(r){
  if(r.ok)return r.json();
  if(r.status===429)throw new Error('iNaturalist is busy. Try again in a minute');
  return r.json().then(function(j){return j&&j.error;},function(){}).then(function(m){var e=new Error(typeof m==='string'&&m?m:'iNaturalist answered '+r.status);e.status=r.status;throw e;});
}
function tell(obs,taxon,on){put(COUNT,Math.max(0,(get(COUNT)||0)+(on?1:-1)));document.dispatchEvent(new CustomEvent('wtid-posted',{detail:{obs:obs,taxon:taxon,on:on}}));}
return function(cfg){
  var on=!!(cfg&&cfg.client&&window.crypto&&crypto.subtle),RENEW=null;CLIENT=cfg&&cfg.client;
  var P=cfg&&cfg.project&&cfg.project.id?cfg.project:null;  // the project that collects what is identified from here
  // Explore holds this page in a frame: the sign in leaves and comes back to the whole page. openbiodiversity.ca holds
  // it too, on another origin whose address the frame cannot read: back to its Identify view, by the referrer.
  function start(keep){
    // iNaturalist returns to the redirect's site only, and the sign in is kept per site: a copy elsewhere (a preview) says so
    var site=new URL(cfg.redirect);
    if(site.origin!==location.origin){put(NOTE,'Sign in works on '+site.host+' only. This is a preview copy.');document.dispatchEvent(new Event('wtid-account'));return;}
    var verifier=random(),state=random(),top,ref=document.referrer;
    try{top=window.top.location.href;}catch(e){top=/^https:\/\/([\w-]+\.)*openbiodiversity\.ca\//.test(ref)?ref+'#identify':location.href;}
    var c=parent!==window&&document.querySelector('.cpon .card.cur');  // framed, the address does not hold the open card
    put(FLOW,{verifier:verifier,state:state,back:top,card:c?+c.dataset.id:null,keep:keep===true});
    return crypto.subtle.digest('SHA-256',new TextEncoder().encode(verifier)).then(function(h){
      var q=new URLSearchParams({client_id:cfg.client,redirect_uri:cfg.redirect,response_type:'code',
        code_challenge:b64(h),code_challenge_method:'S256',state:state});
      window.top.location.href=WWW+'/oauth/authorize?'+q;
    });
  }
  // On the redirect: a code and our state in the query. Resolves true when it handled one (the page then leaves).
  function finish(){
    var q=new URLSearchParams(location.search),f=get(FLOW),code=q.get('code'),err=q.get('error');
    if(!on||!(code||err)||!f||q.get('state')!==f.state)return Promise.resolve(false);
    put(FLOW,null);
    function home(n){if(n)put(NOTE,n);put(CARD,f.card);location.replace(f.back);return true;}  // the page that asked shows the note once
    if(!code)return Promise.resolve(home(err==='access_denied'?'Sign in cancelled.':'Sign in did not finish. Try again.'));
    return fetch(WWW+'/oauth/token',{method:'POST',body:new URLSearchParams({client_id:cfg.client,code:code,
      redirect_uri:cfg.redirect,grant_type:'authorization_code',code_verifier:f.verifier})}).then(ok)
      .then(function(t){
        function drop(){revoke({key:t.access_token}).catch(function(){});}  // a key this browser does not keep would stay good at iNaturalist for ever; the JWT outlives it
        return token(t.access_token).then(function(jwt){return fetch(API+'users/me',{headers:{Authorization:jwt}}).then(ok).then(function(me){
          var u=me.results[0],s={jwt:jwt,user:{id:u.id,login:u.login}};if(f.keep){s.key=t.access_token;s.seen=Date.now();}else drop();
          forget().catch(function(){});ls(KEY,s);});}).catch(function(e){drop();throw e;});})
      .then(function(){return home();},function(){forget().catch(function(){});return home('Sign in did not finish. Try again.');});  // a failed sign in leaves the viewer signed out, on the Identify links
  }
  function token(key){return fetch(WWW+'/users/api_token',{headers:{Authorization:'Bearer '+key}}).then(ok).then(function(j){return j.api_token;});}
  // the sign in with a JWT that still works: a kept one is renewed first when its day is over, once for all who wait
  function fresh(){
    var s=sign();if(!s||!s.key||!ended(s,60000))return Promise.resolve(s);
    return RENEW||(RENEW=token(s.key).then(function(jwt){
      RENEW=null;var n=sign();if(n&&n.key===s.key){n.jwt=jwt;ls(KEY,n);}return n;  // signed out or replaced meanwhile: that stands
    },function(e){RENEW=null;var n=sign();if(e.status===401&&n&&n.key===s.key)lapse();throw e;}));  // any other failure keeps the sign in
  }
  // a request as the viewer; a kept sign in whose JWT is refused asks for another, once
  function authed(url,o,again){return fresh().then(function(s){
    if(!s){lapse();throw new Error('Not signed in');}
    return fetch(url,Object.assign({},o,{headers:Object.assign({Authorization:s.jwt},o.headers)})).then(function(r){
      if(r.status!==401||!s.key||again)return expired(r);
      var n=sign();if(n&&n.jwt===s.jwt){n.jwt=null;ls(KEY,n);}
      return authed(url,o,true);
    });});}
  function visit(){var s=sign();if(s&&s.key&&Date.now()-s.seen>DAY){s.seen=Date.now();ls(KEY,s);}}
  function user(){var s=sign();return s&&s.user||null;}
  function card(){var c=get(CARD);put(CARD,null);return c;}  // the card the sign in left from, once
  function note(){var n=get(NOTE);put(NOTE,null);return n||'';}
  // signed in or out: the account control and the page follow (wtid-account)
  function out(n){
    forget().catch(function(){if(!user()){put(NOTE,'Signed out here, but iNaturalist did not confirm it. To be sure, remove the app in your iNaturalist account settings.');document.dispatchEvent(new Event('wtid-account'));}});
    put(COUNT,null);put(FILED,null);ls(SWEPT,0);if(n)put(NOTE,n);document.dispatchEvent(new Event('wtid-account'));
  }
  // an ID on its way when the sign in ends is kept in this tab (DRAFT {obs, taxon, remark}); its box opens with it after the next one
  function lapse(){out(get(DRAFT)?'iNaturalist signed you out. Sign in again to post your ID':'iNaturalist signed you out. Sign in again.');}
  function expired(r){if(r.status===401)lapse();return r;}
  // The one place to sign in, the header's #acct on every page that posts: Sign in, with the choice to stay signed in, or the login with
  // the IDs posted in this tab, a link to them on iNaturalist, and Sign out. Signed out, <html data-acct=out> hides what posts.
  function account(box){
    if(!box||!on)return;
    var nt='',keep=false;
    function draw(){
      var u=user(),n=get(COUNT)||0,h=document.documentElement.dataset,to=u?'in':'out',nw=u?'':note();
      // a redraw keeps the menu open and the keyboard in it; signing in or out closes it, and so does news that shows beside it
      var was=h.acct===to&&!nw&&box.firstChild&&box.firstChild.open,foc=box.contains(document.activeElement);
      nt=u?'':nw||nt;h.acct=to;box.textContent='';
      if(!u){
        var g=el('details','acctm'),gs=el('summary','acctb','Sign in'),gp=el('div','acctp'),kl=el('label'),kn=el('span',null,'Not for a shared computer. Ends after 30 days without a visit.'),kc=el('input'),b=el('button','acctgo','Sign in with iNaturalist');
        kc.type='checkbox';kc.checked=keep;kc.onchange=function(){keep=kc.checked;};kl.append(kc,' Keep me signed in on this device');
        b.type='button';b.onclick=function(){start(keep);};
        kn.id='acctkeep';kc.setAttribute('aria-describedby',kn.id);
        gp.append(kl,kn,b);g.append(gs,gp);box.append(g);
        g.open=!!was;if(foc)gs.focus();
        nt=nt||(P&&filing()&&receipts().length?'Sign in to count the batch you opened':'');
        if(nt){var s=el('span','acctn',nt);s.setAttribute('role','status');box.append(s);}
        return;
      }
      var d=el('details','acctm'),sm=el('summary','acctb'),p=el('div','acctp'),a=el('a',null,'Your IDs on iNaturalist'),o=el('button',null,'Sign out');
      sm.append(el('span','acctu',u.login));
      if(n){var k=el('span','acctk',String(n));k.title='IDs posted in this tab';sm.append(k);}
      a.href=WWW+'/identifications?user_id='+encodeURIComponent(u.login);a.target='_blank';a.rel='noopener';
      o.type='button';o.onclick=function(){out();};
      p.append(el('span',null,n===1?'1 ID posted in this tab':n+' IDs posted in this tab'),a);
      if(P){
        var f=get(FILED)||{},pa=el('a',null,'Your IDs in '+P.title),lb=el('label'),cb=el('input');
        pa.href=WWW+'/observations?project_id='+encodeURIComponent(P.id)+'&ident_user_id='+encodeURIComponent(u.login)+'&verifiable=any';pa.target='_blank';pa.rel='noopener';
        cb.type='checkbox';cb.checked=filing();cb.onchange=function(){try{localStorage.setItem(SKIP,cb.checked?'':'1');}catch(e){}};
        lb.append(cb,' Add what I identify to the project');p.append(pa,lb);
        if(f.no)p.append(el('span',null,f.no+' not added: refused on iNaturalist'));
        var sw=ls(SWEPT)||0;if(sw)p.append(el('span',null,(sw===1?'1 ID':sw+' IDs')+' from iNaturalist added to the project'));
      }
      p.append(o);d.append(sm,p);box.append(d);d.open=!!was;if(foc)sm.focus();
    }
    document.addEventListener('wtid-account',draw);document.addEventListener('wtid-posted',draw);document.addEventListener('wtid-project',draw);document.addEventListener('wtid-receipt',draw);
    document.addEventListener('click',function(e){var d=box.firstChild;if(d&&d.open&&!box.contains(e.target))d.open=false;});
    document.addEventListener('keydown',function(e){var d=box.firstChild;if(e.key==='Escape'&&d&&d.open){d.open=false;d.firstChild.focus();}});
    draw();
  }
  // A write as the viewer. iNaturalist asks for about a request a second: writes go one at a time, a second apart.
  function call(path,method,body){
    if(!sign()){lapse();return Promise.reject(new Error('Not signed in'));}
    clearTimeout(IDLE);BUSY++;
    var go=Q.then(function(){return new Promise(function(r){setTimeout(r,Math.max(0,LAST+1000-Date.now()));});}).then(function(){
      LAST=Date.now();return authed(API+path,{method:method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    }).catch(function(e){throw e instanceof TypeError?new Error('iNaturalist did not answer'):e;}).then(ok);  // offline, or its 429, which comes without CORS headers
    Q=go.catch(function(){}).then(function(){if(!--BUSY)soon();});return go;
  }
  // After an ID posts, its observation joins the project, unless the viewer turned that off (this browser). The ID never
  // waits on it or fails with it. iNaturalist refuses (a 422) when the observer keeps observations out of projects; whatever a
  // refusal says, the observation itself tells whether it is in (another identifier may have added it first).
  // Fires wtid-project {obs, on}; a withdrawn ID leaves the observation in the project.
  function filing(){try{return localStorage.getItem(SKIP)!=='1';}catch(e){return true;}}
  // The adds wait until no write has been asked for 2 s, so a run of IDs posts at full speed and its adds follow.
  // One that iNaturalist was too busy to answer goes to the back and holds them all for at least 10 s, then 20 s, up to 6 tries (5 to 10 minutes); the wait
  // is up to twice that at random, so people sharing one address do not all ask again together.
  function soon(){clearTimeout(IDLE);if(LATER.length)IDLE=setTimeout(add,Math.max(2000,HOLD-Date.now()));}
  function file(obs,u){  // u: the login that made the ID, read when it was sent: the sign-in may have ended since
    if(!P||!filing())return;
    LATER.push({obs:obs,n:0,u:u});if(!BUSY)soon();
  }
  function due(l){var u=user();return !!u&&filing()&&l.u===u.login;}  // still the one who made the ID, and still wants it in the project
  function add(){
    LATER=LATER.filter(due);var l=LATER.shift(),obs=l&&l.obs;if(!l)return;
    call('projects/'+encodeURIComponent(P.id)+'/add','POST',{observation_id:obs}).then(function(){return true;},function(e){
      if(!e.status||e.status>=500){if(++l.n<6){LATER.push(l);HOLD=Math.max(HOLD,Date.now()+(5e3<<l.n)*(1+Math.random()));if(!BUSY)soon();}}
      if(e.status!==422)throw 0;  // busy, down or signed out: unknown, so not counted
      return fetch(API+'observations?per_page=0&id='+obs+'&project_id='+encodeURIComponent(P.id)).then(ok).then(function(j){return j.total_results>0;});
    }).then(function(inp){
      var f=get(FILED)||{};f[inp?'in':'no']=(f[inp?'in':'no']||0)+1;put(FILED,f);
      document.dispatchEvent(new CustomEvent('wtid-project',{detail:{obs:obs,on:inp}}));
    },function(){});
  }
  // The IDs made on iNaturalist's own Identify page: when this page opens, on sign in and when the tab returns, each receipt's (the viewer's own, or one left signed out)
  // observations the viewer identified within a day after the send (and not yet in the project) go to the add queue, once.
  function sweep(){
    var s=sign(),n=Date.now(),rs=P&&s&&filing()?receipts().filter(function(r){return !r.u||r.u===s.user.login;}):[];
    if(!rs.length||SWEEPING||n-SWEEP<60000)return;
    var fu=FOLLOW;SWEEP=n;SWEEPING=true;clearTimeout(AGAIN);
    rs.reduce(function(q,r){return q.then(function(){
      // no-store: iNaturalist lets the browser keep an answer 5 minutes, and a kept "none yet" hides the ID made since
      return fetch('https://api.inaturalist.org/v2/observations?id='+r.ids.join(',')+'&ident_user_id='+encodeURIComponent(s.user.login)+'&not_in_project='+encodeURIComponent(P.id)+
        '&per_page=200&fields=(id:!t,identifications:(created_at:!t,current:!t,user:(login:!t)))',{cache:'no-store'}).then(ok).then(function(j){
        var hit=(j.results||[]).filter(function(o){return (o.identifications||[]).some(function(i){var d=Date.parse(i.created_at)-r.t;return i.current&&i.user.login===s.user.login&&d>0&&d<DAY;});}).map(function(o){return o.id;});
        if(!hit.length)return;
        var l=ls(RECEIPTS)||[],m=l.filter(function(x){return x.t===r.t;})[0];  // read again: another tab may have written since
        if(m)m.ids=m.ids.filter(function(i){return hit.indexOf(i)<0;});
        ls(RECEIPTS,l.filter(function(x){return x.ids.length;}));
        ls(SWEPT,(ls(SWEPT)||0)+hit.length);hit.forEach(function(i){file(i,s.user.login);});
        document.dispatchEvent(new CustomEvent('wtid-project',{detail:{swept:hit.length}}));
      });});},Promise.resolve()).catch(function(){}).then(function(){
      SWEEPING=false;  // a failed query changes nothing; the next trigger asks again
      // iNaturalist's search lags a few seconds to minutes behind an ID: one more look 2 minutes on, never a chain of them
      if(!fu&&document.visibilityState==='visible'&&receipts().some(function(r){return Date.now()-r.t<DAY;}))AGAIN=setTimeout(function(){FOLLOW=true;sweep();FOLLOW=false;},12e4);
    });
  }
  document.addEventListener('wtid-account',sweep);
  // another tab signed in or out (not a renewal): redraw here; a sign out also drops this tab's own counts
  addEventListener('storage',function(e){if(e.key!==KEY&&e.key!==null||login(e.newValue)&&login(e.oldValue)===login(e.newValue))return;if(!sign()){put(COUNT,null);put(FILED,null);}document.dispatchEvent(new Event('wtid-account'));});
  document.addEventListener('visibilitychange',function(){if(document.visibilityState==='visible'){visit();sweep();}});
  visit();sweep();
  // A closing tab sends the adds still waiting at once: keepalive lets them outlive the page. Their outcome is not counted.
  addEventListener('pagehide',function(){
    var s=sign();if(!P||!s||!s.jwt)return;
    LATER.splice(0).filter(due).forEach(function(l){
      fetch(API+'projects/'+encodeURIComponent(P.id)+'/add',{method:'POST',keepalive:true,headers:{Authorization:s.jwt,'Content-Type':'application/json'},body:JSON.stringify({observation_id:l.obs})}).catch(function(){});
    });
  });
  // every post and withdrawal fires wtid-posted {obs, taxon, on}, so each button for that ID on the page follows
  function identify(obs,taxon,remark,disagree){
    var b={observation_id:obs,taxon_id:taxon},u=user();if(remark)b.body=remark;if(disagree!=null)b.disagreement=disagree;
    return call('identifications','POST',{identification:b}).then(function(j){POSTED.set(obs+':'+taxon,j&&j.id);tell(obs,taxon,true);file(obs,u.login);return j;});
  }
  // iNaturalist's Withdraw: the ID stays on the observation, struck through, and can be restored there
  function withdraw(id){return call('identifications/'+id,'PUT',{identification:{current:false}}).then(function(j){
    POSTED.forEach(function(v,k){if(v===id){POSTED.delete(k);k=k.split(':');tell(+k[0],+k[1],false);}});return j;});}
  // Any taxon, as iNaturalist's Suggest an Identification box: empty, its computer vision suggestions for the observation
  // (the common ancestor it is pretty sure of, then the top taxa, marked visually similar or expected nearby); typed, a
  // name from /v1/taxa/autocomplete. Arrows and Enter or a click choose a taxon; as on iNaturalist, nothing posts until Suggest ID, with an optional remark, and a
  // posted ID can be withdrawn from the box. Its keys stay
  // in the box, so a page's shortcuts (j, k, a, Enter) do not fire while typing.
  function picker(obs){
    style();
    var f=el('form','idpick'),i=el('input'),ul=el('ul'),m=el('span','idpm'),wd=el('span','idpm'),lid='idpk'+(++N),t=0,hits=[],sel=-1,cv=null,q0='';
    i.type='search';i.placeholder='Species or group';i.autocomplete='off';i.spellcheck=false;
    [['role','combobox'],['aria-autocomplete','list'],['aria-expanded','false'],['aria-controls',lid],['aria-label','Suggest an identification on iNaturalist']].forEach(function(a){i.setAttribute(a[0],a[1]);});
    var hd=el('label','idh','Suggest an Identification');i.id=lid+'q';hd.htmlFor=i.id;  // iNaturalist's heading over its box
    ul.id=lid;ul.setAttribute('role','listbox');ul.hidden=true;m.setAttribute('aria-live','polite');wd.setAttribute('aria-live','polite');
    // one option: the photo, the common name over the Latin (its rank above species), why CV offers it, and View
    function row(h,k){
      var x=h.taxon||h,li=el('li'),ph=x.default_photo&&x.default_photo.square_url,im=el('span','idph'),tx=el('span','idtx'),v=el('a','idv','View'),
        rk=x.rank&&x.rank!=='species'?x.rank.charAt(0).toUpperCase()+x.rank.slice(1)+' ':'';
      li.id=lid+'-'+k;li.setAttribute('role','option');li.setAttribute('aria-selected',String(k===sel));
      if(ph){var g=el('img');g.src=ph;g.alt='';g.loading='lazy';im.append(g);}
      tx.append(el('b',null,x.preferred_common_name||x.name));var l=el('span');l.append(rk,el('i',null,x.name));tx.append(l);
      if(h.vision_score!=null){var w=[];if(h.vision_score>0)w.push('Visually similar');if(h.frequency_score>0)w.push('Expected nearby');if(w.length)tx.append(el('span','idwhy',w.join(' / ')));}
      v.href=WWW+'/taxa/'+x.id;v.target='_blank';v.rel='noopener';v.tabIndex=-1;v.onmousedown=function(e){e.stopPropagation();};
      li.append(im,tx,v);li.onmousedown=function(e){if(e.target!==v){e.preventDefault();choose(x);}};
      li.onclick=function(e){if(e.target!==v&&pick!==x)choose(x);};return li;  // a screen reader's click sends no mousedown
    }
    function show(){
      var out=[],k=0;
      hits.forEach(function(h){if(h.head)out.push(el('li','idhd',h.head));else out.push(row(h,k++));});
      out.forEach(function(li){if(li.className==='idhd')li.setAttribute('role','presentation');});
      ul.replaceChildren.apply(ul,out);ul.hidden=!out.length;i.setAttribute('aria-expanded',String(!ul.hidden));
      if(sel>=0){i.setAttribute('aria-activedescendant',lid+'-'+sel);var c=document.getElementById(lid+'-'+sel);if(c)c.scrollIntoView({block:'nearest'});}
      else i.removeAttribute('aria-activedescendant');
    }
    function picks(){return hits.filter(function(h){return !h.head;});}
    function list(l){hits=l;sel=picks().length?0:-1;show();}
    // the observation's computer vision suggestions, asked once per box
    function vision(){
      if(!sign())return;
      if(cv)return list(cv);
      m.textContent='Asking iNaturalist for suggestions…';
      authed(named(API+'computervision/score_observation/'+obs),{}).then(ok).then(function(j){
        var l=[],a=j.common_ancestor&&j.common_ancestor.taxon;
        if(a)l.push({head:'Pretty sure this is in the '+(a.rank||'taxon')+':'},a);
        if((j.results||[]).length)l.push({head:'Top suggestions:'});
        cv=l.concat((j.results||[]).slice(0,8));m.textContent='';if(!i.value.trim()&&document.activeElement===i)list(cv);
      },function(){m.textContent='';cv=[];});
    }
    i.onfocus=function(){if(!i.value.trim())vision();};
    i.oninput=function(){
      clearTimeout(t);var q=i.value.trim();m.textContent='';q0=q;
      if(!q)return vision();
      if(q.length<2){list([]);return;}
      t=setTimeout(function(){fetch(named(API+'taxa/autocomplete?is_active=true&per_page=8&q='+encodeURIComponent(q))).then(ok).then(function(j){
        if(q0!==q)return;list(j.results||[]);if(!hits.length)m.textContent='No taxon named '+q;},function(){m.textContent='iNaturalist did not answer';});},200);
    };
    i.onkeydown=function(e){
      if(e.key!=='Tab')e.stopPropagation();var d={ArrowDown:1,ArrowUp:-1}[e.key],n=picks().length;
      if(d&&n){e.preventDefault();sel=(sel+d+n)%n;show();}
      else if(e.key==='Escape'){if(!ul.hidden){e.preventDefault();list([]);}else i.blur();}
    };
    i.onblur=function(){setTimeout(function(){if(document.activeElement!==i){hits=[];sel=-1;show();}},150);};
    f.onsubmit=function(e){e.preventDefault();if(pick)post();else if(sel>=0)choose(picks()[sel].taxon||picks()[sel]);};
    // the chosen taxon: a chip in place of the search, a remark, Suggest ID and Cancel
    var back=null,pick=null,cp=el('div','idch'),rm=el('textarea'),go=el('button','idgo','Suggest ID'),no=el('button','idno','Cancel'),bar=el('div','idbar');
    var dq=el('fieldset','iddq'),now=null,busy=false,want=false,sending=false;dq.hidden=true;
    rm.rows=2;rm.placeholder='Tell us why (optional)';rm.setAttribute('aria-label','Remark');go.type='submit';no.type='button';
    cp.hidden=rm.hidden=bar.hidden=true;bar.append(go,no);
    // keys stay in the box; Esc puts the search back, and Cmd or Ctrl+Enter in the remark posts
    f.onkeydown=function(e){if(e.key!=='Tab')e.stopPropagation();if(!pick)return;if(e.key==='Escape'){e.preventDefault();reset();}else if(e.key==='Enter'&&e.target===rm&&(e.metaKey||e.ctrlKey)){e.preventDefault();post();}};
    no.onclick=function(){reset();};
    function choose(x){
      back=[hits,sel];pick=x;list([]);var c=row(x,-1);c.removeAttribute('role');c.removeAttribute('id');c.onmousedown=c.onclick=null;
      var z=el('button','idx');z.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';z.type='button';z.setAttribute('aria-label','Choose another taxon');z.onclick=reset;c.append(z);
      cp.replaceChildren(c);i.hidden=true;cp.hidden=rm.hidden=bar.hidden=false;m.textContent='';go.focus();
      ask(x);
    }
    function reset(){if(sending)return;pick=null;dq.hidden=true;cp.hidden=rm.hidden=bar.hidden=true;i.hidden=false;i.disabled=false;go.disabled=no.disabled=rm.disabled=false;rm.value='';i.focus();if(back){hits=back[0];sel=back[1];back=null;show();}}  // the list as it was
    // iNaturalist asks when the pick is coarser than the observation's taxon: unsure of the finer one, or sure it is wrong
    // a Suggest ID pressed before the answer is in waits for it, and posts only if there was nothing to ask
    function ask(x){
      dq.hidden=true;busy=true;want=false;
      (now||(now=fetch(named(API+'observations/'+obs+'?fields=taxon.id,taxon.name,taxon.preferred_common_name,taxon.ancestor_ids'),typeof AbortSignal!=='undefined'&&AbortSignal.timeout?{signal:AbortSignal.timeout(4000)}:{}).then(ok)
        .then(function(j){return (j.results[0]||{}).taxon||null;},function(){now=null;return null;}))).then(function(t){
        if(pick!==x)return;busy=false;
        if(!t||t.id===x.id||(t.ancestor_ids||[]).indexOf(x.id)<0){if(want){want=false;go.disabled=no.disabled=rm.disabled=false;post();}return;}
        if(want){want=false;go.disabled=no.disabled=rm.disabled=false;m.textContent='';}
        var n=t.preferred_common_name||t.name,me=x.preferred_common_name||x.name;
        var hid=document.documentElement.hasAttribute('data-blind')&&!document.querySelector('.card.rev[data-id="'+obs+'"]');  // names hidden: the question does not say the current one
        dq.replaceChildren(el('legend',null,'Is the evidence enough to confirm '+(hid?'the current ID':'this is '+n)+'?'));
        [['',"I don't know but I am sure this is "+me],['1',"No, but it is a member of "+me]].forEach(function(o,k){
          var l=el('label'),r=el('input');r.type='radio';r.name='dq'+lid;r.value=o[0];r.checked=!k;l.append(r,el('span',null,o[1]));dq.append(l);});
        dq.hidden=false;
      });
    }
    function post(){
      if(go.disabled)return;  // Cmd+Enter while one is on its way
      var x=pick,nm=x.preferred_common_name||x.name;go.disabled=no.disabled=rm.disabled=true;m.textContent='Posting '+nm+'…';
      if(busy){want=true;return;}
      put(DRAFT,{obs:obs,taxon:x,remark:rm.value});sending=true;identify(obs,x.id,rm.value.trim(),dq.hidden?null:!!(dq.querySelector('input:checked')||{}).value).then(function(j){
        put(DRAFT,null);sending=false;back=null;reset();i.value='';m.textContent='';wd.replaceChildren('Posted '+nm+'. ');
        var w=el('button','idno','Withdraw');w.type='button';
        w.onclick=function(){w.disabled=true;withdraw(j.id).then(function(){wd.textContent='Withdrew '+nm;i.focus();},function(e){w.disabled=false;m.textContent='Not withdrawn. '+e.message;});};
        if(j&&j.id)wd.append(w);
      },function(e){if(user())put(DRAFT,null);sending=false;go.disabled=no.disabled=rm.disabled=false;go.focus();m.textContent=user()?'Not posted: '+e.message:'Signed out. Sign in again to post';});
    }
    f.append(hd,i,cp,ul,dq,rm,bar,wd,m);
    var kept=user()&&get(DRAFT);if(kept&&kept.obs===obs){put(DRAFT,null);choose(kept.taxon);rm.value=kept.remark;}
    return f;
  }
  return {on:on,start:start,finish:finish,card:card,account:account,user:user,identify:identify,withdraw:withdraw,picker:picker,out:function(){out();}};
};
})();
