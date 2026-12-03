import asyncio
import json
import os
import secrets
import shutil
import time
import uuid
import zipfile
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, File, UploadFile, Header, HTTPException, Depends
from fastapi.responses import FileResponse
from converter import convert, unique_name, sha256

ROOT = Path(os.getenv('DATA_DIR','/data'))
KEY = os.getenv('API_KEY','')
WORKERS = max(1,min(3,int(os.getenv('WORKERS','2'))))
MAX_FILE = 25*1024**2
MAX_BATCH = 500*1024**2
MAX_ACTIVE = 3
TTL = 86400
jobs = {}
tasks = set()
pool = ProcessPoolExecutor(max_workers=WORKERS, mp_context=get_context("spawn"))

def auth(x_api_key: str = Header(default='')):
    if not KEY or not secrets.compare_digest(KEY,x_api_key):
        raise HTTPException(401,'Credencial inválida')

def save(job):
    folder = ROOT/job['id']; tmp = folder/'status.tmp'
    tmp.write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(folder/'status.json')

def process_one(folder, item):
    src = folder/'input'/item['internal']; dst = folder/'output'/item['output']
    try:
        result = convert(src,dst)
        return {'status':'concluido', **result}
    except Exception as exc:
        dst.unlink(missing_ok=True)
        return {'status':'erro','error':f'{type(exc).__name__}: {str(exc)[:300]}'}

async def run(job):
    folder = ROOT/job['id']; loop = asyncio.get_running_loop()
    job['status']='processando'; save(job)
    async def one(item):
        if item['status']=='erro': return
        item['status']='processando'; save(job)
        item.update(await loop.run_in_executor(pool,process_one,folder,item)); save(job)
    try:
        await asyncio.gather(*(one(item) for item in job['files']))
        job['converted']=sum(i['status']=='concluido' for i in job['files'])
        job['failed']=len(job['files'])-job['converted']
        final_status='concluido' if not job['failed'] else 'concluido_com_erros'
        report={**job,'status':final_status,'finished_at':time.time()}
        def archive():
            with zipfile.ZipFile(folder/'result.tmp','w',compression=zipfile.ZIP_DEFLATED) as z:
                for item in job['files']:
                    if item['status']=='concluido': z.write(folder/'output'/item['output'],item['output'])
                z.writestr('relatorio.json',json.dumps(report,ensure_ascii=False,indent=2))
            with zipfile.ZipFile(folder/'result.tmp') as z:
                if z.testzip() is not None: raise ValueError('ZIP inválido')
            (folder/'result.tmp').replace(folder/'result.zip')
        await asyncio.to_thread(archive)
        job.update(status=final_status,finished_at=report['finished_at']); save(job)
    except Exception:
        job['status']='erro_lote'; job['finished_at']=time.time(); save(job)
    finally:
        shutil.rmtree(folder/'input',ignore_errors=True)
        shutil.rmtree(folder/'output',ignore_errors=True)

async def cleanup():
    while True:
        for ident,job in list(jobs.items()):
            if job.get('finished_at',float('inf')) < time.time()-TTL:
                shutil.rmtree(ROOT/ident,ignore_errors=True); jobs.pop(ident,None)
        await asyncio.sleep(300)

@asynccontextmanager
async def lifespan(app):
    if not KEY or KEY=='replace-with-random-secret': raise RuntimeError('Configure API_KEY')
    ROOT.mkdir(parents=True,exist_ok=True)
    for folder in ROOT.iterdir():
        if not folder.is_dir(): continue
        try:
            if str(uuid.UUID(folder.name)) != folder.name: continue
            job=json.loads((folder/'status.json').read_text()); jobs[folder.name]=job
            if job['status'] in {'recebendo','pendente','processando'}:
                job.update(status='erro_lote',finished_at=time.time(),error='Processamento interrompido por reinício; reenvie o lote'); save(job)
            shutil.rmtree(folder/'input',ignore_errors=True); shutil.rmtree(folder/'output',ignore_errors=True)
        except (ValueError,OSError,KeyError): continue
    task=asyncio.create_task(cleanup())
    yield
    task.cancel()

app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)

@app.get('/health')
def health(): return {'status':'ok'}

@app.post('/batches',status_code=202,dependencies=[Depends(auth)])
async def create(files: list[UploadFile]=File(...)):
    if not 1<=len(files)<=100: raise HTTPException(400,'Envie de 1 a 100 arquivos')
    if sum(j['status'] in {'recebendo','pendente','processando'} for j in jobs.values())>=MAX_ACTIVE:
        raise HTTPException(429,'Fila cheia')
    ident=str(uuid.uuid4()); folder=ROOT/ident; (folder/'input').mkdir(parents=True); (folder/'output').mkdir()
    job={'id':ident,'status':'recebendo','created_at':time.time(),'files':[]}; jobs[ident]=job; save(job)
    used=set(); total=0
    try:
        for upload in files:
            original=upload.filename or 'arquivo'; suffix=Path(original).suffix.lower()[:12]
            if not suffix.isascii() or not suffix[1:].isalnum(): suffix=''
            internal=str(uuid.uuid4())+suffix; src=folder/'input'/internal
            item={'original':original,'internal':internal,'output':unique_name(original,used),'status':'pendente'}; job['files'].append(item)
            size=0
            with src.open('wb') as f:
                while chunk:=await upload.read(1024*1024):
                    size+=len(chunk); total+=len(chunk)
                    if total>MAX_BATCH: raise HTTPException(413,'Lote excede 500 MiB')
                    if size<=MAX_FILE: f.write(chunk)
            await upload.close()
            item['bytes_original']=size
            if not 0<size<=MAX_FILE:
                item.update(status='erro',error='Arquivo vazio ou excede 25 MiB'); src.unlink(missing_ok=True)
            else: item['sha256_original']=sha256(src)
        job['status']='pendente'; save(job)
        task=asyncio.create_task(run(job)); tasks.add(task); task.add_done_callback(tasks.discard)
        return {'id':ident,'status':'pendente','received':len(files)}
    except BaseException:
        jobs.pop(ident,None); shutil.rmtree(folder,ignore_errors=True); raise

@app.get('/batches/{ident}',dependencies=[Depends(auth)])
async def status(ident: str):
    if ident not in jobs: raise HTTPException(404,'Lote inexistente')
    job=jobs[ident]
    return {**job,'processed':sum(i['status'] in {'concluido','erro'} for i in job['files'])}

@app.get('/batches/{ident}/download',dependencies=[Depends(auth)])
async def download(ident: str):
    if ident not in jobs: raise HTTPException(404,'Lote inexistente')
    path=ROOT/ident/'result.zip'
    if jobs[ident]['status'] not in {'concluido','concluido_com_erros'} or not path.is_file(): raise HTTPException(409,'ZIP indisponível')
    return FileResponse(path,media_type='application/zip',filename=f'comprovantes-{ident}.zip')
