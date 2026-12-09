
var $ = function(id){ return document.getElementById(id); };

/* ---------- Tabs ---------- */
function showView(name){
  var views = document.querySelectorAll('.view');
  for(var i=0;i<views.length;i++) views[i].classList.toggle('active', views[i].id==='view-'+name);
  var tabs = document.querySelectorAll('.tab');
  for(var j=0;j<tabs.length;j++) tabs[j].setAttribute('aria-selected', tabs[j].getAttribute('data-view')===name ? 'true':'false');
  window.scrollTo(0, 0);
}
document.querySelectorAll('.tab').forEach(function(t){ t.addEventListener('click', function(){ showView(t.getAttribute('data-view')); }); });
document.querySelectorAll('[data-goto]').forEach(function(b){ b.addEventListener('click', function(){ showView(b.getAttribute('data-goto')); }); });

/* ---------- Formats (Wizards format pages + CR, checked Dec 1, 2026) ---------- */
var FORMATS = {
  commander:{life:40,size:100,exact:true,singleton:true,commander:true,cmdDmg:true,freeMull:0,label:'Commander',legalKey:'commander'},
  brawl:{life:25,size:100,exact:true,singleton:true,commander:true,cmdDmg:false,freeMull:1,label:'Arena Brawl',legalKey:'brawl'},
  standardbrawl:{life:25,size:60,exact:true,singleton:true,commander:true,cmdDmg:false,freeMull:1,label:'Standard Brawl',legalKey:'standardbrawl'},
  standard:{life:20,size:60,exact:false,singleton:false,commander:false,cmdDmg:false,freeMull:0,label:'Standard',legalKey:'standard'},
  modern:{life:20,size:60,exact:false,singleton:false,commander:false,cmdDmg:false,freeMull:0,label:'Modern',legalKey:'modern'},
  pioneer:{life:20,size:60,exact:false,singleton:false,commander:false,cmdDmg:false,freeMull:0,label:'Pioneer',legalKey:'pioneer'},
  pauper:{life:20,size:60,exact:false,singleton:false,commander:false,cmdDmg:false,freeMull:0,label:'Pauper',legalKey:'pauper'},
  legacy:{life:20,size:60,exact:false,singleton:false,commander:false,cmdDmg:false,freeMull:0,label:'Legacy',legalKey:'legacy'},
  limited:{life:20,size:40,exact:false,singleton:false,commander:false,cmdDmg:false,freeMull:0,label:'Limited',legalKey:null}
};
function fmt(){ return FORMATS[G.format]; }

/* ---------- Card database (local index, the Proxxied pattern) ----------
   No runtime calls to the Scryfall API at all: no POST, no GET. Names resolve
   against data that ships with the site. The built-in decks' cards are baked
   into the page; every other card comes from the full index in
   assets/card-index-1.b64 through assets/card-index-4.b64, built at build time from Scryfall's oracle_cards
   bulk file (the file Scryfall itself tells heavy lookup tools to use). The
   index downloads once, from this site's own files, the first time a list
   names a card that is not baked in, and is then held in memory for the
   session. A name the index cannot find is reported as unresolved, never
   replaced with a guess. One honest limit: the index holds one representative
   printing per card (that is what oracle_cards is), so a list that names a
   specific set and collector number still resolves to that representative
   printing. Prices in the index are the snapshot from the bulk file's build
   date; Scryfall notes prices go stale after 24 hours. */
var DB = {};        /* normalized name -> card record */
var DB_MISSING = {};/* normalized name -> true */
/* Seed from the baked-in database (built-in decks): those cards, images
   included, are on the board instantly with no download at all. */
if(typeof BAKED_DB!=='undefined'){ for(var _bk in BAKED_DB) DB[_bk]=BAKED_DB[_bk]; }
function stripAccents(s){ return s.normalize ? s.normalize('NFD').replace(/[\u0300-\u036f]/g,'') : s; }
function dbKey(name){ return stripAccents(String(name).toLowerCase().trim()); }
/* Card images are constructed from the Scryfall printing ID alone (verified
   against the live CDN): no lookup needed just to show a picture. */
function cdnImg(id, version, face){
  if(!id) return null;
  var ext = version==='jpeg' ? 'jpg' : 'webp';
  return 'https://cards.scryfall.io/'+version+'/'+(face||'front')+'/'+id.charAt(0)+'/'+id.charAt(1)+'/'+id+'.'+ext;
}
function imgSet(id){
  if(!id) return null;
  return { thumb:cdnImg(id,'thumb'), grid:cdnImg(id,'grid'), display:cdnImg(id,'display'),
    crop:cdnImg(id,'crop'), art:cdnImg(id,'art'), jpeg:cdnImg(id,'jpeg'),
    back_display:cdnImg(id,'display','back') };
}
/* Turn one bulk-index record into the record shape the board uses. The bulk
   index deliberately omits oracle text (that is what keeps it shippable), so
   text-driven extras only run for the baked-in cards that carry full text. */
