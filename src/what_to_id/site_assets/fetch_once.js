// fetchOnce(url): the bytes of one of the site's own data files as an ArrayBuffer, downloaded once.
// Explore's frames and the next page share a content-addressed file (name.<12 hex>.bin or a ?v= URL)
// through Cache Storage, a Web Lock per URL keeping two frames from fetching it at the same time;
// one page asking twice shares the promise. A non-ok answer rejects with Error(status).
// A file whose SHA-256 is in MIRROR (site_mirror.py) comes from there, and from the site when that fails.
// A browser that holds an older version downloads the patches to this one (site_patch.py) when MIRROR lists
// them, and keeps the old version and the patches. It gets the file unzipped, which every reader takes.
var fetchOnce=(function(){
  var memo={},HASH=/^(.*)\.([0-9a-f]{12})(\.[^./]+)$/,PATCH=/([^/.]+)\.[0-9a-f]{12}\.[0-9a-f]{12}\.[0-9a-f]{64}\.bin$/,SLOW=6000,BUSY='?patching',MIRROR=/*mirror*/null,BASE=MIRROR&&MIRROR.base,turn=Promise.resolve();
  function get(u){return fetch(u).then(function(r){if(!r.ok)throw new Error(r.status);return r;});}
  function plain(u){return mirrored(u).then(function(b){return b||get(u).then(function(r){return bytes(u,r);});});}
  // the body, telling fetchOnce.on(url, bytes so far, all of them) as it comes, for a page that shows progress
  function bytes(u,r,tick){
    var n=0,all=+r.headers.get('content-length');
    if(!(tick||fetchOnce.on&&all)||!r.body||!window.TransformStream)return r.arrayBuffer();
    return new Response(r.body.pipeThrough(new TransformStream({transform:function(c,t){n+=c.byteLength;if(tick)tick();if(fetchOnce.on&&all)fetchOnce.on(u,n,all);t.enqueue(c);}}))).arrayBuffer();
  }
  // One file of the mirror; an error too when SLOW ms pass without a byte.
  function ask(name,u){
    if(!MIRROR)return Promise.reject(new Error('mirror off'));
    var c=new AbortController(),t;
    function tick(){clearTimeout(t);t=setTimeout(function(){c.abort();},SLOW);}
    tick();
    return fetch(MIRROR.base+name,{signal:c.signal,credentials:'omit',referrerPolicy:'no-referrer'}).then(function(r){
      if(!r.ok)throw new Error(r.status);tick();return bytes(u,r,tick);
    }).finally(function(){clearTimeout(t);});
  }
  // b when its SHA-256 is `sha`, else an error
  function check(b,sha){return crypto.subtle.digest('SHA-256',b).then(function(d){
    if([].map.call(new Uint8Array(d),function(v){return (v<16?'0':'')+v.toString(16);}).join('')!==sha)throw new Error('other bytes');
    return b;
  });}
  // The mirror's bytes, checked, or null: not on it, an error, other bytes, or SLOW ms without a byte
  // (a browser without TransformStream cannot tell slow from stalled, so it keeps to the site).
  // One failure and this page asks it no more.
  function mirrored(u){
    var x=new URL(u),m=x.origin===location.origin&&x.pathname.match(HASH);
    var sha=MIRROR&&m&&window.TransformStream&&window.crypto&&crypto.subtle&&MIRROR.sha.find(function(s){return s.indexOf(m[2])===0;});
    if(!sha)return Promise.resolve(null);
    return ask(x.pathname.split('/').pop(),u).then(function(b){return check(b,sha);})
      .catch(function(e){MIRROR=null;console.warn('mirror: '+e.message+', using the site');return null;});
  }
  function unzip(b){return new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();}
  // The new file from the old one and a patch, all unzipped; the layout is in site_patch.py.
  function apply(old,p){
    var h=new Uint32Array(p,0,2),k=h[0],step=new Int32Array(p,8,3*k),add=new Uint8Array(p,8+12*k),a=new Uint8Array(old),out=new Uint8Array(h[1]);
    for(var i=0,j=0,l=0,e=0,q;i<k;i++){
      q=step[i];out.set(add.subarray(l,l+q),j);l+=q;j+=q;e+=step[k+i];q=step[2*k+i];
      if(q<64)for(var s=0;s<q;s++)out[j+s]=a[e+s];else out.set(a.subarray(e,e+q),j);  // a view for every short copy is slower
      j+=q;e+=q;
    }
    return out.buffer;
  }
  // The file from the older version in the cache and its patches, or null. One file at a time: old and new are both in memory.
  // The BUSY key is there while it is put together: a page that is left takes it away, so one left behind means the page died of it, and the whole file comes instead.
  function patched(c,u){
    var mr=MIRROR,m=new URL(u).pathname.match(HASH),raw=mr&&mr.raw&&m&&mr.raw[m[2]],name=m&&m[1].split('/').pop();
    if(!raw||!window.TransformStream||!window.DecompressionStream||!window.crypto||!crypto.subtle)return Promise.resolve(null);
    return c.keys().then(function(ks){
      ks=ks.filter(function(k){return k.url!==u&&stem(k.url)===stem(u);});
      if(ks.some(function(k){return k.url.endsWith(BUSY);}))return null;
      var k=null,links=[];
      for(var j=0;j<ks.length;j++){
        var km=new URL(ks[j].url).pathname.match(HASH),h=km&&km[2],ls=[],seen={};
        while(h&&h!==m[2]&&mr.next&&mr.next[h]&&!seen[h]){seen[h]=1;var to=mr.next[h].split('.');ls.push([name+'.'+h+'.'+mr.next[h]+'.bin',to[1]]);h=to[0];}
        if(ls.length&&h===m[2]){k=ks[j];links=ls;break;}
      }
      if(!k)return null;
      return Promise.all(links.map(function(l){var n=l[0],at=mr.base+n;return c.match(at).then(function(hit){
        return hit?hit.arrayBuffer():ask(n,at).then(function(b){return check(b,l[1]);}).then(function(b){return c.put(at,new Response(b)).catch(function(){}).then(function(){return b;});});
      });})).then(function(ps){
        function free(){return c.delete(u+BUSY);}
        var job=turn.then(function(){addEventListener('pagehide',free);return c.put(u+BUSY,new Response('')).catch(function(){});}).then(function(){return c.match(k);}).then(function(r){return r.arrayBuffer();}).then(unzip).then(function(b){
          return ps.reduce(function(w,p){return w.then(function(b){return unzip(p).then(function(p){return apply(b,p);});});},Promise.resolve(b));
        }).then(function(b){return check(b,raw);}).finally(function(){removeEventListener('pagehide',free);return free();});
        turn=job.catch(function(){});
        return job;
      });
    }).catch(function(e){console.warn('patch: '+e.message+', downloading the whole file');return null;});
  }
  // The cache key minus its hash or ?v=: a put drops the other versions of the same file, and its patches.
  function stem(u){var x=new URL(u),m=x.pathname.match(HASH);
    if(m)return x.origin+m[1]+m[3];if(x.searchParams.has('v')){x.searchParams.delete('v');return x.href;}return null;}
  function shared(u){return navigator.locks.request('fetch:'+u,function(){
    return caches.open('wtid-data').then(function(c){
      function drop(){var s=stem(u);return c.keys().then(function(ks){
        return Promise.all(ks.filter(function(k){var p=k.url.match(PATCH);return k.url!==u&&(p?BASE&&k.url.indexOf(BASE)===0&&s.endsWith('/'+p[1]+'.bin'):stem(k.url)===s);}).map(function(k){return c.delete(k);}));
      });}
      function put(b){return c.put(u,new Response(b)).then(drop,function(){return drop().then(function(){return c.put(u,new Response(b));});}).catch(function(){});}
      return c.match(u).then(function(hit){
        if(hit)return hit.arrayBuffer().then(function(b){if(fetchOnce.on&&b.byteLength)fetchOnce.on(u,b.byteLength,b.byteLength);return b;});
        return patched(c,u).then(function(b){
          if(b){if(fetchOnce.on&&b.byteLength)fetchOnce.on(u,b.byteLength,b.byteLength);return b;}
          return mirrored(u).then(function(b){
            if(b)return put(b).then(function(){return b;});
            return get(u).then(function(r){return bytes(u,r);}).then(function(b){return put(b).then(function(){return b;});});
          });});});});});}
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
