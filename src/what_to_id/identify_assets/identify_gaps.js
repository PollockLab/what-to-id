// Prioritize: how the cards of every level are ordered and cut. Two filters: Best x% (level 3 by its rank, hash conf=1..100, all or 100 for everything) and the
// survey days range (observer-days of a cell, hash gap=lo-hi, the old gap=n reads 0-n, absent or 0-30 off). Five prioritizers each carry a weight 0 (off) to 100 and
// add up to one score of weight x metric 0..1 (hash pri=conf:70,gap:100, pri=none for all off): Level order (level 3 by its rank percentile, else the score bucket), Survey gap
// (1 - observer-days/30, 0 without data), At risk, Invasive and Out of range (0 or 1). The old pri values 0..3 read as 0, 33, 67, 100.
// A link without pri= starts from the Blitz the gap preset; an old sort=conf or sort=gaps link keeps the tiered order it always had (the confidence band and the gap tier).
// Presets are sets of weights. Ties go to the confidence order when base= is absent and a prioritizer is on, else to the base order (hash base=new|old|rand:<seed>).
// The best cards of a level are put in the visitor's own order (mix, below): people who identify at the same time then start on different records. Hash mix=off keeps the exact order,
// mix=<seed> pins one visitor's; without it the seed is the visitor's own, drawn once and kept in localStorage.
// Gaps come from where-to-blitz's checklist layer (one 25 km PNG per group, read at run time) for every record of every level,
// unless the records came with their survey days (P.gap, identify_listed.js). A failed load leaves every gap at 0.
// IdentifyGaps(ctx), ctx {P, groups (META.groups), keep(i) the records to read, pct(i) the place of a level 3 record in its level 0..1, band(i) 0..3,
// hasRank(), conf(i,lv) and fine(i,lv) the tiered confidence score 0..3 and its finer order (higher better), cont(i,lv) the confidence 0..1, flag(i,inv) 1 at risk | 2 invasive, risk(i) 0..1 the level 3 record's expected at-risk value (the pri order),
// hasOut(), out(i) 1 outside its range, redraw(late) with late true when records arrived, mayVary() the site has a varied file, hasVaried(), varied() its uint16 array by record, mayRare() the site has a rare file, needRare() asks for it (a rarity weight with none read yet), hasRare(), rare() its uint8 array by record (higher rarer, 255 unknown)}. IdentifyGaps.compare(o) is the pure comparator.
var IdentifyGaps=(function(){
'use strict';
var BASE='https://pollocklab.github.io/where-to-blitz/',DIR=BASE+'cluster_results/checklist/',RES='25000',ALL='All biodiversity',
  KEYS=['conf','gap','risk','vary','rare','inv','out'],LEG=[0,33,67,100],DEFAULT={conf:40,gap:100,risk:60,vary:40,rare:0,inv:0,out:0},LEGACY={conf:1,gap:1,risk:0,vary:0,rare:0,inv:0,out:0},VCAP=20000,NORARE=255,LIT0=30,BAND=120,MK='wtid-mix',
  NAMES={conf:['Level order','level order'],gap:['Survey gap','biggest survey gaps'],risk:['At risk','at-risk species'],inv:['Introduced','introduced species'],
    out:['Out of range','records out of range'],vary:['Variety','most varied'],rare:['Rarity','rarest']},
  EXPLAIN={conf:'level-order',gap:'survey-days'},
  PRESETS=[['blitz','Blitz the gap',{gap:100,risk:60,conf:40,vary:40}],['quick','Quick wins',{conf:100}],['unusual','Unusual',{out:100,conf:40}],['newest','Newest',{},'new'],['varied','Most varied',{},'var']],  // a fourth entry is the base the preset sets
  GRIP='<svg viewBox="0 0 10 16" width="10" height="16" aria-hidden="true" focusable="false" fill="currentColor">'+[3,8,13].map(function(y){return '<circle cx="3" cy="'+y+'" r="1.5"/><circle cx="7" cy="'+y+'" r="1.5"/>';}).join('')+'</svg>',
  BASES={new:'newest first',old:'oldest first',rand:'random order',var:'most varied first'},NODAYS=65535;
function $(id){return document.getElementById(id);}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
// where-to-blitz's Lambert azimuthal equal area (WGS 84, centre 45N 100W) forward: [x, y] metres of lat, lon in degrees
var fwd=(function(){
  var A=6378137,ES=0.0066943799901413165,E=Math.sqrt(ES),RAD=Math.PI/180;
  function q(s){var c=E*s;return (1-ES)*(s/(1-c*c)-(0.5/E)*Math.log((1-c)/(1+c)));}
  var QP=q(1),RQ=Math.sqrt(0.5*QP),S0=Math.sin(45*RAD),SB1=q(S0)/QP,CB1=Math.sqrt(1-SB1*SB1),
    DD=Math.cos(45*RAD)/(Math.sqrt(1-ES*S0*S0)*RQ*CB1),L0=-100*RAD;
  return function(lat,lon){
    var lam=lon*RAD-L0,sb=q(Math.sin(lat*RAD))/QP,cb=Math.sqrt(1-sb*sb),b=Math.sqrt(2/(1+SB1*sb+CB1*cb*Math.cos(lam)));
    return [A*RQ*DD*b*cb*Math.sin(lam),A*RQ/DD*b*(CB1*sb-SB1*cb*Math.cos(lam))];};
})();
function json(url){return fetch(url).then(function(r){if(!r.ok)throw new Error('HTTP '+r.status);return r.json();});}
// a PNG's pixels as {w, h, d} RGBA; the cells that matter are opaque, so premultiplying costs nothing
function png(url){
  return fetch(url).then(function(r){if(!r.ok)throw new Error('HTTP '+r.status);return r.blob();})
    .then(function(b){return createImageBitmap(b,{premultiplyAlpha:'none'});}).then(function(im){
      var c=document.createElement('canvas');c.width=im.width;c.height=im.height;
      var x=c.getContext('2d',{willReadFrequently:true});x.drawImage(im,0,0);
      return {w:im.width,h:im.height,d:x.getImageData(0,0,im.width,im.height).data};});
}
// A comparator that leaves the best last: o {key (the groups of the level's order), score, fine (or null), base 'new'|'old'|'rand'|'var', seed, id, varied (var only: the place in the farthest-first order, 65535 for none)}, arrays by record.
function rnd(o,i){var x=(o.id[i]^o.seed)>>>0;x=Math.imul(x^x>>>16,0x45d9f3b)>>>0;x=Math.imul(x^x>>>16,0x45d9f3b)>>>0;return (x^x>>>16)>>>0;}
function compare(o){
  return function(x,y){
    return o.key[x]-o.key[y]||o.score[x]-o.score[y]||(o.fine?o.fine[x]-o.fine[y]:0)||
      (o.base==='old'?o.id[y]-o.id[x]:o.base==='rand'?rnd(o,x)-rnd(o,y):o.base==='var'&&o.varied[y]-o.varied[x]||o.id[x]-o.id[y]);};
}
// ord.sort(compare(o)) without a comparator: a stable LSD radix sort of the positions, 16 bits a pass, least significant field first (ties keep ord's order, as the stable sort does).
// A pass whose digit is the same everywhere is skipped, and so is a field that the order so far already holds in order (build fills it by key, then by id). Shortcuts: scores are >= 0 (their IEEE bits then sort as integers), fine is integer valued and spans < 2^32, the platform is little-endian.
function rsort(ord,o){
  var m=ord.length,p=new Uint32Array(m),q=new Uint32Array(m),c=new Uint32Array(65537),w=new Uint32Array(m),f=new Float64Array(m),u=new Uint32Array(f.buffer),k,t,mn=Infinity;
  for(k=0;k<m;k++)p[k]=k;
  function pass(s){  // w holds a 32 bit value per position; order p by its 16 bits from bit s
    c.fill(0);for(k=0;k<m;k++)c[(w[k]>>>s&65535)+1]++;
    if(c.indexOf(m)>=0)return;
    for(k=1;k<65537;k++)c[k]+=c[k-1];
    for(k=0;k<m;k++){t=p[k];q[c[w[t]>>>s&65535]++]=t;}
    t=p;p=q;q=t;
  }
  function by(g){for(k=0;k<m;k++)w[k]=g(ord[k]);if(!asc()){pass(0);pass(16);}}
  function asc(){for(var j=1;j<m;j++)if(w[p[j]]<w[p[j-1]])return false;return true;}  // p already orders w: a pass would change nothing
  by(o.base==='old'?function(i){return ~o.id[i];}:o.base==='rand'?function(i){return rnd(o,i);}:function(i){return o.id[i];});
  if(o.base==='var')by(function(i){return 65535-o.varied[i];});  // ranked records after the unranked, rank 0 last; the id pass above orders the unranked
  if(o.fine){for(k=0;k<m;k++)mn=Math.min(mn,o.fine[ord[k]]);by(function(i){return o.fine[i]-mn;});}
  for(k=0;k<m;k++)f[k]=o.score[ord[k]];
  for(var j=0;j<2;j++){for(k=0;k<m;k++)w[k]=u[2*k+j];pass(0);pass(16);}
  for(k=0;k<m;k++)w[k]=o.key[ord[k]];if(!asc())pass(0);
  t=ord.slice();for(k=0;k<m;k++)ord[k]=t[p[k]];
}
// The visitor's own order of the best cards. rows is a level's cards, best first: the first b of its leading group of the level's order (a quarter of the group, BAND at most)
// are put in an order drawn from seed, so every visitor's first cards come from the same top band and differ. Returns b, 0 when the band would not fill a screen and nothing moved.
function mix(rows,key,id,seed,n){  // n: the size of the leading group when rows is only its head
  var m=n||1,b,o={id:id,seed:seed};
  while(!n&&m<rows.length&&key[rows[m]]===key[rows[0]])m++;
  if(!rows.length||(b=Math.min(BAND,m>>2))<12)return 0;
  var top=rows.slice(0,b).sort(function(x,y){return rnd(o,x)-rnd(o,y)||x-y;});
  for(m=0;m<b;m++)rows[m]=top[m];
  return b;
}
// the visitor's own seed for mix: drawn once, kept in localStorage (a private window draws one a visit)
var OWN=0;
function own(){
  if(OWN)return OWN;
  try{OWN=Math.floor(+localStorage.getItem(MK));}catch(e){}
  if(!(OWN>0)){OWN=1+Math.floor(Math.random()*1e6);try{localStorage.setItem(MK,OWN);}catch(e){}}
  return OWN;
}
// the preset a state's weights are, null for Custom; and the name the sort button shows for it
function presetOf(st){
  var hit=PRESETS.filter(function(x){return !st.legacy&&KEYS.every(function(k){return st.w[k]===(x[2][k]||0);})&&(!x[3]||st.base===x[3]);})[0];
  return hit?hit[0]:null;
}
function nameOf(pr){return pr?PRESETS.filter(function(x){return x[0]===pr;})[0][1]:'Custom';}
// Show all, beside the count: one tap past the Best x% cut, and back. on: level 3 with its rank
function all(on,top){var sa=$('showall');if(sa){sa.hidden=!on;sa.textContent=top<100?'Show all':'Best 5% only';}return sa;}
// the state in the hash: top (conf=), gap (gap=), w (pri=, else the Blitz the gap weights), base and seed (base=), mix and pin (mix=off, mix=<seed>). legacy: an old sort= link, so w holds the old 0..3 levels.
function read(){
  var h=location.hash.slice(1),w=Object.assign({},DEFAULT),legacy=false;
  function m(k){var r=new RegExp('(?:^|&)'+k+'=([^&]*)').exec(h);return r?decodeURIComponent(r[1]):null;}
  var c=m('conf'),g=m('gap'),p=m('pri'),s=m('sort'),b=m('base'),x=m('mix'),top=c==='all'?100:Math.round(+c);
  if(p!=null){
    var v={};legacy=false;
    KEYS.forEach(function(k){w[k]=0;});
    p.split(',').forEach(function(t){var kv=t.split(':');if(kv[0] in w)v[kv[0]]=Math.max(0,Math.min(100,Math.round(+kv[1])||0));});
    var old=KEYS.every(function(k){return !(k in v)||v[k]<=3;});  // 0..3 are the old levels
    KEYS.forEach(function(k){if(k in v)w[k]=old?LEG[v[k]]:v[k];});
  }else if(s!=null){
    var l=s.split(',');w=Object.assign({},LEGACY);legacy=true;
    if(l.indexOf('conf')<0||l.indexOf('gaps')<0){w.conf=+(l.indexOf('conf')>=0);w.gap=+(l.indexOf('gaps')>=0);}
  }
  var bm=b&&/^(?:(new|old|var)|rand:(\d+))$/.exec(b),gm=g&&/^(\d+)(?:-(\d+))?$/.exec(g),gap=null;
  if(gm){var lo=gm[2]==null?0:+gm[1],hi=Math.min(LIT0,gm[2]==null?+gm[1]:+gm[2]);if(lo>hi)lo=hi;gap=lo===0&&hi>=LIT0?null:[lo,hi];}
  return {top:top>=1&&top<=100?top:5,gap:gap,w:w,legacy:legacy,sort:p==null?s:null,
    base:bm?bm[1]||'rand':'new',seed:bm&&bm[2]?+bm[2]:1,explicit:!!bm,mix:x!=='off',pin:/^[1-9]\d{0,8}$/.test(x||'')?+x:0};
}
var F=function(ctx){
  var P=ctx.P,st=read(),state='load',settle,ready=new Promise(function(r){settle=r;}),tier=null,days=null,names=null,LIT=LIT0,UI=null,T=0,BUF=null,MISS=false;
  function alloff(){return !KEYS.some(function(k){return st.w[k]>0;});}
  function disp(k){return st.legacy?LEG[st.w[k]]:st.w[k];}  // the weight as the sliders show it, 0..100
  function toNew(){if(st.legacy){KEYS.forEach(function(k){st.w[k]=disp(k);});st.legacy=false;st.sort=null;}}  // a touched slider leaves the old tiered order
  function exact(){return st.explicit||st.legacy||alloff();}  // an order mix leaves as it is: a chosen Then order, an old sort= link, every prioritizer off
  function isdef(){return st.top===5&&st.gap==null&&!st.explicit&&!st.legacy&&st.mix&&!st.pin&&KEYS.every(function(k){return st.w[k]===DEFAULT[k];});}
  // the preset the weights are, null for Custom
  function preset(){return presetOf(st);}
  // record i's 25 km cell on where-to-blitz's checklist layer, for its group; the whole layer until its place is read
  function cell(i){return BASE+'?'+(P.wait?'':'at='+P.lonlat[2*i+1].toFixed(3)+','+P.lonlat[2*i].toFixed(3)+'&')+'res='+RES+'&g='+encodeURIComponent(names[i][0])+'&goal=cl'+(I18N.lang==='fr'?'&lang=fr':'');}
  function tierOf(d,lit){return d>=lit?0:d<lit/2?2:1;}
  // the survey days that came with the records: gaps from the first draw; false without them, or for groups they do not name (split plants)
  function ahead(){
    var g=P.gap;if(!g||!ctx.groups.every(function(x){return x in g.layer;}))return false;
    var of=ctx.groups.map(function(x){return [g.layer[x],g.lit];});tier=new Uint8Array(P.n);days=g.days;names=[];
    for(var i=0;i<P.n;i++)if(days[i]!==NODAYS){tier[i]=tierOf(days[i],g.lit);names[i]=of[P.grp[i]];}
    state='ready';settle();return true;
  }
  function load(){
    (P.wait?P.place():Promise.resolve()).then(function(){return json(DIR+'checklist.json');}).then(function(j){
      var t=j&&j.schema_version===3&&j.tiers&&j.tiers[RES],L=t&&t.lattice,lit=j&&j.rule_of_thumb_units;
      if(!L||!(lit>0))throw new Error('unexpected sidecar');
      var gs=ctx.groups.map(function(g){return t.groups[g]?g:ALL;}),used=[],pic={};
      for(var i=0;i<P.n;i++)if(ctx.keep(i)&&used.indexOf(gs[P.grp[i]])<0)used.push(gs[P.grp[i]]);
      return Promise.all(used.map(function(g){return png(DIR+t.groups[g].png).then(function(v){
        if(v.w!==L.ncol||v.h!==L.nrow)throw new Error('lattice mismatch');pic[g]=v;});})).then(function(){
        var tr=new Uint8Array(P.n),dy=new Uint16Array(P.n).fill(NODAYS),nm=[];
        for(i=0;i<P.n;i++){
          if(!ctx.keep(i))continue;
          var g=gs[P.grp[i]],v=pic[g],f=fwd(P.lonlat[2*i+1],P.lonlat[2*i]),
            col=Math.floor((f[0]-L.x0)/L.res_m),row=Math.floor((L.y1-f[1])/L.res_m);
          if(col<0||row<0||col>=v.w||row>=v.h)continue;
          var k=(row*v.w+col)*4,a=v.d[k+3];
          if(a<32)continue;  // outside Canada: no data
          var d=a<128?0:v.d[k+1]*256+v.d[k+2];  // a Canadian cell without a record of the group has no observer-days
          dy[i]=d;tr[i]=tierOf(d,lit);nm[i]=[g,lit];
        }
        tier=tr;days=dy;names=nm;state='ready';});
    }).catch(function(){state='failed';}).then(function(){ctx.redraw(true);settle();});
  }
  // the hash holds only what differs from the defaults; a legacy link keeps its sort= and its tiers until a weight is touched (pri= values under 4 would read as the old levels, so they are written as 4)
  function hash(){
    var t=location.hash.slice(1).split('&').filter(function(x){return x&&!/^(sort|conf|gap|pri|base|mix)=/.test(x);});
    if(st.top!==5)t.push('conf='+(st.top===100?'all':st.top));
    if(st.gap)t.push('gap='+st.gap[0]+'-'+st.gap[1]);
    if(st.legacy){if(st.sort)t.push('sort='+st.sort);}
    else if(!KEYS.every(function(k){return st.w[k]===DEFAULT[k];}))t.push('pri='+(alloff()?'none':KEYS.filter(function(k){return st.w[k];}).map(function(k){return k+':'+Math.max(4,st.w[k]);}).join(',')));
    if(st.explicit)t.push('base='+(st.base==='rand'?'rand:'+st.seed:st.base));
    if(!st.mix)t.push('mix=off');else if(st.pin)t.push('mix='+st.pin);
    history.replaceState(null,'','#'+t.join('&'));
  }
  // the hash at once, the redraw after wait ms (a slider drags on without redrawing every step)
  function change(wait){
    hash();clearTimeout(T);
    T=setTimeout(function(){ctx.redraw();},wait||0);
  }
  function applies(k,lv){return k==='risk'||k==='inv'?lv===3:k==='out'?!!ctx.hasOut():k==='vary'?lv===3&&!!ctx.mayVary():k==='rare'?!!ctx.mayRare():true;}
  function score(i,lv){
    var w=st.w,s=0;
    if(st.legacy){
      if(w.conf)s+=w.conf*ctx.conf(i,lv);
      if(w.gap&&tier)s+=w.gap*tier[i];
      if(lv===3&&(w.risk||w.inv)){var f=ctx.flag(i,!!w.inv);s+=w.risk*(f&1)+w.inv*(f>>1&1);}
      if(w.out&&ctx.hasOut())s+=w.out*ctx.out(i);
      return s;
    }
    if(w.conf)s+=w.conf*ctx.cont(i,lv);
    if(w.gap&&days&&days[i]!==NODAYS)s+=w.gap*(1-Math.min(days[i],LIT)/LIT);
    if(lv===3&&(w.risk||w.inv)){var g=ctx.flag(i,!!w.inv);s+=w.risk*ctx.risk(i)+w.inv*(g>>1&1);}
    if(w.out&&ctx.hasOut())s+=w.out*ctx.out(i);
    if(lv===3&&w.vary&&ctx.hasVaried()){var r=ctx.varied()[i];if(r<VCAP)s+=w.vary*(1-r/VCAP);}  // the farthest-first place, first 1, unranked 0
    if(w.rare&&ctx.hasRare()){var q=ctx.rare()[i];if(q<NORARE)s+=w.rare*q/(NORARE-1);}  // 254 the rarest taxon in BC, 0 a common one, 255 unknown
    return s/100;
  }
  // the weighted rows by weight, then the others
  function summary(lv){
    var on=KEYS.filter(function(k){return disp(k)>0&&applies(k,lv);}).sort(function(a,b){return disp(b)-disp(a);}),base=BASES[st.base];
    if(!on.length)return base[0].toUpperCase()+base.slice(1);
    var t=on.map(function(k){return NAMES[k][1];}),r=t[0][0].toUpperCase()+t[0].slice(1)+' first'+t.slice(1).map(function(x){return ', then '+x;}).join('');
    return st.explicit?r+', then '+base:r;
  }
  // a row's name: a label for its input, or a toggletip trigger beside it (a term inside a label would not open on a click)
  function name(text,id,key,input){
    var n=el(key?'span':'label',null,text);
    if(key){n.dataset.explain=key;n.id=id+'-n';input.setAttribute('aria-labelledby',n.id);}else n.htmlFor=id;
    return n;
  }
  function slider(id,min,max,text,key){
    var r=el('div','prow2'),i=el('input'),b=el('b');
    i.type='range';i.id=id;i.min=min;i.max=max;i.step=1;r.append(name(text,id,key,i),b,i);
    return {row:r,input:i,out:b};
  }
  // the presets, the weights (one row each, with a bar), Then by, and the two filters, in #sorto; draw hides the rows a level has no data for
  function build(){
    var o=$('sorto');
    if(!o)return;
    var pre=el('div','ppre'),sum=el('p','psum'),box=el('div','prows'),chips={},rows={},sel={},bars={},outs={},ins={},grips={},drop=el('div','pdrop'),live=el('p','vh');
    sum.id='psum';sum.setAttribute('aria-live','polite');live.setAttribute('aria-live','polite');drop.hidden=true;box.appendChild(drop);
    PRESETS.forEach(function(x){
      if(x[3]==='var'&&!ctx.mayVary())return;  // no varied file on this site
      var b=el('button','qchip pchip',x[1]);b.type='button';b.dataset.preset=x[0];chips[x[0]]=b;
      b.onclick=function(){toNew();KEYS.forEach(function(k){st.w[k]=x[2][k]||0;});if(x[3]){st.base=x[3];st.explicit=x[3]!=='new';}change();};
      pre.appendChild(b);});
    KEYS.forEach(function(k){
      var r=el('div','pw'),i=el('input'),b=el('b'),h=el('button','pgrip'),bar=el('span','pbar'),f=el('i');
      i.id='pw-'+k;var l=name(NAMES[k][0],i.id,EXPLAIN[k],i);
      i.type='range';i.min=0;i.max=100;i.step=1;
      h.type='button';h.innerHTML=GRIP;h.onpointerdown=function(e){drag(e,k,h);};
      h.onkeydown=function(e){
        var l=vis(),j=l.indexOf(k),n=j+(e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0);
        if(n===j)return;
        e.preventDefault();if(n<0||n>=l.length)return;
        l.splice(j,1);l.splice(n,0,k);reorder(l,k);};
      i.oninput=function(){toNew();st.w[k]=+i.value;UI.hold=true;show();change(150);};
      i.onchange=function(){UI.hold=false;order();};
      bar.appendChild(f);r.append(h,l,i,b,bar);box.appendChild(r);
      rows[k]=r;grips[k]=h;ins[k]=i;outs[k]=b;bars[k]=f;});
    var bs=el('select'),br=el('div','prow2'),bl=el('label',null,'Then'),sh=el('button','lnk','Shuffle'),rs=el('button','lnk','Reset to defaults');
    bl.htmlFor=bs.id='pbase';sh.type=rs.type='button';rs.id='preset';
    [['new','newest'],['old','oldest'],['rand','random'],['var','most varied']].forEach(function(x){if(x[0]==='var'&&!ctx.mayVary())return;var op=el('option',null,x[1]);op.value=x[0];bs.appendChild(op);});
    bs.onchange=function(){st.base=bs.value;st.explicit=true;if(st.base==='rand')st.seed=1+Math.floor(Math.random()*1e6);change();};
    sh.onclick=function(){st.seed=1+Math.floor(Math.random()*1e6);change();};
    rs.onclick=function(){st=Object.assign(read(),{top:5,gap:null,w:Object.assign({},DEFAULT),legacy:false,sort:null,base:'new',explicit:false,mix:true,pin:0});change();};
    br.append(bl,bs,sh);
    var mx=el('input'),ml=el('label','pmix'),mn=el('p','pnote','You get your own order of the best cards, so people identifying at the same time start on different records.');
    mx.type='checkbox';mx.id='pmix';mn.id='pmixn';mx.setAttribute('aria-describedby',mn.id);ml.append(mx,'Mix the top cards');
    mx.onchange=function(){st.mix=mx.checked;st.pin=0;change();};
    var top=slider('ptop',1,100,'Best','best-match'),dual=el('div','prow2 pdl'),dl=el('span'),gv=el('b'),lo=el('input'),hi=el('input'),box2=el('div','pdual'),cap=el('div','pcap');
    top.input.oninput=function(){st.top=+top.input.value;change(150);};
    dl.textContent='Survey days';dl.dataset.explain='survey-days';
    [[lo,'pgl','Fewest survey days'],[hi,'pgh','Most survey days']].forEach(function(x){
      x[0].type='range';x[0].id=x[1];x[0].min=0;x[0].max=LIT0;x[0].step=1;x[0].setAttribute('aria-label',x[2]);
      x[0].oninput=function(){
        var a=+lo.value,b=+hi.value;if(x[0]===lo&&a>b)hi.value=a;if(x[0]===hi&&b<a)lo.value=b;
        a=+lo.value;b=+hi.value;st.gap=a===0&&b>=LIT0?null:[a,b];change(150);};});
    box2.append(lo,hi);cap.append(el('span',null,'none'),el('span',null,'enough'));dual.append(dl,gv,box2,cap);
    var fl=el('div','pgrp');fl.append(top.row,dual);
    var hr=el('hr');
    o.append(pre,sum,box,live,br,ml,mn,hr,fl);
    (UI={sum:sum,chips:chips,rows:rows,grips:grips,drop:drop,live:live,box:box,ins:ins,outs:outs,bars:bars,top:top,lo:lo,hi:hi,gv:gv,base:bs,shuffle:sh,reset:rs,mix:mx,mixl:ml,mixn:mn,hold:false});
    var ft=$('pfoot');if(ft)ft.prepend(rs);
  }
  function show(){KEYS.forEach(function(k){var v=disp(k);UI.ins[k].value=v;UI.outs[k].textContent=v?v+'%':'off';UI.bars[k].style.width=v+'%';
    UI.ins[k].setAttribute('aria-valuetext',NAMES[k][0]+' '+(v?v+'%':'off'));});}
  // the visible rows by weight, highest first; focus stays where it was
  function order(){
    var at=document.activeElement,l=KEYS.slice().sort(function(a,b){return disp(b)-disp(a)||KEYS.indexOf(a)-KEYS.indexOf(b);});
    l.forEach(function(k){UI.box.appendChild(UI.rows[k]);});
    if(at&&at!==document.activeElement&&at.isConnected)at.focus();
  }
  function vis(){return KEYS.filter(function(k){return !UI.rows[k].hidden;}).sort(function(a,b){return UI.rows[a].compareDocumentPosition(UI.rows[b])&4?-1:1;});}
  // each handle names its row's place among the visible rows
  function labels(){var l=vis();l.forEach(function(k,j){UI.grips[k].setAttribute('aria-label','Move '+NAMES[k][0]+', position '+(j+1)+' of '+l.length);});}
  // l is the visible rows in their new order: the weights they had, heaviest first, go to them in that order; ties are parted by one (down from the top, then up from the bottom where 0 stops it), so the order holds
  function reorder(l,k){
    var ws=l.map(function(x){return disp(x);}).sort(function(a,b){return b-a;}),j;
    if(l.every(function(x,n){return x===vis()[n];}))return;
    for(j=1;j<ws.length;j++)if(ws[j]>=ws[j-1])ws[j]=Math.max(0,ws[j-1]-1);
    for(j=ws.length-2;j>=0;j--)if(ws[j]<=ws[j+1])ws[j]=ws[j+1]+1;
    toNew();l.forEach(function(x,n){st.w[x]=ws[n];});
    UI.live.textContent=NAMES[k][0]+' moved to position '+(l.indexOf(k)+1)+' of '+l.length;
    change();
  }
  // a pointer drag of row k by its handle: the row follows the pointer, a line shows the slot it takes on release
  function drag(e,k,h){
    if(e.button>0)return;
    var l=vis(),oth=l.filter(function(x){return x!==k;}),rc={},top=UI.box.getBoundingClientRect().top,y0=e.clientY,row=UI.rows[k],to=l.indexOf(k);
    l.forEach(function(x){rc[x]=UI.rows[x].getBoundingClientRect();});
    var mid=function(x){return rc[x].top+rc[x].height/2;},home=mid(k);
    e.preventDefault();h.setPointerCapture(e.pointerId);h.focus();UI.hold=true;
    row.classList.add('pdrag');UI.box.classList.add('pdragging');UI.drop.hidden=false;
    function end(go){
      h.onpointermove=h.onpointerup=h.onpointercancel=null;
      row.classList.remove('pdrag');UI.box.classList.remove('pdragging');row.style.transform='';UI.drop.hidden=true;UI.hold=false;
      if(go){var n=oth.slice();n.splice(to,0,k);reorder(n,k);}
    }
    h.onpointermove=function(m){
      var dy=m.clientY-y0;row.style.transform='translateY('+dy+'px) scale(1.02)';
      to=oth.filter(function(x){return mid(x)<home+dy;}).length;
      UI.drop.style.top=(to<oth.length?rc[oth[to]].top-top:rc[oth[oth.length-1]].bottom-top)+'px';
    };
    h.onpointerup=function(){end(true);};h.onpointercancel=function(){end(false);};
    h.onpointermove(e);
  }
  build();
  if(!ahead())load();
  return {
    ready:ready,  // settles once the checklist has loaded or failed and the redraw is done
    reread:function(){st=read();if(UI)show();},  // the address changed under it (Clear filters, back)
    // a level 3 record past the Best x% (build asks for level 3 records only)
    past:function(i){var p=st.top<100?ctx.pct(i):null;return p!=null&&p>st.top/100;},
    // a record the survey days range keeps
    pass:function(i){
      if(!st.gap||state!=='ready')return true;
      var d=days[i];
      return d!==NODAYS&&d>=st.gap[0]&&(st.gap[1]>=LIT||d<=st.gap[1]);
    },
    // 0 lit or no data, 1 a gap, 2 a big gap
    tier:function(i){return tier?tier[i]:0;},
    tiers:function(){return tier;},  // every record's, null until the checklist loads
    weights:function(){var w={};KEYS.forEach(function(k){w[k]=disp(k);});return w;},  // as the sliders show them
    risk:function(){return st.w.risk>0;},
    // what shapes record i of level lv in the order and the cut, for its card's explanation: [prioritizers with a weight that count for it, filters that kept it], each [glossary key, name, detail]
    why:function(i,lv){
      var w=st.w,f=lv===3&&(w.risk||w.inv)?ctx.flag(i,!!w.inv):0,by=[],kept=[];
      if(w.conf)by.push(['level-order',NAMES.conf[0],'']);
      if(w.gap&&days&&days[i]!==NODAYS&&days[i]<LIT)by.push(['survey-days',NAMES.gap[0],days[i]+' of '+names[i][1]+' observer-days in its 25 km cell',cell(i)]);
      if(w.risk&&f&1)by.push(['threatened',NAMES.risk[0],'']);
      if(w.inv&&f&2)by.push(['introduced',NAMES.inv[0],'']);
      if(w.out&&ctx.hasOut()&&ctx.out(i))by.push(['',NAMES.out[0],'']);
      if(lv===3&&st.top<100&&ctx.hasRank())kept.push(['best-match','Best '+st.top+'%','']);
      if(st.gap&&state==='ready')kept.push(['survey-days','Survey days '+st.gap[0]+'-'+st.gap[1],'']);
      return [by,kept];
    },
    // orders a level's records (a typed-array slice), the best last, under key (the groups of the level's order) and the prioritizers
    sort:function(ord,lv,key){
      if(!BUF||BUF[0].length!==P.n)BUF=[new Float64Array(P.n),new Float64Array(P.n)];  // reused: rsort reads only the entries of ord written here
      if(st.w.rare&&!ctx.hasRare())ctx.needRare();
      var sc=BUF[0],fn=null,k,i,fine=st.w.conf>0||!st.explicit&&!alloff();
      for(k=0;k<ord.length;k++)sc[ord[k]]=score(ord[k],lv);
      if(fine){fn=BUF[1];for(k=0;k<ord.length;k++){i=ord[k];fn[i]=ctx.fine(i,lv);}}
      rsort(ord,{key:key,score:sc,fine:fn,base:st.base==='var'&&!ctx.hasVaried()?'new':st.base,seed:st.seed,id:P.id,varied:st.base==='var'?ctx.varied():null});
    },
    // rows (a level's cards, best first, after the per-species cut) with its top band in the visitor's own order; 0 when the order is exact or mix is off
    mix:function(rows,key){return st.mix&&!exact()?mix(rows,key,P.id,st.pin||own()):0;},
    // the gap badge of a record in a gap, else null: the badge keeps the cells with that many days or fewer, the arrow opens where-to-blitz at the cell
    badge:function(i){
      var t=tier?tier[i]:0;
      if(!t)return null;
      var w=el('span','gapw'),b=el('button','gap',days[i]+'/'+names[i][1]+' days'),a=el('a','gapx'),
        full='Survey days: '+days[i]+' of '+names[i][1]+' observer-days in this 25 km cell';
      b.type='button';b.dataset.explain='survey-days';b.title=full+'. Click to keep cells with '+days[i]+' or fewer';b.setAttribute('aria-label',full+'. Keep cells with '+days[i]+' or fewer');
      b.onclick=function(){st.gap=days[i]>=LIT?null:[0,days[i]];change();};
      function to(){a.href=b.dataset.more=cell(i);}
      to();if(P.wait)P.place().then(to,function(){});
      a.innerHTML='<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17L17 7M9 7h8v8"/></svg>';a.target='_blank';a.rel='noopener';a.title=names[i][1]+' make a checklist (where-to-blitz)';a.setAttribute('aria-label','Open this cell in where-to-blitz');
      w.append(b,a);return w;
    },
    // a level 3 record's "Best 1%" badge: a click keeps that band
    confBadge:function(i,text){
      var b=el('button','conf',text),n=[1,5,25][ctx.band(i)];
      b.type='button';b.dataset.explain='best-match';b.title='Click to keep the Best '+n+'%';b.onclick=function(){st.top=n;change();};
      return b;
    },
    // the filters' names for the count line
    label:function(){return st.top<100?'Best '+st.top+'%':'';},
    cut:function(){return st.top<100?'the most confident '+st.top+'% across __REGION__':'';},  // the share is of every such record in the region, not of the filtered ones
    gaplabel:function(){return st.gap&&state==='ready'?'survey days '+st.gap[0]+'-'+st.gap[1]:'';},
    // the controls and the summary line, for level lv
    draw:function(lv){
      if(!UI)return;
      if(st.w.rare&&ctx.rare()===0){st.w.rare=0;MISS=true;change();}  // the rarity file failed: no weight claims an order it cannot give
      var pr=preset(),btn=$('sortb');
      UI.top.row.hidden=!(lv===3&&ctx.hasRank());UI.top.input.value=st.top;UI.top.out.textContent=st.top+'%';
      var sa=all(!UI.top.row.hidden,st.top);if(sa)sa.onclick=function(){st.top=st.top<100?100:5;change();};
      var g=st.gap||[0,LIT0];
      UI.lo.value=g[0];UI.hi.value=g[1];UI.lo.style.zIndex=g[0]>LIT0/2?2:1;UI.gv.textContent=g[0]+'-'+g[1];
      UI.lo.setAttribute('aria-valuetext',g[0]+' survey days');UI.hi.setAttribute('aria-valuetext',g[1]+' survey days');
      KEYS.forEach(function(k){UI.rows[k].hidden=!applies(k,lv);});
      show();if(!UI.hold)order();labels();
      PRESETS.forEach(function(x){if(UI.chips[x[0]])UI.chips[x[0]].setAttribute('aria-pressed',String(pr===x[0]));});
      UI.base.value=st.base;UI.shuffle.hidden=st.base!=='rand';UI.reset.hidden=isdef();
      UI.mix.checked=st.mix;UI.mixl.hidden=UI.mixn.hidden=exact();
      UI.sum.textContent=summary(lv)+(state==='load'&&(st.w.gap||st.gap)?' (reading the where-to-blitz checklist…)':
        state==='failed'?'. The where-to-blitz checklist did not load, so gaps are ignored.':'');
      var rc=MISS?'The rarity file did not load, so rarity is ignored.':st.w.rare&&ctx.rare()===null&&ctx.mayRare()?'(reading the rarity file…)':'';
      UI.sum.hidden=!!pr&&!rc;
      if(rc)UI.sum.append(MISS?'. ':' ',el('span',null,rc));  // its own node, so French finds it under any order
      var nm=nameOf(pr);
      btn.hidden=false;
      if(btn.dataset.name!==nm){btn.dataset.name=nm;document.dispatchEvent(new Event('change'));}  // the shell writes the button's label
    }
  };
};
F.compare=compare;F.rsort=rsort;F.mix=mix;
// The sort button's name and Show all with the first cards, from the address alone: landing with the records, either takes a second row on a phone and moves the cards.
F.label=function(){return nameOf(presetOf(read()));};F.all=function(on){all(on,read().top);};
// mix over a first list, the head of a level: n, how many cards its leading group has in full
F.lead=function(rows,id,n){var s=read();return s.mix&&!s.explicit&&!s.legacy&&KEYS.some(function(k){return s.w[k]>0;})?mix(rows,null,id,s.pin||own(),n):0;};
// a first list's level 3 count (the Best 5%, pool_levels.py) while the address keeps the default Best x% and survey days: null when it does not (no number until the records say), undefined for a first file without one
F.early=function(n){var s=read();return s.top===5&&!s.gap?n:null;};
return F;
})();
