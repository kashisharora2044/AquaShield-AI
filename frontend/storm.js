// Storm: lightning flashes in the sky, plus rain and thunder sound.
// The audio is generated in the browser (Web Audio), so there are no sound files.
(function storm(){
  const btn = document.getElementById('soundBtn');
  const flash = document.querySelector('.lightning');
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)');
  const AudioCtx = window.AudioContext || window.webkitAudioContext;

  let ctx = null, master = null, rain = null, on = false, suspendTimer = null;
  const thunders = new Set();   // thunder that is playing or about to play

  const rand = (a, b) => a + Math.random() * (b - a);

  // A stereo loop of rain: a soft distant wash plus thousands of separate drops
  function makeRain(seconds){
    const sr = ctx.sampleRate, len = sr * seconds, fade = sr;
    const buf = ctx.createBuffer(2, len, sr);
    const left = new Float32Array(len + fade), right = new Float32Array(len + fade);

    [left, right].forEach(d => {
      let soft = 0, low = 0;
      for (let i = 0; i < d.length; i++){
        const w = Math.random() * 2 - 1;
        soft += 0.35 * (w - soft);       // take the harsh top off the noise
        low  += 0.03 * (soft - low);
        d[i] = (soft - low) * 0.11;      // and the boomy bottom
      }
    });

    // Drops: tiny decaying "ticks", mostly faint (far away), a few loud (close by)
    const drops = seconds * 1400;
    for (let n = 0; n < drops; n++){
      const start = Math.floor(Math.random() * (len + fade));
      const size = Math.floor(sr * rand(0.002, 0.012));
      const amp = Math.pow(Math.random(), 5) * 0.45;
      const step = 2 * Math.PI * rand(900, 5000) / sr;
      const pan = Math.random();
      for (let i = 0; i < size && start + i < len + fade; i++){
        const env = Math.exp(-6 * i / size) * Math.min(1, i / 8);
        const v = amp * env * (0.5 * Math.sin(step * i) + (Math.random() - 0.5));
        left[start + i]  += v * (1 - pan);
        right[start + i] += v * pan;
      }
    }

    // Blend the extra second into the start so the loop has no audible seam
    [left, right].forEach((d, ch) => {
      const out = buf.getChannelData(ch);
      out.set(d.subarray(0, len));
      for (let i = 0; i < fade; i++){
        const t = i / fade;
        out[i] = d[i] * Math.sqrt(t) + d[len + i] * Math.sqrt(1 - t);
      }
    });
    return buf;
  }

  // One thunderclap: a few uneven cracks, then a long rolling rumble. Different every time.
  function makeThunder(){
    const sr = ctx.sampleRate, seconds = rand(5, 7), len = Math.floor(sr * seconds);
    const buf = ctx.createBuffer(2, len, sr);
    const rolls = [{ at: 0.05, amp: 1, decay: rand(0.35, 0.6) }];
    for (let i = 0; i < 6; i++){
      rolls.push({ at: rand(0.2, seconds * 0.6), amp: rand(0.25, 0.75), decay: rand(0.3, 1.1) });
    }
    for (let ch = 0; ch < 2; ch++){
      const d = buf.getChannelData(ch);
      let brown = 0, soft = 0;
      for (let i = 0; i < len; i++){
        const t = i / sr, w = Math.random() * 2 - 1;
        brown = (brown + 0.02 * w) / 1.02;
        soft += 0.12 * (w - soft);
        let env = 0;
        for (const r of rolls){
          if (t > r.at) env += r.amp * Math.min(1, (t - r.at) / 0.04) * Math.exp(-(t - r.at) / r.decay);
        }
        const crack = soft * Math.exp(-t / 0.25) * 0.5;
        const tail = Math.min(1, (seconds - t) / 1.5);   // fade out fully
        d[i] = Math.tanh((brown * 2.2 * env + crack) * 1.2) * tail;
      }
    }
    return buf;
  }

  function setup(){
    ctx = new AudioCtx();
    master = ctx.createGain();
    master.gain.value = 0;
    master.connect(ctx.destination);

    rain = ctx.createBufferSource();
    rain.buffer = makeRain(12);
    rain.loop = true;

    // Slow gusts, so the rain swells and eases instead of staying flat
    const gust = ctx.createGain();
    gust.gain.value = 0.9;
    const lfo = ctx.createOscillator();
    const depth = ctx.createGain();
    lfo.frequency.value = 0.07;
    depth.gain.value = 0.15;
    lfo.connect(depth).connect(gust.gain);
    lfo.start();

    rain.connect(gust).connect(master);
    rain.start();
  }

  function thunder(delay){
    const s = ctx.createBufferSource();
    s.buffer = makeThunder();
    const muffle = ctx.createBiquadFilter();   // farther strikes sound duller
    muffle.type = 'lowpass';
    muffle.frequency.value = rand(500, 2200);
    const g = ctx.createGain();
    g.gain.value = rand(0.55, 0.9);
    s.connect(muffle).connect(g).connect(master);
    s.onended = () => thunders.delete(s);
    thunders.add(s);
    s.start(ctx.currentTime + delay);
  }

  function strike(){
    if (document.hidden) return;
    if (!calm.matches){
      flash.classList.remove('strike');
      void flash.offsetWidth;              // restart the animation
      flash.classList.add('strike');
    }
    if (on) thunder(rand(0.4, 1.4));       // sound arrives after the light
  }

  function schedule(){
    setTimeout(() => { strike(); schedule(); }, rand(9000, 20000));
  }

  function setSound(play){
    if (play && !ctx) setup();
    on = play;
    btn.setAttribute('aria-pressed', String(on));
    btn.textContent = on ? '🔊 Storm sound on' : '🔇 Storm sound off';
    if (!ctx) return;
    clearTimeout(suspendTimer);
    master.gain.cancelScheduledValues(ctx.currentTime);
    master.gain.setTargetAtTime(on ? 0.8 : 0, ctx.currentTime, on ? 0.4 : 0.08);
    if (on){
      ctx.resume();
    } else {
      suspendTimer = setTimeout(() => {
        thunders.forEach(s => s.stop());
        thunders.clear();
        ctx.suspend();
      }, 500);
    }
  }

  // Browsers only allow sound after a click, so it starts off
  btn.addEventListener('click', () => {
    setSound(!on);
    if (on) strike();
  });

  // Stop the sound as soon as the person asks for a flood check
  const stop = () => { if (on) setSound(false); };
  document.getElementById('searchBtn').addEventListener('click', stop);
  document.getElementById('checkRiskBtn').addEventListener('click', stop);
  window.addEventListener('aquashield:location', stop);   // Enter, place chips, result list

  document.addEventListener('visibilitychange', () => {
    if (!ctx) return;
    if (document.hidden) ctx.suspend();
    else if (on) ctx.resume();
  });

  if (!AudioCtx) btn.hidden = true;
  setTimeout(strike, 1500);
  schedule();
})();
