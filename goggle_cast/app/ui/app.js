(() => {
  'use strict';
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const SVG = 'http://www.w3.org/2000/svg';
  const CAPTURE = {
    gfxcapture: 'Windows Graphics Capture', ddagrab: 'Desktop Duplication',
    screencapturekit: 'ScreenCaptureKit', avfoundation: 'AVFoundation',
  };
  const NAMES = { capture: CAPTURE };
  // each preset is a frame rate with the highest bitrate tested at that rate
  const PRESETS = { smooth: { label: 'Smooth', fps: 100 }, balanced: { label: 'Balanced', fps: 75 }, sharp: { label: 'Sharp', fps: 60 } };
  const BASIC = [
    { key: 'source', label: 'Source', kind: 'segment', windows: true,
      info: 'Display sends a whole screen. Window sends one app, such as your sim, so pop-ups and other apps never show in the goggles.' },
    { key: 'display_index', label: 'Display', kind: 'display', source: 'display' },
    { key: 'window', label: 'Window', kind: 'window', windows: true, source: 'window',
      info: 'The app to stream. GoggleCast remembers the program, so it finds the window again when you restart the game.' },
    { key: 'quality', label: 'Quality', kind: 'segment',
      info: 'Smooth sends 100 frames a second for the lowest delay. Sharp sends 60 with more detail in each frame. Balanced is in between. Fine-tune under Advanced.' },
    { key: 'show_cursor', label: 'Mouse pointer', kind: 'switch' },
    { key: 'fill', label: 'Fill goggles', kind: 'switch', windows: true,
      info: 'Crops the edges of screens that aren’t 16:9, such as 1920 × 1200, so the picture fills the goggles instead of showing black bars.' },
    { key: 'auto_start', label: 'Start automatically', kind: 'switch',
      info: 'Starts streaming when the goggles are plugged in, and tries again after you reconnect them. After you press Stop, it waits until you replug the goggles.' },
    { key: 'start_with_windows', label: 'Start with Windows', kind: 'switch', windows: true,
      info: 'Opens GoggleCast in the system tray when you sign in, so streaming starts whenever you plug in the goggles.' },
  ];
  // the other engine options keep their tested defaults
  const ADVANCED = [
    { key: 'capture', label: 'Capture method', kind: 'select', windows: true, source: 'display',
      info: 'Windows Graphics Capture scales the picture on the GPU. Desktop Duplication scales it on the CPU. Try it if screen capture fails.' },
    { key: 'fps', label: 'Frame rate', kind: 'segment',
      info: 'Frames sent to the goggles each second. At the same bitrate, a higher frame rate leaves less data for each frame.' },
    { key: 'bitrate_mbps', label: 'Bitrate', kind: 'select',
      info: 'Video data sent each second. Automatic selects the highest bitrate tested at the chosen frame rate.' },
  ];
  // headline and recovery for each problem the engine reports
  const PROBLEMS = {
    virtual_flight: ['Waiting for DJI Virtual Flight', 'On the goggles, go to More > DJI Virtual Flight. Streaming starts when it opens.'],
    unplugged: ['Goggles disconnected', 'Reconnect the cable. Streaming resumes when the goggles are back.'],
    slow_link: ['The USB connection is too slow', 'Unplug the cable and plug it in again. If it repeats, try another port or cable.'],
    rejected: ['The goggles refused the stream', 'On the goggles, leave Virtual Flight and open it again. Then start streaming.'],
    unsupported: ['These goggles are not supported', 'GoggleCast supports DJI Goggles 2 and DJI Goggles Integra.'],
    no_reply: ['The goggles stopped answering', 'Turn the goggles off and on, reconnect the cable, and open More > DJI Virtual Flight. GoggleCast keeps trying.'],
    oversize: ['Frames are too large for the goggles', 'Select a lower bitrate, and then start streaming.'],
    no_video: ['The display stopped sending frames', 'Check that the display is on, and then start streaming.'],
    no_window: ['Waiting for your window', null],
    encoder: ['Screen capture failed', null],
    other: ['Streaming stopped', null],
  };
  const BUSY = { checking: ['Starting', 'Checking screen capture.'], connecting: ['Connecting to the goggles', ''],
    ready: ['Connecting to the goggles', ''] };
  const GUIDE = {
    welcome: ['Fly your sim in your goggles', 'GoggleCast sends this computer’s screen to DJI Goggles 2 or DJI Goggles Integra over a USB cable. Liftoff, Uncrashed, or anything else on screen.'],
    driver: ['Install the DJI USB driver', 'Install DJI Assistant 2 (Consumer Drones Series). It includes the USB driver for the goggles.'],
    screen: ['Allow screen recording', 'GoggleCast needs permission to send this Mac’s screen. Turn it on in System Settings, and then reopen the app.'],
    cable: ['Connect the goggles', 'Use a USB-A to USB-C data cable, with the USB-A end in this computer. Then power the goggles on.'],
    display: ['Choose a display', 'The goggles show one display. Select the one to send.'],
    flight: ['Open DJI Virtual Flight', 'On the goggles, go to More > DJI Virtual Flight and wait for it to load. Then start streaming.'],
    done: ['You’re live', 'Put the goggles on and launch your sim. To stop or change settings, come back to this window.'],
  };
  const params = new URLSearchParams(location.search);
  const calm = matchMedia('(prefers-reduced-motion: reduce)');

  let api, snap, toastTimer, painted, scenes = 0;
  const drawn = {}, controls = {};
  const guide = { open: false, step: 'welcome' };

  function el(tag, props = {}, ...children) {
    const node = props.svg ? document.createElementNS(SVG, tag) : document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key === 'svg') continue;
      if (key === 'text') node.textContent = value;
      else if (key in node && !props.svg) node[key] = value;
      else node.setAttribute(key, value);
    }
    node.append(...children);
    return node;
  }
  // redraw a region only when its data changes, so focus and open menus survive polling
  function once(key, signature, draw) {
    const text = JSON.stringify(signature);
    if (drawn[key] !== text) { drawn[key] = text; draw(); }
  }
  function morph(change) {
    if (document.startViewTransition && !calm.matches) document.startViewTransition(change);
    else change();
  }
  function toast(text) {
    const node = $('#toast');
    node.textContent = text;
    node.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { node.hidden = true; }, 2600);
  }
  const active = s => !['idle', 'error'].includes(s.phase);
  const firmware = d => (d.version ? `Firmware ${d.version}` : `Firmware build ${d.build}`);
  const untested = d => `Firmware build ${d.build} hasn't been tested with GoggleCast.`;
  const start = () => api.start().then(refresh), stop = () => api.stop().then(refresh);

  // one drawing of the goggles for every state; while streaming, the lenses show the screen
  function scene() {
    const id = `scene${++scenes}`;
    const desk = '<rect class="wall" width="200" height="126"/><rect class="win" x="16" y="14" width="104" height="70" rx="6"/>'
      + '<path class="line" d="M28 32h56M28 44h80M28 56h44"/><rect class="win" x="98" y="50" width="86" height="54" rx="6"/>'
      + '<path class="line" d="M110 68h46M110 80h60"/><rect class="dock" x="60" y="110" width="80" height="10" rx="5"/>'
      + '<path class="cursor" d="M0 0v16l4.2-3.8 2.8 6.3 2.6-1.2-2.7-6.1H12z"/>';
    const holder = el('div');
    holder.innerHTML = `<svg class="scene" viewBox="384 40 216 176" role="img">
      <defs>
        <clipPath id="${id}-left"><circle cx="451.2" cy="105.8" r="25.4"/></clipPath>
        <clipPath id="${id}-right"><circle cx="530.4" cy="105.8" r="25.4"/></clipPath>
      </defs>
      <path class="visor" d="M398.4 92.6c0-19.8 13.2-33 33-33h118.8c19.8 0 33 13.2 33 33V119c0 23.1-16.5 39.6-39.6 39.6-13.2 0-23.1-6.6-29.7-16.5l-6.6-9.9a19.8 19.8 0 0 0-33 0l-6.6 9.9c-6.6 9.9-16.5 16.5-29.7 16.5-23.1 0-39.6-16.5-39.6-39.6z"/>
      <circle class="lens" cx="451.2" cy="105.8" r="26.4"/><circle class="lens" cx="530.4" cy="105.8" r="26.4"/>
      <g class="view" clip-path="url(#${id}-left)"><g transform="translate(409.2 79.3) scale(.42)">${desk}</g></g>
      <g class="view" clip-path="url(#${id}-right)"><g transform="translate(488.4 79.3) scale(.42)">${desk}</g></g>
      <circle cx="451.2" cy="105.8" r="26.4"/><circle cx="530.4" cy="105.8" r="26.4"/>
      <g class="tag"><rect x="401" y="178" width="180" height="30" rx="15"/><text x="491" y="198">More &gt; DJI Virtual Flight</text></g>
      <g class="badge driver"><circle cx="584" cy="58" r="13"/><path d="M584 51v8M584 64.5v.2"/></g>
      <g class="badge fault"><circle cx="584" cy="58" r="13"/><path d="M584 51v8M584 64.5v.2"/></g>
    </svg>`;
    return holder.firstElementChild;
  }

  function model(s) {
    const o = s.options, c = s.checks, phase = s.phase, problem = s.problem || {};
    const display = s.displays.find(d => d.index === o.display_index) || s.displays[0];
    const bitrate = o.bitrate_mbps ?? s.choices.bitrates[o.fps].auto;
    const live = phase === 'streaming', failed = phase === 'error';
    const fault = failed || phase === 'waiting' ? (PROBLEMS[problem.code] || PROBLEMS.other) : null;
    const cableFault = ['unplugged', 'slow_link'].includes(problem.code) && phase === 'waiting';

    let headline, subline, look, action = { label: 'Start streaming', kind: 'start', run: start };
    if (!c.driver.ok) {
      [headline, subline, look] = ['Install the DJI USB driver', GUIDE.driver[1], 'driver'];
      action = { label: 'Get DJI Assistant 2', kind: 'start', run: () => api.open_link('driver') };
    } else if (!c.screen.ok) {
      [headline, subline, look] = [...GUIDE.screen, 'driver'];
      action = { label: 'Open Settings', kind: 'start', run: () => api.open_link('screen') };
    } else if (!c.ffmpeg.ok) {
      [headline, subline, look] = ['FFmpeg not found', 'Reinstall GoggleCast. From the repository, set GOGGLECAST_FFMPEG to an FFmpeg executable.', 'error'];
      action.disabled = true;
    } else if (fault) {
      headline = fault[0];
      subline = fault[1] || problem.message.split('\n')[0];
      if (problem.code === 'no_video' && o.source === 'window') {
        [headline, subline] = ['The window stopped sending frames', 'Restore the window if it’s minimized, and then start streaming.'];
      }
      look = problem.code === 'no_window' ? 'window' : failed ? 'error' : cableFault ? 'unplugged' : 'waiting';
      action = failed ? { ...action, label: 'Try again' } : { label: 'Stop', kind: 'stop', run: stop };
    } else if (live) {
      [headline, look] = [`Streaming to ${s.device ? s.device.model : 'the goggles'}`, 'streaming'];
      subline = `${o.source === 'window' && o.window_exe ? `${o.window_exe} at ` : ''}1920 × 1080, ${o.fps} fps, ${bitrate} Mbps${o.fill ? ', filled' : ''}.`
        + (s.hotkey ? ` Press ${s.hotkey} to stop.` : '');
      action = { label: 'Stop', kind: 'stop', run: stop };
    } else if (active(s)) {
      [headline, subline] = BUSY[phase] || ['Starting', ''];
      look = 'waiting';
      action = { label: 'Stop', kind: 'stop', run: stop };
    } else if (c.attached === false) {
      [headline, subline, look] = [GUIDE.cable[0], GUIDE.cable[1], 'unplugged'];
      if (o.auto_start && s.onboarded) subline += ' Streaming starts by itself.';
      action.disabled = true;
    } else {
      // Virtual Flight cannot be detected before a stream starts, so say what to do instead of claiming readiness
      [headline, subline, look] = [GUIDE.flight[0], GUIDE.flight[1], 'idle'];
    }
    // live telemetry tiles: [value, label, warn]
    const stats = live && s.stats ? [[Math.round(s.stats.fps), 'fps'],
      [`${Math.round(s.stats.frame_bytes_max / 1000)}/${Math.round(s.frame_limit / 1000)}`, 'frame KB', s.stats.frame_bytes_max > s.frame_limit * .85],
      [s.stats.send_ms_p95.toFixed(1), 'USB ms'], ...(s.oversize ? [[s.oversize, 'skipped', true]] : [])] : [];
    const checks = [];
    if (c.driver.needed) checks.push(['DJI driver', c.driver.ok ? 'done' : 'attention', c.driver.ok ? 'Installed' : 'Not installed']);
    if (c.screen.needed) checks.push(['Screen recording', c.screen.ok ? 'done' : 'attention', c.screen.ok ? 'Allowed' : 'Not allowed']);
    const d = s.device;
    checks.push([d ? d.model : 'Goggles',
      d && d.tested === false ? 'attention' : c.attached ? 'done' : c.attached === false && c.driver.ok ? 'attention' : 'todo',
      d ? firmware(d) : c.attached ? 'Connected' : c.attached === false ? 'Not connected' : 'Not checked']);
    const notice = d && d.tested === false ? `${untested(d)} Tested firmware: ${d.tested_versions.join(' and ')}.` : '';
    checks.push(['Virtual Flight', live || phase === 'ready' ? 'done' : active(s) && !cableFault ? 'busy' : 'todo',
      live || phase === 'ready' ? 'Open' : active(s) && !cableFault ? 'Waiting' : 'Checked on start']);
    return { display, headline, subline, look, action, stats, checks, notice };
  }

  function setOptions(options) {
    return api.set_options(options).then(result => {
      if (result.error) toast(result.error);
      return refresh();
    });
  }

  function thumbs(node, s) {
    once(`thumbs-${node.id}`, [s.displays, s.options.display_index], () => {
      node.setAttribute('role', 'radiogroup');
      node.setAttribute('aria-label', 'Display');
      node.replaceChildren(...s.displays.map(d => {
        const button = el('button', { className: 'display', type: 'button', role: 'radio', text: String(d.index + 1),
          title: `${d.name}: ${d.width} × ${d.height}${d.hz ? `, ${d.hz} Hz` : ''}` });
        button.setAttribute('aria-checked', d.index === s.options.display_index);
        button.setAttribute('aria-label', button.title);
        button.style.aspectRatio = d.width / d.height;
        button.onclick = () => setOptions({ display_index: d.index });
        return button;
      }));
    });
  }

  function buildRows(target, rows) {
    for (const row of rows) {
      const label = el('span', { className: 'row-label' }, el('span', { text: row.label }));
      if (row.info) {
        const icon = el('svg', { svg: true, viewBox: '0 0 16 16', 'aria-hidden': 'true' },
          el('circle', { svg: true, cx: 8, cy: 8, r: 6.4 }), el('path', { svg: true, d: 'M8 7.3v3.6M8 4.9v.2' }));
        const tip = el('span', { className: 'tip', role: 'tooltip', id: `tip-${row.key}`, text: row.info });
        const button = el('button', { className: 'info', type: 'button' }, icon);
        button.setAttribute('aria-label', `About ${row.label.toLowerCase()}`);
        button.setAttribute('aria-describedby', tip.id);
        label.append(el('span', { className: 'hint' }, button, tip));
      }
      let control;
      if (row.kind === 'select') {
        control = el('select', { id: `opt-${row.key}` });
        control.setAttribute('aria-label', row.label);
        control.onchange = () => {
          const raw = control.value;
          setOptions({ [row.key]: raw === '' ? null : Number.isNaN(Number(raw)) ? raw : Number(raw) });
        };
      } else if (row.kind === 'switch') {
        const input = el('input', { type: 'checkbox', role: 'switch' });
        input.setAttribute('aria-label', row.label);
        input.onchange = () => setOptions({ [row.key]: input.checked });
        control = el('label', { className: 'switch' }, input, el('span', { className: 'track' }));
      } else if (row.kind === 'window') {
        control = el('select', { id: 'opt-window' });
        control.setAttribute('aria-label', row.label);
        control.onchange = () => {
          const [exe, title] = control.value.split('\t');
          setOptions({ window_exe: exe || null, window_title: title || null });
        };
      } else if (row.kind === 'segment') {
        control = el('div', { className: 'segmented', role: 'radiogroup' });
        control.setAttribute('aria-label', row.label);
      } else {
        control = el('div', { className: 'thumbs', id: 'display-picker' });
      }
      controls[row.key] = control;
      const node = el('div', { className: 'row' }, label, control);
      if (row.windows) node.dataset.windows = '';
      if (row.source) node.dataset.source = row.source;
      target.append(node);
    }
  }

  function fill(key, values, labels, current) {
    const node = controls[key];
    once(`select-${key}`, [values, labels], () => {
      node.replaceChildren(...values.map(value => el('option', { value: value ?? '', text: labels[value ?? ''] ?? String(value) })));
    });
    if (document.activeElement !== node) node.value = current ?? '';
  }

  // the open windows, plus the saved choice when its program isn't running
  function windowPicker(s) {
    const o = s.options, node = controls.window, key = w => `${w.exe}\t${w.title}`;
    const items = s.windows.map(w => [key(w), `${w.title.length > 38 ? `${w.title.slice(0, 37)}…` : w.title} · ${w.exe}`]);
    const open = s.windows.find(w => o.window_exe && w.exe.toLowerCase() === o.window_exe.toLowerCase()
      && (w.title === o.window_title || !s.windows.some(x => key(x) === `${o.window_exe}\t${o.window_title}`)));
    let current = open ? key(open) : '';
    if (o.window_exe && !open) {
      current = `${o.window_exe}\t${o.window_title || ''}`;
      items.unshift([current, `${o.window_exe} (not open)`]);
    }
    if (!o.window_exe) items.unshift(['', items.length ? 'Choose a window' : 'No windows open']);
    once('window-options', items, () => node.replaceChildren(...items.map(([value, label]) => el('option', { value, text: label }))));
    if (document.activeElement !== node) node.value = current;
  }

  // a row of choices with a sliding highlight; items are [value, label] pairs
  function segment(key, items, current, pick) {
    const node = controls[key];
    once(`segment-${key}`, items, () => {
      node.replaceChildren(el('span', { className: 'thumb' }), ...items.map(([value, label]) => {
        const input = el('input', { type: 'radio', name: key, value: String(value) });
        input.onchange = () => pick(value);
        return el('label', {}, input, el('span', { text: label }));
      }));
    });
    for (const input of $$('input', node)) input.checked = input.value === String(current);
    once(`thumb-${key}`, [current, items], () => placeThumb(key));
  }
  function placeThumb(key) {
    const node = controls[key], chosen = node && $('input:checked', node);
    if (!node || !$('.thumb', node)) return;
    const thumb = $('.thumb', node).style;
    // no highlight when the settings match no choice, such as a custom frame rate under Quality
    if (!chosen) return thumb.setProperty('--w', '0px');
    if (!chosen.parentElement.offsetWidth) return;
    thumb.setProperty('--x', `${chosen.parentElement.offsetLeft}px`);
    thumb.setProperty('--w', `${chosen.parentElement.offsetWidth}px`);
  }

  function paint(s, m) {
    const o = s.options;
    document.body.dataset.phase = s.phase;
    document.body.dataset.problem = (s.problem && s.problem.code) || '';
    $('#headline').textContent = m.headline;
    $('#subline').textContent = m.subline || '';
    once('stats', m.stats, () => $('#stats').replaceChildren(...m.stats.map(([value, label, warn]) =>
      el('div', { className: warn ? 'stat warn' : 'stat' }, el('b', { text: String(value) }), el('span', { text: label })))));
    $('#notice').textContent = m.notice;
    const button = $('#action');
    button.textContent = m.action.label;
    button.dataset.kind = m.action.kind;
    button.disabled = Boolean(m.action.disabled);
    button.onclick = m.action.run;
    const picture = $('.stage .scene');
    picture.dataset.state = m.look;
    picture.setAttribute('aria-label', m.headline);
    $('#email').textContent = s.app.email;

    once('checks', m.checks, () => {
      $('#checks').replaceChildren(...m.checks.map(([name, state, note]) => {
        const icon = el('svg', { svg: true, viewBox: '0 0 18 18', 'aria-hidden': 'true' },
          state === 'busy' ? el('path', { svg: true, d: 'M9 1.8A7.2 7.2 0 1 1 1.8 9' }) : el('circle', { svg: true, cx: 9, cy: 9, r: 7.2 }),
          el('path', { svg: true, d: state === 'done' ? 'm5.8 9.3 2.2 2.2 4.2-4.6' : state === 'attention' ? 'M9 5.4v4.2M9 12.3v.2' : '' }));
        const item = el('li', {}, icon, el('b', { text: name }), el('span', { text: note }));
        item.dataset.state = state;
        return item;
      }));
    });

    const locked = active(s);
    $('#options').disabled = locked;
    $('#locked').hidden = !locked;
    const win32 = s.app.platform === 'win32';
    for (const node of $$('[data-windows], [data-source]')) {
      node.hidden = (node.dataset.windows !== undefined && !win32) || (node.dataset.source && node.dataset.source !== o.source);
    }
    segment('source', [['display', 'Display'], ['window', 'Window']], o.source, source => setOptions({ source }));
    windowPicker(s);
    once('display-row', s.displays.length, () => {
      const row = controls.display_index;
      row.className = s.displays.length > 1 ? 'thumbs' : 'row-value';
      // the row switches between buttons and plain text, so the buttons must be drawn again next time
      delete drawn['thumbs-display-picker'];
    });
    if (s.displays.length > 1) thumbs(controls.display_index, s);
    else if (m.display) controls.display_index.textContent = `${m.display.width} × ${m.display.height}`;
    segment('fps', s.choices.fps.map(fps => [fps, String(fps)]), o.fps, fps => {
      const allowed = snap.choices.bitrates[fps].allowed.includes(snap.options.bitrate_mbps);
      setOptions(allowed ? { fps } : { fps, bitrate_mbps: null });
    });
    const preset = o.bitrate_mbps === null ? Object.keys(PRESETS).find(k => PRESETS[k].fps === o.fps) : undefined;
    segment('quality', Object.entries(PRESETS).map(([k, p]) => [k, p.label]), preset,
      k => setOptions({ fps: PRESETS[k].fps, bitrate_mbps: null }));
    const rates = s.choices.bitrates[o.fps];
    fill('bitrate_mbps', [null, ...rates.allowed],
      { '': `Automatic (${rates.auto} Mbps)`, ...Object.fromEntries(rates.allowed.map(r => [r, `${r} Mbps`])) }, o.bitrate_mbps);
    fill('capture', s.choices.capture, NAMES.capture, o.capture);
    for (const key of ['show_cursor', 'fill', 'auto_start', 'start_with_windows']) $('input', controls[key]).checked = Boolean(o[key]);
  }

  function render() {
    const m = model(snap);
    const key = [m.headline, m.action.label].join('|');
    // cross-fade only when the window says something new, not on every poll
    if (painted && painted !== key && !guide.open) morph(() => paint(snap, m));
    else paint(snap, m);
    painted = key;
    renderGuide();
    rest();
  }

  const guideSteps = s => ['welcome', ...(s.checks.driver.needed ? ['driver'] : []), ...(s.checks.screen.needed ? ['screen'] : []), 'cable',
    ...(s.displays.length > 1 ? ['display'] : []), 'flight', 'done'];

  function go(step) {
    const change = () => { guide.step = step; renderGuide(); };
    if (guide.open && guide.step !== step && document.body.classList.contains('guiding')) morph(change);
    else change();
  }
  function next() {
    const steps = guideSteps(snap);
    go(steps[Math.min(steps.indexOf(guide.step) + 1, steps.length - 1)]);
  }
  function openGuide(step) {
    guide.open = true;
    guide.step = step;
    $('#guide').classList.add('open');
    renderGuide();
    document.body.classList.add('guiding');
  }
  function closeGuide() {
    guide.open = false;
    $('#guide').classList.remove('open');
    document.body.classList.remove('guiding');
    if (!snap.onboarded) api.finish_setup().then(refresh);
  }
  // where a returning user lands in the guide
  function resumeStep(s) {
    if (s.phase === 'streaming') return 'done';
    if (!s.checks.driver.ok) return 'driver';
    if (!s.checks.screen.ok) return 'screen';
    return s.checks.attached === false ? 'cable' : 'flight';
  }

  function renderGuide() {
    if (!guide.open) return;
    const s = snap, steps = guideSteps(s);
    const at = Math.max(steps.indexOf(guide.step), 0), step = steps[at];
    guide.step = step;
    $('#guide-title').textContent = GUIDE[step][0];
    $('#guide-text').textContent = GUIDE[step][1];
    once('dots', steps.length, () => $('#dots').replaceChildren(...steps.map(() => el('i'))));
    $$('#dots i').forEach((dot, i) => { dot.className = i === at ? 'current' : i < at ? 'past' : ''; });
    const picker = $('#guide-picker');
    picker.hidden = step !== 'display';
    thumbs(picker, s);

    // a detected step shows a check and waits for the user to continue
    let label = 'Continue', kind = 'start', run = next, disabled = false, status = '', state = '';
    let look = { welcome: 'welcome', driver: 'driver', screen: 'driver', cable: 'unplugged', display: 'idle', flight: 'idle', done: 'streaming' }[step];
    if (step === 'welcome') {
      label = 'Set up';
    } else if (step === 'driver') {
      if (s.checks.driver.ok) [status, state, look] = ['Driver installed', 'done', 'unplugged'];
      else [label, run, status, state] = ['Get DJI Assistant 2', () => api.open_link('driver'), 'Waiting for the driver', 'waiting'];
    } else if (step === 'screen') {
      if (s.checks.screen.ok) [status, state, look] = ['Screen recording allowed', 'done', 'unplugged'];
      else [label, run, status, state] = ['Open Settings', () => api.open_link('screen'), 'Waiting for permission', 'waiting'];
    } else if (step === 'cable') {
      const d = s.device;
      if (s.checks.attached === true && d && d.tested === false) [status, state, look] = [`${d.model} connected. ${untested(d)}`, 'warn', 'idle'];
      else if (s.checks.attached === true) [status, state, look] = [d ? `${d.model} connected. ${firmware(d)}.` : 'Goggles connected', 'done', 'idle'];
      else if (s.checks.attached === null) status = 'This computer cannot check the USB port.';
      else [disabled, status, state] = [true, 'Waiting for the goggles', 'waiting'];
    } else if (step === 'flight') {
      if (s.phase === 'streaming') return go('done');
      if (s.phase === 'error') {
        const fault = PROBLEMS[s.problem.code] || PROBLEMS.other;
        [label, run, state, look] = ['Try again', start, 'bad', 'error'];
        status = `${fault[0]}. ${fault[1] || s.problem.message.split('\n')[0]}`;
      } else if (active(s)) {
        [label, kind, run, state, look] = ['Cancel', 'stop', stop, 'waiting', 'waiting'];
        status = s.phase === 'waiting' ? (PROBLEMS[s.problem.code] || PROBLEMS.other)[0] : (BUSY[s.phase] || ['Starting'])[0];
      } else {
        [label, run] = ['Start streaming', start];
      }
    } else if (step === 'done') {
      [label, run] = ['Done', closeGuide];
    }
    $('.guide .scene').dataset.state = look;
    const button = $('#guide-action');
    button.textContent = label;
    button.dataset.kind = kind;
    button.disabled = disabled;
    button.onclick = run;
    $('#guide-status').dataset.state = state;
    const line = $('#guide-status-text');
    if (line.textContent !== status) {
      line.textContent = status;
      line.classList.remove('fresh');
      void line.offsetWidth;
      line.classList.add('fresh');
    }
    const skip = $('#guide-skip');
    skip.textContent = s.onboarded ? 'Close' : 'Skip';
    skip.style.visibility = step === 'done' ? 'hidden' : '';
  }

  // stop drawing when nobody is looking, so a running stream keeps the GPU to itself
  function rest() {
    const idle = document.hidden || (snap && snap.phase === 'streaming' && !document.hasFocus());
    document.documentElement.classList.toggle('asleep', Boolean(idle));
  }

  async function refresh() {
    snap = await api.snapshot();
    render();
  }

  function loop() {
    const again = () => setTimeout(loop, snap && active(snap) ? 1000 : 500);
    if (document.hidden) again();
    else refresh().catch(error => console.error(error)).finally(again);
  }

  async function boot(backend) {
    api = backend;
    for (const slot of $$('[data-scene]')) slot.append(scene());
    buildRows($('#basic'), BASIC);
    buildRows($('#advanced'), ADVANCED);
    // support: copy the troubleshooting details, then open an email to paste them into
    $('#support').onclick = () => api.diagnostics()
      .then(() => toast('Troubleshooting details copied. Paste them into the email.'))
      .finally(() => api.open_link('support'));
    $('#open-guide').onclick = () => openGuide(resumeStep(snap));
    $('#guide-skip').onclick = closeGuide;
    addEventListener('keydown', event => {
      if (!guide.open) return;
      if (event.key === 'Escape') closeGuide();
      if (event.key === 'Enter' && document.activeElement === document.body) $('#guide-action').click();
    });
    addEventListener('resize', () => ['source', 'fps', 'quality'].forEach(placeThumb));
    for (const name of ['visibilitychange', 'focus', 'blur']) addEventListener(name, rest);
    $('#guide').hidden = false;
    await refresh();
    if (!snap.onboarded || params.has('step')) openGuide(params.get('step') || 'welcome');
    requestAnimationFrame(() => requestAnimationFrame(() => document.body.classList.add('ready')));
    loop();
  }

  // opened as a plain file, or with ?demo, the window runs on a simulated backend
  if (location.protocol === 'file:' || params.has('demo')) {
    const script = el('script', { src: 'demo.js' });
    script.onload = () => boot(window.demoBackend);
    document.head.append(script);
  } else if (window.pywebview && window.pywebview.api) {
    boot(window.pywebview.api);
  } else {
    window.addEventListener('pywebviewready', () => boot(window.pywebview.api), { once: true });
  }
})();
