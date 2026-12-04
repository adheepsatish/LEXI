/* Shared, same-origin controller transport and launch screen. */
(() => {
  const $ = id => document.getElementById(id);
  function elem(tag, className, text) {
    const n = document.createElement(tag);
    if (className) n.className = className;
    if (text != null) n.textContent = text;
    return n;
  }
  function splash() {
    let seen = false;
    try { seen = sessionStorage.getItem('lexi.intro') === '1'; } catch {}
    if (seen || location.search.includes('overlay=1')) return;
    const shell = elem('div', 'lexi-intro');
    shell.setAttribute('aria-label', 'Loading LEXI');
    const word = elem('strong', 'intro-word', 'LEXI');
    word.append(elem('i', 'intro-star'));
    const skip = elem('button', 'intro-skip', 'Enter now');
    shell.append(word, skip);
    document.body.append(shell);
    const siblings = [...document.body.children].filter(n => n !== shell && !n.inert);
    siblings.forEach(n => n.inert = true);
    const priorFocus = document.activeElement;
    skip.focus({preventScroll:true});
    const finish = () => {
      shell.remove(); siblings.forEach(n => n.inert = false);
      document.removeEventListener('keydown', key);
      if (priorFocus?.isConnected) priorFocus.focus({preventScroll:true});
      try { sessionStorage.setItem('lexi.intro', '1'); } catch {}
    };
    const key = e => { if (e.key === 'Escape') finish(); };
    document.addEventListener('keydown', key); skip.onclick = finish;
    window.setTimeout(() => { if (shell.isConnected) finish(); },
      matchMedia('(prefers-reduced-motion: reduce)').matches ? 240 : 1450);
  }
  async function request(path, options) {
    const response = await fetch(path, {cache:'no-store', ...options});
    const data = await response.json();
    if (!response.ok) {
      const reason = data.detail || data.reasons || data.message || response.statusText;
      throw Error(Array.isArray(reason) ? reason.join(' · ') : typeof reason === 'string' ? reason : JSON.stringify(reason));
    }
    return data;
  }
  const post = (path, body) => request(path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  const say = text => post('/api/command/text', {text});
  function connect(onData, onStatus) {
    let stopped = false, retry, socket, wait = 400;
    function open() {
      if (stopped) return;
      socket = new WebSocket(location.origin.replace(/^http/, 'ws') + '/ws');
      socket.onopen = () => { wait = 400; onStatus(true); };
      socket.onmessage = e => { const snap = JSON.parse(e.data); if (snap.state) onData(snap); };
      socket.onerror = () => socket.close();
      socket.onclose = () => {
        onStatus(false);
        if (!stopped) { retry = setTimeout(open,wait); wait = Math.min(wait * 2,6000); }
      };
    }
    open();
    return () => { stopped = true; clearTimeout(retry); socket.close(); };
  }
  window.Lexi = {$, elem, request, post, say, connect, splash};
})();
