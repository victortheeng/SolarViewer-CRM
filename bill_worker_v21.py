"""Local bounded document reader. No file retention, no outbound provider."""
import sys, subprocess, shutil, io, warnings
from pathlib import Path

def ocr_image(im,path):
    from PIL import ImageOps
    if im.width*im.height>16_000_000:raise ValueError()
    im=ImageOps.exif_transpose(im).convert('L');im.thumbnail((2400,2400));dst=path.with_suffix('.png');im.save(dst)
    exe=shutil.which('tesseract')
    if not exe:raise ValueError()
    r=subprocess.run([exe,str(dst),'stdout','-l','por','--psm','6'],capture_output=True,timeout=20,check=True)
    return r.stdout.decode('utf-8',errors='replace')[:40000]

def main():
    typ=sys.argv[1];path=Path(sys.argv[2]);data=path.read_bytes()
    if len(data)>5*1024*1024:raise ValueError()
    if typ=='pdf':
        from pypdf import PdfReader
        if not data.startswith(b'%PDF-'):raise ValueError()
        reader=PdfReader(io.BytesIO(data),strict=False)
        if reader.is_encrypted or not 1<=len(reader.pages)<=10:raise ValueError()
        text='\n'.join((p.extract_text() or '')[:12000] for p in reader.pages)[:40000]
        if len(text.strip())<20:
            import pypdfium2 as pdfium
            doc=pdfium.PdfDocument(data)
            try:
                page=doc[0];bitmap=page.render(scale=min(2.5,2400/max(page.get_size())))
                try:text=ocr_image(bitmap.to_pil(),path)
                finally:bitmap.close();page.close()
            finally:doc.close()
    elif typ=='image':
        from PIL import Image,ImageOps
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as im:
                if im.format not in ('PNG','JPEG') or im.width*im.height>16_000_000:raise ValueError()
                text=ocr_image(im,path)
    else:raise ValueError()
    if not text.strip():raise ValueError()
    sys.stdout.buffer.write(text.encode('utf-8'))
if __name__=='__main__':
    try:main()
    except Exception:sys.exit(2)
