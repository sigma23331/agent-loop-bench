Word extraction produces incorrect results after character tolerance changes

#### Description

When extracting words from PDF text, the word boundaries are being incorrectly determined, causing characters that should be part of the same word to be split into separate words, and characters that should be separate words to be merged together.

#### Steps/Code to Reproduce

```python
import pdfplumber

# Open any PDF with text
with pdfplumber.open("sample.pdf") as pdf:
    page = pdf.pages[0]
    
    # Extract words - this will show incorrect word boundaries
    words = page.extract_words()
    
    # Compare with dedupe_chars version
    words_deduped = page.dedupe_chars().extract_words()
    
    # The word boundaries and text content will be different
    print("Regular extraction:", words[-1]['text'])
    print("Deduped extraction:", words_deduped[-1]['text'])
```

The word extraction logic appears to be incorrectly handling character grouping, leading to malformed words where characters that belong together are split apart, and characters from different logical words are incorrectly merged.

This affects text extraction, word extraction, and any downstream processing that relies on proper word boundary detection.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
