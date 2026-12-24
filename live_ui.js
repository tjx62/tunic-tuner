(function(){
  'use strict';
  /* Live update: picker -> bridge (tools/live_bridge.py, HTTP) -> RetroArch network commands, SoH's Sail remote, a Project64 script or Azahar's RPC server. */
  var X=window.TunicExport, on=document.getElementById('liveOn'), st=document.getElementById('liveStatus'), urlEl=document.getElementById('liveUrl'), tgt=document.getElementById('liveTarget');
  /* served by the Bridge app itself (/picker/): that app is the bridge */
  var loc=window.location; if(loc&&/^\/picker\//.test(loc.pathname)&&loc.protocol==='http:') urlEl.value=loc.origin;
  try{ var u=localStorage.getItem('tunicBridge'); if(u) urlEl.value=u; var t0=localStorage.getItem('tunicLiveTarget'); if(t0==='soh'||t0==='retroarch'||t0==='pj64'||t0==='azahar') tgt.value=t0; }catch(e){}
  var current=tgt.value;   /* the game Live is connected to, for restoring it after a change */
  var timer=null, pollT=null, inflight=false, pending=false, last=null, THROTTLE=60;
  var refused=null;   /* why the bridge last answered 501 (the game can't take colors), until a send works */
  /* following: `seen` is the bridge's last known colors; `seq` moves with every change of ours, so that a
     GET /state asked before it is thrown away. */
  var sending=Promise.resolve();
  var C=window.TunicChat, seen=null, seq=0, followT=null, following=false, run=0, FOLLOW_MS=1000;
  function base(){ return urlEl.value.replace(/\/+$/,''); }
  var getEl=document.getElementById('liveGet');
  /* noBridge: nothing answered, so offer the app download next to the message */
  /* A hosted https page (not localhost) calling the bridge on this computer: the browser may block it. Say what to do. */
  window.tunicBridgeDown=function(){
    var l=window.location||{}, h=l.hostname, hosted=l.protocol==='https:' && h!=='localhost' && h!=='127.0.0.1' && h!=='[::1]';
    return hosted ? 'Bridge not reachable. If the Bridge app is running, allow this site to reach apps on this device (Chrome/Edge/Firefox: the address-bar prompt, or Site settings). Safari can\'t do this from the hosted page: use the local picker.'
                  : 'Bridge not found (start the Tunic Bridge app)';
  };
  function say(t,c,noBridge){ st.textContent=t; st.className=c||''; getEl.hidden=!noBridge; }
  function body(){ return JSON.stringify(X.tunicHexes(window.tunicColors)); }
  function send(){
    if(!on.checked) return;
    if(inflight){ pending=true; return; }
    var b=body(), mine=run; inflight=true; pending=false; seq++;
    sending=fetch(base()+'/colors?target='+tgt.value,{method:'POST',headers:{'Content-Type':'application/json'},body:b}).then(function(r){
      if(r.status===501) return r.json().then(function(j){
        if(mine===run&&on.checked){ refused=j.error; say(refused,'bad'); }
        throw new Error('unsupported');
      });
      if(!r.ok) throw new Error('http'); last=b; refused=null;
      if(seen){ var sent=JSON.parse(b); Object.keys(sent).forEach(function(k){ seen[k]=sent[k].toLowerCase(); }); }
    }).catch(function(){ last=null; }).then(function(){ inflight=false; if(pending) send(); });
  }
  function onChange(){
    if(following) return;   /* these colors came from the game */
    seq++;
    if(!on.checked||timer) return;
    timer=setTimeout(function(){ timer=null; send(); },THROTTLE);  /* trailing throttle: latest color only */
  }
  function poll(){
    if(!on.checked) return;
    fetch(base()+'/status',{cache:'no-store'}).then(function(r){return r.json();}).then(function(j){
      if(!on.checked) return;
      if(tgt.value==='azahar') azaharStatus(j);
      else if(tgt.value==='pj64') pj64Status(j);
      else if(tgt.value==='soh'){
        if(j.sail===false){ last=null; say('Bridge has no Sail port (43384 busy?)','bad'); }
        else if(j.soh){ say('Connected to Ship of Harkinian','ok'); if(last!==body()) send(); }
        else { last=null; say('Waiting for SoH (Network > Sail > Enable)','bad'); }
      } else retroarchStatus(j);
    }).catch(function(){ if(on.checked){ last=null; say(window.tunicBridgeDown(),'bad',true); } })
    .then(function(){ if(on.checked) pollT=setTimeout(poll,tgt.value==='soh'?1000:2000); });
  }
  /* /status: retroarch = RetroArch answers; retroarch_game.state = ready (message names the build) |
     unsupported | waiting (no game) | no_answer. An older bridge sends no retroarch_game. */
  function retroarchStatus(j){
    var game=j.retroarch&&j.retroarch_game, state=game&&game.state;
    if(!j.retroarch){ last=null; say('RetroArch not found (network commands on? game running?)','bad'); }
    else if(state==='unsupported'){ last=null; say('RetroArch: '+game.message,'bad'); }
    else if(state==='waiting'){ last=null; say('RetroArch connected, no game yet (start Ocarina of Time)','bad'); }
    else {
      say(state==='ready'?'RetroArch connected: '+game.message.replace('Ocarina of Time','OoT'):'Connected','ok');
      if(last!==body()) send();
    }
  }
  /* /status: azahar = Azahar answers; azahar_game.state = ready | waiting (no save loaded, or an area is
     loading: the bridge paints as soon as Link is there) | unsupported | offline */
  function azaharStatus(j){
    var game=j.azahar&&j.azahar_game, state=game&&game.state;
    if(state==='ready'||state==='waiting'){
      if(refused) say(refused,'bad');
      else if(state==='ready') say('Azahar: connected','ok');
      else say('Azahar: waiting for Link (load a save)','bad');
      if(last!==body()) send();
      return;
    }
    last=null; refused=null;
    if(state==='unsupported') say('Azahar: unsupported version. '+game.message,'bad');
    else if(j.azahar===undefined) say('This bridge has no Azahar support (update it)','bad');
    else say('Azahar: game not found (RPC server on? game running?)','bad');
  }
  /* /status: pj64 = the script running in Project64 is connected to the bridge */
  function pj64Status(j){
    if(j.pj64){
      if(refused) say(refused,'bad'); else say('Connected to Project64','ok');
      if(last!==body()) send();
      return;
    }
    last=null; refused=null;
    if(j.pj64===undefined) say('This bridge has no Project64 support (update it)','bad');
    else say('Project64 not found (in 4.x: Debugger > Scripts, run tunic-bridge.js)','bad');
  }
  /* SoH, Project64 and Azahar can put the game's own colors back; RetroArch can't */
  function restore(target){
    if(target==='retroarch') return Promise.resolve(null);
    seq++;
    var url=base()+'/restore?target='+target;
    /* a color still on its way must land first */
    return sending.then(function(){ return fetch(url,{method:'POST'}); }).then(function(r){
      seq++; seen=null;
      if(r.ok) return null;
      return r.json().then(function(j){ return j.error; });
    }).catch(function(){ seq++; seen=null; return window.tunicBridgeDown(); });
  }
  /* Live goes off too, or the next poll could paint the picked color straight back */
  document.getElementById('liveRestore').addEventListener('click',function(){
    on.checked=false; stop(); say('Restoring…');
    var mine=run;
    restore(tgt.value).then(function(err){
      if(mine===run&&!on.checked) say(err||"Off. The game's own colors are back",err?'bad':'');
    });
  });
  /* The picker follows the bridge: colors chat chose show up here. Never while the user is changing them. */
  function follow(mine){
    if(mine!==run||!on.checked) return;
    var asked=seq;
    fetch(base()+'/state',{cache:'no-store'}).then(function(r){ if(!r.ok) throw new Error('http'); return r.json(); }).then(function(j){
      if(mine!==run||asked!==seq||timer||inflight||pending||window.tunicColors.busy()) return;  /* look again next time */
      var next=C.followPicker(window.tunicColors,C.stateChanges(seen,j.colors));
      seen=j.colors;
      if(!next) return;
      following=true;
      try{ window.tunicColors.set(next); } finally { following=false; }
      if(last!==null) last=body();   /* don't send them straight back */
    }).catch(function(){ if(mine===run) seen=null; })
    .then(function(){ if(mine===run&&on.checked) followT=setTimeout(function(){follow(mine);},FOLLOW_MS); });
  }
  function startFollow(){ run++; clearTimeout(followT); seen=null; follow(run); }
  function stop(){ run++; clearTimeout(followT); seen=null; clearTimeout(pollT); clearTimeout(timer); timer=null; last=null; pending=false; refused=null; }
  on.addEventListener('change',function(){
    stop();
    if(on.checked){ say('Connecting…'); poll(); startFollow(); } else { say('Off'); restore(tgt.value); }
  });
  tgt.addEventListener('change',function(){
    try{localStorage.setItem('tunicLiveTarget',tgt.value);}catch(e){}
    var before=current; current=tgt.value;
    /* a change of game while Live is on is between the N64 games (a change of version turns Live off first) */
    if(on.checked){ stop(); restore(before); say('Connecting…'); poll(); startFollow(); }
  });
  urlEl.addEventListener('change',function(){ try{localStorage.setItem('tunicBridge',urlEl.value);}catch(e){} if(on.checked){ clearTimeout(pollT); last=null; poll(); startFollow(); } });
  window.tunicColors.addEventListener('change',onChange);
})();
