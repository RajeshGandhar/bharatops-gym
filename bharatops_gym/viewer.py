"""Replay a run in the browser: one self-contained HTML file, no server, no network."""

from __future__ import annotations

import json
from html import escape
from typing import Any

from . import grader, tasks, tools
from .env import MAX_CALLS, Action


def trace(task_id: str, seed: int, actions: list[Action]) -> dict[str, Any]:
    """Play the calls again and note, for each, the answer and every record that changed."""
    w = tasks.build(task_id, seed)
    t = tasks.TASKS[task_id]
    steps = []
    for name, args in actions[:MAX_CALLS]:
        before, day = len(w.journal), w.day
        try:
            result: Any = tools.call(w, name, args)
        except tools.ToolError as e:
            result = {"error": str(e)}
        text = json.dumps(result, ensure_ascii=False, indent=1)
        steps.append({
            "day": day, "tool": name or "(not a tool call)", "args": args,
            "kind": "error" if isinstance(result, dict) and "error" in result else "day" if name == "wait" else "write" if name in tools.WRITES else "read",
            "result": text if len(text) < 6000 else text[:6000] + "\n... cut here by the viewer",
            "changes": [{"by": x[2], "op": x[3], "table": x[4], "id": x[5], "field": x[6], "old": x[7], "new": x[8]} for x in w.journal[before:]],
        })
    case = grader.Case(w)
    rules = [{"name": r.name, "group": r.group, "ok": r.check(case)} for r in grader.rules(w)]
    return {"task": task_id, "seed": seed, "title": t.title, "level": t.level, "kind": t.kind, "trap": t.trap,
            "job": tasks.prompt(task_id, tasks.build(task_id, seed)).split("Job: ")[1], "steps": steps, "rules": rules, "reward": int(all(r["ok"] for r in rules))}


def page(run: dict[str, Any]) -> str:
    data = json.dumps(run, ensure_ascii=False).replace("<", "\\u003c")
    return HTML.replace("__TITLE__", escape(f"{run['task']} seed {run['seed']}: {run['title']}")).replace("__DATA__", data)


HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<style>
:root{color-scheme:light dark;--bg:#f9f9f9;--card:#fff;--ink:#191919;--soft:#666;--line:#e7e7e7;--pick:#e4effc;--accent:#1b64be;--good:#006c10;--bad:#b92b2c}
@media(prefers-color-scheme:dark){:root{--bg:#0b0b0b;--card:#191919;--ink:#efefef;--soft:#9c9c9c;--line:#303030;--pick:#15304f;--accent:#84b9f3;--good:#53c556;--bad:#f08a8a}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
header{padding:16px 20px 12px;max-width:1300px;margin:auto}
h1{font-size:20px;margin:0 0 4px}h2{font-size:14px;margin:18px 0 6px}
p{margin:4px 0;max-width:85ch}.soft{color:var(--soft)}
.verdict{font-weight:650}.ok{color:var(--good)}.no{color:var(--bad)}
.bar{display:flex;gap:8px;align-items:center;margin-top:12px;flex-wrap:wrap}
button{font:inherit;padding:6px 12px;min-height:36px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--ink);cursor:pointer}
button:focus-visible,input:focus-visible,li:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
input[type=range]{flex:1;min-width:160px;accent-color:var(--accent)}
main{display:grid;grid-template-columns:minmax(250px,360px) 1fr;gap:16px;max-width:1300px;margin:auto;padding:0 20px 24px}
ol{list-style:none;margin:0;padding:0;overflow:auto;max-height:72vh;background:var(--card);border:1px solid var(--line);border-radius:8px}
.dayhead{position:sticky;top:0;background:var(--card);color:var(--soft);font-size:12px;padding:8px 12px 4px;border-bottom:1px solid var(--line)}
.step{padding:6px 12px;cursor:pointer;display:flex;justify-content:space-between;gap:8px}
.step[aria-current=true]{background:var(--pick)}
.step span:last-child{font-size:12px;color:var(--soft)}
.read>span:first-child{color:var(--soft)}.error>span:last-child{color:var(--bad)}.write>span:first-child{font-weight:600}
section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 18px;min-width:0}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.45 ui-monospace,Consolas,monospace;margin:0;max-height:34vh;overflow:auto}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-size:13px;width:100%}
th,td{text-align:left;padding:4px 10px 4px 0;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}th{color:var(--soft);font-weight:500}
.mine{font-weight:600}
@media(max-width:760px){main{grid-template-columns:1fr}ol{max-height:32vh}}
</style></head><body>
<header><h1 id="title"></h1><p id="job"></p><p class="soft" id="about"></p><p class="verdict" id="verdict"></p>
<div class="bar"><button id="prev">Previous</button><button id="play">Play</button><button id="next">Next</button>
<input type="range" id="slide" min="0" value="0" aria-label="Step"><span id="count" class="soft"></span>
<label><input type="checkbox" id="reads"> Hide reads</label></div></header>
<main><ol id="steps"></ol><section aria-live="polite"><div id="detail"></div><h2>Final check</h2><div class="scroll"><table id="rules"></table></div></section></main>
<script id="data" type="application/json">__DATA__</script>
<script>
const run=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
const show=v=>v===null||v===''?'(empty)':typeof v==='object'?JSON.stringify(v):String(v);
let at=0,timer=null;const items=[];
$('title').textContent=run.task+' · '+run.title;$('job').textContent=run.job;
$('about').textContent='Level '+run.level+', seed '+run.seed+'. The trap: '+run.trap+'.';
const failed=run.rules.filter(r=>!r.ok);
$('verdict').textContent=run.reward?'✓ Scored 1. All '+run.rules.length+' rules passed.':'✗ Scored 0. Failed: '+failed.map(r=>r.name).join(', ')+'.';
$('verdict').classList.add(run.reward?'ok':'no');
let day=null;run.steps.forEach((s,i)=>{if(s.day!==day){day=s.day;$('steps').append(el('li','Day '+day,'dayhead'))}
 const li=el('li',undefined,'step '+s.kind);li.tabIndex=0;li.append(el('span',s.tool),el('span',s.kind==='error'?'refused':s.kind==='write'?'changes records':''));
 li.onclick=()=>go(i);li.onkeydown=e=>{if(e.key==='Enter')go(i)};items.push(li);$('steps').append(li)});
