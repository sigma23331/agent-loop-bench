Reactor installation logic broken when reactor_class is provided

#### Description

When a custom reactor class is specified, the reactor installation logic is inverted. The code attempts to import the default reactor when a custom reactor is provided, and tries to install a custom reactor when none is specified.

#### Steps/Code to Reproduce

```python
from scrapy.crawler import Crawler
from scrapy.settings import Settings

# This should install a custom reactor but instead imports default reactor
settings = Settings()
settings.set('TWISTED_REACTOR', 'twisted.internet.selectreactor.SelectReactor')
crawler = Crawler(spidercls=None, settings=settings)
```

The issue manifests when running scrapy with custom reactor settings - the wrong reactor gets installed or imported, causing reactor-related functionality to fail.

#### Expected behavior

When `reactor_class` is provided, `install_reactor(reactor_class, event_loop)` should be called. When no reactor class is specified, the default reactor should be imported.

#### Actual behavior

The logic is reversed - when `reactor_class` is provided, the default reactor is imported instead of installing the custom reactor. When no reactor class is specified, it attempts to install a reactor with `None` parameters.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
