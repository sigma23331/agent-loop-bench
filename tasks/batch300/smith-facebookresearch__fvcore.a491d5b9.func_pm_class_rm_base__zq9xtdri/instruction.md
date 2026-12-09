CfgNode class not inheriting from _CfgNode causes multiple failures

I'm seeing some strange behavior with the CfgNode class. When trying to use it, I get various errors depending on what methods I call.

```python
from fvcore.common.config import CfgNode

# Create a config node
cfg = CfgNode()
cfg.KEY1 = 'value1'  # This fails with TypeError

# Try to merge from list
cfg.merge_from_list(['KEY1', 'list1'])  # AttributeError: 'CfgNode' object has no attribute 'merge_from_list'

# Try to merge from file
cfg.merge_from_file('config.yaml')  # Also fails
```

The errors I'm getting are:
- TypeError when trying to set attributes
- AttributeError when trying to use merge_from_list
- TypeError when trying to use merge_from_file

I think there's something wrong with the CfgNode class implementation. It seems like it's missing functionality that should be inherited from somewhere.

To reproduce:
1. Import CfgNode from fvcore.common.config
2. Try to create a CfgNode instance and set attributes
3. Try to use merge_from_list or merge_from_file methods

Expected behavior: CfgNode should work like a configuration node that allows setting attributes and merging from lists/files.
Actual behavior: Various errors when trying to use basic functionality.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
