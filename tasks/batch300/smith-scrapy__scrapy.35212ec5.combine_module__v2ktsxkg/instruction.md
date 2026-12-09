genspider and runspider commands broken after recent changes

Description

The `genspider` and `runspider` commands are completely broken and throwing errors. When trying to use either command, they fail with various exceptions.

Steps to Reproduce

```python
# Try to generate a spider
scrapy genspider myspider example.com

# Try to run a spider file
scrapy runspider myspider.py
```

Both commands fail with errors related to undefined variables and incorrect execution order.

The `genspider` command fails because `parsed` is used before being defined in the `verify_url_scheme` function. The function tries to check `parsed.scheme` and `parsed.netloc` but `parsed = urlparse(url)` comes after this check.

The `runspider` command has similar issues where variables like `filename`, `module`, `spclasses`, and `spidercls` are being used before they're defined, and the execution flow is completely scrambled.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
