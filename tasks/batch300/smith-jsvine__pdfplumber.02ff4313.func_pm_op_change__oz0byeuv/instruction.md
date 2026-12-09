Table extraction fails with TypeError on string concatenation

#### Description

When trying to extract tables from PDFs, the table finder is throwing a `TypeError: unsupported operand type(s) for -: 'str' and 'str'` error. This appears to be affecting all table extraction functionality.

#### Steps/Code to Reproduce

```python
import pdfplumber

# Any PDF with table extraction will fail
with pdfplumber.open('some_pdf.pdf') as pdf:
    page = pdf.pages[0]
    table = page.extract_table()  # This will raise TypeError
```

The error also occurs when using different table extraction strategies:

```python
# Text-only strategy also fails
table = page.extract_table(dict(horizontal_strategy='text', vertical_strategy='text'))

# Finding tables also fails
table_finder = page.find_table()
```

#### Error Message

```
TypeError: unsupported operand type(s) for -: 'str' and 'str'
```

This error is happening during the table edge detection process, making all table extraction functionality unusable.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
