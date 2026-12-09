ResponseTypes.from_args ignores URL-based response type detection

#### Description

When calling `ResponseTypes.from_args()` with a URL parameter, the response type is not being determined from the URL's file extension. The method appears to skip URL-based detection entirely.

#### Steps/Code to Reproduce

```python
from scrapy.responsetypes import responsetypes
from scrapy.http import TextResponse

# This should return TextResponse based on .csv extension
result = responsetypes.from_args(url='http://www.example.com/data.csv')
print(f"Expected: {TextResponse}")
print(f"Got: {result}")
```

The above code returns the base `Response` class instead of `TextResponse`, even though the URL has a `.csv` extension which should be detected as text content.

#### Expected Behavior

URLs with file extensions like `.csv`, `.txt`, `.json` etc. should be automatically detected and return the appropriate response type (e.g., `TextResponse` for text-based formats).

#### Actual Behavior

The method returns the generic `Response` class regardless of the URL's file extension.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
