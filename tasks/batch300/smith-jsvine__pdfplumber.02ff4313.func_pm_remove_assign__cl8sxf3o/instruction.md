UnboundLocalError in WordExtractor when processing text

#### Description

When extracting text or words from PDF pages, an `UnboundLocalError` is raised for local variables `bx` and `cx` that are referenced before assignment in the `WordExtractor.chars_share_line` method.

#### Steps/Code to Reproduce

```python
import pdfplumber

# Any PDF processing that involves text extraction will trigger this error
with pdfplumber.open('any_pdf_file.pdf') as pdf:
    page = pdf.pages[0]
    text = page.extract_text()  # UnboundLocalError
    # or
    words = page.extract_words()  # UnboundLocalError
    # or
    tables = page.extract_tables()  # UnboundLocalError
```

The error occurs during the word extraction process when the `chars_share_line` method tries to access variables `bx` and `cx` that haven't been defined in certain code paths.

#### Error Message

```
UnboundLocalError: local variable 'bx' referenced before assignment
```

or

```
UnboundLocalError: local variable 'cx' referenced before assignment
```

This affects most text extraction functionality including `extract_text()`, `extract_words()`, and `extract_tables()` methods.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
