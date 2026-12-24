  A = /*ATLAS*/;
  C = { bg:'#080808', card:'#18202A', line:'#212C33', text:'#FFFFFF', soft:'#B5C2CE', dim:'#8C9AA5', sel:'#086D84', hi:'#39BEDE', amber:'#FFB642', green:'#4ADB84', red:'#D63031', redt:'#FF7D7B' };
  // ---- what the panel can do: filled boxes, fixed-cell text, icons
  box(c, x, y, w, h) { this.g.fillStyle = c; this.g.fillRect(x, y, w, h); }
  str(w, c, x, y, s) {
    const t = this.tmp, g = t.getContext('2d'), per = Math.floor(1024 / w);
    g.globalCompositeOperation = 'source-over'; g.clearRect(0, 0, 480, 64);
    for (let i = 0; i < s.length; i++) { const n = s.charCodeAt(i) - 32; g.drawImage(this.img, (n % per) * w, this.A.f[w] + Math.floor(n / per) * 2 * w, w, 2 * w, i * w, 0, w, 2 * w); }
    g.globalCompositeOperation = 'source-in'; g.fillStyle = c; g.fillRect(0, 0, 480, 64);
    this.g.drawImage(t, 0, 0, s.length * w, 2 * w, x, y, s.length * w, 2 * w);
  }
  mid(w, c, x, wide, y, s) { this.str(w, c, x + Math.floor((wide - s.length * w) / 2), y, s); }
  right(w, c, end, y, s) { this.str(w, c, end - s.length * w, y, s); }
  icon(n, x, y) { const i = this.A.i[n]; this.g.drawImage(this.img, i[0], i[1], i[2], i[3], x, y, i[2], i[3]); }
  // ---- menu model
  fresh(scene) {
    const p = scene === 'print' || scene === 'paused';
    this.s = { scene, ht: p ? 215 : 24, htT: p ? 215 : 0, bt: p ? 60 : 23, btT: p ? 60 : 0, speed: 100, flow: 100, fan: p ? 100 : 0, zo: -1.42, x: 117.5, y: 117.5, z: p ? 14.2 : 10, homed: true, e: 0, pct: 68, el: 84, left: 39, to: 10, br: 127, snd: true, rev: false, pidT: 60 };
    this.stack = []; this.btn = 0; this.edit = null; this.note = '';
  }
  menu(name, title, items, sel) { return { name, title, items: [{ k: 'back', c: 'Back', i: 13 }].concat(items), sel: sel || 0, top: 0 }; }
  build(n) {
    const sub = (c, i, to) => ({ k: 'sub', c, i, to }), act = (c, i, run) => ({ k: 'act', c, i, run }), info = (c, v) => ({ k: 'info', c, i: 57, v });
    const val = (c, i, key, step, lo, hi, dec, extra) => Object.assign({ k: 'val', c, i, key, step, lo, hi, dec: dec || 0 }, extra || {});
    const ask = (c, i, q, b, run, danger) => act(c, i, () => this.stack.push({ pop: 1, q, b, yes: false, run, danger }));
    const say = (t) => () => { this.note = t; };
    const baby = () => val('Babystep Z', 12, 'zo', 0.01, -9, 9, 2), hot = () => val('Hotend Temp', 9, 'htT', 1, 0, 285), bed = () => val('Bed Temp', 47, 'btT', 1, 0, 110), fan = () => val('Fan Speed', 48, 'fan', 1, 0, 100);
    const ext = () => val('Extrude', 38, 'e', 0.1, -100, 100, 1, { guard: () => this.s.ht < 170 ? 'Hotend too cold' : '' });
    const cool = () => act('Cooldown', 33, () => { this.s.htT = 0; this.s.btT = 0; this.note = 'Heaters off'; });
    if (n === 'quick') return this.menu(n, 'Quick menu', [act('Auto Home', 29, say('Homing...')), cool(), act('Raise Z 20 mm', 95, () => { this.s.z = Math.min(250, this.s.z + 20); }), hot(), ext(), ask('Restart Printer', 44, 'Restart printer?', '', say('Restarting...'))], 1);
    if (n === 'prepare') return this.menu(n, 'Prepare', [act('Auto Home', 29, say('Homing...')), sub('Move Axis', 27, 'move'), act('Disable Steppers', 28, say('Steppers off')), cool()]);
    if (n === 'move') return this.menu(n, 'Move Axis', [val('Move X', 35, 'x', 0.1, 0, 235, 1), val('Move Y', 36, 'y', 0.1, 0, 235, 1), val('Move Z', 37, 'z', 0.1, 0, 250, 1), ext()]);
    if (n === 'level') return this.menu(n, 'Level', [sub('Bed Tramming', 54, 'tram'), ask('Auto Bed Mesh', 203, 'Start bed mesh?', 'Homes, then probes the bed', say('Probing...')), baby()]);
    if (n === 'tram') return this.menu(n, 'Bed Tramming', [ask('Tramming Wizard', 54, 'Start tramming?', 'Homes, then probes 4 corners', () => this.stack.push({ page: 'tramres', yes: true }))].concat(['Front Left', 'Front Right', 'Back Right', 'Back Left', 'Center'].map((c) => act(c, 27, say('Moving...')))));
    if (n === 'control') return this.menu(n, 'Control', [sub('Temperature', 40, 'temp'), sub('Advanced Settings', 34, 'adv'), ask('Restart Printer', 44, 'Restart printer?', '', say('Restarting...')), sub('Info', 45, 'info')]);
    if (n === 'temp') return this.menu(n, 'Temperature', [hot(), bed(), fan(), sub('MPC Settings', 9, 'mpc'), sub('Bed PID Settings', 47, 'pid')]);
    if (n === 'mpc') return this.menu(n, 'MPC Settings', [ask('MPC Autotune', 40, 'Start MPC autotune?', '', say('Tuning...')), info('Heater Power W', '40.00'), info('Heat Capacity J/K', '11.20'), info('Sensor Resp.', '0.1200'), info('Ambient W/K', '0.0700'), info('Fan Coeff. W/K', '0.0900')]);
    if (n === 'pid') return this.menu(n, 'Bed PID Settings', [ask('Bed PID Autotune', 47, 'Start bed PID tune?', '', () => this.stack.push({ page: 'tuneres', yes: true })), val('Temperature', 40, 'pidT', 1, 40, 110), info('Kp', '68.420'), info('Ki', '1.105'), info('Kd', '1059.2')]);
    if (n === 'adv') return this.menu(n, 'Advanced Settings', [val('Screen Timeout', 16, 'to', 1, 0, 99, 0, { small: 1 }), val('Brightness', 205, 'br', 1, 1, 250), { k: 'tog', c: 'Enable Sound', i: 94, key: 'snd' }, { k: 'tog', c: 'Reverse Encoder', i: 41, key: 'rev' }]);
    if (n === 'info') return this.menu(n, 'Info', []);
    if (n === 'tune') return this.menu(n, 'Tune', [baby(), val('Speed', 11, 'speed', 1, 10, 999), val('Flow', 74, 'flow', 1, 10, 999), hot(), bed(), fan()], 1);
    return this.menu('files', 'Print a file', ['benchy_PLA_0.2mm', 'bracket_v3_PETG', 'cable_clip_x8', 'fan_duct_ABS', 'knob_cap', 'temp_tower_PETG', 'vase_mode_test', 'xyz_cube'].map((f) => act(f, 14, () => this.stack.push({ pop: 1, q: 'Print this file?', b: f, ok: 'Print', yes: false, run: () => { this.fresh('print'); this.s.pct = 0; this.s.el = 0; this.s.left = null; } }))));
  }
  open(n) { this.stack.push(this.build(n)); }
  get up() { return this.stack[this.stack.length - 1]; }
  turn(d) {
    this.note = ''; const u = this.up;
    if (this.edit) { const e = this.edit, m = Math.pow(10, e.dec); this.s[e.key] = Math.round(Math.max(e.lo, Math.min(e.hi, this.s[e.key] + d * e.step)) * m) / m; }
    else if (!u) { if (this.s.scene !== 'halt') this.btn = Math.max(0, Math.min(this.s.scene === 'idle' ? 3 : 2, this.btn + d)); }
    else if (u.items) { u.sel = Math.max(0, Math.min(u.items.length - 1, u.sel + d)); if (u.sel < u.top) u.top = u.sel; if (u.sel > u.top + 7) u.top = u.sel - 7; }
    else u.yes = d < 0;
    this.draw();
  }
  press() {
    this.note = ''; const u = this.up, sc = this.s.scene;
    if (this.edit) this.edit = null;
    else if (!u) {
      if (sc === 'halt') this.stack.push({ pop: 1, q: 'Restart printer?', b: '', yes: false, run: () => this.fresh('idle') });
      else if (sc === 'idle') this.open(['files', 'prepare', 'control', 'level'][this.btn]);
      else if (this.btn === 0) this.open('tune');
      else if (this.btn === 1) this.s.scene = sc === 'print' ? 'paused' : 'print';
      else this.stack.push({ pop: 1, q: 'Stop print?', b: this.s.pct + '% done', ok: 'Stop', yes: false, danger: 1, run: () => this.fresh('idle') });
    } else if (u.pop) { this.stack.pop(); if (u.yes) u.run(); }
    else if (u.page) { this.stack.pop(); }
    else {
      const it = u.items[u.sel];
      if (it.k === 'back') this.stack.pop();
      else if (it.k === 'sub') this.open(it.to);
      else if (it.k === 'act') it.run();
      else if (it.k === 'tog') this.s[it.key] = !this.s[it.key];
      else if (it.k === 'val') { const no = it.guard && it.guard(); if (no) this.note = no; else this.edit = it; }
    }
    this.draw();
  }
  hold() {
    // idle only, and never while a value is being edited or a question is open
    if (this.s.scene !== 'idle' || this.edit || (this.up && (!this.up.items || this.up.name === 'quick'))) return;
    this.note = ''; this.open('quick'); this.draw();
  }
  tick() {
    const s = this.s, go = (t, to, up) => { const goal = to || 23; return t < goal ? Math.min(goal, t + up) : t > goal ? Math.max(goal, t - 1) : t; };
    if (s.scene === 'halt') return;
    s.ht = go(s.ht, s.htT, 6); s.bt = go(s.bt, s.btT, 2); this.draw();
  }
  // ---- drawing
  word() {
    const s = this.s, C = this.C;
    if (s.scene === 'halt') return ['Halted', C.redt];
    if (s.scene === 'paused') return ['Paused', C.amber];
    if ((s.htT && s.ht < s.htT - 2) || (s.btT && s.bt < s.btT - 2)) return ['Heating', C.amber];
    return s.scene === 'print' ? ['Printing', C.hi] : ['Ready', C.green];
  }
  hhmm(m) { return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0'); }
  draw() {
    if (!this.img || !this.g) return;
    const C = this.C, s = this.s, u = this.up;
    this.g.imageSmoothingEnabled = false; this.box(C.bg, 0, 0, 272, 480);
    const title = u && u.items ? u.title : u && u.page === 'tramres' ? 'Bed Tramming' : u && u.page === 'tuneres' ? 'Bed PID' : 'Aquila', w = this.word();
    this.box(C.card, 0, 0, 272, 30); this.str(10, C.text, 12, 5, title); this.right(8, w[1], 262, 7, w[0]);
    if (u && u.items) this.list(u); else if (u && u.pop) this.ask(u); else if (u) this[u.page](u); else this[s.scene === 'idle' ? 'home' : s.scene === 'halt' ? 'halted' : 'print']();
    if (this.note) this.mid(8, C.amber, 0, 272, 355, this.note);
    this.dash();
  }
  home() {
    [['Print', 1], ['Prepare', 3], ['Control', 5], ['Level', 7]].forEach((b, i) => { const x = i % 2 ? 142 : 20, y = i > 1 ? 162 : 50, on = this.btn === i; this.icon(b[1] + (on ? 1 : 0), x, y); this.mid(8, on ? this.C.text : this.C.soft, x, 110, y + 72, b[0]); });
    this.box(this.C.line, 20, 288, 232, 1); this.mid(8, this.C.dim, 0, 272, 304, 'Hold knob: quick menu');
  }
  print() {
    const s = this.s, C = this.C, p = s.scene === 'paused';
    this.mid(8, C.soft, 0, 272, 44, 'benchy_PLA_0.2mm.gcode');
    const n = String(s.pct); this.str(28, C.text, 16, 70, n); this.str(16, C.dim, 20 + n.length * 28, 90, '%');
    [['Elapsed', this.hhmm(s.el)], ['Left', s.left === null ? '--:--' : this.hhmm(s.left)]].forEach((r, i) => { this.str(8, C.dim, 130, 76 + i * 28, r[0]); this.right(12, C.text, 260, 72 + i * 28, r[1]); });
    this.box(C.line, 12, 148, 248, 12); this.box(p ? C.amber : C.hi, 12, 148, Math.round(248 * s.pct / 100), 12);
    [['Tune', 17], p ? ['Resume', 21] : ['Pause', 19], ['Stop', 23]].forEach((b, i) => { const x = 8 + i * 88, on = this.btn === i; this.icon(b[1] + (on ? 1 : 0), x, 214); this.mid(8, on ? C.text : C.soft, x, 80, 286, b[0]); });
  }
  halted() {
    const C = this.C; this.mid(12, C.redt, 0, 272, 70, 'Printer halted');
    ['Shutdown due to', 'webhooks request'].forEach((t, i) => this.mid(8, C.soft, 0, 272, 122 + i * 20, t));
    this.box(C.sel, 56, 220, 160, 38); this.mid(8, C.text, 56, 160, 231, 'Click to restart');
  }
  list(u) {
    const C = this.C;
    u.items.slice(u.top, u.top + 8).forEach((it, r) => {
      const y = 32 + r * 40, on = u.top + r === u.sel, ed = this.edit === it;
      if (on) { this.box(C.card, 0, y, 268, 39); this.box(C.hi, 0, y, 5, 39); }
      this.box(C.line, 14, y + 39, 246, 1); this.icon(it.i, it.i === 16 ? 12 : 14, it.i === 16 ? y + 8 : y + 10); this.str(8, on ? C.text : C.soft, 44, y + 12, it.c);
      if (it.k === 'sub') this.icon(26, 242, y + 10);
      if (it.k === 'tog') { const v = this.s[it.key]; this.box(v ? C.hi : C.line, 226, y + 11, 34, 18); this.box(v ? C.bg : C.dim, v ? 244 : 228, y + 13, 14, 14); }
      if (it.k === 'info') this.right(8, C.text, 260, y + 12, it.v);
      if (it.k === 'val') { const t = this.s[it.key].toFixed(it.dec); if (ed) this.box(C.hi, 260 - t.length * 8 - 6, y + 9, t.length * 8 + 12, 22); this.right(8, ed ? C.bg : C.text, 260, y + 12, t); }
    });
    if (u.items.length > 8) { const h = Math.round(320 * 8 / u.items.length); this.box(C.line, 269, 32, 3, 320); this.box(C.dim, 269, 32 + Math.round((320 - h) * u.top / (u.items.length - 8)), 3, h); }
    if (u.name === 'info') [['Firmware', 'Kalico v2026.10.00'], ['MCU', 'v2026.10.00'], ['KlipPocket', '24'], ['Bed', '235 x 235 x 250'], ['Link srtt', '8 ms'], ['Retransmit', '0'], ['Invalid', '0'], ['Address', '192.168.1.50'], ['Dashboard', ':4400'], ['Mainsail', ':4409']].forEach((r, i) => { this.str(8, C.dim, 14, 84 + i * 26, r[0]); this.right(8, C.text, 260, 84 + i * 26, r[1]); });
  }
  pair(y, a, b, yes, danger) {
    const C = this.C; [[a, 26, yes, danger ? C.red : C.sel], [b, 146, !yes, C.sel]].forEach((k) => { this.box(k[2] ? k[3] : '#2B3843', k[1], y, 100, 38); this.mid(8, k[2] ? C.text : C.soft, k[1], 100, y + 11, k[0]); });
  }
  ask(u) {
    const C = this.C; this.box(C.card, 14, 84, 244, 200); this.box(u.danger ? C.red : C.hi, 14, 84, 244, 3);
    this.mid(u.q.length > 18 ? 10 : 12, C.text, 14, 244, 124, u.q); if (u.b) this.mid(8, C.soft, 14, 244, 168, u.b);
    this.pair(226, u.ok || 'Confirm', 'Cancel', u.yes, u.danger);
  }
  tramres(u) {
    const C = this.C; [['Back Left', 'Lower', '1/8 turn', 0, 0], ['Back Right', 'OK', '', 1, 0], ['Front Left', 'Base', '', 0, 1], ['Front Right', 'Raise', '1/4 turn', 1, 1]].forEach((c) => {
      const x = 12 + c[3] * 128, y = 44 + c[4] * 112; this.box(C.card, x, y, 120, 104); this.mid(8, C.dim, x, 120, y + 10, c[0]);
      this.mid(12, c[1] === 'OK' ? C.green : c[1] === 'Base' ? C.text : C.amber, x, 120, y + 36, c[1]); if (c[2]) this.mid(8, C.text, x, 120, y + 72, c[2]); });
    this.mid(8, C.soft, 0, 272, 274, 'Turn the screws, then Again'); this.pair(302, 'Again', 'Done', u.yes);
  }
  tuneres(u) {
    const C = this.C; [['Kp', '68.420'], ['Ki', '1.105'], ['Kd', '1059.2']].forEach((r, i) => { this.str(8, C.dim, 20, 56 + i * 34, r[0]); this.right(10, C.text, 252, 54 + i * 34, r[1]); this.box(C.line, 20, 82 + i * 34, 232, 1); });
    this.mid(10, C.text, 0, 272, 218, 'Save and restart?'); this.pair(268, 'Confirm', 'Cancel', u.yes);
  }
  dash() {
    const C = this.C, s = this.s, off = s.scene === 'halt';
    [[9, s.ht, s.htT, 8], [47, s.bt, s.btT, 140]].forEach((t) => {
      this.box(C.card, t[3], 378, 124, 34); this.icon(t[0], t[3] + 7, 385);
      this.str(12, off || !t[2] ? C.soft : t[1] < t[2] - 2 ? C.amber : C.text, t[3] + 32, 383, String(t[1]).padStart(3)); this.str(8, C.dim, t[3] + 72, 389, '/' + t[2]); });
    [['Speed', s.speed + '%'], ['Flow', s.flow + '%'], ['Fan', s.fan + '%'], ['Z off', s.zo.toFixed(2)]].forEach((v, i) => { const x = 8 + i * 66; this.str(6, C.dim, x + 2, 418, v[0]); this.str(8, C.text, x + 2, 431, v[1]); });
    this.box(C.line, 8, 452, 256, 1);
    ['x', 'y', 'z'].forEach((a, i) => { const x = 10 + i * 88; this.str(8, C.dim, x, 458, a.toUpperCase()); this.str(8, C.text, x + 14, 458, s[a].toFixed(2)); });
  }
