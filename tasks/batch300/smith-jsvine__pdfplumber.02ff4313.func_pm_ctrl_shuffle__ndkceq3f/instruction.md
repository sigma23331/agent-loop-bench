UnboundLocalError in annots property when accessing rotated pages

#### Description

When accessing the `annots` property on pages with rotation, an `UnboundLocalError` is raised because the `turns` variable is referenced before assignment in the `rotate_point` function.

#### Steps/Code to Reproduce

```python
import pdfplumber

# Open any PDF with annotations and rotation
with pdfplumber.open('path/to/rotated_pdf_with_annotations.pdf') as pdf:
    page = pdf.pages[0]
    annots = page.annots  # This will raise UnboundLocalError
```

The error occurs when trying to access annotations on rotated pages:

```
UnboundLocalError: local variable 'turns' referenced before assignment
```

This affects any functionality that relies on the `annots` property, including JSON serialization and annotation extraction from rotated PDF pages.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
