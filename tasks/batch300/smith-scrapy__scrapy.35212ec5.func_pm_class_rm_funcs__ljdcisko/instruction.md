Scheduler missing _mqpush method causing AttributeError

#### Description

The Scheduler class is missing the `_mqpush` method, which causes an AttributeError when trying to enqueue requests in memory-based schedulers.

#### Steps/Code to Reproduce

```python
from scrapy.core.scheduler import Scheduler
from scrapy.http import Request

# Create a scheduler instance
scheduler = Scheduler()

# Try to enqueue a request
request = Request('http://example.com')
scheduler.enqueue_request(request)
```

This will raise:
```
AttributeError: 'Scheduler' object has no attribute '_mqpush'
```

The error occurs because the scheduler tries to call `self._mqpush(request)` internally but this method was removed from the class.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
