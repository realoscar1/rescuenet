const $ = id => document.getElementById(id);
let state = null, refreshing = false;
const labels = {MESH:'Wi-Fi Mesh', LORA:'LoRa', OFFLINE:'Sem ligação',CHECKING:'A verificar'};
const statuses = {delivered:'Entregue · ACK',received:'Recebida',pending:'Pendente',sending:'A aguardar ACK',queued:'Em fila'};
function time(value){return new Date(value*1000).toLocaleTimeString('pt-PT');}
async function api(path, data){const response=await fetch(path,{method:data===undefined?'GET':'POST',headers:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)});const result=await response.json();if(!response.ok)throw Error(result.error||'Erro na comunicação');return result;}
function text(id,value){$(id).textContent=value;}
function cell(row,value,detail){const td=document.createElement('td');td.textContent=value;if(detail){const small=document.createElement('small');small.textContent=detail;td.append(small);}row.append(td);return td;}
function render(s){state=s; const mode=s.mode;
  text('side-zone',s.zone);text('zone-letter',s.zone);text('zone-peer','Gateway remoto: '+s.other);text('destination','→ Zona '+s.other);
  text('env',s.simulation?'SIMULAÇÃO LOCAL':'REDE DE LABORATÓRIO');text('channel',labels[mode]);text('rtt',s.rtt===null?'—':s.rtt+' ms');
  text('delivered',s.counts.delivered||0);text('pending',(s.counts.pending||0)+(s.counts.sending||0)+(s.counts.queued||0));
  const messages={MESH:['Comunicação operacional','O gateway remoto responde. As mensagens seguem pela rede IP.'],LORA:['Modo de emergência',s.simulation?'A ligação IP falhou. As mensagens utilizam o canal LoRa simulado.':'A ligação IP falhou. Canal LoRa local disponível; entrega sujeita a ACK.'],OFFLINE:['Comunicação interrompida','Sem canal disponível. As mensagens permanecem guardadas localmente.'],CHECKING:['A verificar ligação','A aguardar confirmação de conectividade entre gateways.']};
  text('mode-title',messages[mode][0]);text('mode-description',messages[mode][1]);
  text('channel-detail',mode==='LORA'?(s.simulation?'Canal simulado':'USB / rádio físico'):mode==='MESH'?'Transporte HTTP local':mode==='OFFLINE'?'Fila persistente':'A aguardar heartbeat');
  document.querySelector('.hero').classList.toggle('emergency',mode==='LORA');document.querySelector('.hero').classList.toggle('offline',mode==='OFFLINE');
  document.querySelector('.topology').setAttribute('class','topology '+mode.toLowerCase());text('network-state',labels[mode]);text('radio-caption',s.simulation?'(simulado)':s.radio_enabled?'(USB ligado)':'(USB indisponível)');
  $('radio-diagnostics').hidden=s.simulation;
  const radio=s.radio||{};
  text('radio-usb',radio.connected?(radio.device||'Ligado'):'Indisponível');
  text('radio-rssi',radio.rssi==null?'—':radio.rssi+' dBm');
  text('radio-snr',radio.snr==null?'—':radio.snr+' dB');
  text('radio-rx-age',radio.last_rx_age==null?'Sem pacote recebido':Math.floor(radio.last_rx_age)+' s desde último RX');
  text('radio-cooldown',radio.cooldown?radio.cooldown+' s':'Pronto');
  text('radio-queue',radio.queued_frames||0);
  text('radio-error',radio.error||'Ligação USB local; não comprova alcance remoto.');
  $('sim-controls').hidden=!s.simulation;document.querySelectorAll('.toggle').forEach(b=>b.setAttribute('aria-checked',String(b.dataset.link==='mesh'?s.mesh_enabled:s.radio_enabled)));
  text('heartbeat',s.failures?`${s.failures} falha(s) consecutiva(s)`:`${s.successes} heartbeat(s) OK`);
  $('empty').hidden=s.messages.length!==0;$('messages').replaceChildren();
  s.messages.forEach(m=>{const row=document.createElement('tr');cell(row,time(m.created));cell(row,m.body,`Zona ${m.source} → ${m.destination} · ${m.priority==='sos'?'SOS · ':''}${m.id.slice(0,8)}`);cell(row,m.transport?labels[m.transport]+(m.transport==='LORA'&&s.simulation?' (sim.)':''):'—');const td=cell(row,'');const tag=document.createElement('span');tag.className='status '+(['delivered','received'].includes(m.status)?'ok':'wait');tag.textContent=statuses[m.status]||m.status;td.append(tag);$('messages').append(row);});
  $('event-list').replaceChildren();s.events.forEach(e=>{const row=document.createElement('div');row.className='event';const t=document.createElement('time');t.textContent=time(e.ts);const detail=document.createElement('span');detail.textContent=e.detail;row.append(t,detail);$('event-list').append(row);});
}
async function refresh(){if(refreshing)return;refreshing=true;try{render(await api('/api/state'));}catch(e){text('env','GATEWAY INACESSÍVEL');}finally{refreshing=false;}}
function notice(message,error=false){text('notice',message);$('notice').classList.toggle('error',error);}
function updateCount(){const n=new TextEncoder().encode($('message').value).length;text('byte-count',n+' / 120 bytes');$('send').disabled=n>120||!$('message').value.trim();}
$('message').addEventListener('input',updateCount);
document.querySelectorAll('[data-message]').forEach(b=>b.onclick=()=>{$('message').value=b.dataset.message;if(b.textContent!=='Em segurança')document.querySelector('input[value=sos]').checked=true;updateCount();});
$('message-form').onsubmit=async e=>{e.preventDefault();$('send').disabled=true;try{await api('/api/messages',{body:$('message').value,priority:new FormData(e.target).get('priority')});$('message').value='';notice('Mensagem guardada. A aguardar confirmação do destino.');await refresh();}catch(e){notice(e.message,true);}finally{updateCount();}};
document.querySelectorAll('.toggle').forEach(b=>b.onclick=async()=>{b.disabled=true;try{await api('/api/link',{link:b.dataset.link,enabled:b.getAttribute('aria-checked')!=='true'});await refresh();}catch(e){notice(e.message,true);}finally{b.disabled=false;}});
$('retry').onclick=async()=>{try{await api('/api/retry',{});await refresh();notice('Fila reativada.');}catch(e){notice(e.message,true);}};
setInterval(()=>text('clock',new Date().toLocaleTimeString('pt-PT')),1000);updateCount();refresh();setInterval(refresh,1000);
