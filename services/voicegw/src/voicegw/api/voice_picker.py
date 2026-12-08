"""Self-contained voice picker page, served at ``/voices``."""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>voicegw voices</title>
<style>
body{font-family:system-ui,sans-serif;max-width:900px;margin:24px auto;padding:0 12px}
textarea{width:100%;font-size:18px;padding:8px;box-sizing:border-box}
table{border-collapse:collapse;width:100%;margin-top:12px}
td,th{border-bottom:1px solid #ddd;padding:8px;text-align:left}
button{padding:6px 14px;cursor:pointer}
.off{color:#999}.status{color:#555;margin:8px 0}
</style></head><body>
<h2>Voices <small id="engine"></small></h2>
<textarea id="text" rows="3" dir="auto">مرحبا، أنا مساعد الدعم. كيف أقدر أساعدك النهاردة؟ I can also help in English.</textarea>
Engine: <select id="engines"></select> <button id="switch">Switch engine</button>
<div class="status" id="status"></div>
<button id="all">Play all in order</button>
<table><thead><tr><th>Voice</th><th>Label</th><th>Lang</th><th>Type</th><th></th></tr></thead>
<tbody id="rows"></tbody></table>
<audio id="player" controls style="width:100%;margin-top:12px"></audio>
<script>
const rows=document.getElementById('rows'),status=document.getElementById('status');
const player=document.getElementById('player');
let voices=[];
async function speak(id){
  status.textContent='Generating '+id+'...';
  const t0=performance.now();
  const r=await fetch('/v1/audio/speech',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({model:'tts',input:document.getElementById('text').value,voice:id,response_format:'wav'})});
  if(!r.ok){status.textContent=id+': '+r.status+' '+(await r.text());return false}
  player.src=URL.createObjectURL(await r.blob());
  status.textContent=id+': generated in '+((performance.now()-t0)/1000).toFixed(1)+'s';
  await player.play();
  return new Promise(res=>player.onended=()=>res(true));
}
const sel=document.getElementById('engines');
document.getElementById('switch').onclick=async()=>{
  status.textContent='Switching to '+sel.value+' (first load can take minutes)...';
  const r=await fetch('/v1/tts/engine',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({engine:sel.value})});
  status.textContent=r.ok?'Active engine: '+sel.value:'Switch failed: '+(await r.text());
  load();
};
async function load(){
  rows.innerHTML='';
  const [v,e]=await Promise.all([fetch('/v1/voices').then(r=>r.json()),fetch('/v1/tts/engines').then(r=>r.json())]);
  sel.innerHTML=e.available.map(x=>'<option'+(x===e.active?' selected':'')+'>'+x+'</option>').join('');
  document.getElementById('engine').textContent='(active TTS: '+e.active+')';
  voices=v.data;
  for(const x of voices){
    const tr=document.createElement('tr');
    if(!x.playable)tr.className='off';
    tr.innerHTML='<td>'+x.id+'</td><td>'+x.label+'</td><td>'+x.language+'</td><td>'+(x.is_clone?'clone':'preset/design')+'</td><td></td>';
    if(x.playable){const b=document.createElement('button');b.textContent='Play';b.onclick=()=>speak(x.id);tr.lastChild.appendChild(b)}
    else tr.lastChild.textContent='not for this engine';
    rows.appendChild(tr);
  }
}
document.getElementById('all').onclick=async()=>{for(const x of voices.filter(v=>v.playable)){if(!await speak(x.id))break}};
load();
</script></body></html>
"""
