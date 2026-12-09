Metadata extraction issue with PDF files

It seems there's a problem with extracting metadata from certain PDF files. When attempting to access the metadata, the expected string values are not being returned, which is causing some operations to fail.

To reproduce the issue, you can try the following:

1. Open a PDF file with known metadata using pdfplumber.
2. Attempt to access the 'Producer' field from the metadata.
3. The expected result should be a string, but it appears to be returning an unexpected type or value.

Example:
```python
import pdfplumber

with pdfplumber.open("path/to/your/pdf.pdf") as pdf:
    metadata = pdf.metadata
    print(metadata['Producer'])  # Expected a string, but got a different result
```

This issue might be affecting other metadata fields as well, so it would be good to check those too.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
