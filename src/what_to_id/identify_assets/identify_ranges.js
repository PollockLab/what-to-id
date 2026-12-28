// Range maps on the Identify cards (pool-levels-range.bin, format in pool_levels.py). Beside Identify a chip gives the
// verdict in a few words and opens one shared popover: BC grid cells, label-only / look-alike-only / both, the record.
// Over the level, the far-outside control (All / Hide / Only) in #rout; Clear matches start with records far outside left out.
// Level 3 (narrowing) has no species label, so its control asks instead whether the record sits in the suggested species' range,
// and starts with the records that do.
// IdentifyRanges(buf,ctx), ctx {P, name(i) the label, look(i) the look-alike or null, code(i) its index (-1 for none), ver() what the look-alikes (or the ahead-read fit bits) are read from (null until they load), fit(i) optional: 1 or 0 for level 3's fits() before the look-alikes load, else null, redraw(), sdm the ECCC habitat
// models (META.sdm, sdm_manifest.py; P.tax then indexes sdm.taxa) or none}. While P.wait (identify_listed.js) no record has its place: maps show no point and P.place() draws them again. The map's record card takes only the chip and
// its popover (chip(i,lv)); it has no #rout, so no segmented control.
var IdentifyRanges=(function(){
'use strict';
var LOC=typeof I18N==='undefined'?'en':I18N.loc;  // the map page shares this file without the translator
// OUT_KM: a res-4 cell is ~22 km across, so under 50 km is cell-edge noise, not a range outlier.
var OUT_KM=50,NONE=255,KX=Math.cos(54*Math.PI/180),NEITHER='Outside both ranges: maybe neither.',
  REFS=[['Vancouver',-123120,49280],['Prince George',-122750,53920]],
  SDM_TILE='https://tiler2.biodiversite-quebec.ca/cog/tiles/WebMercatorQuad/',SDM_Z=8,SDM='Habitat model (ECCC 1 km): ';
function $(id){return document.getElementById(id);}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function svg(tag,attrs){var e=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(var k in attrs)e.setAttribute(k,attrs[k]);return e;}
function pin(){
  var s=svg('svg',{viewBox:'0 0 16 16',width:12,height:12,'aria-hidden':'true'});
  s.appendChild(svg('path',{d:'M8 15s5-4.5 5-8.2A5 5 0 0 0 3 6.8C3 10.5 8 15 8 15z',fill:'none',
    stroke:'currentColor','stroke-width':1.6,'stroke-linejoin':'round'}));
  s.appendChild(svg('circle',{cx:8,cy:6.8,r:1.8,fill:'currentColor'}));return s;
}
function inside(g,x,y){
  for(var k=0,n=g.length,r=false,j=n-2;k<n;j=k,k+=2)
    if((g[k+1]>y)!==(g[j+1]>y)&&x<(g[j]-g[k])*(y-g[k+1])/(g[j+1]-g[k+1])+g[k])r=!r;
  return r;
}
return function(buf,ctx){
  var P=ctx.P,n=P.n,dv=new DataView(buf),size=dv.getUint32(0,true);
  if(buf.byteLength!==4+size+2*n)throw new Error('the range file holds '+buf.byteLength+' bytes, expected '+(4+size+2*n));
  var D=JSON.parse(new TextDecoder().decode(new Uint8Array(buf,4,size))),OKM=new Uint8Array(buf,4+size,n),NOTE=new Uint8Array(buf,4+size+n,n),
    RI=new Map(D.names.map(function(x,k){return [x,k];})),memo=[],CB=[],BOX=null,OUTL=null,FAR=null,BIN=null,CELL=null,
    S={lv:0,o:0},Q={i:-1,lv:0,only:null,other:null,cmp:null,zoom:false,chip:null,pin:false,t:0},pop=null,HAB=new Map(),TILE=new Map(),AB=null,M=null,MK='',MV=null;  // S.o: 0 all, 1 only far outside, -1 hide far outside
  // a name's bitset over the grid cells, null when its range is unknown
  function bits(name){
    var k=name==null?undefined:RI.get(name);
    if(k===undefined)return null;
    if(memo[k])return memo[k];
    var b=atob(D.rng[k]),a=new Uint8Array(b.length);
    for(var j=0;j<b.length;j++)a[j]=b.charCodeAt(j);
    return(memo[k]=a);
  }
  function has(a,c){return c>=0&&(a[c>>3]>>(c&7))&1;}
  // okm_code back to km, already rounded as the page shows it: a coarser step farther out
  function km(i){var c=OKM[i];return c<50?c:c<=95?50+(c-50)*10:c<=105?500+(c-95)*50:1000+(c-105)*100;}
  function kmText(i){return km(i).toLocaleString(LOC);}
  function far(i){return OKM[i]!==NONE&&OKM[i]>=OUT_KM;}
  // the suggested species' range holds the record's cell; an unknown range does not, as the suggestion is unchecked; ctx.fit(i), when not null, is that answer read ahead of the look-alikes (pool-levels-fit.bin)
  function fits(i){var f=ctx.fit&&ctx.fit(i),v,a;if(f!=null)return f===1;v=ctx.code(i);a=v<0?null:CB[v]!==undefined?CB[v]:(CB[v]=bits(ctx.look(i)));return !!a&&!!has(a,cellOf(i));}  // CB: the bitset by look-alike code
  // outside: far from the label's range, or for level 3 not in the suggestion's
  function out(i,lv){return lv===3?!fits(i):far(i);}
  // Clear matches are for confirming in bulk and level 3 for adding a species, so both start with the doubtful left out
  function def(lv){return lv===1||lv===3?-1:0;}
  // the toggle of each level 1..5 as one string; verdicts per record (M: 0 not asked, 1 left out, 2 kept) stand while it and the look-alikes are the same
  function modes(){return [0,1,2,3,4,5].map(function(lv){return lv===S.lv?S.o:def(lv);}).join();}
  function pass(i,lv){
    var m=M[i],o,r;
    if(m)return m>1;
    o=lv===S.lv?S.o:def(lv);r=!o||(o>0)===out(i,lv);M[i]=r?2:1;
    return r;
  }
  function two(i,lv){var l=(lv===2||lv===5)&&ctx.look(i);return l&&bits(l)?l:null;}
  function box(){
    if(BOX)return BOX;
    var x0=1e9,x1=-1e9,y0=1e9,y1=-1e9;
    D.grid.forEach(function(g){for(var k=0;k<g.length;k+=2){x0=Math.min(x0,g[k]);x1=Math.max(x1,g[k]);
      y0=Math.min(y0,g[k+1]);y1=Math.max(y1,g[k+1]);}});
    return(BOX={x0:x0,y0:y0,w:(x1-x0)*KX,h:y1-y0});
  }
  // The BC outline: grid edges no other cell shares (vertices are rounded, so shared ones match).
  function outline(){
    if(OUTL)return OUTL;
    var c={},e=[];
    D.grid.forEach(function(g){for(var k=0,m=g.length;k<m;k+=2){var j=(k+2)%m,
      a=g[k]+','+g[k+1],b=g[j]+','+g[j+1],key=a<b?a+'|'+b:b+'|'+a;
      c[key]=c[key]?c[key]+1:1;if(c[key]===1)e.push([key,g[k],g[k+1],g[j],g[j+1]]);}});
    return(OUTL=e.filter(function(x){return c[x[0]]===1;}));
  }
  function cellAt(i){
    var x=P.lonlat[2*i]*1000,y=P.lonlat[2*i+1]*1000;
    for(var c=0;c<D.grid.length;c++)if(inside(D.grid[c],x,y))return c;
    return -1;
  }
  // cellAt for every record of a level: grid cells binned by 0.1 degree, so a point tests only the few cells near it
  function cellOf(i){
    if(P.wait)return -1;
    if(!BIN){
      BIN=new Map();CELL=new Int16Array(n).fill(-2);
      D.grid.forEach(function(g,c){
        var x0=1e9,x1=-1e9,y0=1e9,y1=-1e9;
        for(var k=0;k<g.length;k+=2){x0=Math.min(x0,g[k]);x1=Math.max(x1,g[k]);y0=Math.min(y0,g[k+1]);y1=Math.max(y1,g[k+1]);}
        for(var bx=Math.floor(x0/100);bx<=Math.floor(x1/100);bx++)for(var by=Math.floor(y0/100);by<=Math.floor(y1/100);by++){
          var key=bx*4096+by;if(!BIN.has(key))BIN.set(key,[]);BIN.get(key).push(c);}});
    }
    if(CELL[i]!==-2)return CELL[i];
    var x=P.lonlat[2*i]*1000,y=P.lonlat[2*i+1]*1000,cs=BIN.get(Math.floor(x/100)*4096+Math.floor(y/100))||[];
    CELL[i]=-1;
    for(var k=0;k<cs.length;k++)if(inside(D.grid[cs[k]],x,y)){CELL[i]=cs[k];break;}
    return CELL[i];
  }
  // What the map says about the record's point, as words (caption and aria-label).
  function mapText(i,lv){
    var a=ctx.name(i),b=two(i,lv),t=!!b;
    if(OKM[i]===NONE||P.wait)return{aria:'Range map of '+a+(t?' and '+b:'')+' in __REGION_LONG__',cap:''};
    var la=OKM[i]===0,lb=t&&has(bits(b),cellAt(i)),f=far(i),cap=[];
    if(f)cap.push('About '+kmText(i)+" km outside the label's usual range.");
    else if(t&&!la&&!lb)cap.push(NEITHER);
    else if(!la)cap.push("Outside the label's usual range.");
    if(f&&t&&lb)cap.push("Inside the look-alike's.");
    if(f&&t&&!lb)cap.push(NEITHER);
    return{aria:'Range map: this record is '+(la?'inside':'outside')+' the range of '+a+
      (t?', '+(lb?'inside':'outside')+' the range of '+b:'')+(cap.length?'. '+cap.join(' '):''),cap:cap.join(' ')};
  }
  // Cell count and approximate distance (km) from the record's point to any species' range.
  function rangeStats(i,name){
    var a=bits(name);if(!a)return null;
    var cells=0,c,best=1e9,px=P.lonlat[2*i]*1000,py=P.lonlat[2*i+1]*1000,inCell=!P.wait&&has(a,cellOf(i));
    for(c=0;c<D.grid.length;c++){
      if(!has(a,c))continue;
      cells++;
      if(!inCell&&!P.wait){
        var g=D.grid[c];
        for(var q=0;q<g.length;q+=2){var d=Math.hypot((g[q]-px)*KX,g[q+1]-py);if(d<best)best=d;}
      }
    }
    var dist=inCell||P.wait||best===1e9?0:Math.round(best*0.11132);
    if(dist>=50)dist=Math.round(dist/10)*10;
    return {cells:cells,inside:inCell,km:dist};
  }
  // only: one species' range alone (or with `other` overlaid in --rlook/--rboth); zoom: crop near the record
  function drawMap(cv,i,lv,only,other,zoom){
    var r=cv.getBoundingClientRect(),dpr=window.devicePixelRatio||1,B=box(),b=only?(other||null):two(i,lv);
    if(!r.width)return;
    cv.width=Math.round(r.width*dpr);cv.height=Math.round(r.height*dpr);
    var g=cv.getContext('2d'),st=getComputedStyle(cv),pad=2*dpr,big=r.width>=180;
    var vx0=B.x0,vy0=B.y0,vw=B.w,vh=B.h;
    var px0=P.lonlat[2*i]*1000,py0=P.lonlat[2*i+1]*1000;
    if(zoom&&!P.wait){
      vh=Math.min(B.h/2.5,Math.max(B.h/7,3500));
      vw=vh*(B.w/B.h);
      var spanX=vw/KX,maxX=B.x0+B.w/KX-spanX,maxY=B.y0+B.h-vh;
      vx0=Math.max(B.x0,Math.min(maxX,px0-spanX/2));
      vy0=Math.max(B.y0,Math.min(maxY,py0-vh/2));
    }
    var k=(cv.width-2*pad)/vw;
    function X(v){return pad+(v-vx0)*KX*k;}
    function Y(v){return cv.height-pad-(v-vy0)*k;}
    function col(c){return st.getPropertyValue(c);}
    var A=bits(only||ctx.name(i)),L=b?bits(b):A;
    g.clearRect(0,0,cv.width,cv.height);
    g.lineWidth=dpr*.5;g.lineJoin='round';
    D.grid.forEach(function(p,c){
      var a=has(A,c),l=has(L,c);
      g.fillStyle=g.strokeStyle=col(a?(b&&l?'--rboth':'--rlab'):l?'--rlook':'--line');
      g.beginPath();
      for(var q=0;q<p.length;q+=2)g[q?'lineTo':'moveTo'](X(p[q]),Y(p[q+1]));
      g.closePath();g.fill();g.stroke();});
    g.strokeStyle=col('--muted');g.lineWidth=dpr;g.beginPath();
    outline().forEach(function(e){g.moveTo(X(e[1]),Y(e[2]));g.lineTo(X(e[3]),Y(e[4]));});g.stroke();
    var px=X(px0),py=Y(py0);
    g.font=10*dpr+'px system-ui,sans-serif';g.textBaseline='middle';
    if(big)REFS.forEach(function(x){
      var rx=X(x[1]),ry=Y(x[2]);
      if(rx<10*dpr||rx>cv.width-50*dpr||ry<10*dpr||ry>cv.height-22*dpr)return;
      g.beginPath();g.arc(rx,ry,2.2*dpr,0,7);g.fillStyle=col('--panel');g.fill();
      g.beginPath();g.arc(rx,ry,1.5*dpr,0,7);g.fillStyle=col('--ink');g.fill();
      if(Math.hypot(rx-px,ry-py)>15*dpr){
        g.save();g.lineJoin='round';g.lineWidth=2.6*dpr;g.strokeStyle=col('--panel');g.strokeText(x[0],rx+4*dpr,ry);
        g.fillStyle=col('--ink');g.fillText(x[0],rx+4*dpr,ry);g.restore();
      }});
    if(!P.wait){
      var u=big?1:.8;
      if(zoom){g.beginPath();g.arc(px,py,9*dpr,0,7);g.strokeStyle='rgba(17,17,17,.35)';g.lineWidth=1.5*dpr;g.stroke();}
      g.beginPath();g.arc(px,py,5*u*dpr,0,7);g.fillStyle='#fff';g.fill();
      g.beginPath();g.arc(px,py,3.2*u*dpr,0,7);g.fillStyle='#111';g.fill();
    }
    if(big){
      var kmPerPx=(vh/1000*111.32)/(cv.height-2*pad),steps=[10,20,50,100,200,500,1000,2000],kmW=100;
      for(var s=0;s<steps.length;s++){var pxW=steps[s]/kmPerPx;if(pxW>=34*dpr&&pxW<=96*dpr){kmW=steps[s];break;}}
      var bw=kmW/kmPerPx,bx=8*dpr,by=cv.height-10*dpr,lbl=kmW.toLocaleString(LOC)+' km';
      g.font=9.5*dpr+'px system-ui,sans-serif';
      var tw=Math.max(bw,g.measureText(lbl).width)+10*dpr,bh=18*dpr;
      g.save();g.globalAlpha=.86;g.fillStyle=col('--panel');
      g.fillRect(bx-4*dpr,by-bh+4*dpr,tw,bh);g.restore();
      g.strokeStyle=col('--ink');g.lineWidth=1.4*dpr;g.beginPath();
      g.moveTo(bx,by-3*dpr);g.lineTo(bx,by);g.lineTo(bx+bw,by);g.lineTo(bx+bw,by-3*dpr);g.stroke();
      g.fillStyle=col('--ink');g.textBaseline='bottom';g.fillText(lbl,bx,by-3.5*dpr);
    }
  }
  // level 3's range words: whether the suggestion's range holds the record
  function says(i){return !bits(ctx.look(i))?'No range map for the suggestion':fits(i)?"Range: fits the suggestion":"Range: outside the suggestion's";}
  // The chip on a card: the verdict in a few words.
  function verdict(i,lv){
    if((lv===2||lv===5)&&NOTE[i]!==NONE){var t=D.notes[NOTE[i]].replace('Range: ','');
      return t.charAt(0).toUpperCase()+t.slice(1).replace('both ranges','both ranges: maybe neither');}
    if(far(i))return 'About '+kmText(i)+' km outside';
    return OKM[i]===NONE?'Range map':OKM[i]===0?'In range':'Just outside range';
  }
  function popEl(){
    if(pop)return pop;
    pop=el('div','rpop');pop.id='rpop';pop.setAttribute('role','dialog');pop.hidden=true;
    pop.setAttribute('aria-label','Range map');pop.tabIndex=-1;
    var top=el('div','rtop'),acts=el('div','rtop-acts'),
      zb=el('button','rzbtn'),cb=el('button','rcmp'),x=el('button','rx');
    zb.type='button';zb.setAttribute('aria-pressed','false');zb.textContent='Zoom near record';
    cb.type='button';cb.setAttribute('aria-pressed','false');cb.hidden=true;
    x.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';x.type='button';x.setAttribute('aria-label','Close range map');
    x.onclick=function(){closePop(true);};
    function toggleZoom(){
      if(P.wait||!pop||pop.hidden)return;
      Q.zoom=!Q.zoom;Q.pin=true;
      syncZoom();
      drawMap(pop._cv,Q.i,Q.lv,Q.only,Q.other,Q.zoom);
    }
    zb.onclick=toggleZoom;
    cb.onclick=function(){
      if(!Q.cmp||!pop||pop.hidden)return;
      Q.other=Q.other?null:Q.cmp;Q.pin=true;
      cb.setAttribute('aria-pressed',String(!!Q.other));
      renderInspectLegend();
      drawMap(pop._cv,Q.i,Q.lv,Q.only,Q.other,Q.zoom);
      placePop();
    };
    var cv=el('canvas'),lg=el('ul','rleg'),cap=el('p','rcap'),sdm=el('p','rsdm');
    cv.onclick=toggleZoom;
    var lk=el('a','rsdml');lk.target='_blank';lk.rel='noopener';lk.hidden=true;
    lk.append(document.createTextNode('Explore habitat map on openbiodiversity.ca'));
    lk.insertAdjacentHTML('beforeend','<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17L17 7M9 7h8v8"/></svg>');
    lk.onclick=function(e){var d=lk._sdm;if(d&&window.WtidParent&&WtidParent.openSdm&&WtidParent.openSdm(d.s,d.lat,d.lon,d.view))e.preventDefault();};
    acts.append(zb,cb);top.append(acts,x);
    pop.append(top,cv,lg,cap,sdm,lk);
    pop._zb=zb;pop._cb=cb;pop._cv=cv;pop._lg=lg;pop._cap=cap;pop._sdm=sdm;pop._lk=lk;
    pop.onmouseenter=function(){clearTimeout(Q.t);};
    pop.onmouseleave=leave;
    document.body.appendChild(pop);return pop;
  }
  function syncZoom(){
    if(!pop)return;
    var ok=!P.wait;
    pop._zb.hidden=!ok;
    pop._zb.setAttribute('aria-pressed',String(!!Q.zoom));
    pop._zb.textContent=Q.zoom?'Full map':'Zoom near record';
    pop._cv.classList.toggle('canz',ok);
    pop._cv.classList.toggle('zoomed',ok&&!!Q.zoom);
  }
  function renderInspectLegend(){
    var lg=pop._lg,a=Q.only,b=Q.other;
    lg.textContent='';
    (b?[['lab',a,1],['look',b,1],['both','both']]:[['lab',a,1]]).concat([[null,'this record']]).forEach(function(x){
      var li=el('li');li.appendChild(x[0]?el('span','sw '+x[0]):el('span','sw dot'));
      li.appendChild(x[2]?el('i',null,x[1]):document.createTextNode(x[1]));lg.appendChild(li);});
  }
  // The habitat model at the record's point (0-100 %, plus optional 4-model agreement 0..4), read from a z=8 .npy tile
  // because tiler2's /cog/point omits CORS headers while its tiles return Access-Control-Allow-Origin: *.
  var NPY={
    '|u1':[1,function(d,o){return d.getUint8(o);}],'|i1':[1,function(d,o){return d.getInt8(o);}],
    '<u2':[2,function(d,o){return d.getUint16(o,true);}],'<i2':[2,function(d,o){return d.getInt16(o,true);}],
    '<u4':[4,function(d,o){return d.getUint32(o,true);}],'<i4':[4,function(d,o){return d.getInt32(o,true);}],
    '<f4':[4,function(d,o){return d.getFloat32(o,true);}],'<f8':[8,function(d,o){return d.getFloat64(o,true);}]
  };
  function parseNpy(buf){
    if(!buf||buf.byteLength<12)return null;
    var d=new DataView(buf);
    if(d.getUint8(0)!==147||d.getUint8(1)!==78)return null;
    var maj=d.getUint8(6),hlen=maj===1?d.getUint16(8,true):d.getUint32(8,true),start=maj===1?10:12;
    if(start+hlen>buf.byteLength)return null;
    var hdr=new TextDecoder().decode(new Uint8Array(buf,start,hlen)),
      dm=/'descr':\s*'([^']+)'/.exec(hdr),sm=/'shape':\s*\((\d+),\s*(\d+),\s*(\d+)\)/.exec(hdr),
      tp=dm&&NPY[dm[1]];
    if(!tp||!sm)return null;
    return {d:d,o:start+hlen,size:tp[0],get:tp[1],bands:+sm[1],h:+sm[2],w:+sm[3]};
  }
  function sampleNpy(t,fx,fy,x,y,max){
    if(!t||!t.h||!t.w)return null;
    var px=Math.min(t.w-1,Math.max(0,Math.floor((fx-x)*t.w))),
      py=Math.min(t.h-1,Math.max(0,Math.floor((fy-y)*t.h))),idx=py*t.w+px;
    if(t.bands>=2&&!t.get(t.d,t.o+((t.bands-1)*t.h*t.w+idx)*t.size))return null;
    var v=t.get(t.d,t.o+idx*t.size);
    return typeof v==='number'&&isFinite(v)&&v>=0&&v<=max?v:null;
  }
  function tileVal(cogUrl,lon,lat,signal,max){
    var n=1<<SDM_Z,fx=(lon+180)/360*n,
      fy=(1-Math.log(Math.tan(Math.PI/4+lat*Math.PI/360))/Math.PI)/2*n,
      x=Math.floor(fx),y=Math.floor(fy),tk=cogUrl+' '+SDM_Z+'/'+x+'/'+y;
    if(TILE.has(tk))return Promise.resolve(sampleNpy(TILE.get(tk),fx,fy,x,y,max));
    var url=SDM_TILE+SDM_Z+'/'+x+'/'+y+'.npy?url='+encodeURIComponent(cogUrl)+'&bidx=1';
    var ask=function(u){return fetch(u,{signal:signal}).then(function(r){
      if(r.status===404)return null;
      if(!r.ok)throw new Error('http '+r.status);
      return r.arrayBuffer().then(parseNpy);});};
    return ask(url).catch(function(e){if(signal.aborted)throw e;
      return ask(url+'&cb='+Date.now().toString(36)+Math.random().toString(36).slice(2,6));})
      .then(function(t){
        if(TILE.size>=64)TILE.delete(TILE.keys().next().value);
        TILE.set(tk,t);
        return sampleNpy(t,fx,fy,x,y,max);})
      .catch(function(){return null;});
  }
  function setSdmLink(lk,s,lat,lon,disagree){
    if(!lk)return;
    var view=disagree?'uncertainty':null;
    lk._sdm={s:s,lat:lat,lon:lon,view:view};
    lk.href=window.WtidParent?WtidParent.sdmUrl(s,lat,lon,view):
      'https://openbiodiversity.ca/#sdm-explorer?sp='+encodeURIComponent(s)+
      (view?'&view='+view:'')+'&at=7/'+lat.toFixed(3)+'/'+lon.toFixed(3)+
      '&pt='+lat.toFixed(3)+','+lon.toFixed(3);
    lk.firstChild.nodeValue=disagree?'Model disagreement on openbiodiversity.ca':
      'Explore habitat map on openbiodiversity.ca';
  }
  function habText(i,v,ag){
    if(v==null)return SDM+'no value here';
    // shortcut: the 50 and 20 % cut-offs sit in the trough of the live distribution (2026-11-06, 480 far-outside
    // modelled records: 348 at 50 % and up, 62 under 20 %), not yet set against expert-checked records
    var t=SDM+Math.round(v)+' % suitable here',fl=P.flags||P.fl,intro=fl&&(fl[i]&1);
    if(far(i)){
      if(v>=50)t+=intro?'. Habitat suits it and the species is introduced: the range map may lag its spread':
        '. Habitat suits it: possibly a range extension, worth an expert look';
      else if(v<20)t+='. Habitat does not suit it either: check the ID or the location';
    }
    if(ag!=null){
      t+=' · '+ag+' of 4 models agree'+(ag>=1&&ag<=3?' (models disagree here: an expert ID helps test the model)':'');
    }
    return t;
  }
  function habitat(h,i,taxRow){
    var m=ctx.sdm,rowIdx=taxRow!=null?taxRow:P.tax[i],s=m&&rowIdx!=null&&m.taxa[rowIdx],cog=s&&m.cog.replace(/\{slug\}/g,s),
      unc=s&&m.unc&&m.unc.replace(/\{slug\}/g,s),k=cog+' '+(unc||'')+' '+i,lk=pop._lk;
    if(AB){AB.abort();AB=null;}
    h.hidden=!s||P.wait;
    if(lk)lk.hidden=h.hidden;
    if(h.hidden)return;
    var lat=P.lonlat[2*i+1],lon=P.lonlat[2*i];
    if(HAB.has(k)){
      var c=HAB.get(k);
      h.textContent=habText(i,c.v,c.ag);
      setSdmLink(lk,s,lat,lon,c.ag!=null&&c.ag>=1&&c.ag<=3);
      return;
    }
    setSdmLink(lk,s,lat,lon,false);
    h.textContent=SDM+'checking…';
    var ab=AB=new AbortController();
    var pSuit=tileVal(cog,lon,lat,ab.signal,100),
      pUnc=unc?tileVal(unc,lon,lat,ab.signal,100):Promise.resolve(null);
    Promise.all([pSuit,pUnc]).then(function(res){
      if(AB!==ab)return;AB=null;
      var v=res[0],ag=res[1]==null?null:Math.round(res[1]/25);
      HAB.set(k,{v:v,ag:ag});
      h.textContent=habText(i,v,ag);
      setSdmLink(lk,s,lat,lon,ag!=null&&ag>=1&&ag<=3);
      placePop();
    });
  }
  function placePop(){
    if(!pop||pop.hidden||!Q.chip)return;
    if(innerWidth>=600||matchMedia('(hover:hover)').matches){
      var r=Q.chip.getBoundingClientRect(),w=pop.offsetWidth,h=pop.offsetHeight;
      var left=r.left+w+8<=innerWidth?r.left:r.right-w>=8?r.right-w:Math.max(8,innerWidth-w-8);
      pop.style.left=Math.max(8,left)+'px';
      var top=r.bottom+h+12<=innerHeight?r.bottom+6:r.top-h-6>=8?r.top-h-6:Math.max(8,innerHeight-h-8);
      pop.style.top=top+'px';
    }else{pop.style.left=pop.style.top='';}
  }
  function openPop(chip,i,lv,pinned,kb){
    clearTimeout(Q.t);
    document.dispatchEvent(new CustomEvent('wtid-pop-open',{detail:'rpop'}));
    if(Q.chip&&Q.chip!==chip)Q.chip.setAttribute('aria-expanded','false');
    var p=popEl(),cv=p._cv,lg=p._lg,t=mapText(i,lv),b=two(i,lv),a=ctx.name(i);
    Q={i:i,lv:lv,only:null,other:null,cmp:null,zoom:false,chip:chip,pin:pinned,t:0};
    if(P.wait)P.place().then(function(){if(Q.chip===chip&&!p.hidden)openPop(chip,i,lv,Q.pin);},function(){});
    chip.setAttribute('aria-expanded','true');
    p._cb.hidden=true;syncZoom();
    cv.setAttribute('role','img');cv.setAttribute('aria-label',t.aria);
    cv.style.aspectRatio=box().w+'/'+box().h;
    lg.textContent='';
    (b?[['lab',a,1],['look',b,1],['both','both']]:[['lab',a,1]]).concat([[null,'this record']]).forEach(function(x){
      var li=el('li');li.appendChild(x[0]?el('span','sw '+x[0]):el('span','sw dot'));
      li.appendChild(x[2]?el('i',null,x[1]):document.createTextNode(x[1]));lg.appendChild(li);});
    p._cap.textContent=t.cap;p._cap.hidden=!t.cap;habitat(p._sdm,i);
    p.hidden=false;
    placePop();
    drawMap(cv,i,lv);
    placePop();
    if(kb)p.focus();
  }
  // Enlarged range map popover for a candidate species in Compare (reuses #rpop, with zoom and optional primary overlay).
  function inspectPop(btn,i,name,opts){
    opts=opts||{};
    if(!bits(name))return;
    clearTimeout(Q.t);
    document.dispatchEvent(new CustomEvent('wtid-pop-open',{detail:'rpop'}));
    if(Q.chip&&Q.chip!==btn)Q.chip.setAttribute('aria-expanded','false');
    var p=popEl(),cv=p._cv,st=rangeStats(i,name),cmp=opts.compare&&opts.compare!==name&&bits(opts.compare)?opts.compare:null;
    Q={i:i,lv:0,only:name,other:null,cmp:cmp,zoom:false,chip:btn,pin:!!opts.pinned,t:0};
    if(P.wait)P.place().then(function(){if(Q.chip===btn&&!p.hidden)inspectPop(btn,i,name,opts);},function(){});
    btn.setAttribute('aria-expanded','true');
    p._cb.hidden=!cmp;
    if(cmp){p._cb.setAttribute('aria-pressed','false');p._cb.textContent='Overlay '+cmp;}
    syncZoom();
    var aria='Range map: this record is '+(st&&st.inside?'inside':'outside')+' the range of '+name;
    cv.setAttribute('role','img');cv.setAttribute('aria-label',aria);
    cv.style.aspectRatio=box().w+'/'+box().h;
    renderInspectLegend();
    var cap='';
    if(st&&!P.wait){
      cap=st.inside?'Record in range':'About '+(st.km||1).toLocaleString(LOC)+' km outside known range';
      if(st.cells)cap+=' · '+st.cells.toLocaleString(LOC)+(st.cells===1?' grid cell':' grid cells')+' in __REGION__';
    }
    p._cap.textContent=cap;p._cap.hidden=!cap;
    habitat(p._sdm,i,opts.taxRow!=null?opts.taxRow:ctx.name(i)===name?P.tax[i]:-1);
    p.hidden=false;
    placePop();
    drawMap(cv,i,0,name,null,false);
    placePop();
    if(opts.kb)p.focus();
  }
  function closePop(refocus){
    if(!pop||pop.hidden)return;
    clearTimeout(Q.t);pop.hidden=true;if(Q.chip)Q.chip.setAttribute('aria-expanded','false');
    if(AB){AB.abort();AB=null;}
    if(refocus&&Q.chip)Q.chip.focus();
    Q.chip=null;
  }
  function leave(){
    clearTimeout(Q.t);
    if(Q.chip&&!Q.pin)Q.t=setTimeout(function(){closePop(false);},220);
  }
  function chip(i,lv){
    var b=el('button','rchip'),v=verdict(i,lv);
    b.type='button';b.setAttribute('aria-haspopup','dialog');b.setAttribute('aria-expanded','false');
    b.setAttribute('aria-controls','rpop');b.append(pin(),el('span',null,v));
    if(v!=='In range'&&v!=='Range map')b.classList.add('bad');
    b.onclick=function(e){
      if(Q.chip===b&&!pop.hidden&&(Q.pin||e.detail===0)){closePop(e.detail===0);return;}
      openPop(b,i,lv,true,e.detail===0);};
    b.onmouseenter=function(){
      if(!matchMedia('(hover:hover)').matches)return;
      clearTimeout(Q.t);if(Q.chip===b)return;
      Q.t=setTimeout(function(){openPop(b,i,lv,false,false);},300);};
    b.onmouseleave=leave;
    return b;
  }
  addEventListener('keydown',function(e){if(e.key==='Escape')closePop(true);});
  addEventListener('pointerdown',function(e){
    if(pop&&!pop.hidden&&!pop.contains(e.target)&&!(Q.chip&&Q.chip.contains(e.target)))closePop(false);});
  document.addEventListener('wtid-pop-open',function(e){if(e.detail!=='rpop')closePop(false);});
  function repaintPop(){if(pop&&!pop.hidden)drawMap(pop._cv,Q.i,Q.lv,Q.only,Q.other,Q.zoom);}
  matchMedia('(prefers-color-scheme:dark)').addEventListener('change',repaintPop);
  new MutationObserver(repaintPop).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
  // The toggle state is kept in the hash under out=, only when it is not the level's default.
  function hash(){
    var t=location.hash.slice(1).split('&').filter(function(x){return x&&x.indexOf('out=')!==0;});
    if(S.o!==def(S.lv))t.push('out='+S.o);
    history.replaceState(null,'','#'+t.join('&'));
  }
  var OPTS=[[0,'All'],[-1,'Hide far outside'],[1,'Only far outside']],SEG=null,SEGNOTE=null,
    FAR_NOTE='Far outside: '+OUT_KM+" km or more from the labelled species' known range in __REGION__. Records with no range map count as in range.",
    // level 3's labels and note, in OPTS order
    FIT_OPTS=['All','Suggestion in range','Suggestion not in range'],
    FIT_NOTE="In range: the record's grid cell is in the suggested species' known range in __REGION__. Records with no range map for the suggestion count as not in range.";
  function seg(){
    var g=$('rout');
    if(!g)return null;
    var r=el('div','seg');r.setAttribute('role','radiogroup');r.setAttribute('aria-label','Records far outside their range');
    OPTS.forEach(function(x){
      var b=el('button','segb');b.type='button';b.setAttribute('role','radio');
      b.onclick=function(){S.o=x[0];hash();ctx.redraw();};
      r.appendChild(b);});
    r.onkeydown=function(e){
      var k=['ArrowLeft','ArrowUp','ArrowRight','ArrowDown','Home','End'].indexOf(e.key),
        all=[].filter.call(r.children,function(b){return !b.disabled;}),at=all.indexOf(document.activeElement);
      if(k<0||at<0)return;e.preventDefault();
      var to=k===4?0:k===5?all.length-1:(at+(k%4<2?-1:1)+all.length)%all.length;
      all[to].focus();all[to].click();
    };
    SEGNOTE=el('span','segnote',FAR_NOTE);
    g.append(r);($('hintbody')||g).append(SEGNOTE);  // the note sits in the page's one muted line
    return r;
  }
  SEG=seg();
  return {
    pass:pass,
    // build asks once before its pass over the records: a toggle or the look-alikes changed since the last one forgets the verdicts
    prep:function(){var k=modes(),v=ctx.ver();if(!M)M=new Uint8Array(ctx.P.n);else if(k!==MK||v!==MV)M.fill(0);MK=k;MV=v;},
    // 1 per record far outside its label's range, for the map's Outside usual range chip
    outside:function(){if(!FAR){FAR=new Uint8Array(n);for(var i=0;i<n;i++)FAR[i]=far(i)?1:0;}return FAR;},
    // the chip alone, or null when the label's range is unknown; close drops its popover
    chip:function(i,lv){return bits(ctx.name(i))?chip(i,lv):null;},
    close:function(){closePop(false);},
    // Enlarged interactive popover for a candidate species in Compare (supports hover, click, keyboard, zoom, overlay).
    inspect:function(btn,i,name,opts){
      if(opts&&opts.hover){
        if(!matchMedia('(hover:hover)').matches)return;
        clearTimeout(Q.t);if(Q.chip===btn&&pop&&!pop.hidden)return;
        Q.t=setTimeout(function(){inspectPop(btn,i,name,Object.assign({},opts,{pinned:false,kb:false}));},260);
        return;
      }
      if(opts&&opts.leave){leave();return;}
      if(Q.chip===btn&&pop&&!pop.hidden&&(Q.pin||opts&&opts.kb)){closePop(!!(opts&&opts.kb));return;}
      inspectPop(btn,i,name,Object.assign({},opts,{pinned:true}));
    },
    // the range line of a record's explanation: level 3 the suggestion's, else the label's chip verdict, null when unknown
    says:function(i,lv){return lv===3?says(i):bits(ctx.name(i))?verdict(i,lv):null;},
    // one name's range alone on cv, with the record's point: {inside} whether the record's cell is in it, {wait} a promise while its place is still read, null when its range is unknown
    mini:function(cv,i,name){var a=bits(name);if(!a)return null;cv.style.aspectRatio=box().w+'/'+box().h;drawMap(cv,i,0,name);return P.wait?{wait:P.place()}:{inside:!!has(a,cellOf(i))};},
    // a name's range cells as a GeoJSON MultiPolygon in degrees (the grid holds lon/lat times 1000), null when unknown
    cells:function(name){
      var a=bits(name),m=[];
      if(!a)return null;
      D.grid.forEach(function(g,c){if(!has(a,c))return;
        var r=[];for(var k=0;k<g.length;k+=2)r.push([g[k]/1000,g[k+1]/1000]);r.push(r[0]);m.push([r]);});
      return m.length?{type:'MultiPolygon',coordinates:m}:null;
    },
    // the chosen level, with the toggle out of the hash on load and at the level's default after
    level:function(lv,fromHash){
      var m=fromHash&&/(?:^|&)out=(-1|0|1)(?:&|$)/.exec(location.hash.slice(1));
      S.lv=lv;S.o=m?+m[1]:def(lv);hash();
    },
    // beside Identify, the range chip, or why there is none
    links:function(a,i,lv){
      var row=el('div','links');row.appendChild(a);
      if(lv===3)row.appendChild(el('span','range',says(i)));
      else if(bits(ctx.name(i)))row.appendChild(chip(i,lv));
      else if((lv===2||lv===5)&&NOTE[i]!==NONE)row.appendChild(el('span','range',D.notes[NOTE[i]]));
      else row.appendChild(el('span','range','No range map: range unknown'));
      return row;
    },
    // level 3's range filter as the count line words it, '' when off
    label:function(lv){var o=lv===S.lv?S.o:def(lv);return lv===3&&o?o<0?'in range':'not in range':'';},
    // the control and its counts, over the selected records of the level
    draw:function(lv,sel,level){
      if(!SEG)return;
      var f=0,t=0;
      for(var i=0;i<n;i++)if(sel[i]&&level[i]===lv){t++;if(out(i,lv))f++;}
      closePop(false);
      $('rout').hidden=false;
      var c={0:t,'-1':t-f,1:f};
      SEGNOTE.textContent=lv===3?FIT_NOTE:FAR_NOTE;
      SEG.setAttribute('aria-label',lv===3?"Records in the suggested species' range":'Records far outside their range');
      [].forEach.call(SEG.children,function(b,k){
        var o=OPTS[k][0],on=o===S.o;
        b.textContent=(lv===3?FIT_OPTS[k]:OPTS[k][1])+' '+c[o].toLocaleString(LOC);
        b.setAttribute('aria-checked',String(on));b.tabIndex=on?0:-1;
        b.disabled=o===1&&!f&&!on;});
    }
  };
};
})();
