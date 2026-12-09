Fixes issue with calling fetch in scrapy shell.
Reference Issue Fixes #5740 ,  #5742

You can recreate the issue with the following script.

```
import asyncio
import threading
from twisted.internet import asyncioreactor
from scrapy.utils.defer import deferred_from_coro
from scrapy.utils.reactor import get_asyncio_event_loop_policy

async def test_coro():
    pass

def test_deferred_from_coro():
    return deferred_from_coro(test_coro())

def trigger_warning_message():
    event_loop = get_asyncio_event_loop_policy().new_event_loop()
    asyncio.set_event_loop(event_loop)
    asyncioreactor.install()
    thread = threading.Thread(target=test_deferred_from_coro)
    thread.start()
    thread.join()

trigger_warning_message()
```

I was able to recreate this issue using `scrapy shell` and `fetch` on both windows and linux.  However it only occurs inside of a project with the `TWISTED_REACTOR` setting set to AsyncioSelectorReactor. 

What causes the issue is when `get_asyncio_event_loop_policy().get_event_loop()` is called, there is no event loop in the thread that the function is called from. Which raises an exception.  
asyncio exception in scrapy shell
We got a bug report that using `fetch(<url>)` in `scrapy shell` on Windows in a new project (so with `TWISTED_REACTOR` set to the asyncio one) raises "There is no current event loop" in `deferred_from_coro()`. The Python version is 3.9 and 3.10 and the Scrapy version is 2.7.1. It is possible that the recenty changed loop code indeed doesn't work correctly on Windows but I cannot test or fix it at this time.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
