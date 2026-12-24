(function(){
  function el(tag,cls,text){ var e=document.createElement(tag); if(cls) e.className=cls; if(text!==undefined) e.textContent=text; return e; }
  function btn(text,k){ var b=el('button','act',text); b.type='button'; if(k) b.dataset.k=k; return b; }
  var X=window.TunicExport, rowsEl=document.getElementById('xrows'), jsonEl=document.getElementById('xjson'), modeEl=document.getElementById('xmode'), rows={};
  X.TUNICS.forEach(function(t){
    var r=document.createElement('div'); r.className='xrow';
    r.appendChild(el('span','chip')); r.appendChild(el('span','lab',t.name)); r.appendChild(el('code')); r.appendChild(btn('Copy'));
    rowsEl.appendChild(r); rows[t.key]=r;
    r.lastChild.addEventListener('click',function(){ window.tunicCopy(r.querySelector('code').textContent,this); });
  });
  document.getElementById('xcopyAll').addEventListener('click',function(){ window.tunicCopy(jsonEl.textContent,this); });
  function render(){
    var st=window.tunicColors, hex=X.tunicHexes(st);
    modeEl.textContent=st.mode==='same'?'All three fields get the same hex.':'Each field gets its own hex.';
    X.TUNICS.forEach(function(t){ var r=rows[t.key]; r.firstChild.style.background=hex[t.key]; r.querySelector('code').textContent=hex[t.key]; });
    jsonEl.textContent=X.cosmeticsJson(st);
    cheatEl.textContent=X.gamesharkText(st);
  }
  function save(name,text,btn){
    try{
      var a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([text],{type:'text/plain'})); a.download=name;
      document.body.appendChild(a); a.click(); document.body.removeChild(a); setTimeout(function(){URL.revokeObjectURL(a.href);},1000);
      var o=btn.textContent; btn.textContent='Saved'; setTimeout(function(){btn.textContent=o;},1200);
    }catch(e){}
  }
  var cheatEl=document.getElementById('xcheat');
  document.getElementById('xcopyGs').addEventListener('click',function(){ window.tunicCopy(cheatEl.textContent,this); });
  document.getElementById('xdlRa').addEventListener('click',function(){ save('Ocarina of Time (U) (V1.2) tunics.cht',X.retroarchCht(window.tunicColors),this); });
  document.getElementById('xdlPj').addEventListener('click',function(){ save('Ocarina of Time (U) (V1.2) tunics.cht',X.project64Cht(window.tunicColors),this); });
  window.tunicColors.addEventListener('change',render);
  render();
  /* Ship of Harkinian block */
  var sr=document.getElementById('sohrows'), sj=document.getElementById('sohjson'), sm=document.getElementById('sohmode'), srows={};
  X.TUNICS.forEach(function(t){
    var r=document.createElement('div'); r.className='xrow';
    r.appendChild(el('span','chip')); r.appendChild(el('span','lab',t.name)); r.appendChild(el('code')); r.appendChild(btn('JSON','json')); r.appendChild(btn('Commands','cmd'));
    sr.appendChild(r); srows[t.key]=r;
    r.querySelectorAll('button').forEach(function(b){
      b.addEventListener('click',function(){
        var st=window.tunicColors;
        window.tunicCopy(b.dataset.k==='json'?X.sohConfigJson(st,[t.key]):X.sohCommands(st,[t.key]),b);
      });
    });
  });
  document.getElementById('sohCopyJson').addEventListener('click',function(){ window.tunicCopy(sj.textContent,this); });
  document.getElementById('sohCopyCmd').addEventListener('click',function(){ window.tunicCopy(X.sohCommands(window.tunicColors),this); });
  function renderSoh(){
    var st=window.tunicColors, hex=X.tunicHexes(st);
    sm.textContent=st.mode==='same'?'All three entries get the same color.':'Each entry gets its own color.';
    X.TUNICS.forEach(function(t){ var r=srows[t.key]; r.firstChild.style.background=hex[t.key]; r.querySelector('code').textContent=hex[t.key]; });
    sj.textContent=X.sohConfigJson(st);
  }
  window.tunicColors.addEventListener('change',renderSoh);
  renderSoh();
  /* OoT3D Randomizer block: its keyboard takes the 6 digits without the # */
  var r3=document.getElementById('rows3ds'), m3=document.getElementById('mode3ds'), rows3={};
  X.TUNICS.forEach(function(t){
    var r=document.createElement('div'); r.className='xrow';
    r.appendChild(el('span','chip')); r.appendChild(el('span','lab',t.name)); r.appendChild(el('code')); r.appendChild(btn('Copy'));
    r3.appendChild(r); rows3[t.key]=r;
    r.lastChild.addEventListener('click',function(){ window.tunicCopy(r.querySelector('code').textContent,this); });
  });
  function render3ds(){
    var st=window.tunicColors, hex=X.tunicHexes(st);
    m3.textContent=st.mode==='same'?'All three settings get the same hex.':'Each setting gets its own hex.';
    X.TUNICS.forEach(function(t){ var r=rows3[t.key]; r.firstChild.style.background=hex[t.key]; r.querySelector('code').textContent=hex[t.key].replace('#',''); });
  }
  window.tunicColors.addEventListener('change',render3ds);
  render3ds();
})();
