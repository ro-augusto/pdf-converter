from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pytest
from PIL import Image
from converter import convert,unique_name

def test_names():
    used=set()
    assert [unique_name(n,used) for n in ['Pagamento.png','pagamento.docx','Pagamento (2).jpg','Pagamento.png']]==['Pagamento.pdf','pagamento (2).pdf','Pagamento (2) (2).pdf','Pagamento (3).pdf']

def test_png(tmp_path):
    src=tmp_path/'a.png'; dst=tmp_path/'a.pdf'
    Image.new('RGBA',(100,100),(255,0,0,128)).save(src)
    assert convert(src,dst)['pages']==1
    from converter import sha256
    assert convert(dst,tmp_path/'copy.pdf')['sha256_pdf']==sha256(dst)

def test_gif(tmp_path):
    src=tmp_path/'a.gif'; dst=tmp_path/'a.pdf'
    a=Image.new('RGB',(20,20),'red'); b=Image.new('RGB',(20,20),'blue')
    a.save(src,save_all=True,append_images=[b],duration=100)
    assert convert(src,dst)['pages']==2

def test_bad(tmp_path):
    src=tmp_path/'a.png'; src.write_bytes(b'broken')
    with pytest.raises(ValueError): convert(src,tmp_path/'a.pdf')
