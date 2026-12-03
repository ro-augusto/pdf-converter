import hashlib
import os
import re
import subprocess
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory
import fitz
from PIL import Image, ImageOps, ImageSequence

Image.MAX_IMAGE_PIXELS = 30_000_000
IMAGE_FORMATS = {'PNG','JPEG','GIF','TIFF','WEBP','BMP','HEIF','ICO','AVIF'}
OFFICE = {'.doc','.docx','.odt','.rtf','.txt','.xls','.xlsx','.ods','.ppt','.pptx','.odp'}
MAX_PAGES = 250
MAX_PIXELS = 100_000_000
MAX_PDF = 100 * 1024**2

def sha256(path):
    with open(path,'rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def unique_name(original, used):
    name = unicodedata.normalize('NFC', original.replace('\\','/').split('/')[-1])
    stem = Path(name).stem
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', '_', stem).strip(' .') or 'arquivo'
    stem = stem[:100]
    if re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])', stem):
        stem = '_' + stem
    candidate = stem + '.pdf'
    i = 2
    while candidate.casefold() in used:
        candidate = f'{stem} ({i}).pdf'; i += 1
    used.add(candidate.casefold())
    return candidate

def validate_pdf(path):
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_PDF:
        raise ValueError('PDF ausente ou tamanho inválido')
    with fitz.open(path) as doc:
        if not doc.is_pdf or doc.needs_pass or doc.is_repaired or not 1 <= len(doc) <= MAX_PAGES:
            raise ValueError('PDF inválido, protegido, reparado ou excede limite de páginas')
        for page in doc:
            rect = page.rect
            if rect.width <= 0 or rect.height <= 0:
                raise ValueError('Página inválida')
            scale = min(1, 1000/max(rect.width,rect.height))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale,scale), alpha=False)
            if not pix.width or not pix.height:
                raise ValueError('Página não renderizável')
        return len(doc)

def image_to_pdf(src, dst):
    with Image.open(src) as im:
        if im.format not in IMAGE_FORMATS:
            raise ValueError('Formato de imagem não permitido')
        count = getattr(im,'n_frames',1)
        if count > MAX_PAGES:
            raise ValueError('Limite de quadros excedido')
        total = 0
        with fitz.open() as doc:
            import io
            for frame in ImageSequence.Iterator(im):
                total += frame.width * frame.height
                if total > MAX_PIXELS or frame.width*frame.height > Image.MAX_IMAGE_PIXELS:
                    raise ValueError('Limite de pixels excedido')
                img = ImageOps.exif_transpose(frame).convert('RGBA')
                bg = Image.new('RGB',img.size,'white'); bg.paste(img,mask=img.getchannel('A'))
                buf = io.BytesIO(); bg.save(buf,format='PNG')
                w,h = bg.size; scale = min(1, 1440/max(w,h))
                page = doc.new_page(width=w*scale,height=h*scale)
                page.insert_image(page.rect,stream=buf.getvalue())
            doc.save(dst, deflate=True)
        return count

def office_to_pdf(src,dst):
    with TemporaryDirectory() as tmp:
        root = Path(tmp); profile = root/'profile'; out = root/'out'; out.mkdir()
        # Macro security level 3 (very high), fresh profile for every conversion.
        user = profile/'user'; user.mkdir(parents=True)
        (user/'registrymodifications.xcu').write_text('''<?xml version="1.0" encoding="UTF-8"?><oor:items xmlns:oor="http://openoffice.org/2001/registry"><item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item></oor:items>''')
        cmd = ['libreoffice',f'-env:UserInstallation={profile.as_uri()}','--headless','--nologo','--nodefault','--norestore','--convert-to','pdf','--outdir',str(out),str(src)]
        result = subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90,check=False)
        generated = out/(src.stem+'.pdf')
        if result.returncode or not generated.is_file():
            raise ValueError('LibreOffice não conseguiu converter o documento')
        import shutil
        shutil.move(generated,dst)

def convert(src,dst):
    import shutil
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass
    with src.open('rb') as f: header = f.read(1024)
    expected = None
    if b'%PDF-' in header[:1024]:
        shutil.copyfile(src,dst)
    else:
        from PIL import UnidentifiedImageError
        try:
            with Image.open(src) as im: fmt = im.format
        except UnidentifiedImageError:
            fmt = None
        if fmt in IMAGE_FORMATS:
            expected = image_to_pdf(src,dst)
        elif src.suffix.lower() in OFFICE:
            import magic
            mime = magic.from_file(str(src),mime=True)
            allowed = (mime.startswith(('application/vnd.','text/')) or mime in {'application/msword','application/rtf','application/x-ole-storage','application/CDFV2','application/zip'})
            if not allowed:
                raise ValueError('Conteúdo incompatível com documento Office')
            office_to_pdf(src,dst)
        else:
            raise ValueError('Formato não suportado')
    pages = validate_pdf(dst)
    if expected is not None and pages != expected:
        raise ValueError('Quantidade de páginas diferente da origem')
    return {'pages':pages,'sha256_pdf':sha256(dst),'bytes_pdf':dst.stat().st_size}
