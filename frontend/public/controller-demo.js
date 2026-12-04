(() => {
  const {$, elem, say, post, connect, splash} = Lexi;
  const overlay = new URLSearchParams(location.search).get('overlay') === '1';
  if (overlay) { document.body.classList.add('overlay-mode'); $('overlay').hidden = false; }
  splash();
  let state = {}, handKey, feedKey;
  const label = s => (s || '').replaceAll('_', ' ');
  function display({state: current, history}) {
    state = current;
    const mode = state.mode === 'mock' ? 'Simulated' : 'Phone';
    $('mode').textContent = mode;
    $('mic-status').textContent = state.listening ? 'Listening' : 'Off';
    $('execution').textContent = state.paused ? 'Paused' : 'Ready';
    $('vision-refresh').textContent = Number.isFinite(state.vision_interval_ms)
      ? Math.round(state.vision_interval_ms)+' ms'+(state.mode === 'mock' ? ' · simulated' : '') : '—';
    $('mic').textContent = state.listening ? 'Stop mic' : 'Start mic';
    $('pause').textContent = state.paused ? 'Resume' : 'Pause';
    $('voice-error').textContent = state.voice_error || '';
    $('vision-error').textContent = state.vision_error || '';
    $('elixir').textContent = '◆ ' + (state.elixir ?? '?') + ' / 10';
    $('screen').textContent = 'Screen · ' + label(state.screen || 'unknown');
    $('timing').textContent = mode;
    const hand = JSON.stringify(state.hand);
    if (handKey !== hand) {
      handKey = hand;
      const slots = Array.from({length:4}, (_, i) => {
        const card = state.hand?.find(c => c.slot === i + 1);
        const tile = elem('div');
        tile.append(elem('b', '', card ? '◆ ' + card.cost : '—'), elem('span','',label(card?.name) || 'Unknown'));
        return tile;
      });
      $('hand').replaceChildren(...slots);
    }
    const latest = history?.at(-1);
    const transcript = state.voice_events?.filter(e => e.type === 'transcript' || e.event === 'transcript').at(-1);
    $('overlay-mode').textContent = mode + ' · ' + $('execution').textContent;
    $('overlay-heard').textContent = 'Heard · ' + (transcript?.text || '—');
    $('overlay-latest').textContent = latest ? label(latest.card_name) + ' · ' + latest.status : 'Awaiting a command';
    if (feedKey !== (latest?.event_id || null)) {
      feedKey = latest?.event_id || null;
      const rows = (history || []).slice(-20).reverse().map(h => {
        const row = elem('li');
        const status = elem('span','status',h.status);
        if (['unconfirmed','rejected'].includes(h.status)) status.classList.add('issue');
        row.append(elem('strong','',label(h.card_name)),status,
          elem('small','',[label(h.zone),h.reason,Number.isFinite(h.latency?.total_ms) ? Math.round(h.latency.total_ms)+' ms' : ''].filter(Boolean).join(' · ')));
        return row;
      });
      $('history').replaceChildren(...(rows.length ? rows : [elem('li','','Awaiting the first command.')]));
    }
  }
  async function operate(action) {
    try { await action(); } catch (error) { $('reply').textContent = error.message; }
  }
  $('mic').onclick = () => operate(() => post('/api/' + (state.listening ? 'stop' : 'start')));
  $('pause').onclick = () => operate(() => say(state.paused ? 'resume' : 'pause'));
  $('command-form').onsubmit = e => {
    e.preventDefault(); const phrase = $('command').value.trim();
    if (!phrase) return;
    operate(async () => { await say(phrase); $('reply').textContent = 'Received · ' + phrase; $('command').value = ''; });
  };
  connect(display, online => {
    $('connection').textContent = online ? 'Connected' : 'Reconnecting';
    $('connection').classList.toggle('on',online);
    [$('mic'),$('pause'),$('command'),document.querySelector('.send')].forEach(n => n.disabled = !online);
  });
})();
