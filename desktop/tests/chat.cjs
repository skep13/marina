const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
class Element {
  constructor(tag = 'div') {
    this.tag = tag;
    this.children = [];
    this.attributes = {};
    this.classes = new Set();
    this.classList = {
      contains: (name) => this.classes.has(name),
      add: (name) => this.classes.add(name),
      remove: (name) => this.classes.delete(name),
      toggle: (name, enabled) => enabled ? this.classes.add(name) : this.classes.delete(name),
    };
    this.style = { setProperty: (name, value) => { this.style[name] = value; } };
    this.dataset = {};
    this.events = {};
    this.value = '';
    this.hidden = false;
    this._text = '';
  }
  set textContent(text) { this._text = String(text); this.children = []; }
  get textContent() { return this._text + this.children.map((child) => child.textContent).join(''); }
  get isConnected() { return Boolean(this.parentElement); }
  get childElementCount() { return this.children.length; }
  append(...children) { for (const child of children) { child.parentElement = this; this.children.push(child); } }
  before(...nodes) { const p = this.parentElement; if (!p) return; const i = p.children.indexOf(this); for (const n of nodes) n.parentElement = p; p.children.splice(i, 0, ...nodes); }
  remove() { const p = this.parentElement; if (p) p.children = p.children.filter((c) => c !== this); this.parentElement = null; }
  after(...nodes) { const p = this.parentElement; if (!p) return; const i = p.children.indexOf(this); for (const n of nodes) n.parentElement = p; p.children.splice(i + 1, 0, ...nodes); }
  get nextElementSibling() { if (this._next) return this._next; const p = this.parentElement; return p ? p.children[p.children.indexOf(this) + 1] ?? null : null; }
  set nextElementSibling(value) { this._next = value; }
  get previousElementSibling() { const p = this.parentElement; return p ? p.children[p.children.indexOf(this) - 1] ?? null : null; }
  querySelector(selector) {
    const match = (child) => selector.startsWith('.') ? child.className?.split(' ').includes(selector.slice(1)) : child.tag === selector;
    for (const child of this.children) { if (match(child)) return child; const deep = child.querySelector(selector); if (deep) return deep; }
    return null;
  }
  replaceChildren(...children) { this.children = []; this._text = ''; this.append(...children); }
  querySelectorAll(selector) {
    return this.children.flatMap((child) => [...(child.tag === selector ? [child] : []), ...child.querySelectorAll(selector)]);
  }
  addEventListener(name, fn) { this.events[name] = fn; }
  setAttribute(key, value) { this.attributes[key] = value; }
  setPointerCapture(id) {this.captured = id;}
  focus() {}
  blur() {}
  getBoundingClientRect() {return {x:400,y:150,width:800,height:650}}
  showModal() { this.open = true; }
  close() { this.open = false; }
}
const html = fs.readFileSync('desktop/dist/index.html', 'utf8');
// The only frame is Marina's bundled avatar page, loaded on demand.
const frames = [...html.matchAll(/<iframe[^>]*>/g)].map(([tag]) => tag);
assert.deepEqual(frames.map((tag) => /data-src="([^"]+)"/.exec(tag)?.[1]), ['./avatar/index.html']);
assert(frames.every((tag) => !/\ssrc=/.test(tag)));
const elements = new Map([...html.matchAll(/id="([^"]+)"/g)].map(([,id]) => [id,new Element()]));
const get = (id) => elements.get(id);
get('composer').parentElement = new Element();
get('inspector').parentElement = new Element();
get('inspector').hidden = true;
get('upload-options').hidden = true;
const tabs = ['activity','browser','vm'].map((name) => Object.assign(new Element('button'), {dataset: {panel:name}}));
const views = tabs.map((tab) => Object.assign(new Element(), {dataset: {view:tab.dataset.panel}}));
const forms = ['browser','vm'].map((surface) => Object.assign(new Element('form'), {
  dataset: {surface}, elements: {address:new Element()}, nextElementSibling:new Element(),
}));
const memory = new Map();
const calls = [];
let rpc;
class Channel {}
class Option extends Element {
  constructor(label, value) { super('option'); this.textContent = label; this.value = value; }
}
const session = {id:'marina-test',title:'Smoke chat'};
const context = {
  document: {
    addEventListener(){},
    getElementById:get, createElement:(type)=>new Element(type), createDocumentFragment:()=>new Element(),
    createTextNode:(text)=>Object.assign(new Element('text'),{textContent:text}),
    querySelectorAll:(selector)=>({'[data-panel]':tabs,'[data-view]':views,'[data-surface]':forms}[selector]||[]),
  },
  navigator:{clipboard:{writeText:async text=>memory.set('copied',text)}},
  setTimeout(){}, getComputedStyle:()=>({lineHeight:'24px'}),
  window: { addEventListener(){}, innerWidth:1210, __TAURI__: { core: {invoke:(name,data)=>rpc(name,data),Channel} } },
  Option, crypto:require('node:crypto').webcrypto,
  localStorage:{removeItem:key=>memory.delete(key),getItem:key=>memory.get(key),setItem:(key,value)=>memory.set(key,value)},
  setInterval(){}, clearInterval(){}, performance, console,
  readAttachments:async()=>({next:[{kind:'text',name:'project/brief.md',data:'test file'}],errors:[]}),
};
rpc = async (command, args) => {
  calls.push([command,args]);
  if (command === 'credentials') return {hermes:true, voice:false, guest:true};
  if (command === 'works_on') return memory.get('works-on') || 'mac';
  if (command === 'job_action') {
    if (args.action === 'create') { if (!/^(in |every |\d)/.test(args.job.schedule)) throw 'Hermes (400): Invalid schedule'; memory.set('jobs',[{id:'abc123',name:args.job.name,schedule_display:args.job.schedule,state:'scheduled',enabled:true,next_run_at:'2026-12-18T09:00:00Z'}]); return {job:memory.get('jobs')[0]}; }
    if (args.action === 'pause') { memory.get('jobs')[0].state='paused'; memory.get('jobs')[0].enabled=false; return {job:memory.get('jobs')[0]}; }
    if (args.action === 'delete') { memory.set('jobs',[]); return {ok:true}; }
    return {job:memory.get('jobs')?.[0]};
  }
  if (command === 'set_works_on') { memory.set('works-on', args.target); return args.target; }
  if (command === 'read_hermes') return {
    session:{session:{id:'x', input_tokens:1000*calls.filter(([n])=>n==='stream_chat').length, output_tokens:40*calls.filter(([n])=>n==='stream_chat').length}},
    capabilities:{}, sessions:{object:'list',data:[session],has_more:false}, jobs:{jobs:memory.get('jobs')||[{name:'Backup',running:true}]}, job_runs:{object:'list',data:[{id:'cron-1',title:'Lab check · Dec 17 09:00',source:'cron',started_at:5}]},
    messages:{object:'list',data:[{role:'user',content:'Check the lab'},
      {role:'assistant',content:'',tool_calls:[{id:'call_1',function:{name:'terminal',arguments:'{"command":"free -g"}'}}]},
      {role:'tool',tool_call_id:'call_1',content:'Mem: 23 18 0'},
      {role:'assistant',content:'Saved result'}]},
  }[args.resource];
  if (command === 'stream_chat' || command === 'stream_her') {
    for (const line of ['event: hermes.tool.progress','data: {"tool":"computer_use"}','',
      'event: hermes.tool.progress','data: {"tool":"terminal","emoji":"💻","label":"free -g","toolCallId":"call_1","status":"running"}','',
      'event: hermes.tool.progress','data: {"tool":"terminal","toolCallId":"call_1","status":"completed"}','', 'event: hermes.status','data: {"kind":"wait","text":"Waiting for the provider"}','',
      'data: {"choices":[{"delta":{"reasoning_content":"Check the brief first."}}]}','', 'data: {"choices":[{"delta":{"content":"**Updated**"}}]}','',
      'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}','','data: [DONE]','']) args.events.onmessage(line);
  }
};
vm.runInNewContext(fs.readFileSync('desktop/dist/screen.js','utf8').replace(/^export /gm,''),context);
vm.runInNewContext(fs.readFileSync('desktop/dist/chat.js','utf8').replace(/^import.*\n/gm,''),context);
{
  // Her steps on the screen are read out of her reply and hidden from it.
  const read = vm.runInContext('parseSteps', context);
  const got = read('ok, opening it\n[[double-click 261 430]]\n[[type "hello"]]\n[[key cmd+s]]\n[[scroll up 3]]\n[[click 2000 5]]');
  assert.equal(got.text, 'ok, opening it');
  assert.equal(JSON.stringify(got.steps), JSON.stringify([
    {kind:'click',x:261,y:430,count:2,right:false}, {kind:'type',text:'hello'},
    {kind:'key',combo:'cmd+s'}, {kind:'scroll',amount:-3}]));
  const strip = vm.runInContext('withoutContext', context);
  assert.equal(strip(vm.runInContext('withScreen', context)('open it', 'Marina')), 'open it');
  assert.equal(vm.runInContext('glanceLine', context)('*yawns* …'), '');
}
const event = {preventDefault(){}};
(async () => {
  await new Promise(setImmediate);
  assert.equal(get('activity').textContent,'Ready');
  assert.deepEqual(get('models').children.map((entry)=>entry.textContent),['Gemma','Claude','ChatGPT','Qwen4','Qwen4 Heretic']);
  await get('chats').children[0].events.click();
  const saved = get('messages').children[1];
  assert.equal(saved.children.find((c)=>c.className==='message-body').textContent,'Saved result');
  const savedStep = saved.children.find((c)=>c.className==='steps').children[0];
  assert(savedStep.textContent.startsWith('terminal'));
  assert(savedStep.textContent.includes('free -g') && savedStep.textContent.includes('Mem: 23 18 0'));
  get('folder-name').value = 'House';
  get('folder-form').onsubmit(event);
  get('chat-folder').value = get('chat-folder').children[1].value;
  get('chat-folder').onchange();
  assert.equal(get('chats').children[0].children[0].textContent,'House');
  assert(!html.includes('panel-toggle') && !html.includes('data-open='));
  for (const kind of ['files','folder']) {
    let clicked = false;
    get(kind==='files'?'file-input':'folder-input').click=()=>{clicked=true;};
    get('attach').onclick();
    assert(!get('upload-options').hidden);
    get('attach-'+kind).onclick();
    assert(clicked && get('upload-options').hidden);
  }
  get('attach').onclick();
  get('upload').onkeydown({key:'Escape'});
  assert(get('upload-options').hidden);
  get('folder-input').onchange({target:{files:[{}],value:'unused'}});
  await new Promise(setImmediate);
  assert(get('attachments').textContent.includes('project/brief.md'));
  get('prompt').value = 'Review it';
  get('models').value = 'qwen4_abliterated';
  await get('composer').events.submit(event);
  const sent = calls.find(([name])=>name==='stream_chat')[1];
  assert.equal(sent.selection,'qwen4_abliterated');
  assert.equal(sent.attachments[0].name,'project/brief.md');
  const turn = get('messages').children.at(-1);
  const part = (name) => turn.children.find((child) => child.className === name);
  assert.equal(part('message-body').textContent,'Updated');
  assert(part('thinking').textContent.includes('Check the brief first.'));
  assert(part('thinking').textContent.startsWith('Thought for'));
  await new Promise(setImmediate);
  const step = part('steps').children.at(-1);
  assert(step.classes.has('done'));
  assert(step.textContent.startsWith('💻 free -g'));
  assert(step.textContent.includes('Mem: 23 18 0'));
  assert.equal(context.toolOutput('{"output": "Mem: 23Gi\\n", "exit_code": 0, "error": null}'), 'Mem: 23Gi');
  assert.equal(context.toolOutput('{"output": "", "exit_code": 255, "error": null}'), '(exit code 255)');
  assert.equal(vm.runInContext('label', context)({id:'x', title:'', preview:'Check   the lab'}), 'Check the lab');
  assert.deepEqual(JSON.parse(JSON.stringify(context.historySteps([
    {role:'assistant',tool_calls:[{id:'a',function:{name:'read_file',arguments:{path:'x.md'}}}]},
    {role:'tool',tool_call_id:'a',content:'hello'}]))), [{id:'a',tool:'read_file',input:'x.md',output:'hello'}]);
  get('toggle').onclick();
  assert(get('sidebar').hidden);
  get('toggle').onclick();
  assert(!get('sidebar').hidden);
  get('prompt').scrollHeight=250;
  get('prompt').oninput();
  assert.equal(get('prompt').rows,8);
  await part('copy quiet').onclick();
  assert.equal(memory.get('copied'),'**Updated**');
  // Time and size: Hermes's running totals give this turn's share.
  assert.match(part('reply-meta').textContent, /^Qwen4 Heretic · [\d.]+s · 1\.0k in · 40 out$/);
  assert.equal(context.replyMeta({model:'qwen4',total:19900,first:4100,input:13643,output:212,cached:12142}),
    'Qwen4 · 20s, first word 4.1s · 14k in, 89% cached · 212 out');
  assert(sent.message.includes('Echo Dot'));
  assert(!memory.has('marina.context.v1.mac'), 'file turn should not be saved');
  const sendText = async text => {
    get('prompt').value = text;
    await get('composer').events.submit(event);
    return calls.filter(([name])=>name==='stream_chat' || name==='stream_her').at(-1)[1];
  };
  await sendText('Remember that the test server uses staging');
  await sendText('Todo: Review the layout');
  await get('new').onclick();
  for (const choice of get('models').children) {
    // A chat with Marina stays with her, so each other model gets its own chat.
    if (choice.value !== 'gemma') await get('new').onclick();
    get('models').value = choice.value;
    const request = await sendText('What remains?');
    if (choice.value === 'gemma') {
      assert.equal(calls.at(-1)[0] === 'stream_her' || calls.some(([name])=>name==='stream_her'), true);
      assert.equal(request.message, 'What remains?');
      assert(Array.isArray(request.history));
      const saved = Object.values(JSON.parse(memory.get('marina.herChats')));
      assert(saved.some((chat) => chat.messages.at(-1).content === 'Updated' && chat.messages.some((turn) => turn.content === 'What remains?')));
      continue;
    }
    assert.equal(request.selection,choice.value);
    assert(request.message.includes('the test server uses staging'));
    assert(request.message.includes('Review the layout'));
    assert.equal(context.fromHistory(request.message).text, 'What remains?');
    assert.equal(context.fromHistory([{text:request.message}]).text, 'What remains?');
  }
  {
    // Her chats never reach another model: nothing said with Marina goes into
    // the shared memory every Hermes model gets, and her chat can't be switched
    // to another model (docs/LIFE.md, separation audit A and B).
    await get('new').onclick();
    get('models').value = 'gemma';
    await sendText('Remember that my sister is called Nadia');
    const shared = memory.get('marina.context.v1.mac') || '';
    assert(!shared.includes('Nadia'), 'a turn with Marina leaked into shared memory');
    const before = calls.length;
    get('models').value = 'qwen4';
    get('models').onchange();
    assert.equal(get('models').value, 'gemma', 'her chat switched to another model');
    get('models').value = 'qwen4';
    get('prompt').value = 'Summarise this chat';
    await get('composer').events.submit(event);
    assert(!calls.slice(before).some(([name]) => name === 'stream_chat'), 'her chat was sent to Hermes');
  }
  {
    // Retry in a Hermes chat: a new session (a branch) carrying the turns before it.
    await get('new').onclick();
    get('models').value = 'claude';
    await sendText('First question');
    await sendText('Second question');
    const firstId = calls.filter(([name])=>name==='stream_chat').at(-1)[1].id;
    const reply = get('messages').children.at(-1);
    await reply.children.find((c)=>c.textContent==='Retry').onclick();
    await new Promise(setImmediate);
    const retried = calls.filter(([name])=>name==='stream_chat').at(-1)[1];
    assert.notEqual(retried.id, firstId);
    const recap = context.splitRecap(retried.message);
    assert.equal(JSON.stringify(recap.turns.map((t)=>t.content)), '["First question","Updated"]');
    assert(recap.text.startsWith('Second question'));
    assert.equal(context.withoutContext(retried.message), 'Second question');
    assert.equal(get('messages').children.filter((c)=>/user/.test(c.className)).length, 2);
    assert(get('title').textContent.endsWith('· branch'));
    // Edit: the bubble becomes a box; sending replaces that turn and what followed.
    const mine = get('messages').children.filter((c)=>/user/.test(c.className)).at(-1);
    mine.children.find((c)=>c.textContent==='Edit').onclick();
    const editor = mine.children.find((c)=>c.className==='editor');
    editor.children[0].value = 'Second question, reworded';
    await editor.children[1].onclick();
    await new Promise(setImmediate);
    const edited = calls.filter(([name])=>name==='stream_chat').at(-1)[1];
    assert.equal(context.withoutContext(edited.message), 'Second question, reworded');
    assert.equal(context.splitRecap(edited.message).turns.length, 2);
    const users = get('messages').children.filter((c)=>/user/.test(c.className));
    assert.equal(JSON.stringify(users.map((u)=>u.children.find((c)=>c.className==='message-body').textContent)), '["First question","Second question, reworded"]');
    // Her chats rewind in place: same chat, shorter history.
    await get('new').onclick();
    get('models').value = 'gemma';
    await sendText('One');
    await sendText('Two');
    const herBefore = calls.filter(([name])=>name==='stream_her').length;
    await get('messages').children.at(-1).children.find((c)=>c.textContent==='Retry').onclick();
    await new Promise(setImmediate);
    const herRetry = calls.filter(([name])=>name==='stream_her').at(-1)[1];
    assert.equal(calls.filter(([name])=>name==='stream_her').length, herBefore + 1);
    assert.equal(herRetry.message, 'Two');
    assert.equal(JSON.stringify(herRetry.history.map((t)=>t.content)), '["One","Updated"]');
    assert.equal(get('messages').children.length, 4);
  }
  await get('new').onclick();
  get('models').value = 'claude';
  await sendText('Wake handling updated');
  get('models').value = 'chat_gpt';
  await sendText('Desktop sign-in updated');
  get('models').value = 'gemma';
  for (let i = 0; i < 6; i++) await sendText('Follow-up ' + i);
  const herTurn = calls.filter(([name])=>name==='stream_her').at(-1)[1];
  assert.equal(JSON.stringify(herTurn.history.slice(-2).map((turn)=>turn.content)), '["Follow-up 4","Updated"]');
  const carried = context.withContext('Continue');
  assert(carried.includes('Wake handling updated') && carried.includes('Desktop sign-in updated'));
  assert(carried.includes('9452b3a') && carried.includes('desktop/connect-vm.sh'));
  assert(!context.contextState().recent.includes('Follow-up'), 'her turns went into shared memory');
  get('memory').onclick();
  assert(get('memory-claude').value.includes('Wake handling updated'));
  assert(get('memory-chat_gpt').value.includes('Desktop sign-in updated'));
  get('memory-cancel').onclick();
  const snapshot = memory.get('marina.context.v1.mac');
  assert.equal(JSON.parse(snapshot).recent.split('\n').length,5);
  await sendText('password: test-only');
  assert.equal(memory.get('marina.context.v1.mac'),snapshot);
  get('memory').onclick();
  get('memory-enabled').checked = false;
  get('memory-form').onsubmit(event);
  assert.equal((await sendText('Private')).message, 'Private');
  assert(!memory.get('marina.context.v1.mac').includes('Private'));
  for (const provider of ['claude','chatgpt']) {
    await get('login-'+provider).onclick();
    assert.equal(calls.at(-1)[0], 'sign_in');
    assert.equal(calls.at(-1)[1].provider, provider);
  }
  // The Works on button flips where she does computer work, and the VM view
  // is ready to show the shared Fedora desktop.
  assert.equal(get('works-on-label').textContent,'Works on Mac');
  await get('works-on').onclick();
  assert.equal(calls.at(-1)[0],'set_works_on');
  assert.equal(calls.at(-1)[1].target,'fedora');
  assert.equal(get('works-on-label').textContent,'Works on Fedora');
  assert.equal(get('works-on').attributes['aria-pressed'],'true');
  assert(forms[1].elements.address.value.startsWith('http://marina-desk.local:6080/vnc.html'));
  await get('works-on').onclick();
  assert.equal(memory.get('works-on'),'mac');
  assert.equal(get('works-on-label').textContent,'Works on Mac');
  get('work-mode').onclick();
  await new Promise(setImmediate);
  assert(get('jobs').children[0].textContent.startsWith('Backuprunning'));
  // Scheduling from Work mode: a bad time shows Hermes's reason, a good one
  // lists the job with Run now / Pause / Delete, and Result opens its run.
  get('job-form').hidden = true;
  get('new-job').onclick();
  assert.equal(get('job-form').hidden,false);
  get('job-name').value='Lab check'; get('job-when').value='tomorrow-ish'; get('job-what').value='Check the lab';
  await get('job-form').onsubmit({preventDefault(){}});
  assert(get('job-status').textContent.includes('Invalid schedule'));
  get('job-when').value='every day 9am';
  await get('job-form').onsubmit({preventDefault(){}});
  assert.equal(get('job-form').hidden,true);
  assert.equal(calls.filter(([n,a])=>n==='job_action'&&a.action==='create').at(-1)[1].job.schedule,'every day 9am');
  const job = get('jobs').children[0];
  assert(job.textContent.startsWith('Lab checkscheduled'));
  const jobButtons = job.children.at(-1).children;
  assert.deepEqual(jobButtons.map((b)=>b.textContent),['Result','Run now','Pause','Delete']);
  await jobButtons[2].onclick();
  assert.equal(calls.at(-3)[1].action,'pause');
  assert(get('jobs').children[0].textContent.startsWith('Lab checkpaused'));
  const del = get('jobs').children[0].children.at(-1).children.at(-1);
  del.onclick();
  assert.equal(del.textContent,'Delete?');
  await del.onclick();
  assert.equal(memory.get('jobs').length,0);
  await new Promise(setImmediate);
  assert(get('jobs').children[0].textContent.startsWith('No scheduled jobs'));
  assert(!calls.some(([name])=>name==='fullscreen'));
  assert(!html.includes('eyes-room') && html.includes('workspace panel-hidden'));
  const splitter = get('splitter');
  for (const total of [638,650,800,968,1120,1440,1920]) {
    for (const tab of ['activity','browser','vm']) {
      const {preferred, maximum, minimum} = context.splitLimits(total,tab);
      assert(minimum <= maximum);
      assert(total-12-maximum >= Math.min(470,Math.floor((total-12)*.49)));
      assert(preferred <= total/2);
    }
  }
  splitter.onpointerdown({button:0, pointerId:3, clientX:500});
  splitter.onpointermove({pointerId:3,clientX:465});
  splitter.onpointerup({pointerId:3});
  assert.equal(memory.get('marina.width.activity'),'264');
  tabs[2].onclick();
  assert.equal(get('layout').style['--panel-width'],'370px');
  // The VM tab opens the shared Fedora desktop by itself (signed in by the backend).
  await new Promise(setImmediate);
  assert(calls.some(([n,a])=>n==='workspace'&&a.action==='desk'&&a.surface==='vm'));
  splitter.onkeydown({...event,key:'ArrowRight'});
  assert.equal(get('layout').style['--panel-width'],'354px');
  tabs[0].onclick();
  assert.equal(get('layout').style['--panel-width'],'264px');
  tabs[2].onclick();
  assert.equal(get('layout').style['--panel-width'],'354px');
  splitter.ondblclick();
  assert.equal(get('layout').style['--panel-width'],'370px');
  forms[1].elements.address.value = 'https://console.example.test';
  await forms[1].onsubmit(event);
  assert.equal(calls.at(-1)[0], 'workspace');
  assert.equal(calls.at(-1)[1].action,'navigate');
  assert.equal(calls.at(-1)[1].surface,'vm');
  get('work-mode').onclick();
  assert(get('inspector').hidden);
  get('work-mode').onclick();
  assert(!get('inspector').hidden);
  assert(views[0].hidden && !views[2].hidden);
  await new Promise(setImmediate);
  get('expand').onclick();
  await new Promise(setImmediate);
  assert(get('layout').classes.has('expanded'));
  tabs[1].onclick();
  await new Promise(setImmediate);
  assert.equal(calls.at(-1)[1].action,'hide');
  forms[0].elements.address.value='a search';
  await forms[0].onsubmit(event);
  assert.equal(calls.at(-1)[1].address,'https://duckduckgo.com/?q=a%20search');
  forms[0].elements.address.value='javascript:alert(1)';
  await forms[0].onsubmit(event);
  assert(!forms[0].nextElementSibling.hidden);
  assert.equal(calls.at(-1)[1].address,'https://duckduckgo.com/?q=a%20search');
  await get('settings').onclick();
  get('target').value='guest';
  get('follow').checked=true;
  await get('settings-form').onsubmit({...event,submitter:new Element()});
  assert.equal(calls.at(-1)[1].guest,true);
  assert.equal(sent.guest,false);
  get('models').value='claude';   // her turns never go into shared memory
  get('prompt').value='Use the guest';
  await get('composer').events.submit(event);
  assert.equal(calls.filter(([name])=>name==='stream_chat').at(-1)[1].guest,true);
  assert(!views[2].hidden);
  assert(!calls.filter(([name])=>name==='stream_chat').at(-1)[1].message.includes('staging'));
  assert(memory.get('marina.context.v1.guest').includes('Use the guest'));
  // Gemma in guest mode still goes straight to her bridge, never through the guest Hermes.
  await get('new').onclick();
  get('models').value='gemma';
  get('prompt').value='Hello from the guest side';
  await get('composer').events.submit(event);
  assert.equal(calls.filter(([name])=>name==='stream_her'||name==='stream_chat').at(-1)[0],'stream_her');
  get('models').value='claude';
  get('memory').onclick();
  get('memory-clear').onclick();
  get('memory-form').onsubmit(event);
  assert.equal(context.withContext('Clean'),'Clean');
  console.log('Passed desktop checks for the cross-model handoffs, memory isolation, chat, uploads, resizable Work mode and VM launch, the Works on switch, the VM tab opening the Fedora desktop, and scheduled jobs.');
})().catch((error)=>{console.error(error);process.exitCode=1;});
