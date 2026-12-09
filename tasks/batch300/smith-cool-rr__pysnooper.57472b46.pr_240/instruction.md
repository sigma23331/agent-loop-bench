NameError: 'ipykernel_filename_pattern' not defined

I encountered an issue after a recent change in the `pysnooper` module. It seems that the `ipykernel_filename_pattern` is no longer defined, which is causing several functions to fail with a `NameError`. This is affecting the functionality of the module, especially when dealing with IPython or Jupyter environments.

Steps to reproduce:
1. Use the `pysnooper` module in an environment where IPython or Jupyter is involved.
2. Attempt to run a function that utilizes `pysnooper.snoop`.
3. Observe the `NameError` indicating that `ipykernel_filename_pattern` is not defined.

This issue is critical as it breaks the expected behavior of the module in environments that rely on IPython or Jupyter. It would be great to have this addressed to restore full functionality.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
