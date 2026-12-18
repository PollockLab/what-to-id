// Food web annotations: appends one row per answer the page sends, and tells the page which photos need no more answers.
// Paste into the project, then Deploy > Manage deployments > edit > New version (keeps the /exec URL).
// Execute as: Me, Who has access: Anyone.
// The page posts JSON as text/plain (no CORS preflight, which Apps Script cannot answer).
// Anyone with the URL can append rows, so rows are validated and kept narrow; a GET returns photo ids only, never answers.

var COLUMNS = ['received', 'observation_id', 'part', 'shared', 'answer', 'is_predator', 'is_prey',
  'is_eating', 'label', 'predator', 'prey', 'seconds', 'saved_at', 'version', 'annotator', 'name',
  // the photo judged and where it sits in the frozen set; added at the end so earlier rows keep their columns
  'photo_id', 'photo_position', 'slice', 'weight', 'pairs', 'in_index', 'manifest'];
var MAX = 500; // longest value kept, longer is cut (the longest pairs value in the frozen set is 226)
// a single answer with one of these labels is asked again
var UNCLEAR = ['cannot_tell'];

function doPost(e) {
  var d;
  try { d = JSON.parse(e.postData.contents); } catch (err) { return out('bad json'); }
  if (!d || !/^\d{1,12}$/.test(String(d.observation_id))) return out('bad observation_id');
  if (d.photo_id != null && d.photo_id !== '' && !/^\d{1,12}$/.test(String(d.photo_id))) return out('bad photo_id');
  var row = COLUMNS.map(function (k) {
    if (k === 'received') return new Date();
    var v = d[k] == null ? '' : String(d[k]).slice(0, MAX);
    return /^[=+\-@]/.test(v) ? "'" + v : v; // a leading = would run as a formula
  });
  var lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    var sh = book().getSheets()[0];
    if (sh.getLastRow() === 0) sh.appendRow(COLUMNS);
    else sh.getRange(1, 1, 1, COLUMNS.length).setValues([COLUMNS]); // a header from an older version gains the new columns
    sh.appendRow(row);
  } finally { lock.releaseLock(); }
  return out('ok');
}

// {done: photo ids that need no more answers, more: photo ids answered but wanting another, board: the top 10 [name, photos answered]}
function doGet() {
  var sh = book().getSheets()[0], n = sh.getLastRow();
  var rows = n > 1 ? sh.getRange(2, 1, n - 1, COLUMNS.length).getValues() : [];
  return ContentService.createTextOutput(JSON.stringify(Object.assign(need(rows), { board: board(rows) }))).setMimeType(ContentService.MimeType.JSON);
}

// retirement: one clear answer is enough; an unclear one asks for a second; two that differ ask for a third; three is the cap.
// Each annotator counts once per photo, with their last answer (rows without an annotator count by part, else each on its own).
function need(rows) {
  var O = COLUMNS.indexOf('observation_id'), L = COLUMNS.indexOf('label'), A = COLUMNS.indexOf('annotator'), P = COLUMNS.indexOf('part');
  var by = {};
  // a card is one photo, so the queue is keyed by photo. Until the first row with a photo id arrives the earlier page is still the live one,
  // and its queue stays keyed by observation; after that, rows without a photo id are left out (an observation id is not a photo id)
  var F = COLUMNS.indexOf('photo_id'), I = rows.some(function (r) { return /^\d+$/.test(String(r[F])); }) ? F : O;
  rows.forEach(function (r, k) {
    if (!/^\d+$/.test(String(r[I]))) return;
    var id = String(r[I]), who = String(r[A] || r[P] || 'row' + k);
    (by[id] = by[id] || {})[who] = String(r[L]);
  });
  var done = [], more = [];
  Object.keys(by).forEach(function (id) {
    var l = Object.keys(by[id]).map(function (w) { return by[id][w]; });
    var ok = l.length >= 3 || l.length === 2 && l[0] === l[1] || l.length === 1 && UNCLEAR.indexOf(l[0]) < 0;
    (ok ? done : more).push(+id);
  });
  return { done: done, more: more };
}

// the mini leaderboard: distinct photos (else observations) answered per typed name, case-insensitive, top 10; names only, never answers
function board(rows) {
  var N = COLUMNS.indexOf('name'), F = COLUMNS.indexOf('photo_id'), O = COLUMNS.indexOf('observation_id'), by = {};
  rows.forEach(function (r) {
    var name = String(r[N]).replace(/^'/, '').trim(), k = name.toLowerCase(), id = String(r[F] || 'o' + r[O]);
    if (!name) return;
    var b = by[k] = by[k] || { name: name, ids: {} };
    b.ids[id] = 1;
  });
  return Object.keys(by).map(function (k) { return [by[k].name, Object.keys(by[k].ids).length]; })
    .sort(function (a, b) { return b[1] - a[1] || (a[0] < b[0] ? -1 : 1); }).slice(0, 10);
}

// The Sheet the script is bound to, else one it made on its first run (a standalone project).
function book() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  if (ss) return ss;
  var p = PropertiesService.getScriptProperties(), id = p.getProperty('sheet');
  if (id) return SpreadsheetApp.openById(id);
  ss = SpreadsheetApp.create('Food web annotations');
  p.setProperty('sheet', ss.getId());
  return ss;
}

// Run once from the editor: authorizes the script and logs the Sheet's link.
function setup() { Logger.log(book().getUrl()); }

function out(s) { return ContentService.createTextOutput(s); }
