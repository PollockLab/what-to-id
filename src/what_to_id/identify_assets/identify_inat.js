// Sign in with iNaturalist (OAuth with PKCE, a public client) so a card can post an identification as the viewer.
// IdentifyInat(cfg), cfg {client, redirect} from page_identify (INAT_CLIENT_ID, INAT_REDIRECT); no client, no sign in.
// The redirect page (identify.html) trades the code for an access token, the token for an API token (a JWT), and keeps
// only the JWT and the user's id and login, in sessionStorage, for this tab. Nothing here logs a token.
var IdentifyInat=(function(){
'use strict';
var WWW='https://www.inaturalist.org',API='https://api.inaturalist.org/v1/',KEY='wtid-inat',FLOW='wtid-inat-flow';
function get(k){try{return JSON.parse(sessionStorage.getItem(k));}catch(e){return null;}}
function put(k,v){try{if(v==null)sessionStorage.removeItem(k);else sessionStorage.setItem(k,JSON.stringify(v));}catch(e){}}
function b64(bytes){return btoa(String.fromCharCode.apply(null,new Uint8Array(bytes))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');}
function random(){return b64(crypto.getRandomValues(new Uint8Array(32)));}
var N=0;
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
// the picker's look, once per page; both pages' tokens, with plain fallbacks
function style(){if(document.getElementById('idpick-css'))return;var s=el('style');s.id='idpick-css';s.textContent=
  '.idpick{position:relative;display:flex;flex-wrap:wrap;align-items:center;gap:4px;margin-top:4px}'+
  '.idpick input{flex:1 1 12em;min-width:0;min-height:36px;padding:2px 12px;font:inherit;border:1px solid var(--line,#bbb);border-radius:8px;background:var(--panel,Canvas);color:inherit}'+
  '.idpick [hidden]{display:none}'+  // .idbar and .iddq set display, which would beat hidden
  '.idpick input:focus{outline:2px solid var(--accent,Highlight);outline-offset:1px}'+
  '.idpick ul{position:absolute;z-index:30;left:0;right:0;top:100%;margin:2px 0 0;padding:0;list-style:none;max-height:min(24em,60vh);overflow:auto;border:1px solid var(--line,#bbb);border-radius:8px;background:var(--panel,Canvas);box-shadow:0 8px 24px rgba(0,0,0,.2)}'+
  '.idpick li{display:flex;align-items:center;gap:10px;padding:6px 10px;cursor:pointer;line-height:1.25}'+
  '.idpick li[aria-selected=true],.idpick li:not(.idhd):hover{background:var(--chip,rgba(127,127,127,.14))}'+
  '.idpick .idhd{cursor:default;padding:6px 10px;font-size:.85em;color:var(--muted,GrayText);background:var(--bg,rgba(127,127,127,.08))}'+
  '.idph{flex:0 0 44px;height:44px;border-radius:4px;overflow:hidden;background:var(--line,#ddd)}.idph img{width:100%;height:100%;object-fit:cover;display:block}'+
  '.idtx{flex:1;min-width:0;display:flex;flex-direction:column}.idtx>*{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.idtx span{font-size:.9em;color:var(--muted,GrayText)}'+
  '.idtx .idwhy{color:var(--good,#4a8a2a);font-size:.82em}.idv{font-size:.9em;padding:4px}.idch{flex:1 1 100%;min-width:0}.idch .idtx>*{white-space:normal;overflow-wrap:anywhere}.idch li{gap:6px;padding:6px}.idch .idph{flex-basis:36px;height:36px}.idch li{list-style:none;border:1px solid var(--line,#bbb);border-radius:8px;cursor:default}.idx{border:0;background:none;color:inherit;font-size:1.3em;line-height:1;padding:4px 8px;cursor:pointer}.idpick textarea{flex:1 1 100%;font:inherit;padding:6px 10px;border:1px solid var(--line,#bbb);border-radius:8px;background:var(--panel,Canvas);color:inherit;resize:vertical}.idbar{display:flex;gap:10px;align-items:center}.idgo{font:inherit;font-weight:650;min-height:36px;padding:0 16px;border:0;border-radius:999px;background:var(--on,var(--good,#2f5d2a));color:var(--onink,#fff);cursor:pointer}.idgo:disabled{opacity:.6}.iddq{flex:1 1 100%;margin:0;padding:6px 10px;border:1px solid var(--line,#bbb);border-radius:8px;display:flex;flex-direction:column;gap:4px}.iddq label{display:flex;gap:8px;align-items:baseline}.iddq legend{padding:0 4px;font-weight:600}.idno{font:inherit;border:0;background:none;color:inherit;text-decoration:underline;cursor:pointer;padding:4px}.idpm{font-size:.9em;color:var(--muted,GrayText)}';document.head.append(s);}
function ok(r){if(!r.ok)throw new Error('iNaturalist answered '+r.status);return r.json();}
return function(cfg){
  var on=!!(cfg&&cfg.client&&window.crypto&&crypto.subtle);
  // Explore holds this page in a frame: the sign in leaves and comes back to the whole page.
  function start(){
    var verifier=random(),state=random(),top;
    try{top=window.top.location.href;}catch(e){top=location.href;}
    put(FLOW,{verifier:verifier,state:state,back:top});
    return crypto.subtle.digest('SHA-256',new TextEncoder().encode(verifier)).then(function(h){
      var q=new URLSearchParams({client_id:cfg.client,redirect_uri:cfg.redirect,response_type:'code',
        code_challenge:b64(h),code_challenge_method:'S256',state:state});
      window.top.location.href=WWW+'/oauth/authorize?'+q;
    });
  }
  // On the redirect: a code and our state in the query. Resolves true when it handled one (the page then leaves).
  function finish(){
    var q=new URLSearchParams(location.search),f=get(FLOW),code=q.get('code');
    if(!on||!code||!f||q.get('state')!==f.state)return Promise.resolve(false);
    put(FLOW,null);
    return fetch(WWW+'/oauth/token',{method:'POST',body:new URLSearchParams({client_id:cfg.client,code:code,
      redirect_uri:cfg.redirect,grant_type:'authorization_code',code_verifier:f.verifier})}).then(ok)
      .then(function(t){return fetch(WWW+'/users/api_token',{headers:{Authorization:'Bearer '+t.access_token}}).then(ok);})
      .then(function(j){return fetch(API+'users/me',{headers:{Authorization:j.api_token}}).then(ok).then(function(me){
        var u=me.results[0];put(KEY,{jwt:j.api_token,user:{id:u.id,login:u.login}});});})
      .catch(function(){put(KEY,null);})  // a failed sign in leaves the viewer signed out, on the Identify links
      .then(function(){location.replace(f.back);return true;});
  }
  function user(){var s=get(KEY);return s&&s.user||null;}
  // POST /v1/identifications as the viewer; an expired token signs them out.
  function call(path,method,body){
    var s=get(KEY);if(!s)return Promise.reject(new Error('Not signed in'));
    return fetch(API+path,{method:method,headers:{Authorization:s.jwt,'Content-Type':'application/json'},body:JSON.stringify(body)})
      .then(function(r){if(r.status===401)put(KEY,null);return ok(r);});
  }
  function identify(obs,taxon,remark,disagree){
    var b={observation_id:obs,taxon_id:taxon};if(remark)b.body=remark;if(disagree!=null)b.disagreement=disagree;return call('identifications','POST',{identification:b});
  }
  // iNaturalist's Withdraw: the ID stays on the observation, struck through, and can be restored there
  function withdraw(id){return call('identifications/'+id,'PUT',{identification:{current:false}});}
  // Any taxon, as iNaturalist's Suggest an Identification box: empty, its computer vision suggestions for the observation
  // (the common ancestor it is pretty sure of, then the top taxa, marked visually similar or expected nearby); typed, a
  // name from /v1/taxa/autocomplete. Arrows and Enter or a click choose a taxon; as on iNaturalist, nothing posts until Suggest ID, with an optional remark, and a
  // posted ID can be withdrawn from the box. done(taxon) after a post. Its keys stay
  // in the box, so a page's shortcuts (j, k, a, Enter) do not fire while typing.
  function picker(obs,done){
    style();
    var f=el('form','idpick'),i=el('input'),ul=el('ul'),m=el('span','idpm'),lid='idpk'+(++N),t=0,hits=[],sel=-1,cv=null,q0='';
    i.type='search';i.placeholder='Species name';i.autocomplete='off';i.spellcheck=false;
    [['role','combobox'],['aria-autocomplete','list'],['aria-expanded','false'],['aria-controls',lid],['aria-label','Suggest an identification on iNaturalist']].forEach(function(a){i.setAttribute(a[0],a[1]);});
    ul.id=lid;ul.setAttribute('role','listbox');ul.hidden=true;m.setAttribute('aria-live','polite');
    // one option: the photo, the common name over the Latin (its rank above species), why CV offers it, and View
    function row(h,k){
      var x=h.taxon||h,li=el('li'),ph=x.default_photo&&x.default_photo.square_url,im=el('span','idph'),tx=el('span','idtx'),v=el('a','idv','View'),
        rk=x.rank&&x.rank!=='species'?x.rank.charAt(0).toUpperCase()+x.rank.slice(1)+' ':'';
      li.id=lid+'-'+k;li.setAttribute('role','option');li.setAttribute('aria-selected',String(k===sel));
      if(ph){var g=el('img');g.src=ph;g.alt='';g.loading='lazy';im.append(g);}
      tx.append(el('b',null,x.preferred_common_name||x.name));var l=el('span');l.append(rk,el('i',null,x.name));tx.append(l);
      if(h.vision_score!=null){var w=[];if(h.vision_score>0)w.push('Visually similar');if(h.frequency_score>0)w.push('Expected nearby');if(w.length)tx.append(el('span','idwhy',w.join(' / ')));}
      v.href=WWW+'/taxa/'+x.id;v.target='_blank';v.rel='noopener';v.tabIndex=-1;v.onmousedown=function(e){e.stopPropagation();};
      li.append(im,tx,v);li.onmousedown=function(e){if(e.target!==v){e.preventDefault();choose(x);}};return li;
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
      var s=get(KEY);if(!s)return;
      if(cv)return list(cv);
      m.textContent='Asking iNaturalist for suggestions…';
      fetch(API+'computervision/score_observation/'+obs,{headers:{Authorization:s.jwt}}).then(ok).then(function(j){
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
      t=setTimeout(function(){fetch(API+'taxa/autocomplete?is_active=true&per_page=8&q='+encodeURIComponent(q)).then(ok).then(function(j){
        if(q0!==q)return;list(j.results||[]);if(!hits.length)m.textContent='No taxon named '+q;},function(){m.textContent='iNaturalist did not answer';});},200);
    };
    i.onkeydown=function(e){
      e.stopPropagation();var d={ArrowDown:1,ArrowUp:-1}[e.key],n=picks().length;
      if(d&&n){e.preventDefault();sel=(sel+d+n)%n;show();}
      else if(e.key==='Escape'){if(!ul.hidden){e.preventDefault();list([]);}else i.blur();}
    };
    i.onblur=function(){setTimeout(function(){if(document.activeElement!==i){hits=[];sel=-1;show();}},150);};
    f.onsubmit=function(e){e.preventDefault();if(pick)post();else if(sel>=0)choose(picks()[sel].taxon||picks()[sel]);};
    // the chosen taxon: a chip in place of the search, a remark, Suggest ID and Cancel
    var back=null,pick=null,cp=el('div','idch'),rm=el('textarea'),go=el('button','idgo','Suggest ID'),no=el('button','idno','Cancel'),bar=el('div','idbar');
    var dq=el('fieldset','iddq'),now=null;dq.hidden=true;
    rm.rows=2;rm.placeholder='Tell us why (optional)';rm.setAttribute('aria-label','Remark');go.type='submit';no.type='button';
    cp.hidden=rm.hidden=bar.hidden=true;bar.append(go,no);
    // keys stay in the box; Esc puts the search back, and Cmd or Ctrl+Enter in the remark posts
    f.onkeydown=function(e){e.stopPropagation();if(!pick)return;if(e.key==='Escape'){e.preventDefault();reset();}else if(e.key==='Enter'&&e.target===rm&&(e.metaKey||e.ctrlKey)){e.preventDefault();post();}};
    no.onclick=function(){reset();};
    function choose(x){
      back=[hits,sel];pick=x;list([]);var c=row(x,-1);c.removeAttribute('role');c.removeAttribute('id');c.onmousedown=null;
      var z=el('button','idx','×');z.type='button';z.setAttribute('aria-label','Choose another taxon');z.onclick=reset;c.append(z);
      cp.replaceChildren(c);i.hidden=true;cp.hidden=rm.hidden=bar.hidden=false;m.textContent='';go.focus();
      ask(x);
    }
    function reset(){pick=null;dq.hidden=true;cp.hidden=rm.hidden=bar.hidden=true;i.hidden=false;i.disabled=false;go.disabled=false;rm.value='';i.focus();if(back){hits=back[0];sel=back[1];back=null;show();}}  // the list as it was
    // iNaturalist asks when the pick is coarser than the observation's taxon: unsure of the finer one, or sure it is wrong
    function ask(x){
      dq.hidden=true;
      (now||(now=fetch(API+'observations/'+obs+'?fields=taxon.id,taxon.name,taxon.preferred_common_name,taxon.ancestor_ids').then(ok)
        .then(function(j){return (j.results[0]||{}).taxon||null;},function(){now=null;return null;}))).then(function(t){
        if(pick!==x||!t||t.id===x.id||(t.ancestor_ids||[]).indexOf(x.id)<0)return;
        var n=t.preferred_common_name||t.name,me=x.preferred_common_name||x.name;
        dq.replaceChildren(el('legend',null,'Is the evidence enough to confirm this is '+n+'?'));
        [['',"I don't know but I am sure this is "+me],['1',"No, but it is a member of "+me]].forEach(function(o,k){
          var l=el('label'),r=el('input');r.type='radio';r.name='dq'+lid;r.value=o[0];r.checked=!k;l.append(r,el('span',null,o[1]));dq.append(l);});
        dq.hidden=false;
      });
    }
    function post(){
      var x=pick,nm=x.preferred_common_name||x.name;go.disabled=true;m.textContent='Posting '+nm+'…';
      identify(obs,x.id,rm.value.trim(),dq.hidden?null:!!(dq.querySelector('input:checked')||{}).value).then(function(j){
        reset();i.value='';m.replaceChildren('Posted '+nm+'. ');
        var w=el('button','idno','Withdraw');w.type='button';
        w.onclick=function(){w.disabled=true;withdraw(j.id).then(function(){m.textContent='Withdrew '+nm;},function(e){w.disabled=false;m.append(' Not withdrawn: '+e.message);});};
        if(j&&j.id)m.append(w);if(done)done(x);
      },function(e){go.disabled=false;m.textContent=user()?'Not posted: '+e.message:'Signed out. Sign in again to post';});
    }
    f.append(i,cp,ul,dq,rm,bar,m);return f;
  }
  return {on:on,start:start,finish:finish,user:user,identify:identify,withdraw:withdraw,picker:picker,out:function(){put(KEY,null);}};
};
})();
