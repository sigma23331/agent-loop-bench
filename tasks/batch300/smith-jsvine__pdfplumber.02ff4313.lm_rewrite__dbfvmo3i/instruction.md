Curve to Edges Conversion Issue

Description

Hi there,

I've encountered an issue with the `curve_to_edges` function in the `geometry.py` module. It seems that the function is not handling the conversion of curves to edges correctly, which is causing unexpected behavior when processing PDF files with curves.

To reproduce the issue, you can use a PDF file that contains curves, such as 'table-curves-example.pdf'. When attempting to extract tables from a page with curves, the function does not return the expected number of tables. Specifically, the last but one cell in the table should contain the text 'Uncommon', but this is not being extracted correctly.

Here's a snippet to demonstrate the problem:

```python
import pdfplumber
import os

path = os.path.join('path_to_pdfs', 'table-curves-example.pdf')
with pdfplumber.open(path) as pdf:
    page = pdf.pages[0]
    tables = page.extract_tables()
    print(len(tables))  # Expected: 1
    if tables:
        t = tables[0]
        print(t[-2][-2])  # Expected: 'Uncommon'
```

The function should ensure that the edges are correctly identified and processed, so that the table extraction works as expected. Any insights or fixes would be greatly appreciated!

Thanks!

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