function indexRecord(r){
  return { name:r.name, id:r.id, mana_cost:r.mana_cost||'', cmc:(typeof r.cmc==='number'?r.cmc:0),
    type_line:r.type_line||'', oracle_text:'', power:r.power, toughness:r.toughness, loyalty:r.loyalty,
    colors:r.colors||[], color_identity:r.color_identity||[], keywords:r.keywords||[],
    legalities:r.legalities||{}, game_changer:!!r.game_changer,
    prices: r.usd ? {usd:r.usd} : {}, rarity:r.rarity||'', set_name:r.set_name||'', set:r.set||'',
    img: imgSet(r.id), faces: r.faces||null,
    scryfall_uri:r.scryfall_uri||'' };
}
var INDEX_STATE = 'idle'; /* idle | loading | ready | failed */
var INDEX_PROMISE = null;
function ensureIndex(onProgress){
  if(INDEX_STATE==='ready') return Promise.resolve(true);
  if(INDEX_PROMISE) return INDEX_PROMISE;
  INDEX_STATE='loading';
  INDEX_PROMISE = (async function(){
    try{
      if(onProgress) onProgress(0, 1);
      var parts = await Promise.all([1,2,3,4].map(async function(n){
        var partResp = await fetch('assets/card-index-' + n + '.b64');
        if(!partResp.ok) throw new Error('HTTP ' + partResp.status);
        return (await partResp.text()).trim();
      }));
      var resp = await fetch('data:application/octet-stream;base64,' + parts.join(''));
      if(!resp.ok) throw new Error('HTTP '+resp.status);
      var buf = await resp.arrayBuffer();
      var text;
      if(typeof DecompressionStream!=='undefined'){
        var stream = new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'));
        text = await new Response(stream).text();
      } else {
        /* Very old browser without DecompressionStream: the baked-in cards
           still work; outside cards stay unresolved rather than guessed. */
        throw new Error('this browser cannot unpack the card index');
      }
      var idx = JSON.parse(text);
      Object.keys(idx).forEach(function(k){ if(!DB[k]) DB[k]=indexRecord(idx[k]); });
      INDEX_STATE='ready';
      if(onProgress) onProgress(1, 1);
      return true;
    }catch(e){
      INDEX_STATE='failed';
      return false;
    }
  })();
  return INDEX_PROMISE;
}
async function resolveNames(names, onProgress){
  var todo = [], seen = {};
  names.forEach(function(n){ var k=dbKey(n); if(!DB[k] && !DB_MISSING[k] && !seen[k]){ seen[k]=1; todo.push(n); } });
  if(!todo.length) return;
  var ok = await ensureIndex(onProgress);
  todo.forEach(function(n){
    var k=dbKey(n);
    if(DB[k]) return;
    /* Split and double-faced cards: also try the front-face name alone. */
    var front = n.split('//')[0].trim();
    if(front && front!==n && DB[dbKey(front)]){ DB[k]=DB[dbKey(front)]; return; }
    DB_MISSING[k]=true;
  });
  if(!ok) log('The full card index could not be loaded, so cards outside the built-in decks play by name only this session. Nothing was sent anywhere; the index is a file this site serves itself.');
}
function cardData(name){ return DB[dbKey(name)] || null; }
function isLandName(name){
  var d = cardData(name);
  if(d) return d.type_line.indexOf('Land')>=0;
  var n = name.toLowerCase();
  var basics = ['plains','island','swamp','mountain','forest','wastes','snow-covered plains','snow-covered island','snow-covered swamp','snow-covered mountain','snow-covered forest'];
  if(basics.indexOf(n)>=0) return true;
  var hints = ['triome','temple of','pathway',' tower',' tomb','orchard','passage','wilds','expanse','landscape','strand','delta','foothills','heath','mesa','flats','tarn','catacombs','marsh','grave','fountain','pool','crypt','shrine','vents','foundry','courtyard','headquarters','citadel','outpost','refuge','sanctum','grove','canopy','falls','beach','coast','cove','islet','reef','peak','ridge','cliffs','canyon','valley','hollow','fen','bog','moor','steppe','savanna','tundra','taiga','jungle','oasis','quarry','mine','vault','ruins','port','harbor','market','plaza','guildgate','lair','cave','cavern','den','nest','roost','burrows'];
  for(var i=0;i<hints.length;i++){ if(n.indexOf(hints[i])>=0) return true; }
  return false;
}
function isCreature(name){ var d=cardData(name); return d ? d.type_line.indexOf('Creature')>=0 : false; }
function hasKeyword(name, kw){ var d=cardData(name); if(!d) return false; return d.keywords.some(function(k){ return k.toLowerCase()===kw.toLowerCase(); }); }

/* ---------- Deck parsing ---------- */
function parseDecklist(text){
  var lines = text.split(/\r?\n/), cards=[], commander=null, commanders=[], section='deck';
  lines.forEach(function(raw){
    var line = raw.trim(); if(!line) return;
    var low = line.toLowerCase().replace(/:$/,'');
    if(low==='commander'||low==='commanders'){ section='commander'; return; }
    if(low==='deck'||low==='mainboard'||low==='main'){ section='deck'; return; }
    if(low==='sideboard'){ section='side'; return; }
    if(low==='companion'){ section='deck'; return; }
    var m = line.match(/^(\d+)\s*x?\s+(.+)$/);
    var qty=1, name=line;
    if(m){ qty=parseInt(m[1],10); name=m[2]; }
    name = name.replace(/\s*\([A-Za-z0-9]{2,5}\)\s*[\dA-Za-z*-]*\s*$/,'').replace(/\s*\*?[FE]?\*?\s*$/,'').trim();
    if(!name) return;
    if(section==='commander'){ if(!commander) commander=name; commanders.push(name); for(var k=0;k<qty;k++) cards.push({name:name,commander:true}); return; }
    if(section==='side') return;
    for(var i=0;i<qty;i++) cards.push({name:name});
  });
  return {cards:cards, commander:commander, commanders:commanders};
}
