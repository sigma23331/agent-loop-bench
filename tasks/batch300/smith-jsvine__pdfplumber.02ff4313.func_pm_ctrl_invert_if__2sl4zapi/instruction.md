find_all() with regex patterns fails with TypeError

#### Description

When using `find_all()` with a compiled regex pattern, the function raises a `TypeError: 'regex.Pattern' object is not callable`.

#### Steps/Code to Reproduce

```python
import pdfplumber
import re
from pdfplumber.structure import PDFStructTree

# Load a PDF with structure
pdf = pdfplumber.open('some_pdf_with_structure.pdf')
stree = PDFStructTree(pdf, pdf.pages[0])

# This works fine
figs = list(stree.find_all('Figure'))

# This fails with TypeError
figs = list(stree.find_all(re.compile('Fig.*')))
```

The error occurs when trying to use compiled regex patterns as matchers in the find_all method. String matchers and callable matchers work correctly, but regex pattern objects cause the function to fail.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
