from pypdf import PdfWriter, PdfReader
from pathlib import Path

def split_pdf(path, pages_per_chunk=15):
    reader = PdfReader(path)
    stem = Path(path).stem
    out_dir = Path(path).parent / "chunks"
    out_dir.mkdir(exist_ok=True)
    for i in range(0, len(reader.pages), pages_per_chunk):
        writer = PdfWriter()
        for pg in reader.pages[i:i+pages_per_chunk]:
            writer.add_page(pg)
        chunk_path = out_dir / f"{stem}_part{i//pages_per_chunk+1}.pdf"
        with open(chunk_path, "wb") as f:
            writer.write(f)
        print(f"✓ {chunk_path.name}")

for f in Path("./pdfs/large").glob("*.pdf"):
    if f.stat().st_size > 10_000_000:  # أكبر من 10MB
        print(f"\nSplitting: {f.name}")
        split_pdf(f)