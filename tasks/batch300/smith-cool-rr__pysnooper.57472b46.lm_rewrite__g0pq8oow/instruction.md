# Custom repr function not working with condition-action tuples in PySnooper

#### Description
When using custom representation functions with PySnooper in the form of condition-action tuples, the custom representations are not being applied. This happens after a recent change to the `get_repr_function` implementation.

#### Steps/Code to Reproduce
```python
import pysnooper
import io

def large(l):
    return isinstance(l, list) and len(l) > 5

def print_list_size(l):
    return 'list(size={})'.format(len(l))

def print_dict(d):
    return 'dict(keys={})'.format(sorted(list(d.keys())))

string_io = io.StringIO()

@pysnooper.snoop(string_io, custom_repr=((large, print_list_size), (dict, print_dict)))
def sum_to_x(x):
    l = list(range(x))
    a = {'1': 1, '2': 2}
    return sum(l)

result = sum_to_x(10000)
print(string_io.getvalue())
```

#### Expected Results
The output should show custom representations for the list and dictionary:
```
Starting var:.. x = 10000
17:23:32.080 call         def sum_to_x(x):
17:23:32.080 line             l = list(range(x))
17:23:32.081 line             a = {'1': 1, '2': 2}
New var:....... l = list(size=10000)
17:23:32.081 line             return sum(l)
New var:....... a = dict(keys=['1', '2'])
17:23:32.082 return           return sum(l)
Return value:.. 49995000
```

#### Actual Results
The output shows regular representations instead of the custom ones:
```
Starting var:.. x = 10000
17:23:32.080 call         def sum_to_x(x):
17:23:32.080 line             l = list(range(x))
17:23:32.081 line             a = {'1': 1, '2': 2}
New var:....... l = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, ...]
17:23:32.081 line             return sum(l)
New var:....... a = {'1': 1, '2': 2}
17:23:32.082 return           return sum(l)
Return value:.. 49995000
```

#### System Information
- Python version: 3.10.15
- PySnooper version: latest

The issue appears to be in the `get_repr_function` implementation in `utils.py`, which no longer properly handles condition-action tuples for custom representations.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