$('slide').max=Math.max(0,run.steps.length-1);
function row(tr,cells,tag){for(const c of cells)tr.append(el(tag||'td',c));return tr}
const head=el('tr');row(head,['Rule','Checks','Result'],'th');$('rules').append(head);
for(const r of [...failed,...run.rules.filter(r=>r.ok)]){const tr=row(el('tr'),[r.name,r.group==='goal'?'the job':'nothing else changed']);tr.append(el('td',r.ok?'✓ pass':'✗ fail',r.ok?'ok':'no'));$('rules').append(tr)}
function go(i){if(!run.steps.length)return;at=Math.max(0,Math.min(run.steps.length-1,i));const s=run.steps[at],d=$('detail');
 items.forEach((x,k)=>x.setAttribute('aria-current',k===at));items[at].scrollIntoView({block:'nearest'});
 $('slide').value=at;$('count').textContent='Step '+(at+1)+' of '+run.steps.length+', day '+s.day;d.replaceChildren();
 d.append(el('h2','Call'),el('pre',s.tool+'('+Object.entries(s.args).map(([k,v])=>k+'='+JSON.stringify(v)).join(', ')+')'),el('h2','Answer'),el('pre',s.result));
 if(s.changes.length){d.append(el('h2','Records changed: '+s.changes.length));const t=el('table');t.append(row(el('tr'),['By','Record','Field','Before','After'],'th'));
  for(const c of s.changes){const tr=row(el('tr'),[c.by==='agent'?'agent':'shop',c.table+' / '+c.id,c.op==='update'?c.field:c.op,show(c.old),show(c.new)]);if(c.by==='agent')tr.className='mine';t.append(tr)}
  const b=el('div',undefined,'scroll');b.append(t);d.append(b)}}
const hidden=i=>$('reads').checked&&run.steps[i].kind==='read';
function move(n){let i=at+n;while(run.steps[i]&&hidden(i))i+=n;if(run.steps[i])go(i);else stop()}
function stop(){clearInterval(timer);timer=null;$('play').textContent='Play'}
$('prev').onclick=()=>move(-1);$('next').onclick=()=>move(1);$('slide').oninput=e=>go(+e.target.value);
$('play').onclick=()=>{if(timer)return stop();if(at===run.steps.length-1)go(0);$('play').textContent='Pause';timer=setInterval(()=>move(1),700)};
$('reads').onchange=()=>items.forEach((x,i)=>x.style.display=hidden(i)?'none':'');
document.addEventListener('keydown',e=>{if(e.target.tagName==='INPUT')return;if(e.key==='ArrowRight')move(1);if(e.key==='ArrowLeft')move(-1)});
go(0);
</script></body></html>
"""
