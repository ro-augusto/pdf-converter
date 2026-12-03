'use strict';
const $ = id => document.getElementById(id);
const MiB = 1024 ** 2;
const terminal = new Set(['concluido', 'concluido_com_erros', 'erro_lote']);
let files = [], busy = false, batchId = null;
const size = n => `${(n / MiB).toFixed(2)} MiB`;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
function render() {
  $('count').textContent = `${files.length} arquivo(s) · ${size(files.reduce((s,f)=>s+f.size,0))}`;
  $('files').replaceChildren();
  files.forEach((file, i) => {
    const li = document.createElement('li'), text = document.createElement('span'), info = document.createElement('small'), btn = document.createElement('button');
    text.textContent = file.name; info.textContent = size(file.size); text.append(info);
    btn.textContent = 'Remover'; btn.className = 'secondary'; btn.disabled = busy;
    btn.addEventListener('click',()=>{files.splice(i,1);render();});
    li.append(text,btn); $('files').append(li);
  });
  $('clear').disabled = busy || !files.length; $('convert').disabled = busy || !files.length;
  $('picker').disabled = busy; $('drop').classList.toggle('disabled',busy);
}
function add(incoming) {
  if (busy) return;
  const next = [...files,...incoming];
  const invalid = next.find(f=>f.size===0 || f.size>25*MiB);
  if (invalid) {$('notice').textContent = `Arquivo vazio ou acima de 25 MiB: ${invalid.name}. Seleção não adicionada.`;return;}
  if(next.length>100 || next.reduce((s,f)=>s+f.size,0)>500*MiB){$('notice').textContent='O lote excede 100 arquivos ou 500 MiB. Seleção não adicionada.';return;}
  files=next; $('notice').textContent='';render();
}
$('picker').addEventListener('change',e=>{add(e.target.files);e.target.value='';});
$('clear').addEventListener('click',()=>{files=[];$('notice').textContent='';render();});
for(const event of ['dragenter','dragover','dragleave','drop']) $('drop').addEventListener(event,e=>{e.preventDefault();$('drop').classList.toggle('over',!busy && ['dragenter','dragover'].includes(event));if(event==='drop')add(e.dataTransfer.files);});
async function api(path, options={}) {
  const response = await fetch(`/api${path}`,{...options,cache:'no-store'});
  if(!response.ok){const data=await response.json().catch(()=>null);throw new Error(typeof data?.detail==='string'?data.detail:`Falha HTTP ${response.status}`);}
  return response.json();
}
function show(job){
  const items=job.files || [], done=items.filter(f=>f.status==='concluido').length, failed=items.filter(f=>f.status==='erro').length;
  $('progress').value=items.length?100*(done+failed)/items.length:0;
  $('state').textContent=({recebendo:'Recebendo arquivos',pendente:'Aguardando processamento',processando:'Convertendo arquivos',concluido:'Conversão concluída',concluido_com_erros:'Concluído com falhas',erro_lote:'Falha no lote'})[job.status] || 'Processamento';
  $('summary').textContent=`${done} convertido(s) · ${failed} falha(s) · ${items.length} arquivo(s)`;
  $('details').replaceChildren();
  for(const f of items){const li=document.createElement('li'), name=document.createElement('span'), status=document.createElement('small');name.textContent=f.original;status.textContent=f.status==='concluido'?`PDF: ${f.output}`:f.status==='erro'?`Falha: ${f.error || 'Erro de conversão'}`:f.status==='processando'?'Processando':'Aguardando';status.className=f.status==='erro'?'failed':f.status==='concluido'?'ok':'';name.append(status);li.append(name);$('details').append(li);}
  if(job.status==='erro_lote') $('notice').textContent='O lote não pôde ser finalizado. '+(job.error || 'Reenvie os originais.');
  if(['concluido','concluido_com_erros'].includes(job.status)){$('download').href=`/api/batches/${encodeURIComponent(batchId)}/download`;$('download').hidden=false;}
}
async function poll(){
  for(;;){const job=await api(`/batches/${encodeURIComponent(batchId)}`,{signal:AbortSignal.timeout(15000)});show(job);if(terminal.has(job.status))return;await sleep(2500);}
}
async function monitor(){try{await poll();}catch(e){$('notice').textContent=`Não foi possível consultar o lote: ${e.message}. A conversão pode continuar no servidor.`;$('resume').hidden=false;}finally{busy=false;render();}}
$('resume').addEventListener('click',async()=>{if(busy||!batchId)return;busy=true;render();$('resume').hidden=true;$('notice').textContent='';await monitor();});
$('convert').addEventListener('click',async()=>{
  if(busy||!files.length)return;busy=true;batchId=null;render();$('notice').textContent='';$('result').hidden=false;$('download').hidden=true;$('resume').hidden=true;$('details').replaceChildren();$('progress').removeAttribute('value');$('state').textContent='Enviando arquivos';$('summary').textContent='Aguarde o recebimento do lote.';
  const body=new FormData();for(const file of files)body.append('files',file);
  try{const job=await api('/batches',{method:'POST',body});if(!job.id)throw new Error('Resposta sem identificador de lote');batchId=job.id;await monitor();}
  catch(e){$('state').textContent='Envio não confirmado';$('progress').value=0;$('summary').textContent='';$('notice').textContent=`${e.message}. Se a conexão caiu durante o envio, o servidor pode ter recebido o lote.`;busy=false;render();}
});
render();
