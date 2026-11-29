#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"
MMDC="$HOME/.local/bin/mmdc"
TMP_DIR=".build_tmp"

rm -rf "$TMP_DIR"
mkdir -p "$TMP_DIR"

for f in *.md; do
    base="${f%.md}"
    echo "Generating ${base}.pdf..."

    "$MMDC" -i "$f" -o "$TMP_DIR/$f" -e png -s 3 -b white -p .puppeteer.json
    [ -f "$TMP_DIR/$f" ] || cp "$f" "$TMP_DIR/$f"

    # Rewrite internal .md links to .pdf in the temp copy
    sed -i -E 's|\(\./([^)]+)\.md\)|(\1.pdf)|g; s|\(([^/:)]+)\.md\)|(\1.pdf)|g' "$TMP_DIR/$f"

    (
        cd "$TMP_DIR"
        pandoc "$f" \
            -f markdown-implicit_figures \
            --css="../pdf_style.css" \
            --metadata title="$base" \
            --pdf-engine=weasyprint \
            -o "../${base}.pdf"
    )

    # Strip hardcoded file:///... paths so links resolve in the current folder
    python3 -c '
import os, sys
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, TextStringObject

pdf_path = sys.argv[1]
reader = PdfReader(pdf_path)
writer = PdfWriter()
for page in reader.pages:
    writer.add_page(page)

for page in writer.pages:
    for annot_ref in page.get("/Annots") or []:
        annot = annot_ref.get_object()
        if annot.get("/Subtype") == "/Link" and "/A" in annot:
            action = annot["/A"].get_object()
            uri = str(action.get("/URI", ""))
            if uri.startswith("file://"):
                action[NameObject("/URI")] = TextStringObject(os.path.basename(uri))

with open(pdf_path, "wb") as fp:
    writer.write(fp)
' "${base}.pdf"
done

rm -rf "$TMP_DIR"
echo "Done."