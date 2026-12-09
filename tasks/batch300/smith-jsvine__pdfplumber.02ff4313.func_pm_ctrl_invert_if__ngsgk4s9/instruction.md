cluster_list function produces incorrect groupings when tolerance is used

#### Description

The `cluster_list` function in `pdfplumber/utils/clustering.py` is not working correctly when a tolerance value is provided. Values that should be grouped together are being split into separate clusters, and values that should be in different clusters are being grouped together.

#### Steps/Code to Reproduce

```python
from pdfplumber.utils.clustering import cluster_list

# Test case 1: Basic clustering with tolerance
values = [1, 2, 5, 6, 10]
result = cluster_list(values, tolerance=1)
print("Result:", result)
print("Expected: [[1, 2], [5, 6], [10]]")

# Test case 2: Sequential values within tolerance
values = [0, 1, 2, 3, 10, 11, 12]
result = cluster_list(values, tolerance=1)
print("Result:", result)
print("Expected: [[0, 1, 2, 3], [10, 11, 12]]")
```

The function currently produces incorrect clustering results where consecutive values within the tolerance are not properly grouped together, and the grouping logic appears to be inverted.

This affects various text extraction and table parsing functionality throughout pdfplumber that relies on clustering coordinates and positions.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
