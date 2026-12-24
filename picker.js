(function(){
  'use strict';
  function el(tag,cls,text){ var e=document.createElement(tag); if(cls) e.className=cls; if(text!==undefined) e.textContent=text; return e; }
  var SIZE=448, HALF=SIZE/2, RAD=206, DISP=224, K=DISP/SIZE;

  /* ---------- color math ---------- */
  function hsvToRgb(h,s,v){
    h=((h%360)+360)%360;
    var c=v*s, x=c*(1-Math.abs((h/60)%2-1)), m=v-c, r,g,b;
    if(h<60){r=c;g=x;b=0}else if(h<120){r=x;g=c;b=0}
    else if(h<180){r=0;g=c;b=x}else if(h<240){r=0;g=x;b=c}
    else if(h<300){r=x;g=0;b=c}else{r=c;g=0;b=x}
    return [Math.round((r+m)*255),Math.round((g+m)*255),Math.round((b+m)*255)];
  }
  function rgbToHsv(r,g,b){
    r/=255;g/=255;b/=255;
    var M=Math.max(r,g,b), m=Math.min(r,g,b), d=M-m, h=0;
    if(d){
      if(M===r) h=60*(((g-b)/d)%6);
      else if(M===g) h=60*((b-r)/d+2);
      else h=60*((r-g)/d+4);
      if(h<0) h+=360;
    }
    return [h, M?d/M:0, M];
  }
  function toHex(r,g,b){return((r<<16)|(g<<8)|b).toString(16).toLowerCase().padStart(6,'0');}
  function parseHex(s){
    var m=/^([0-9a-f]{6})$/i.exec(String(s).trim().replace(/^#/,''));
    if(!m) return null;
    var v=parseInt(m[1],16);
    return [(v>>16)&255,(v>>8)&255,v&255];
  }

  /* ---------- elements ---------- */
  var cvs=document.getElementById('wheel'), ctx=cvs.getContext('2d');
  var dot=document.getElementById('dot');
  var valInput=document.getElementById('val');
  var hexInput=document.getElementById('hex');
  var hexrow=document.getElementById('hexrow');
  var chipRaw=document.getElementById('chipRaw'), chipQ=document.getElementById('chipQ');
  var hexRawEl=document.getElementById('hexRaw'), hexQEl=document.getElementById('hexQ');
  var presetsEl=document.getElementById('presets');
  var state={h:95,s:.76,v:.61};

  /* ---------- N64 / 3DS / Remake version ---------- */
  var VERS=['n64','3ds','remake'];
  var NOTES={
    remake:'Remake colors are tuned by eye against in-game screenshots, so the game may look a little different.'
  };
  function readSaved(){try{return localStorage.getItem('tunicVersion');}catch(e){return null;}}
  function saveVer(v){try{localStorage.setItem('tunicVersion',v);}catch(e){}}
  var urlVer=new URLSearchParams(location.search).get('version');
  urlVer=urlVer&&urlVer.toLowerCase();
  var version=VERS.indexOf(urlVer)>=0?urlVer:(VERS.indexOf(readSaved())>=0?readSaved():'n64');
  window.__version=version;

  /* ---------- wheel base (hue ring + saturation radius, v=1) ---------- */
  var base=document.createElement('canvas'); base.width=SIZE; base.height=SIZE;
  (function(){
    var g=base.getContext('2d'), img=g.createImageData(SIZE,SIZE), d=img.data;
    for(var y=0;y<SIZE;y++){
      for(var x=0;x<SIZE;x++){
        var dx=x+.5-HALF, dy=y+.5-HALF, dist=Math.sqrt(dx*dx+dy*dy);
        var i=(y*SIZE+x)*4, a=dist>RAD?0:Math.max(0,Math.min(255,(RAD-dist)*255/1.4));
        if(a>0){
          var ang=Math.atan2(dy,dx)*180/Math.PI+360; if(ang>=360)ang-=360;
          var rgb=hsvToRgb(ang,Math.min(1,dist/RAD),1);
          d[i]=rgb[0]; d[i+1]=rgb[1]; d[i+2]=rgb[2];
        }
        d[i+3]=a;
      }
    }
    g.putImageData(img,0,0);
  })();

  var wheelV=null; // brightness the wheel was last drawn at: hue/saturation moves don't change it
  function renderWheel(){
    if(wheelV===state.v) return;
    wheelV=state.v;
    ctx.globalCompositeOperation='source-over';
    ctx.clearRect(0,0,SIZE,SIZE);
    ctx.drawImage(base,0,0);
    var g=Math.round(255*state.v);
    ctx.save();
    ctx.beginPath(); ctx.arc(HALF,HALF,RAD+2,0,Math.PI*2); ctx.clip();
    ctx.globalCompositeOperation='multiply';
    ctx.fillStyle='rgb('+g+','+g+','+g+')';
    ctx.fillRect(0,0,SIZE,SIZE);
    ctx.restore();
    ctx.globalCompositeOperation='source-over';
  }

  function moveDot(){
    var a=state.h*Math.PI/180, r=state.s*RAD;
    dot.style.left=(DISP/2+Math.cos(a)*r*K)+'px';
    dot.style.top=(DISP/2+Math.sin(a)*r*K)+'px';
  }

  /* ---------- tunicColors: shared state for other panels ----------
     window.tunicColors is an EventTarget: {mode:'same'|'different', kokiri, goron, zora}
     as '#rrggbb' (the picked "Donated" color, which is also the exact in-game color on N64 and 3DS). In 'same'
     mode all three are equal. Also .selected (slot being edited, 'different' mode only).
     Listen with tunicColors.addEventListener('change', e => e.detail) — fires on every
     picker move, mode switch and slot switch; detail is a plain snapshot copy. */
  var SLOTS=['kokiri','goron','zora'];
  var sharedHex='#3b9b24', slotHex={kokiri:'#3b9b24',goron:'#b02818',zora:'#2762c4'};
  var tmode='same', selSlot='kokiri';
  var tunicColors=new EventTarget();
  Object.defineProperties(tunicColors,{
    mode:{get:function(){return tmode;},enumerable:true},
    selected:{get:function(){return tmode==='different'?selSlot:null;},enumerable:true},
    kokiri:{get:function(){return tmode==='same'?sharedHex:slotHex.kokiri;},enumerable:true},
    goron:{get:function(){return tmode==='same'?sharedHex:slotHex.goron;},enumerable:true},
    zora:{get:function(){return tmode==='same'?sharedHex:slotHex.zora;},enumerable:true}
  });
  window.tunicColors=tunicColors;
  /* set({mode, selected, kokiri, goron, zora}) shows colors that came from the game (chat). */
  tunicColors.set=function(next){
    tmode=next.mode==='same'?'same':'different';
    if(tmode==='same') sharedHex=next.kokiri;
    SLOTS.forEach(function(k){ slotHex[k]=next[k]; });
    if(next.selected) selSlot=next.selected;
    document.querySelector('input[name=tmode][value='+tmode+']').checked=true;
    loadCurrent();
  };
  /* true while the user is mid-drag or half way through typing a hex */
  tunicColors.busy=function(){
    return dragging||sliding||!!pickFrame||(document.activeElement===hexInput&&hexInput.value.trim().length!==6);
  };
  function emitColors(){
    tunicColors.dispatchEvent(new CustomEvent('change',{detail:{mode:tunicColors.mode,selected:tunicColors.selected,kokiri:tunicColors.kokiri,goron:tunicColors.goron,zora:tunicColors.zora}}));
  }
  function curHex(){return tmode==='same'?sharedHex:slotHex[selSlot];}

  /* ---------- apply ---------- */
  function apply(commit){
    while(state.h>=360) state.h-=360; while(state.h<0) state.h+=360;
    state.s=Math.max(0,Math.min(1,state.s));
    state.v=Math.max(0,Math.min(1,state.v));
    var rgb=hsvToRgb(state.h,state.s,state.v);
    var hexD=toHex(rgb[0],rgb[1],rgb[2]);
    var hexG=hexD; // both games use the 8-bit hex exactly (N64 verified in emulation, TP-35)
    chipRaw.style.background='#'+hexD;  chipQ.style.background='#'+hexG;
    hexRawEl.textContent='#'+hexD;      hexQEl.textContent='#'+hexG;
    hexRawEl.className=''; hexQEl.className='';
    if(commit){
      if(tmode==='same') sharedHex='#'+hexD; else slotHex[selSlot]='#'+hexD;
      paintSlots(); emitColors();
    }
    window.__pendingTunic = hexG;
    if(window.__tunicApply) window.__tunicApply(hexG);
    if(document.activeElement!==hexInput) hexInput.value=hexD;
  }
  function refresh(commit){ cancelPick(); renderWheel(); moveDot(); apply(commit!==false); }
  /* wheel drags: the dot moves on every event, the rest at most once per frame */
  var pickFrame=0;
  function cancelPick(){ if(pickFrame){cancelAnimationFrame(pickFrame); pickFrame=0;} }
  function queuePick(){ if(!pickFrame) pickFrame=requestAnimationFrame(function(){pickFrame=0; apply(true);}); }
  function flushPick(){ if(pickFrame){cancelPick(); apply(true);} }
  var slotsEl=document.getElementById('slots'), slotBtns={};
  SLOTS.forEach(function(k){
    var b=document.createElement('button'); b.type='button'; b.className='slot';
    b.appendChild(el('span','sw')); b.appendChild(el('span','',k.charAt(0).toUpperCase()+k.slice(1))); b.appendChild(el('code'));
    b.addEventListener('click',function(){flushPick();selSlot=k;loadCurrent();});
    slotsEl.appendChild(b); slotBtns[k]=b;
  });
  function paintSlots(){
    slotsEl.hidden=tmode!=='different';
    SLOTS.forEach(function(k){
      var b=slotBtns[k];
      b.classList.toggle('on',k===selSlot); b.setAttribute('aria-pressed',k===selSlot?'true':'false');
      b.firstChild.style.background=slotHex[k]; b.lastChild.textContent=slotHex[k].toUpperCase();
    });
  }
  /* put the selected target's color into the picker without rewriting it */
  function loadCurrent(){
    cancelPick();
    var rgb=parseHex(curHex()), hsv=rgbToHsv(rgb[0],rgb[1],rgb[2]);
    state.h=hsv[0]; state.s=hsv[1]; state.v=hsv[2]; valInput.value=Math.round(state.v*100);
    hexrow.classList.remove('err');
    renderWheel(); moveDot(); apply(false);
    if(document.activeElement===hexInput) hexInput.value=curHex().slice(1);
    paintSlots(); emitColors();
  }
  Array.prototype.forEach.call(document.querySelectorAll('input[name=tmode]'),function(r){
    r.addEventListener('change',function(){ if(r.checked){flushPick();tmode=r.value;loadCurrent();} });
  });
  function paintVersionUI(){
    VERS.forEach(function(v){
      var b=document.getElementById('ver-'+v);
      b.classList.toggle('on',v===version); b.setAttribute('aria-pressed',v===version?'true':'false');
    });
    var note=document.getElementById('vernote');
    note.textContent=NOTES[version]||'';
    note.hidden=!NOTES[version];
    window.dispatchEvent(new Event('tunicversion'));
  }
  function setVersion(v,persist){
    if(VERS.indexOf(v)<0) return;
    var prev=version; version=v; window.__version=v;
    paintVersionUI(); apply(false);
    if(persist){
      saveVer(v);
      try{var u=new URL(location.href); u.searchParams.set('version',v); history.replaceState(null,'',u);}catch(e){}
    }
    if(window.__switchModels){
      window.__switchModels(v).then(function(ok){ if(!ok && version===v){ version=prev; window.__version=prev; paintVersionUI(); apply(false); saveVer(prev); } });
    }
  }
  window.__versionFailed=function(v){ version=v; window.__version=v; paintVersionUI(); apply(false); };
  VERS.forEach(function(v){ document.getElementById('ver-'+v).addEventListener('click',function(){ setVersion(v,true); }); });
  function setHSV(h,s,v){ state.h=h; state.s=s; state.v=v; refresh(); }
  function setFromHex(str){
    var rgb=parseHex(str); if(!rgb) return false;
    var hsv=rgbToHsv(rgb[0],rgb[1],rgb[2]);
    setHSV(hsv[0],hsv[1],hsv[2]);
    return true;
  }

  /* ---------- wheel events ---------- */
  var dragging=false, sliding=false;
  function pick(e){
    var rect=cvs.getBoundingClientRect();
    var x=(e.clientX-rect.left)*(SIZE/rect.width)-HALF;
    var y=(e.clientY-rect.top)*(SIZE/rect.height)-HALF;
    var dist=Math.sqrt(x*x+y*y);
    state.h=Math.atan2(y,x)*180/Math.PI+360; if(state.h>=360) state.h-=360;
    state.s=Math.min(1,dist/RAD);
    moveDot(); queuePick();
  }
  cvs.addEventListener('pointerdown',function(e){dragging=true;cvs.setPointerCapture(e.pointerId);pick(e);});
  cvs.addEventListener('pointermove',function(e){if(dragging)pick(e);});
  cvs.addEventListener('pointerup',function(){dragging=false;flushPick();});
  cvs.addEventListener('pointercancel',function(){dragging=false;flushPick();});

  valInput.addEventListener('input',function(){state.v=valInput.value/100;refresh();});
  valInput.addEventListener('pointerdown',function(){sliding=true;});
  ['pointerup','pointercancel'].forEach(function(n){ window.addEventListener(n,function(){sliding=false;}); });

  /* ---------- hex input ---------- */
  hexInput.addEventListener('input',function(){
    var v=hexInput.value.trim();
    if(/^[0-9a-f]{6}$/i.test(v)){
      hexrow.classList.remove('err');
      setFromHex(v);
    }
  });
  hexInput.addEventListener('keydown',function(e){
    if(e.key!=='Enter')return;
    var v=hexInput.value.trim();
    if(!setFromHex(v)){hexrow.classList.add('err');}
    else{hexrow.classList.remove('err');hexInput.blur();}
  });

  /* ---------- presets ---------- */
  var presets=[
    {name:'Kokiri',hex:'3b9b24'},
    {name:'Goron',hex:'b02818'},
    {name:'Zora',hex:'2762c4'},
    {name:'White',hex:'f2f2f2'},
    {name:'Black',hex:'1e1e1e'},
    {name:'Gold',hex:'e3c874'}
  ];
  presets.forEach(function(p){
    var b=document.createElement('button');
    b.className='preset'; b.type='button';
    var dot=el('span','dot'); dot.style.background='#'+p.hex; b.appendChild(dot); b.appendChild(document.createTextNode(p.name));
    b.addEventListener('click',function(){hexrow.classList.remove('err');setFromHex(p.hex);});
    presetsEl.appendChild(b);
  });

  /* ---------- random ---------- */
  document.getElementById('random').addEventListener('click',function(){
    hexrow.classList.remove('err');
    setHSV(Math.random()*360, .3+Math.random()*.7, .45+Math.random()*.55);
  });

  /* ---------- copy ---------- */
  window.tunicCopy=copy;
  function copy(text,btn){
    function done(ok){
      var old=btn.textContent;
      btn.textContent=ok?'Copied ✓':'Copy failed';
      setTimeout(function(){btn.textContent=old;},1200);
    }
    if(navigator.clipboard&&navigator.clipboard.writeText){
      navigator.clipboard.writeText(text).then(function(){done(true);},function(){fallback();});
    } else fallback();
    function fallback(){
      try{
        var t=document.createElement('textarea');
        t.value=text; document.body.appendChild(t); t.select();
        var ok=document.execCommand('copy');
        document.body.removeChild(t); done(ok);
      }catch(err){done(false);}
    }
  }
  document.getElementById('copyRaw').addEventListener('click',function(){copy(hexRawEl.textContent,this);});

  /* ---------- init ---------- */
  valInput.value=Math.round(state.v*100);
  paintVersionUI();
  paintSlots();
  setFromHex('3b9b24');
})();
