(function(){
  'use strict';
  /* Apply to your game: pick a game, then a method; only that game+method's controls show.
     Only the games of the picked version are offered; a version with none shows just the note. */
  var METHODS={soh:[['live','Live bridge'],['json','Copy JSON'],['cmd','Console commands']],ra:[['live','Live bridge'],['cheat','Cheat codes']],pj64:[['live','Live bridge'],['cheat','Cheat codes']],rando:[['rando','Cosmetics JSON']],azahar:[['live','Live bridge']],rando3ds:[['hex3ds','Hex codes']]};
  var GAMES={n64:['soh','ra','pj64','rando'],'3ds':['azahar','rando3ds'],remake:[]};
  var gameSeg=document.getElementById('gameseg'), methSeg=document.getElementById('methodseg'), methRow=document.getElementById('methodrow'), tgt=document.getElementById('liveTarget'), liveOn=document.getElementById('liveOn');
  var saved={};
  try{ saved=JSON.parse(localStorage.getItem('tunicApply')||'{}')||{}; }catch(e){}
  /* game/method are the person's own picks: what is shown falls back when the version doesn't offer them,
     and they are only saved on a click, so a look at another version doesn't lose them */
  var game=saved.game, method=saved.method;
  var TARGETS={soh:'soh',ra:'retroarch',pj64:'pj64',azahar:'azahar'};   /* game -> live target */
  var GAME_OF={soh:'soh',retroarch:'ra',pj64:'pj64',azahar:'azahar'};
  function has(g,m){ return METHODS[g].some(function(x){return x[0]===m;}); }
  function render(){
    var games=GAMES[window.__version];
    document.getElementById('applyNone').hidden=games.length>0;
    document.getElementById('gamerow').hidden=!games.length;
    var g=games.indexOf(game)>=0?game:games[0];
    var m=g&&(has(g,method)?method:METHODS[g][0][0]);
    /* Live off first, while the target still names the game it was connected to (restores SoH / Project64 / Azahar) */
    if(liveOn.checked && games.indexOf(GAME_OF[tgt.value])<0){ liveOn.checked=false; liveOn.dispatchEvent(new Event('change')); }
    [].forEach.call(gameSeg.children,function(b){ var on=b.dataset.game===g; b.hidden=games.indexOf(b.dataset.game)<0; b.classList.toggle('on',on); b.setAttribute('aria-pressed',on); });
    methSeg.textContent='';
    (g?METHODS[g]:[]).forEach(function(x){
      var b=document.createElement('button'); b.type='button'; b.className='modebtn'+(x[0]===m?' on':''); b.dataset.method=x[0]; b.textContent=x[1]; b.setAttribute('aria-pressed',x[0]===m); methSeg.appendChild(b);
    });
    methRow.hidden=!g||METHODS[g].length<2;
    [].forEach.call(document.querySelectorAll('#apply [data-methods]'),function(el){
      el.hidden=el.dataset.methods.split(' ').indexOf(m)<0;
    });
    if(!g) return;
    [].forEach.call(document.querySelectorAll('#apply .agrp[data-game]'),function(el){ el.dataset.game=g; });
    var want=TARGETS[g];
    if(m==='live' && tgt.value!==want){ tgt.value=want; tgt.dispatchEvent(new Event('change')); }
  }
  function save(){ try{ localStorage.setItem('tunicApply',JSON.stringify({game:game,method:method})); }catch(e){} }
  gameSeg.addEventListener('click',function(e){ var b=e.target.closest('button[data-game]'); if(!b) return; game=b.dataset.game; if(!has(game,method)) method=METHODS[game][0][0]; save(); render(); });
  methSeg.addEventListener('click',function(e){ var b=e.target.closest('button[data-method]'); if(!b) return; method=b.dataset.method; save(); render(); });
  window.addEventListener('tunicversion',render);
  render();
})();
