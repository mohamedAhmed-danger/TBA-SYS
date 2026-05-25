from pathlib import Path
from PIL import Image
import fitz  # pip install pymupdf

def compress_pdf(input_path, output_path, dpi=100):
    doc = fitz.open(input_path)
    out = fitz.open()
    for page in doc:
        mat = fitz.Matrix(dpi/72, dpi/72)
        pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB)
        img_page = fitz.open()
        img_page.new_page(width=pix.width, height=pix.height)
        img_page[0].insert_image(img_page[0].rect, pixmap=pix)
        out.insert_pdf(img_page)
    out.save(output_path, garbage=4, deflate=True)
    orig = Path(input_path).stat().st_size / 1_000_000
    comp = Path(output_path).stat().st_size / 1_000_000
    print(f"  {orig:.1f}MB → {comp:.1f}MB")

out_dir = Path("./pdfs/compressed")
out_dir.mkdir(exist_ok=True)

for f in Path("./pdfs/large").glob("*.pdf"):
    print(f"\n{f.name}")
    compress_pdf(f, out_dir / f.name)