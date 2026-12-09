Selector initialization fails with NameError when using response parameter

#### Description

When creating a Selector with a response parameter, the initialization fails with a NameError for undefined variable `st`.

#### Steps/Code to Reproduce

```python
from scrapy.selector import Selector
from scrapy.http import TextResponse

# Create a simple response
response = TextResponse(url='http://example.com', body=b'<html><body>test</body></html>', encoding='utf-8')

# This should work but raises NameError
sel = Selector(response=response)
```

The error occurs because the `st` variable is referenced in the `super().__init__()` call but is no longer defined after the recent changes to the initialization logic.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
