LxmlLinkExtractor returns empty list instead of extracted links

#### Description

The LxmlLinkExtractor is not extracting any links from HTML pages and returns an empty list instead of the expected links.

#### Steps/Code to Reproduce

```python
from scrapy.linkextractors import LinkExtractor
from scrapy.http import HtmlResponse

html = """
<html>
<body>
    <a href="http://example.com/page1">Link 1</a>
    <a href="http://example.com/page2">Link 2</a>
    <a href="/relative">Relative Link</a>
</body>
</html>
"""

response = HtmlResponse(url="http://example.com", body=html, encoding='utf-8')
extractor = LinkExtractor()
links = extractor.extract_links(response)

print(f"Expected: 3 links")
print(f"Actual: {len(links)} links")
print(f"Links: {[link.url for link in links]}")
```

Expected output:
```
Expected: 3 links
Actual: 3 links
Links: ['http://example.com/page1', 'http://example.com/page2', 'http://example.com/relative']
```

Actual output:
```
Expected: 3 links
Actual: 0 links
Links: []
```

The link extractor should find and return the links present in the HTML, but it's returning an empty list instead.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
