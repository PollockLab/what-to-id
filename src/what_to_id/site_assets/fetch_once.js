// fetchOnce(url): the bytes of one of the site's own data files as an ArrayBuffer, downloaded once.
// Explore's frames and the next page share a content-addressed file (name.<12 hex>.bin or a ?v= URL)
// through Cache Storage, a Web Lock per URL keeping two frames from fetching it at the same time;
// one page asking twice shares the promise. A non-ok answer rejects with Error(status).
// A file whose SHA-256 is in MIRROR (site_mirror.py) comes from there, and from the site when that fails.
var fetchOnce=(function(){
  var memo={},HASH=/^(.*)\.([0-9a-f]{12})(\.[^./]+)$/,SLOW=6000,MIRROR=/*mirror*/null;
  function get(u){return fetch(u).then(function(r){if(!r.ok)throw new Error(r.status);return r;});}
  function plain(u){return mirrored(u).then(function(b){return b||get(u).then(function(r){return bytes(u,r);});});}
  // the body, telling fetchOnce.on(url, bytes so far, all of them) as it comes, for a page that shows progress
  function bytes(u,r,tick){
    var n=0,all=+r.headers.get('content-length');
    if(!(tick||fetchOnce.on&&all)||!r.body||!window.TransformStream)return r.arrayBuffer();
    return new Response(r.body.pipeThrough(new TransformStream({transform:function(c,t){n+=c.byteLength;if(tick)tick();if(fetchOnce.on&&all)fetchOnce.on(u,n,all);t.enqueue(c);}}))).arrayBuffer();
  }
  // The mirror's bytes, checked, or null: not on it, an error, other bytes, or SLOW ms without a byte
  // (a browser without TransformStream cannot tell slow from stalled, so it keeps to the site).
  // One failure and this page asks it no more.
  function mirrored(u){
    var x=new URL(u),m=x.origin===location.origin&&x.pathname.match(HASH),c=new AbortController(),t;
    var sha=MIRROR&&m&&window.TransformStream&&window.crypto&&crypto.subtle&&MIRROR.sha.find(function(s){return s.indexOf(m[2])===0;});
    if(!sha)return Promise.resolve(null);
    function tick(){clearTimeout(t);t=setTimeout(function(){c.abort();},SLOW);}
    tick();
    return fetch(MIRROR.base+x.pathname.split('/').pop(),{signal:c.signal,credentials:'omit',referrerPolicy:'no-referrer'}).then(function(r){
      if(!r.ok)throw new Error(r.status);tick();return bytes(u,r,tick);
    }).then(function(b){clearTimeout(t);return crypto.subtle.digest('SHA-256',b).then(function(d){
      if([].map.call(new Uint8Array(d),function(v){return (v<16?'0':'')+v.toString(16);}).join('')!==sha)throw new Error('other bytes');
      return b;
    });}).catch(function(e){clearTimeout(t);MIRROR=null;console.warn('mirror: '+e.message+', using the site');return null;});
  }
  // The cache key minus its hash or ?v=: a put drops the other versions of the same file.
  function stem(u){var x=new URL(u),m=x.pathname.match(HASH);
    if(m)return x.origin+m[1]+m[3];if(x.searchParams.has('v')){x.searchParams.delete('v');return x.href;}return null;}
  function shared(u){return navigator.locks.request('fetch:'+u,function(){
    return caches.open('wtid-data').then(function(c){
      function put(r){var s=stem(u);return c.put(u,r).then(function(){return c.keys();}).then(function(ks){
        return Promise.all(ks.filter(function(k){return k.url!==u&&stem(k.url)===s;}).map(function(k){return c.delete(k);}));
      }).catch(function(){});}
      return c.match(u).then(function(hit){
        if(hit)return hit.arrayBuffer();
        return mirrored(u).then(function(b){
          if(b)return put(new Response(b)).then(function(){return b;});
          return get(u).then(function(r){return Promise.all([bytes(u,r.clone()),put(r)]).then(function(a){return a[0];});});
        });});});});}
  return function(url){
    var u=new URL(url,location.href).href;
    if(!memo[u]){
      var ok=window.caches&&navigator.locks&&new URL(u).origin===location.origin&&stem(u)!==null;
      memo[u]=(ok?shared(u).catch(function(e){if(/^\d+$/.test(e.message))throw e;return plain(u);}):plain(u))
        .catch(function(e){delete memo[u];throw e;});
    }
    return memo[u];
  };
})();
