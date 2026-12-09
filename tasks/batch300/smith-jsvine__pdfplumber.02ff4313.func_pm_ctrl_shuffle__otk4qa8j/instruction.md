UnboundLocalError in page object processing

When processing PDF pages, getting `UnboundLocalError: local variable 'k' referenced before assignment` errors across multiple operations.

#### Steps to Reproduce

```python
import pdfplumber

# Any basic PDF operation fails
with pdfplumber.open('any_pdf_file.pdf') as pdf:
    page = pdf.pages[0]
    text = page.extract_text()  # Fails with UnboundLocalError
```

The error occurs when trying to access any page objects like chars, rects, or extract text/words from PDF pages.

#### Error Details

```
UnboundLocalError: local variable 'k' referenced before assignment
```

This happens in the `process_attr` function when processing page object attributes. The variable `k` is being referenced before it's defined in the tuple unpacking operation.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
