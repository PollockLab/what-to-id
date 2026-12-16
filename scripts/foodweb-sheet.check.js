// self-check of foodweb-sheet.gs: node scripts/foodweb-sheet.check.js scripts/foodweb-sheet.gs
var fs=require('fs'),vm=require('vm'),assert=require('assert');
var sheet=[],ctx={ContentService:{createTextOutput:function(s){return {s:s,setMimeType:function(){return this;}};},MimeType:{JSON:1}},
  LockService:{getScriptLock:function(){return {waitLock:function(){},releaseLock:function(){}};}},
  SpreadsheetApp:{getActiveSpreadsheet:function(){return {getSheets:function(){return [{getLastRow:function(){return sheet.length;},appendRow:function(r){sheet.push(r);},
    getRange:function(a,b,n,m){return {setValues:function(v){sheet[0]=v[0];},getValues:function(){return sheet.slice(a-1,a-1+n).map(function(r){r=r.slice(0,m);while(r.length<m)r.push('');return r;});}};}}];}};}}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),ctx);
function post(d){return ctx.doPost({postData:{contents:JSON.stringify(d)}}).s;}
var C=ctx.COLUMNS;
assert.deepStrictEqual(Array.from(C.slice(-7)),['photo_id','photo_position','slice','weight','pairs','in_index','manifest']);
assert.strictEqual(C.indexOf('observation_id'),1);  // earlier rows keep their columns
sheet.push(C.slice(0,16));sheet.push(['t',111,'','','yes','yes','yes','yes','not_eating','','','','','','ann1','']);  // an earlier-study row, 16 columns
assert.deepStrictEqual(JSON.parse(ctx.doGet().s),{done:[111],more:[]});  // before any photo row: the earlier page's queue, by observation
var base={observation_id:5,photo_position:2,slice:'sample+draw',weight:3.5,pairs:'x'.repeat(226),in_index:1,manifest:'v7'};
function ans(pid,label,who,prey){return Object.assign({},base,{photo_id:pid,label:label,annotator:who,prey:prey||''});}
assert.strictEqual(post(ans(10,'not_eating','a')),'ok');             // photo 10: one clear answer, done
assert.strictEqual(post(ans(11,'cannot_tell','a')),'ok');            // photo 11 of the same observation: unclear, more
assert.strictEqual(post(ans(12,'eating_prey','a','Mus')),'ok');      // prey above species is a clear answer too: done
assert.strictEqual(post(ans(13,'eating_prey','a','Mus musculus')),'ok');
assert.strictEqual(post(ans(14,'cannot_tell','a')),'ok');assert.strictEqual(post(ans(14,'not_eating','b')),'ok');  // two that differ: more
assert.strictEqual(post(ans(15,'cannot_tell','a')),'ok');assert.strictEqual(post(ans(15,'cannot_tell','b')),'ok'); // two that agree: done
assert.strictEqual(post(ans(16,'cannot_tell','a')),'ok');assert.strictEqual(post(ans(16,'not_eating','a')),'ok');  // one annotator's last answer counts
assert.strictEqual(post(ans('abc','not_eating','a')),'bad photo_id');
assert.strictEqual(post({observation_id:'x'}),'bad observation_id');
assert.strictEqual(post({observation_id:7,label:'not_eating',annotator:'a'}),'ok');  // a row without a photo id is stored, and left out of the queue
var last=sheet[sheet.length-2],row=sheet[2];
assert.strictEqual(sheet[0].length,23);assert.strictEqual(row[C.indexOf('pairs')].length,226);assert.strictEqual(row[C.indexOf('photo_id')],'10');assert.strictEqual(row[C.indexOf('slice')],'sample+draw');
var q=JSON.parse(ctx.doGet().s);
assert.deepStrictEqual(q.done.sort(),[10,12,13,15,16]);assert.deepStrictEqual(q.more.sort(),[11,14]);  // 111, 5 and 7 are observation ids: never in the queue
console.log('ok',q);
