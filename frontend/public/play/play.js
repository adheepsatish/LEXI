(() => {
  'use strict';
  const {$, elem, request, post, say, splash, connect} = Lexi;
  const all = selector => [...document.querySelectorAll(selector)];
  const label = value => String(value ?? '').replaceAll('_',' ');
  const achievements = {
    'First deploy':'Confirm one card deployment.', 'Combo x3':'Confirm three cards in a row.',
    'Unstoppable x10':'Confirm ten cards in a row.', 'Quick draw':'Dispatch a confirmed card in under 400 ms.',
    Navigator:'Visit every bottom tab.', 'Deck master':'Select all five decks.',
    'Iron discipline':'Pause the controller.', 'Hands-free':'Confirm a deployment by voice.'
  };
  const sigils = {valkyrie:'✦',fireball:'☄',hog_rider:'♞',musketeer:'⚜',the_log:'▧',skeletons:'⁙',ice_spirit:'❄',cannon:'◉'};
  const symbol = id => sigils[id] || '◆';
  const emptyRound = () => ({played:0,attempts:0,xp:0,fastest:null});
  const defaults = () => ({xp:0,streak:0,awards:[],tabs:[],decks:[],seen:[],round:emptyRound()});
  let player = defaults();
  try {
    const saved = JSON.parse(localStorage.getItem('lexi.player.v1'));
    if (saved && Number.isFinite(saved.xp) && ['awards','tabs','decks','seen'].every(k => Array.isArray(saved[k])))
      player = {...player,...saved,round:{...emptyRound(),...saved.round}};
  } catch {}
  const save = () => { try { localStorage.setItem('lexi.player.v1',JSON.stringify(player)); } catch {} };
  let meta, state = {}, history = [], connected = false, selected, screen, handKey, feedKey;
  let latestTranscript, modalTrigger, lastEmoteTimer;
  let submission = 0, pendingHeard = null;
  const sessionSeen = new Set(), dispatchTimes = new Map();
  const isUI = h => Boolean(h.action || h.card_name?.startsWith('UI '));
  const actionOf = h => h.action || h.card_name?.replace(/^UI /,'');
  const cardById = id => meta.deck.find(c => c.id === id);
  function toast(text, kind='') {
    const stack = $('toast-stack');
    while (stack.children.length >= 3) stack.firstChild.remove();
    const node = elem('div','toast-item '+kind,text);
    stack.append(node); setTimeout(() => node.remove(),3200);
  }
  function unlock(name, notify=true) {
    if (!player.awards.includes(name)) {
      player.awards.push(name);
      if (notify) toast('Achievement · '+name,'is-achievement');
    }
  }
  function renderPlayer() {
    const progress = player.xp % 100;
    $('player-level').textContent = 'LVL '+(1+Math.floor(player.xp/100));
    $('player-xp-text').textContent = progress+' / 100 XP';
    $('xp-fill').style.width = progress+'%';
    $('xp-progressbar').setAttribute('aria-valuenow',progress);
    $('streak-count').textContent = player.streak;
    $('streak-pill').classList.toggle('is-hot',player.streak >= 3);
    $('achievement-counter').textContent = player.awards.length+'/8';
  }
  async function command(phrase) {
    if (!connected) { toast('Reconnecting to controller','is-error'); return; }
    const current = ++submission;
    pendingHeard = null;
    const heard = $('heard-text');
    heard.removeAttribute('data-status');
    try {
      const response = await say(phrase);
      if (current !== submission) return;
      heard.textContent = response.queued ? 'Queued: '+phrase : phrase;
      if (response.queued) {
        pendingHeard = {phrase, ids:response.card_ids, visibleAt:performance.now()+180};
        setTimeout(updateHeard,185);
      }
    }
    catch (error) { toast(error.message,'is-error'); }
  }
  function updateHeard() {
    if (!pendingHeard || performance.now() < pendingHeard.visibleAt) return;
    const results = pendingHeard.ids.map(id => history.find(h => h.command_id === id && h.status !== 'dispatched'));
    if (!results.every(Boolean)) return;
    const failure = results.find(h => h.status !== 'confirmed');
    const heard = $('heard-text');
    heard.dataset.status = failure ? 'rejected' : 'confirmed';
    heard.textContent = pendingHeard.phrase+' · '+(failure ? failure.reason : 'Confirmed');
    pendingHeard = null;
  }
  function allowed(action) {
    return action.screens.includes(screen === 'battle' ? 'match' : screen);
  }
  function openModal(title, children) {
    if ($('info-modal').hidden) modalTrigger = document.activeElement;
    $('modal-title').textContent = title;
    $('modal-body').replaceChildren(...children);
    $('info-modal').hidden = false; $('app').inert = true;
    $('btn-modal-close').focus({preventScroll:true});
  }
  function closeModal() {
    if ($('info-modal').hidden) return;
    $('info-modal').hidden = true; $('app').inert = false;
    if (modalTrigger?.isConnected) modalTrigger.focus({preventScroll:true});
  }
  function awards() {
    const list = elem('ul');
    Object.entries(achievements).forEach(([name,goal]) => {
      const li = elem('li'); li.append(elem('strong','',(player.awards.includes(name) ? '★ ' : '☆ ')+name), document.createTextNode(' · '+goal)); list.append(li);
    });
    openModal('Achievements',[list]);
  }
  function renderScreen(next) {
    next = next === 'match' ? 'battle' : next === 'home' ? 'lobby' : next;
    if (!next || screen === next) return;
    const known = Boolean($('screen-'+next));
    closeModal(); selected = null; handKey = null; screen = next;
    all('[data-screen]').forEach(n => n.classList.toggle('is-active',n.dataset.screen === next));
    $('unknown-screen').hidden = known;
    all('[data-say]').forEach(btn => {
      const phrase = btn.dataset.say.replace(/^2v2$/, 'two versus two');
      const action = meta.ui_actions.find(a => a.aliases.some(alias => phrase === alias ||
        (a.number !== 'none' && phrase.startsWith(alias+' '))));
      if (!action) return;
      const disabled = !allowed(action);
      btn.disabled = disabled;
      btn.setAttribute('aria-disabled',String(disabled));
      btn.dataset.originalTitle ??= btn.title;
      btn.title = disabled ? 'Not available in '+next : btn.dataset.originalTitle;
    });
    all('[data-tab]').forEach(n => {
      const active = n.dataset.tab === next || (n.dataset.tab === 'lobby' && ['battle','results'].includes(next));
      n.classList.toggle('is-active',active);
      if (active) n.setAttribute('aria-current','page'); else n.removeAttribute('aria-current');
    });
  }
  function chooseCard(id) {
    selected = selected === id ? null : id; handKey = null; renderHand();
    if (selected) $('hand-instruction').textContent = 'Choose a zone for '+cardById(id).say+'.';
  }
  function deploy(zone,id=selected) {
    if (!id) { toast('Select a hand card first.'); return; }
    if (!state.hand?.some(c => c.name === id)) { toast('That card has left the hand.','is-error'); return; }
    command(cardById(id).say+' '+zone.say);
  }
  function renderMeta() {
    const preview = [], details = [];
    meta.deck.forEach(card => {
      const tile = elem('div','mini-card-tile');
      tile.append(elem('span','mini-cost',card.cost),elem('span','sigil',symbol(card.id)),elem('small','',card.say));
      preview.push(tile);
      const detail = elem('article','deck-detail-card');
      const top = elem('div','detail-card-head');
      top.append(elem('span','detail-cost','◆ '+card.cost),elem('span','detail-type',card.type));
      const phrases = elem('div','nickname-pills');
      [...new Set([card.say,...card.nicknames])].forEach(name => phrases.append(elem('span','nick-pill',name)));
      detail.append(top,elem('span','sigil',symbol(card.id)),elem('h2','detail-card-title',label(card.id)),phrases); details.push(detail);
    });
    $('lobby-deck-preview').replaceChildren(...preview); $('cards-deck-grid').replaceChildren(...details);
    $('drop-zones-layer').replaceChildren(...meta.locations.map(zone => {
      const btn = elem('button','drop-zone',zone.say);
      btn.style.left = zone.x*100+'%'; btn.style.top = zone.y*100+'%'; btn.dataset.zone = zone.id;
      btn.onclick = () => deploy(zone);
      btn.ondragover = e => { if (e.dataTransfer.types.includes('text/lexi-card')) { e.preventDefault(); btn.classList.add('is-drag-over'); } };
      btn.ondragleave = () => btn.classList.remove('is-drag-over');
      btn.ondrop = e => { e.preventDefault(); btn.classList.remove('is-drag-over'); deploy(zone,e.dataTransfer.getData('text/lexi-card')); };
      return btn;
    }));
    all('[data-utility]').forEach(btn => { const action = meta.ui_actions.find(a => a.id === 'open_'+btn.dataset.utility); if (action) btn.dataset.say = action.say; });
  }
  function renderHand() {
    if (!meta) return;
    const hand = state.hand || [];
    if (!hand.some(c => c.name === selected)) selected = null;
    const key = JSON.stringify([hand,state.elixir,state.paused,selected]);
    if (key === handKey) return;
    handKey = key;
    $('arena-board').classList.toggle('has-selected-card',!!selected);
    if (!selected) $('hand-instruction').textContent = 'Tap a card then a zone, drag to deploy, or say a card and zone.';
    const oldFocus = document.activeElement.dataset.card;
    $('battle-hand').replaceChildren(...Array.from({length:4},(_,i) => {
      const card = hand.find(c => c.slot === i+1);
      const btn = elem('button','hand-card');
      if (!card) { btn.disabled = true; btn.classList.add('empty-slot'); btn.setAttribute('aria-label','Empty slot'); return btn; }
      const affordable = state.elixir != null && state.elixir >= card.cost;
      btn.dataset.card = card.name;
      btn.disabled = !affordable || state.paused;
      btn.draggable = !btn.disabled;
      btn.classList.toggle('is-unaffordable',!affordable); btn.classList.toggle('is-selected',selected === card.name);
      btn.setAttribute('aria-pressed',String(selected === card.name));
      btn.setAttribute('aria-label',label(card.name)+', '+card.cost+' elixir');
      btn.append(elem('span','card-cost-gem',card.cost),elem('span','sigil',symbol(card.name)),elem('span','card-say-label',label(card.name)));
      btn.onclick = () => chooseCard(card.name);
      btn.ondragstart = e => { e.dataTransfer.setData('text/lexi-card',card.name); e.dataTransfer.effectAllowed = 'copy'; };
      return btn;
    }));
    if (oldFocus) all('[data-card]').find(n => n.dataset.card === oldFocus)?.focus({preventScroll:true});
    $('elixir-value').textContent = state.elixir ?? '?';
    all('.elixir-seg').forEach((n,i) => n.classList.toggle('is-filled',i < (state.elixir || 0)));
  }
  function mark(h) {
    const loc = meta.locations.find(l => l.id === h.zone);
    if (!loc) return;
    const marker = elem('span','zone-marker is-'+(h.status === 'unconfirmed'?'rejected':h.status),label(h.card_name)+' · '+h.status);
    marker.style.left = loc.x*100+'%'; marker.style.top = loc.y*100+'%';
    $('arena-markers-layer').append(marker); setTimeout(() => marker.remove(),1600);
  }
  function renderFeed() {
    const key = history.at(-1)?.event_id;
    if (key === feedKey) return;
    feedKey = key;
    const groups = [], latest = new Map();
    for (const item of history) {
      const key = JSON.stringify([item.card_name,item.number,item.zone,item.reason]);
      const previous = latest.get(key);
      if (item.status === 'rejected' && previous && item.timestamp - previous.timestamp <= 3) {
        previous.count++;
        previous.timestamp = item.timestamp;
        continue;
      }
      const group = {...item,count:1};
      groups.push(group);
      if (item.status === 'rejected') latest.set(key,group);
    }
    const entries = groups.slice(-18).reverse().map(h => {
      const li = elem('li','play-item'), top = elem('div','play-item-top');
      top.append(elem('strong','',label(h.card_name)),elem('span','play-status status-'+h.status,h.status+(h.count>1?' ×'+h.count:'')));
      const latency = state.mode === 'mock' ? 'sim' : Number.isFinite(h.latency?.total_ms) ? Math.round(h.latency.total_ms)+' ms' : '';
      li.append(top,elem('div','play-item-meta',[label(h.zone),h.reason,latency].filter(Boolean).join(' · ')));
      return li;
    });
    $('plays-feed-list').replaceChildren(...(entries.length ? entries : [elem('li','plays-empty','Awaiting the first command.')]));
  }
  function renderResults() {
    const r = player.round;
    $('res-cards-played').textContent = r.played;
    $('res-accuracy').textContent = r.attempts ? Math.round(100*r.played/r.attempts)+'%' : '—';
    $('res-fastest-latency').textContent = r.fastest == null ? '—' : Math.round(r.fastest)+' ms';
    $('res-latency-note').textContent = state.mode === 'mock' ? '(simulated)' : '';
    $('res-xp-earned').textContent = '+'+r.xp+' XP';
    const crowns = state.crowns ?? (state.mode === 'mock' ? Math.min(3,r.played) : null);
    $('results-crowns').title = state.mode === 'mock' ? 'Simulated crowns · one per confirmed play, up to three' : (crowns == null ? 'Crown count unavailable' : 'Crowns earned');
    $('results-crowns').setAttribute('aria-label',$('results-crowns').title);
    all('[data-crown]').forEach(n => n.classList.toggle('is-earned',crowns != null && +n.dataset.crown <= crowns));
  }
  function account(h,fresh) {
    const key = h.command_id+'|'+h.status;
    const ms = h.latency?.total_ms;
    if (h.status === 'dispatched' && Number.isFinite(ms)) {
      dispatchTimes.set(h.command_id,ms);
      if (dispatchTimes.size > 256) dispatchTimes.delete(dispatchTimes.keys().next().value);
    }
    if (h.status === 'dispatched' || player.seen.includes(key)) return;
    player.seen = [...player.seen.slice(-511),key];
    const ui = isUI(h), action = actionOf(h), ok = h.status === 'confirmed';
    if (ui && ok && ['start_battle','training_camp','mode_2v2','party_mode','friendly_battle','play_again'].includes(action)) player.round = emptyRound();
    if (!ui) player.round.attempts++;
    if (ok) {
      let gain = ui ? 10 : h.source === 'voice' ? 20 : 15;
      if (!ui) {
        player.streak++; player.round.played++;
        if (player.streak >= 3) { gain += 5; unlock('Combo x3',fresh); }
        if (player.streak >= 10) unlock('Unstoppable x10',fresh);
        unlock('First deploy',fresh); if (h.source === 'voice') unlock('Hands-free',fresh);
        const dispatch = dispatchTimes.get(h.command_id);
        if (Number.isFinite(dispatch)) {
          player.round.fastest = Math.min(player.round.fastest ?? Infinity,dispatch);
          if (state.mode !== 'mock' && dispatch < 400) unlock('Quick draw',fresh);
        }
      }
      if (ui && action.startsWith('tab_') && !player.tabs.includes(action)) player.tabs.push(action);
      if (ui && action === 'select_deck' && !player.decks.includes(h.number)) player.decks.push(h.number);
      if (player.tabs.length >= 5) unlock('Navigator',fresh);
      if (player.decks.length >= 5) unlock('Deck master',fresh);
      player.xp += gain; player.round.xp += gain;
    } else if (!ui) player.streak = 0;
    save();
  }
  function uiEffect(h) {
    const a = actionOf(h), num = h.number;
    const routes = {start_battle:'battle',training_camp:'battle',mode_2v2:'battle',
      party_mode:'battle',friendly_battle:'battle',play_again:'battle',leave:'results',
      tab_home:'lobby',tab_shop:'shop',tab_cards:'cards',tab_clan:'clan',tab_events:'events'};
    if (routes[a]) { if (state.mode === 'mock') renderScreen(routes[a]); return; }
    if (a === 'close' || a === 'back' || a === 'ok') {
      closeModal();
      if (state.mode === 'mock') renderScreen(state.screen);
      return;
    }
    if (['open_profile','open_quests','open_trophy_road'].includes(a)) { awards(); return; }
    if (a === 'open_battle_log') { openModal('Battle log',[...$('plays-feed-list').children].map(n => n.cloneNode(true))); return; }
    if (a === 'open_settings') { const link = elem('a','','Open controller dashboard'); link.href='/'; openModal('Voice & audio',[elem('p','',state.voice_error || (state.listening ? 'Microphone listening.' : 'Microphone off.')),link]); return; }
    if (a === 'emote') {
      const bubble = $('arena-emote-bubble'); bubble.hidden = false; bubble.textContent = ['✦','👍','♛','⚔'][num-1] || '✦';
      clearTimeout(lastEmoteTimer); lastEmoteTimer = setTimeout(() => bubble.hidden = true,1500); return;
    }
    if (a.startsWith('scroll_')) {
      const amount = ['scroll_up','scroll_left'].includes(a) ? -260 : 260;
      window.scrollBy({[['scroll_left','scroll_right'].includes(a) ? 'left':'top']:amount,
        behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'}); return;
    }
    if (['select_chest','open_chest'].includes(a)) {
      const status = $('chest-status-'+(num || 1));
      if (status) { status.textContent = a === 'open_chest'?'OPENED':'SELECTED'; status.closest('button').classList.add('is-opened'); }
    }
    toast(label(a)+(num == null ? '' : ' '+num));
  }
  let initial = true;
  function display(snapshot) {
    if (snapshot.state.mode === 'phone') { location.replace('/'); return; }
    state = snapshot.state; history = snapshot.history || [];
    // Reconnects and phone captures restore the authoritative screen. In simulation
    // a click and a spoken phrase navigate via the same confirmed history item.
    if (initial || state.mode !== 'mock') renderScreen(state.screen);
    renderFeed();
    for (const h of history) {
      if (sessionSeen.has(h.event_id)) continue;
      sessionSeen.add(h.event_id);
      if (sessionSeen.size > 2048) sessionSeen.delete(sessionSeen.values().next().value);
      account(h,!initial);
      if (!initial && h.status !== 'dispatched') {
        if (isUI(h) && h.status === 'confirmed') uiEffect(h);
        if (!isUI(h)) mark(h);
        if (h.status !== 'confirmed') toast(h.reason || h.status,'is-error');
      }
    }
    if (state.paused && !player.awards.includes('Iron discipline')) { unlock('Iron discipline',!initial); save(); }
    const transcript = (state.voice_events || []).filter(e => e.type === 'transcript' || e.event === 'transcript').at(-1);
    if (transcript && !pendingHeard && JSON.stringify(transcript) !== latestTranscript) {
      $('heard-text').removeAttribute('data-status');
      latestTranscript = JSON.stringify(transcript); $('heard-text').textContent = transcript.text;
      $('heard-text').classList.toggle('is-partial',transcript.partial === true || transcript.final === false);
    }
    const deck = state.deck_number || 1;
    $('active-deck-label').textContent = '#'+deck;
    all('[data-deck]').forEach(n => { n.classList.toggle('is-selected',+n.dataset.deck === deck); n.setAttribute('aria-pressed',String(+n.dataset.deck === deck)); });
    $('mic-label').textContent = state.listening ? 'MIC ON' : 'MIC OFF';
    $('btn-mic').classList.toggle('is-listening',state.listening); $('btn-mic').setAttribute('aria-pressed',String(state.listening));
    $('btn-mic').title = state.voice_error || 'Toggle microphone';
    $('pause-label').textContent = state.paused ? 'RESUME' : 'PAUSE';
    $('btn-pause').classList.toggle('is-paused',state.paused); $('btn-pause').setAttribute('aria-pressed',String(state.paused));
    $('mode-badge').textContent = state.mode === 'mock' ? 'SIMULATED' : 'PHONE';
    $('feed-latency-mode').textContent = state.mode === 'mock' ? 'Simulated' : 'Measured';
    updateHeard(); renderHand(); renderPlayer(); renderResults(); initial = false;
  }
  splash();
  const unknown = elem('p','panel-card','Game screen unknown. Waiting for a recognised frame.'); unknown.id='unknown-screen'; unknown.hidden=true; $('screen-stage').append(unknown);
  document.addEventListener('click',e => { const btn = e.target.closest('[data-say]'); if (btn) command(btn.dataset.say); });
  $('btn-pause').onclick = () => command(state.paused ? 'resume':'pause');
  $('btn-mic').onclick = async () => { try { await post('/api/'+(state.listening ? 'stop':'start')); } catch(error) { toast(error.message,'is-error'); } };
  $('cmd-form').onsubmit = e => { e.preventDefault(); const phrase = $('cmd-input').value.trim(); if (phrase) { command(phrase); $('cmd-input').value=''; } };
  document.addEventListener('keydown',e => {
    if (e.key === 'Escape' && !$('info-modal').hidden) {
      closeModal();
      if (connected && !state.paused && allowed(meta.ui_actions.find(a => a.id === 'close'))) command('close');
    }
    if (e.key === 'Tab' && !$('info-modal').hidden) {
      const buttons = [...$('info-modal').querySelectorAll('button,a[href]')];
      const first = buttons[0], last = buttons.at(-1);
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });
  async function start() {
    try {
      meta = await request('/api/play/meta'); renderMeta();
      connect(display,online => { connected=online; if (!online) { initial=true; $('mode-badge').textContent='RECONNECTING'; } });
    } catch(error) { $('heard-text').textContent = 'Controller unavailable · '+error.message; setTimeout(start,3000); }
  }
  start();
})();
