WordExtractor char_dir_rotated parameter assignment incorrect

#### Description

When creating a WordExtractor with custom direction parameters, the `char_dir_rotated` parameter gets assigned incorrectly, causing text extraction to fail with a validation error.

#### Steps/Code to Reproduce

```python
import pdfplumber
from pdfplumber.utils import text

# This should work but raises ValueError
extractor = text.WordExtractor(
    char_dir='ltr',
    line_dir='ttb', 
    char_dir_rotated='ltr',
    line_dir_rotated='ttb'
)
```

The error occurs because the `char_dir_rotated` parameter is being set to `line_dir` instead of the provided value when `line_dir` is truthy, which breaks the direction validation.

This affects text extraction from rotated PDFs where you need to specify custom direction parameters for both normal and rotated text orientations.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
