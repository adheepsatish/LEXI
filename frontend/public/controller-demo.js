(() => {
  const {$, elem, say, post, request, connect, splash} = Lexi;
  const icons = {
    battle:'M5 3l15 15-2 2L3 5V3h2zm14 0h2v2l-6 6m-5 4l-5 5-2-2 5-5',
    game:'M7 7h10c3 0 4 3 5 10 0 3-3 4-5 1l-2-2H9l-2 2c-2 3-5 2-5-1 1-7 2-10 5-10zm0 3v4m-2-2h4m7-1h.1m2 3h.1',
    command:'M5 7h14M5 12h14M5 17h9', chart:'M3 4v16h18M7 15l4-6 4 3 5-7',
    mic:'M9 5a3 3 0 016 0v7a3 3 0 01-6 0zm-4 7a7 7 0 0014 0m-7 7v3m-4 0h8',
    phone:'M7 2h10a2 2 0 012 2v16a2 2 0 01-2 2H7a2 2 0 01-2-2V4a2 2 0 012-2zm3 17h4',
    settings:'M3 6h18M3 17h18M8 3v6m8 5v6', scan:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6m4-3h10',
    expand:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6'
  };
  for (const icon of document.querySelectorAll('[data-icon]')) {
    const ns='http://www.w3.org/2000/svg', svg=document.createElementNS(ns,'svg'), path=document.createElementNS(ns,'path');
    svg.setAttribute('viewBox','0 0 24 24'); svg.setAttribute('aria-hidden','true');
    path.setAttribute('d',icons[icon.dataset.icon]); svg.append(path); icon.append(svg);
  }
  const overlay = new URLSearchParams(location.search).get('overlay') === '1';
  if (overlay) { document.body.classList.add('overlay-mode'); $('overlay').hidden=false; }
  splash();
  let state = {}, history = [], serial = '', online = false, url, timer, generation=0, pulling=false;
  let tracked=[], lastHand='', lastHistory='', lastTranscript=null;
  const nice = value => String(value || '').replaceAll('_',' ');
  const feedback = message => $('feedback').textContent=message;
  function clearFrame() {
    $('frame').hidden=true; $('frame').removeAttribute('src');
    if (url) URL.revokeObjectURL(url);
    url=null; $('placeholder').hidden=false;
    document.querySelector('.device').classList.remove('online');
  }
  function resetFeed() {
    generation++; clearTimeout(timer); pulling=false; clearFrame();
  }
  async function pull() {
    if (overlay || pulling || !online || document.hidden || (!serial && state.mode !== 'phone')) return;
    const epoch=generation;
    pulling=true;
    try {
      const response=await fetch('/api/phone/frame?serial='+encodeURIComponent(serial),{
        cache:'no-store',headers:{'X-Lexi-Preview':'1'},signal:AbortSignal.timeout(7000)
      });
      if (!response.ok) throw Error((await response.json()).detail || 'Capture unavailable');
      const blob=await response.blob();
      if (epoch!==generation) return;
      const next=URL.createObjectURL(blob), previous=url;
      $('frame').src=next; url=next; $('frame').hidden=false; $('placeholder').hidden=true;
      if (previous) URL.revokeObjectURL(previous);
      document.querySelector('.device').classList.add('online');
      $('feed-state').textContent=state.mode==='phone'?'Live':'Preview';
      $('device').textContent=state.mode==='phone'?state.phone_serial:serial;
    } catch(error) {
      if (epoch!==generation) return;
      clearFrame(); $('screen-title').textContent='Waiting for phone screen';
      $('screen-hint').textContent=error.message; $('feed-state').textContent='Unavailable';
      $('device').textContent='Device settings';
    } finally {
      if (epoch===generation) {
        clearTimeout(timer);
        timer=setTimeout(() => { pulling=false; pull(); },url && state.mode==='phone'?65:350);
      }
    }
  }
  document.addEventListener('visibilitychange',()=>{ if (!document.hidden) pull(); });
  function preview(id) {
    resetFeed(); serial=id; $('feed-source').textContent='USB preview · read only'; pull();
  }
  function drawHand() {
    const img=$('frame');
    if (!img.naturalWidth || img.hidden || state.mode!=='phone' || !state.vision_fresh) return;
    for (const canvas of $('hand').querySelectorAll('canvas')) {
      const rect=state.hand_regions?.[Number(canvas.dataset.slot)-1];
      if (!rect) continue;
      const [l,t,r,b]=rect;
      canvas.getContext('2d').drawImage(img,l*img.naturalWidth,t*img.naturalHeight,
        (r-l)*img.naturalWidth,(b-t)*img.naturalHeight,0,0,canvas.width,canvas.height);
    }
  }
  $('frame').onload=drawHand;
  $('connect').onclick=async()=>{
    if (state.mode==='phone') {resetFeed(); pull(); return;}
    $('connect').disabled=true;
    try {
      const {devices}=await request('/api/phone/devices');
      const ready=devices.filter(d=>d.status==='device');
      if (!ready.length) throw Error(devices.length?'Unlock the phone and authorize USB debugging.':'No device found. Check the USB cable and USB debugging.');
      $('devices').replaceChildren(new Option('Select a phone',''),...ready.map(d=>new Option(d.model,d.serial)));
      $('devices').hidden=ready.length===1;
      if (ready.length===1) preview(ready[0].serial);
      else $('screen-hint').textContent='Select the phone to preview.';
    } catch(error) { $('screen-hint').textContent=error.message; }
    finally { $('connect').disabled=false; }
  };
  $('devices').onchange=e=>preview(e.target.value);
  $('fullscreen').onclick=()=>document.fullscreenElement?document.exitFullscreen():$('viewport').requestFullscreen().catch(e=>feedback(e.message));
  for (const b of document.querySelectorAll('[data-setup]')) b.onclick=()=>$('setup').showModal();
  $('enable-phone').onclick=async()=>{
    $('enable-phone').disabled=true;
    $('setup-message').textContent='Checking calibration and waiting for the first frame…';
    try {
      const headers={'X-Lexi-Phone-Input':'enable'};
      if (serial) headers['X-Lexi-Device']=serial;
      await request('/api/phone/enable',{method:'POST',headers});
      $('setup-message').textContent='Phone input enabled.'; $('setup').close();
    } catch(error){ $('setup-message').textContent=error.message; }
    finally { $('enable-phone').disabled=false; }
  };
  $('disable-phone').onclick=async()=>{
    try {await post('/api/phone/disable'); $('setup-message').textContent='Phone input off.';}
    catch(error){$('setup-message').textContent=error.message;}
  };
  document.querySelectorAll('nav a[href^="#"]').forEach(a=>a.onclick=()=>{
    document.querySelectorAll('nav a').forEach(link=>link.classList.toggle('active',link.hash===a.hash));
  });
  function showResults() {
    if (!tracked.length) return;
    const matches=tracked.map(id=>history.findLast(h=>h.command_id===id && h.status!=='dispatched'));
    if (matches.every(Boolean)) {
      feedback(matches.map(h=>nice(h.card_name)+' · '+h.status+' · '+h.reason).join(' / ')); tracked=[];
    }
  }
  function display(snapshot) {
    if(state.mode && state.mode!==snapshot.state.mode) {
      resetFeed(); serial=''; tracked=[]; lastTranscript=null; $('heard').textContent='Waiting for speech';
      $('screen-title').textContent='Connect your phone'; $('feed-state').textContent='Standby';
      $('device').textContent='Device settings'; $('feed-source').textContent='USB mirror';
    }
    state=snapshot.state; history=snapshot.history||[];
    const phone=state.mode==='phone', valid=phone && state.vision_fresh && !state.vision_error;
    document.querySelector('.practice').hidden=phone;
    document.querySelector('.practice-mobile').hidden=phone;
    $('enable-phone').hidden=phone; $('disable-phone').hidden=!phone;
    $('connect').textContent=phone?'Retry capture':'Find USB device';
    const commands=phone && online;
    if (phone && !overlay) { $('feed-source').textContent='Calibrated capture'; pull(); }
    $('scene').textContent=valid?nice(state.screen):'—';
    $('refresh').textContent=valid && Number.isFinite(state.vision_interval_ms)?Math.round(state.vision_interval_ms)+' ms':'—';
    $('input-state').textContent=phone?(state.paused?'Paused':'Enabled'):'Off';
    const elixir=valid?state.elixir:null;
    $('elixir').textContent=(elixir??'—')+' / 10'; $('bar').value=elixir??0;
    const hand=valid?state.hand:[];
    if (JSON.stringify(hand)!==lastHand) {
      lastHand=JSON.stringify(hand);
      $('hand').replaceChildren(...Array.from({length:4},(_,i)=>{
        const c=hand.find(v=>v.slot===i+1);
        const slot=elem('div','slot'+(c?'':' empty'),c?nice(c.name):'—');
        slot.setAttribute('aria-label',c?c.name+', '+c.cost+' elixir':'Empty slot');
        if (c) {
          const crop=elem('canvas'); crop.width=72; crop.height=88; crop.dataset.slot=c.slot;
          crop.setAttribute('aria-hidden','true'); slot.prepend(crop);
          slot.append(elem('small','',c.cost+' elixir'));
        }
        return slot;
      }));
      drawHand();
    }
    $('mic').disabled=!commands; $('pause').disabled=!commands;
    $('command').disabled=$('send').disabled=!commands;
    $('mic').title=state.voice_error || (phone?'Toggle offline microphone':'Enable calibrated phone input in Device settings');
    $('mic').textContent=state.listening?'Stop microphone':'Start microphone';
    $('pause').textContent=state.paused?'Resume':'Pause';
    $('mic-status').textContent=phone && state.listening?'Listening':'Off';
    const levels=phone && state.listening ? (state.mic_levels||[]) : [];
    const bars=$('wave').children;
    $('wave').classList.toggle('listening',levels.length>0);
    for(let i=0;i<bars.length;i++) {
      const level=levels[i-bars.length+levels.length]||0;
      bars[i].style.height=(2+Math.min(1,Math.sqrt(level)*2)*25)+'px';
    }
    const transcript=phone && state.voice_events.findLast(e=>e.type==='transcript');
    if (transcript && lastTranscript!==transcript.text) {
      lastTranscript=transcript.text; $('heard').textContent=transcript.text.replaceAll('[unk]','(unclear)');
    }
    const items=phone?history:[];
    if (lastHistory!==(items.at(-1)?.event_id||'empty')) {
      lastHistory=items.at(-1)?.event_id||'empty';
      $('count').textContent=items.filter(h=>h.status!=='dispatched').length;
      $('events').replaceChildren(...(items.length?items.slice(-12).reverse().map(h=>{
        const li=elem('li','',nice(h.card_name)+' '+nice(h.zone));
        li.append(elem('small','',h.status+' · '+h.reason)); return li;
      }):[elem('li','muted','No phone actions yet.')]));
    }
    showResults();
    $('overlay-mode').textContent=phone?'Phone input':'Simulated controller';
    $('overlay-heard').textContent=transcript?.text||'Waiting for speech';
    $('overlay-latest').textContent=history.at(-1)?.reason||'No commands yet';
  }
  for(let i=0;i<31;i++) {
    $('wave').append(elem('span'));
  }
  $('mic').onclick=async()=>{try {await post('/api/'+(state.listening?'stop':'start'));}
    catch(e){feedback(e.message);$('mic').title=e.message;}};
  $('pause').onclick=async()=>{try{await say(state.paused?'resume':'pause');}catch(e){feedback(e.message);}};
  $('command-form').onsubmit=async e=>{
    e.preventDefault(); const phrase=$('command').value.trim(); if (!phrase) return;
    try {const result=await say(phrase); tracked=result.command_ids||[]; feedback('Queued · '+phrase); showResults();}
    catch(err){feedback(err.message);}
  };
  request('/api/play/meta').then(meta=>{
    for(const c of meta.deck) $('card').add(new Option(c.say,c.say));
    for(const z of meta.locations) $('zone').add(new Option(z.say,z.say));
  }).catch(e=>feedback(e.message));
  $('compose').onclick=()=>{const phrase=$('card').value+' '+$('zone').value;
    $('command').value=phrase; if (!$('command').disabled) $('command').focus(); else feedback('Practice phrase · '+phrase);};
  connect(display,connected=>{online=connected; $('connection').textContent=connected?'Controller online':'Reconnecting';
    $('connection').classList.toggle('on',connected);
    if (!connected){resetFeed(); $('feed-state').textContent='Offline'; $('mic').disabled=$('pause').disabled=$('command').disabled=$('send').disabled=true;}
  });
})();
