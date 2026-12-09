ConstantParamScheduler and PolynomialDecayParamScheduler not working as expected

Description

I'm using the parameter schedulers in fvcore and noticed that they're not behaving as expected. Here's what I'm seeing:

1. The ConstantParamScheduler is not returning a constant value as it should:

```python
scheduler = ConstantParamScheduler(0.1)
# This should return 0.1 for all values of where between 0 and 1
# But instead it's returning 0.1 * where
print(scheduler(0.5))  # Returns 0.05 instead of 0.1
```

2. The PolynomialDecayParamScheduler is also broken:

```python
scheduler = PolynomialDecayParamScheduler(base_value=0.1, power=1)
# This should return base_value * (1 - where) ** power
# But instead it's returning (base_value - where) ** power
print(scheduler(0.02))  # Returns 0.08^1 = 0.08 instead of 0.1 * (1-0.02)^1 = 0.098
```

Additionally, there seems to be an issue with the boundary check in ConstantParamScheduler. It's rejecting `where=1.0` with a RuntimeError, but according to the error message, the valid range should be [0, 1].

These issues are causing problems with my training schedules. The constant scheduler should return the same value regardless of the training progress, and the polynomial decay scheduler should properly decay from the base value.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
