Implement the Python repository from scratch in `/workspace/pydlm` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`pydlm` is a Python library for Bayesian dynamic linear models (DLMs) aimed at structural time-series analysis and forecasting. It exposes a programmatic API centered on the `dlm` class, where a univariate time series is modeled by composing reusable components—such as polynomial trends, nonparametric seasonality, dynamic regressors, autoregressive terms, and grouped long-season effects—into a single state-space model.

The main workflow is to build a model in Python, fit it with forward filtering and optional backward smoothing, then inspect or visualize the fitted series, component contributions, latent states, and forecasts. The package also supports updating an existing model with new observations or revised feature values, exporting and rebuilding model structures, and tuning discount factors to improve one-step-ahead prediction error.

Major subsystems include:
- **Model construction** through the `dlm` API and component classes such as `trend`, `seasonality`, `dynamic`, `autoReg`, and `longSeason`.
- **Inference and forecasting** based on Kalman filtering, smoothing, one-step prediction, and multi-step forecasting with future feature inputs for dynamic components.
- **Result access and decomposition** for fitted means, variances, residuals, confidence intervals, latent states, and per-component summaries.
- **Visualization and diagnostics** for plotting observed data, filtered/smoothed/predicted series, component breakdowns, coefficients, and forecast trajectories.
- **Model maintenance and tuning** for appending or altering data/features, handling ignored observations, controlling logging, and optimizing discount factors with `modelTuner`.

## DLM model construction

This ability covers construction of a univariate DLM by registering named components, assembling their latent-state blocks into one model, and rebuilding that structure for another data series.

### Component: low-level model assembly with `pydlm.modeler.builder.builder`

**Import Path**: `from pydlm.modeler.builder import builder`

#### Class: `pydlm.modeler.builder.builder`

**Signature:**
```python
class builder:
    def __init__(self, logger=None): ...
    def add(self, component): ...
    def __add__(self, component): ...
    def ls(self): ...
    def delete(self, name): ...
    def initialize(self, data=[], noise=1): ...
    def initializeFromBuilder(self, data, exported_builder): ...
    def updateEvaluation(self, step, data): ...
```

A `builder` stores component objects and creates the combined state-space model used by filtering. On construction it creates these public attributes: `model=None`, `initialized=False`, empty dictionaries `staticComponents`, `dynamicComponents`, `automaticComponents`, `componentIndex={}`, `statePrior=None`, `sysVarPrior=None`, `noiseVar=None`, `initialDegreeFreedom=1`, `discount=None`, `renewTerm=-1.0`, and `renewDiscount=None`.

Component registries are selected from `component.componentType`: `trend` and `seasonality` go to `staticComponents`; `dynamic` goes to `dynamicComponents`; `autoReg` and `longSeason` go to `automaticComponents`. Duplicate names are rejected only within the target registry, raising `NameError` with message `Please rename the component to a different name.` or `Please rename the component to a different name.` assembled from adjacent string fragments. `__add__(component)` registers the component, sets `initialized=False`, and returns `self`; `add(component)` delegates to `__add__` and returns `None`.

`delete(name)` removes a component from whichever registry contains it, sets `initialized=False`, and raises `NameError('Such component does not exisit!')` for an unknown name.

`ls()` is a printing API. For each registry it prints either a heading or an empty message: `The static components are` / `There is no static component.`, `The dynamic components are` / `There is no dynamic component.`, and `The automatic components are` / `There is no automatic component.` Static component lines are formatted as `<name> (degree = <d>)`; dynamic and automatic lines are formatted as `<name> (dimension = <d>)`.

#### Model assembly lifecycle

`initialize(data=[], noise=1)` requires at least one component, otherwise raising `NameError('The model must contain at least one component')`. It concatenates blocks in this exact order: all static components first, then dynamic components, then automatic components, preserving dictionary iteration/insertion order within each registry. `componentIndex` records each component's inclusive latent-state slice `(start, end)` in that concatenation order. The method builds combined transition, evaluation, state prior, system covariance prior, and discount arrays; stores `statePrior`, `sysVarPrior`, `noiseVar=np.array([[noise]])`, `discount`, `model`, and `renewTerm`; calls dynamic components with `updateEvaluation(0)` and automatic components with `updateEvaluation(0, data)` before including their current evaluation rows. If automatic components are present, the caller must provide data suitable for those component updaters; otherwise their own errors propagate.

`initializeFromBuilder(data, exported_builder)` rebuilds from a previously exported builder snapshot. It deep-copies `staticComponents`, `dynamicComponents`, `automaticComponents`, `componentIndex`, `discount`, `statePrior`, `sysVarPrior`, `noiseVar`, and the built `model`; sets `initialDegreeFreedom` from the exported model degree of freedom; refreshes evaluation at `step=0` using the receiving data; calls `model.initializeObservation()`; recomputes `renewTerm` using an existing or derived `renewDiscount`; and sets `initialized=True`.

#### Method: `pydlm.modeler.builder.builder.updateEvaluation`

**Signature:**
```python
def updateEvaluation(self, step, data): ...
```

`pydlm.modeler.builder.builder.updateEvaluation` refreshes only the dynamic and automatic slices of the already-built combined `model.evaluation` row. For each dynamic component it calls `comp.updateEvaluation(step)` and writes `comp.evaluation` into that component's inclusive `componentIndex` slice. For each automatic component it calls `comp.updateEvaluation(step, data)` and writes the result into its slice. Static slices remain unchanged. The method mutates `self.model.evaluation` in place and returns `None`; it has no explicit initialization guard, so callers must initialize the builder first. Step validation and range errors are delegated to the component updaters, such as `ValueError('The step is out of range')` from dynamic components.

### Component: public construction workflow through `dlm`

**Import Paths**: `from pydlm.dlm import dlm`; also re-exported as `from pydlm import dlm`.

A `dlm` instance owns a `builder` at `self.builder`. Its construction methods mirror builder behavior: `__add__(component)` delegates to `self.builder.__add__`, marks the `dlm` uninitialized, and returns `self` for chaining; `add(component)` delegates and returns `None`; `ls()` prints through `builder.ls()`; `delete(name)` delegates to `builder.delete(name)` and marks the model uninitialized. Model initialization later calls `builder.initialize(noise=self.options.noise, data=self.padded_data)` and creates filtering/result state from the assembled `componentIndex` and `discount`.

`buildFromModel(self, model)` expects `model` to be a builder snapshot produced by `exportModel()`, not another `dlm` instance. It initializes the receiving `dlm` immediately against that receiving instance's own data, creating a fresh filter and result cache sized to the new series. The export/rebuild workflow is intended for initialized models without dynamic components; `exportModel()` returns a deep copy of `self.builder` and reports invalid lifecycle states with `ValueError` messages `Cannot export dlm builder with dynamic components.` and `Cannot export dlm before the model was initilized.` in the public contract.

The key construction invariant used by later filtering, access, and tuning code is that component names map to stable inclusive `(start, end)` latent-state slices in the assembled order: static, then dynamic, then automatic.

## Trend and seasonality components

`pydlm` represents structural time-series patterns with static model components: polynomial `trend` blocks and nonparametric `seasonality` blocks. These components expose fixed evaluation vectors after construction, so the builder registers them as static components and concatenates their `evaluation`, `transition`, `meanPrior`, `covPrior`, `discount`, `name`, `d`, and `componentType` fields without per-step evaluation updates.

### Component: Polynomial trend

#### Class: `pydlm.modeler.trends.trend`

**Import Path**: canonical/tested: `from pydlm.modeler.trends import trend`; also supported: `from pydlm import trend`; package attribute access must also allow `import pydlm; pydlm.modeler.trends.trend(...)`.

**Signature:**
```python
class trend(component):
    def __init__(self, degree=0, discount=0.99, name='trend', w=100): ...
```

**Constructor contract:**
- `degree` is the polynomial degree; `d == degree + 1`. `degree=0` is a constant level, `degree=1` adds slope, and higher values add higher-order states.
- `discount` is expanded to a one-dimensional NumPy array of length `d` using the same scalar value for every state.
- `name` is the component name used by model assembly and component-level result access.
- `w` initializes the prior covariance during construction.
- Raises `NameError('degree has to be non-negative')` when `degree < 0`.

**Initialized fields:**
- `componentType == 'trend'`
- `evaluation`: NumPy array of shape `(1, d)` with the first entry `1` and all other entries `0`.
- `transition`: dense NumPy array of shape `(d, d)` with ones on and above the diagonal and zeros below it.
- `covPrior`: `w * I_d` as a NumPy array.
- `meanPrior`: NumPy column array of shape `(d, 1)` filled with zeros.

**Methods:** all mutate the instance in place and return `None`.
- `createEvaluation(self)`: resets `evaluation` to the one-hot row `[1, 0, ..., 0]`.
- `createTransition(self)`: resets `transition` to the upper-triangular-ones trend transition matrix.
- `createCovPrior(self, cov=1e7)`: resets `covPrior` to `cov * I_d`. Note the method default is `1e7`; the constructor default prior uses `w=100` because `__init__` passes `cov=w`.
- `createMeanPrior(self, mean=0)`: resets `meanPrior` to a `(d, 1)` column filled with `mean`.
- `checkDimensions(self)`: validates that `meanPrior` and `covPrior` have compatible vector/matrix dimensions. On mismatch it propagates `pydlm.base.tools.matrixErrors('The dimensions do not match!')`. On success it prints exactly `The dimesnion looks good!`.

### Component: Nonparametric seasonality

#### Class: `pydlm.modeler.seasonality.seasonality`

**Import Path**: canonical/tested: `from pydlm.modeler.seasonality import seasonality`; also supported: `from pydlm import seasonality`.

**Signature:**
```python
class seasonality(component):
    def __init__(self, period=7, discount=0.99, name='seasonality', w=100): ...
```

**Constructor contract:**
- `period` is both the seasonal cycle length and the latent-state dimension `d`.
- `discount` is expanded to a one-dimensional NumPy array of length `d`.
- `name` is the component name used in model assembly and result access.
- `w` initializes the covariance prior before the automatic free-form conversion.
- Raises `ValueError('Period has to be greater than 1.')` when `period <= 1`.

**Initialized fields:**
- `componentType == 'seasonality'`
- `evaluation`: NumPy array of shape `(1, d)` with first entry `1` and all other entries `0`.
- `transition`: cyclic rotation matrix with ones on the first superdiagonal and a final one at row `d - 1`, column `0`.
- `covPrior` and `meanPrior` are first initialized as `w * I_d` and a zero `(d, 1)` column, then `freeForm()` is called automatically.

**Methods:** all mutate the instance in place and return `None`.
- `createEvaluation(self)`: resets `evaluation` to the one-hot row `[1, 0, ..., 0]`.
- `createTransition(self)`: resets `transition` to the cyclic seasonal transition matrix.
- `createCovPrior(self, cov=1e7)`: resets `covPrior` to `cov * I_d`; calling this later with no argument uses `1e7`, not constructor `w`.
- `createMeanPrior(self, mean=0)`: resets `meanPrior` to a `(d, 1)` column filled with `mean`.
- `freeForm(self)`: requires both `covPrior` and `meanPrior` to already exist, otherwise raises `NameError('freeForm can only be called after prior created.')`. It projects the current prior mean and covariance into the zero-sum seasonal subspace, changing whatever prior values are currently stored so the seasonal states sum to zero and the covariance is degenerate with rank `d - 1`. For example, `seasonality(period=2, discount=1, w=1.0)` yields `meanPrior.tolist() == [[0], [0]]` and `covPrior.tolist() == [[0.5, -0.5], [-0.5, 0.5]]`.
- `checkDimensions(self)`: validates `meanPrior` and `covPrior`; on mismatch it propagates `pydlm.base.tools.matrixErrors('The dimensions do not match!')`. On success it returns `None` without printing the trend success message.

### Integration notes

Both `pydlm.modeler.trends.trend` and `pydlm.modeler.seasonality.seasonality` are static components: they do not define or require `updateEvaluation`. In a `dlm`, their fixed evaluation rows are combined with other component blocks by the builder, while dynamic and automatic components are responsible for date-specific evaluation changes.

## Regression and automatic components

Regression components augment a `dlm` with predictors beyond fixed trend/seasonal structure: `dynamic` uses caller-supplied time-indexed feature rows, while `autoReg` and `longSeason` are automatic components whose evaluation rows are generated from the series history or from grouped seasonal position. These components must expose the shared component fields consumed by model assembly: `componentType`, `name`, `d`, `discount`, `evaluation`, `transition`, `covPrior`, and `meanPrior`.

### Component: Dynamic regression features

**Import Path**: `from pydlm.modeler.dynamic import dynamic`
**Also supported**: `from pydlm import dynamic`

#### Class: `pydlm.modeler.dynamic.dynamic`

**Signature:**
```python
class dynamic(component):
    def __init__(self, features=None, discount=0.99, name='dynamic', w=100): ...
```

`dynamic` models externally supplied regressors with time-varying latent coefficients. `features` must be a 2-D collection where each outer element is one date's feature vector. NumPy arrays and matrices are accepted; stored `features` are a deep-copied Python nested list. `None` anywhere in the nested feature data is rejected with `ValueError("The current version does not support missing datain the features.")`.

**Initialized attributes / invariants:**
- `n = len(features)` and `d = len(features[0])`.
- `componentType = 'dynamic'`, `name = name`, and `discount = np.ones(d) * discount`.
- `evaluation` is initialized for step `0` as a NumPy array row of shape `(1, d)`.
- `transition` is the `d x d` identity matrix.
- `covPrior` is initialized by `createCovPrior(scale=w)`: `np.eye(d) * w` when no explicit covariance is supplied.
- `meanPrior` is initialized by `createMeanPrior()` as a zero column vector of shape `(d, 1)`.

**Key methods:**
```python
def createEvaluation(self, step): ...
def updateEvaluation(self, step): ...
def appendNewData(self, newData): ...
def popout(self, date): ...
def alter(self, date, feature): ...
def createTransition(self): ...
def createCovPrior(self, cov=None, scale=1e6): ...
def createMeanPrior(self, mean=None, scale=1): ...
def checkDimensions(self): ...
```
- `createEvaluation(step)` sets `evaluation` to `np.array([self.features[step]])`, a `(1, d)` row.
- `updateEvaluation(step)` sets `evaluation` to `np.matrix([self.features[step]])`, records `self.step = step`, returns `None`, and raises `ValueError('The step is out of range')` when `step >= self.n`.
- `appendNewData(newData)` expects a list of feature rows, rejects missing values with the same `ValueError`, extends `features` with a duplicated copy of the supplied rows, and refreshes `n`.
- `popout(date)` removes one feature row and decrements `n`; `alter(date, feature)` replaces one row after the same missing-value validation.
- `createCovPrior(cov, scale)` stores `np.eye(d) * scale` if `cov is None`, otherwise `cov * scale`. `createMeanPrior(mean, scale)` stores zeros `(d, 1) * scale` if `mean is None`, otherwise `mean * scale`.
- `checkDimensions()` validates the prior mean/covariance dimensions through the package checker.

### Component: Automatic autoregressive features

**Import Path**: `from pydlm.modeler.autoReg import autoReg`
**Also supported**: `from pydlm import autoReg`

#### Class: `pydlm.modeler.autoReg.autoReg`

**Signature:**
```python
class autoReg(component):
    def __init__(self, degree=2, discount=0.99, name='ar2', w=100, padding=0): ...
```

`autoReg` creates regression features from prior observations of the modeled series. Its latent coefficients are ordered `[today - degree, ..., today - 1]`; the current observation is not included in the evaluation row.

**Initialized attributes / invariants:**
- `componentType = 'autoReg'`, `d = degree`, `name = name`, `discount = np.ones(d) * discount`, and `padding = padding`.
- `evaluation` starts as `None` until an evaluation update is requested.
- `transition` is the `d x d` identity matrix.
- `covPrior` and `meanPrior` are initialized with the same shape rules as `dynamic`: default covariance `np.eye(d) * w`, default mean zero column `(d, 1)`.

**Key methods:**
```python
def createEvaluation(self, step, data): ...
def updateEvaluation(self, step, data): ...
def appendNewData(self, data): ...
def createTransition(self): ...
def createCovPrior(self, cov=None, scale=1e6): ...
def createMeanPrior(self, mean=None, scale=1): ...
def checkDimensions(self): ...
```
- `createEvaluation(step, data)` and `pydlm.modeler.autoReg.autoReg.updateEvaluation(step, data)` mutate `self.evaluation` to a NumPy array row of shape `(1, d)` and return `None`.
- The row is `data[max(0, step - degree):step]` left-padded to length `degree` with the literal `padding` value. `padding=None` is inserted as `None`; it is not converted or skipped.
- `NameError("There is no sufficient data for creating autoregressor.")` is raised only when `step > len(data)`; `step == len(data)` is valid.
- Unlike `dynamic.updateEvaluation`, this updater does not record a `step` attribute.
- `appendNewData(data)` is a no-op returning `None`, because features are regenerated from the main series.

Examples for `degree=4`, `padding=0`: step `0 -> [0, 0, 0, 0]`, `1 -> [0, 0, 0, 0]`, `2 -> [0, 0, 0, 1]`, `3 -> [0, 0, 1, 2]`, `4 -> [0, 1, 2, 3]` for data beginning `[0, 1, 2, 3, ...]`.

### Component: Grouped long-season automatic effects

`longSeason` is a public automatic component, also exported from the package root, for grouped seasonal effects. It has constructor shape `longSeason(period=4, stay=7, discount=0.99, name='longSeason', w=100)`, with `componentType = 'longSeason'`, `period` states, and each state active for `stay` consecutive dates. Its `evaluation` starts as an all-zero `(1, period)` row; sequential `updateEvaluation(step, data=None)` calls produce a one-hot row where the active index is `int(step / stay) % period`, advancing cyclically.

### Integration behavior

Model assembly stores `dynamic` instances in dynamic-component registries and `autoReg`/`longSeason` instances in automatic-component registries. During fitting, access, and prediction, dynamic components are refreshed with `updateEvaluation(step)`, while automatic components are refreshed with `updateEvaluation(step, data)`. The resulting `(1, d)` evaluation rows are concatenated with structural components into the model evaluation vector.

## Kalman filtering and smoothing

This ability is the fitting core of `pydlm`: `_dlm` owns model lifecycle, result caches, forward-filter/backward-smoother status, missing-observation padding, and logging, while `kalmanFilter` performs the single-step state-space updates used by fitting and prediction.

### Component: Core fitting lifecycle in `pydlm.core._dlm._dlm`

**Import Path**: `from pydlm.core._dlm import _dlm`

#### Class: `pydlm.core._dlm._dlm`

```python
class _dlm(object):
    def __init__(self, data, **options): ...
```

Construction converts `data` to `list(data)`, sets `padded_data` to the same list object, sets `n = len(data)`, creates `options = self._defaultOptions(**options)`, `_logger = options.logger`, `builder = builder(self._logger)`, and initializes `result = None`, `Filter = None`, `initialized = False`, and `time = None`. Fitting options relevant here are `noise=1.0`, `stable=False`, `innovationType=kwargs.get('component', 'component')`, `useAutoNoise=False`, and a default logger named `'pydlm'` at `INFO` level.

After initialization, `result` is an `_result(n)` cache with per-date lists of length `n`, all initialized to `None`: `filteredObs`, `predictedObs`, `smoothedObs`, `filteredObsVar`, `predictedObsVar`, `smoothedObsVar`, `noiseVar`, `df`, `filteredState`, `predictedState`, `smoothedState`, `filteredCov`, `predictedCov`, and `smoothedCov`. Status fields start as `filteredSteps = [0, -1]`, `smoothedSteps = [0, -1]`, `filteredType = None`, and `predictStatus = None`.

#### `pydlm.core._dlm._dlm._initialize`

```python
def _initialize(self): ...
```

Always calls `_autoNoise()` first; this is a no-op unless `options.useAutoNoise` is true, in which case `options.noise` becomes `min(var(non_missing_data), 1)`. It then calls `builder.initialize(noise=self.options.noise, data=self.padded_data)`, constructs a fresh `pydlm.base.kalmanFilter.kalmanFilter` with `discount=self.builder.discount`, `updateInnovation=self.options.innovationType`, and `index=self.builder.componentIndex`, replaces `self.result` with a new cache, and sets `initialized = True`. Upstream builder errors, such as an empty model or mismatched dynamic feature length, propagate. `_initializeFromBuilder(exported_builder)` is the parallel lifecycle hook used when rebuilding from an exported builder: it initializes the builder from that object and similarly replaces `Filter`, `result`, and `initialized`.

#### `pydlm.core._dlm._dlm._forwardFilter`

```python
def _forwardFilter(self, start=0, end=None, save='all', ForgetPrevious=False, renew=False): ...
```

Runs inclusive forward filtering from `start` through `end`; `end=None` means `self.n - 1`. If `start > end`, it returns `None`. If `start == 0` or `ForgetPrevious=True`, it resets to model priors; otherwise it restores the model to `start - 1` and raises `ValueError('The data before start date has yet to be filtered! Otherwise set ForgetPrevious to be True. Check the <filteredSteps> in <result> object.')` if previous filtered results are unavailable.

For each step, dynamic and automatic evaluations are refreshed against `self.padded_data`, then `Filter.forwardFilter(self.builder.model, self.data[step])` is called. Results are persisted only when `save == 'all'` or `save == step`; other dates remain unchanged in `self.result`. The method returns `None` and does **not** update `result.filteredSteps` or `result.filteredType`; direct callers and wrappers must maintain those status fields. When the original observation is `None`, the saved filtered observation is also written into `padded_data[step]` so later automatic components can use the imputed value.

With `renew=True`, renewal triggers when `step - lastRenewPoint > self.builder.renewTerm` and `renewTerm > 0.0`. The model is reset to priors, the recent window `range(step - int(renewTerm), step)` is refiltered without saving intermediate cache entries, and only the outer-loop step is saved if allowed by `save`.

#### `pydlm.core._dlm._dlm._backwardSmoother`

```python
def _backwardSmoother(self, start=None, days=None, ignoreFuture=False): ...
```

Smooths backward over already filtered results. `start=None` means `self.n - 1`. The inclusive end date is `0` when `days is None`, otherwise `max(start - days + 1, 0)`. If `start < end`, it returns `None`. The intended precondition is that forward filtering has reached `start`; public wrappers enforce this. The repository has a typo in this guarded failure branch (`valueError`), so normal callers should not depend on that branch as a stable exception API.

If `start == self.n - 1` or `ignoreFuture is True`, the smoothed result at `start` is seeded directly from the filtered result and smoothing continues from `start - 1`. Otherwise, smoothing starts from the already smoothed future state/covariance at `start + 1`. Each backward step restores the next day’s stored predicted state/covariance, refreshes time-varying evaluations for that day when needed, calls `Filter.backwardSmoother(...)`, mutates `builder.model.state`, `sysVar`, `obs`, `obsVar`, and writes smoothed state/observation/covariance fields into `result`.

#### Status helpers and logging

```python
def _setModelStatus(self, date=0): ...
def _resetModelStatus(self): ...
def setLoggingLevel(self, level='INFO'): ...
def getLoggingLevel(self): ...
```

`pydlm.core._dlm._dlm._setModelStatus` restores from **filtered** cache entries at `date`: filtered and one-step-predicted observation, variance, state, covariance, plus `noiseVar` and `df`. It refreshes dynamic/automatic evaluation at the same `date`. It raises `ValueError('The date has yet to be filtered yet. Check the <filteredSteps> in <result> object.')` when `date` lies outside `result.filteredSteps`.

`pydlm.core._dlm._dlm._resetModelStatus` restores `builder.statePrior`, `builder.sysVarPrior`, `builder.noiseVar`, and `builder.initialDegreeFreedom`, then resets observation/prediction bookkeeping through the model.

`pydlm.core._dlm._dlm.setLoggingLevel` accepts exactly `'DEBUG'`, `'INFO'`, `'WARNING'`, and `'CRITICAL'`; otherwise it raises `ValueError(f"Log at {level} is not supported.")`. `pydlm.core._dlm._dlm.getLoggingLevel` returns the effective level name string.

### Component: Public fit wrappers on `dlm`

`fitForwardFilter(useRollingWindow=False, windowLength=3)` initializes if needed, checks dynamic feature sizes, and drives `_forwardFilter`. Non-rolling mode resumes from the next unfiltered step only when `filteredType == 'non-rolling'`; otherwise it refits from `0` and clears `smoothedSteps` to `[0, -1]`. Rolling mode first filters the initial window normally, then for each later `today` calls `_forwardFilter(start=today - windowLength + 1, end=today, save=today, ForgetPrevious=True)`. On completion it sets `result.filteredSteps = [0, self.n - 1]`, `filteredType` to `'non-rolling'` or `'rolling'`, and enables filtered/predicted plots.

`fitBackwardSmoother(backLength=None)` requires initialization and full forward filtering through `self.n - 1`; otherwise it raises `ValueError` with messages beginning `Backward Smoother has to be run after forward filter` or `Forward Fiter needs to run on full data beforeusing backward Smoother`. Default `backLength` is `self.n`; after work it sets `result.smoothedSteps = [self.n - backLength, self.n - 1]`. `fit()` simply calls forward filtering then backward smoothing.

### Component: Low-level updates in `pydlm.base.kalmanFilter.kalmanFilter`

**Import Path**: `from pydlm.base.kalmanFilter import kalmanFilter`

#### Class: `pydlm.base.kalmanFilter.kalmanFilter`

```python
class kalmanFilter:
    def __init__(self, discount=[0.99], updateInnovation='whole', index=None): ...
    def predict(self, model, dealWithMissingEvaluation=False): ...
    def forwardFilter(self, model, y, dealWithMissingEvaluation=False): ...
    def backwardSmoother(self, model, rawState, rawSysVar): ...
    def updateDiscount(self, newDiscount): ...
```

The constructor validates every discount is within `[0, 1]`, raising `pydlm.base.tools.matrixErrors('discount factor must be between 0 and 1')` otherwise. It stores `discount` as `diag(1 / sqrt(discount))`, stores the raw `updateInnovation` string, and stores `index` unchanged. `_dlm`-created filters default to component innovation because `_dlm.options.innovationType` defaults to `'component'`, even though the standalone constructor default is `'whole'`.

`predict()` advances `model.prediction`. When `model.prediction.step == 0`, it predicts from `model.state/sysVar`, updates innovation either over the whole matrix or per component block, adds innovation to predicted covariance, computes predicted observation/variance, and sets `prediction.step = 1`. Later prediction steps propagate from the existing prediction fields, do not recompute innovation, and increment `prediction.step`.

`forwardFilter()` first calls `predict()`. For non-missing `y`, it resets `model.prediction.step = 0`, increments `model.df`, updates `model.noiseVar`, and writes filtered `state`, `sysVar`, `obs`, and `obsVar`. For `y is None`, it copies predicted state/covariance/observation/variance into the filtered slots, leaves `df` and `noiseVar` unchanged, and intentionally leaves `prediction.step` unchanged.

`backwardSmoother()` performs one backward smoothing update using the future smoothed state/covariance already in `model` and the supplied filtered `rawState/rawSysVar`, then updates model state, covariance, observation, and observation variance. `updateDiscount(newDiscount)` revalidates the vector and replaces the stored discount matrix with `diag(1 / sqrt(newDiscount))`.

When `dealWithMissingEvaluation=True`, entries equal to `None` in the evaluation row are treated as inactive for the step; after prediction/filtering those evaluation entries are restored to `None` and the corresponding transition diagonal entries are restored to `1.0`.

## Forecasting workflows

`pydlm` forecasting starts from an initialized model that has already been forward-filtered through the forecast origin, restores the filtered state at that origin, and then advances prediction-only state for one or more future dates. Dynamic components may receive future feature values, while automatic components evaluate future steps from the original series plus prior forecasts.

### Component: Direct internal prediction engine

**Import Path**: `from pydlm.predict._dlmPredict import _dlmPredict`

#### Class: `pydlm.predict._dlmPredict._dlmPredict`

```python
class _dlmPredict(_dlm):
    def __init__(self, data, **options): ...
```

`pydlm.predict._dlmPredict._dlmPredict` inherits the core `_dlm` constructor and is directly instantiable with a univariate `data` sequence plus the same keyword options as `_dlm`. Before using its forecasting methods, the object must have components added, must be initialized, and must have forward-filter results cached through the requested origin date; forecasting restores state from `result.filteredSteps` and the stored filtered result arrays.

The internal prediction methods mutate the `_dlmPredict` instance on which they are called: they update the live builder/model prediction state, may update dynamic component feature storage, and maintain `self.result.predictStatus`. That status has the schema:

```python
[start_date, last_predicted_date, [scalar_predicted_observations]]
```

where `start_date` is the filtered forecast origin and `last_predicted_date` is the most recent date already predicted.

#### Method: `pydlm.predict._dlmPredict._dlmPredict._oneDayAheadPredict`

```python
def _oneDayAheadPredict(self, date, featureDict=None): ...
```

- `date` is the filtered origin; the returned forecast is for `date + 1`.
- `featureDict` is an optional mapping from dynamic component name to the single-day feature value to use for the forecasted date. Direct internal usage accepts the value in the form stored by that dynamic component; for a one-dimensional dynamic component this may be a scalar.
- Returns `(predictedObs, predictedObsVar)`, the raw matrix-like one-step forecast mean and variance from the underlying model.
- Raises `NameError('The date is beyond the data range.')` when `date > self.n - 1`.
- If `date` is not within the cached filtered range, state restoration raises `ValueError('The date has yet to be filtered yet. Check the <filteredSteps> in <result> object.')`.
- On success, it sets `result.predictStatus` to `[date, date + 1, [predictedObs[0, 0]]]`.

For automatic components, this first forecast constructs evaluation using the model’s padded data through `date` only; later observed data after the origin is ignored.

#### Method: `pydlm.predict._dlmPredict._dlmPredict._continuePredict`

```python
def _continuePredict(self, featureDict=None): ...
```

- Continues from the current live prediction state and forecasts `result.predictStatus[1] + 1`; it does not restore the filtered origin again.
- `featureDict` follows the same single-day dynamic-feature contract as `_oneDayAheadPredict`.
- Returns `(predictedObs, predictedObsVar)` as raw matrix-like forecast mean and variance.
- Raises `NameError('_continoousPredict can only be used after _oneDayAheadPredict')` if no prior one-day prediction initialized `result.predictStatus`.
- After success, increments `result.predictStatus[1]` and appends `predictedObs[0, 0]` to `result.predictStatus[2]`.

Shared dynamic-feature behavior for `pydlm.predict._dlmPredict._dlmPredict._oneDayAheadPredict` and `pydlm.predict._dlmPredict._dlmPredict._continuePredict`: keys in `featureDict` that are not dynamic component names are ignored. For dynamic component names, a supplied value is written into that component’s stored feature history for the forecasted date; an in-history date is overwritten, the next unseen date is appended, and a gap beyond the next unseen date raises `NameError("Feature is missing between the last predicted day and the new day")`. Without a supplied value, the component reuses an existing stored feature when the forecasted date is still in range. Out-of-sample forecasts for dynamic components therefore require supplied future features.

For multi-step forecasts with automatic components such as autoregression, continuation evaluates future dates against the original padded data up to the origin followed by the scalar forecasts already accumulated in `predictStatus`.

### Component: Public `dlm` forecasting API

**Import Paths**: `from pydlm.dlm import dlm` and root re-export `from pydlm import dlm`

Forecasting methods are provided on `pydlm.dlm.dlm` by its prediction mixin, but callers use them as methods of `dlm`.

```python
def predict(self, date=None, featureDict=None): ...
def continuePredict(self, featureDict=None): ...
def predictN(self, N=1, date=None, featureDict=None): ...
```

- `predict(date=None, featureDict=None)` performs a one-step forecast. `date` defaults to `self.n - 1`. The model must have been forward-filtered through `date`; any `date <= self.result.filteredSteps[1]` is allowed. If `date > self.result.filteredSteps[1]`, it raises `NameError('Prediction can only be made right after the filtered date')`. It returns the raw matrix-like `(obs, var)` from the copied prediction model.
- `continuePredict(featureDict=None)` continues the latest public prediction sequence and returns raw matrix-like `(obs, var)`. Calling it before `predict()` raises `NameError('continuePredict has to come after predict.')`.
- `predictN(N=1, date=None, featureDict=None)` runs `predict()` once and `continuePredict()` for the remaining `N - 1` days. It raises `NameError('N has to be greater or equal to 1')` when `N < 1`. It returns `(predictedObs, predictedVar)` as flattened one-dimensional Python lists produced from the collected one-day matrix outputs.

Public single-day `featureDict` values are passed through as the caller supplies them; common public usage for a one-dimensional dynamic component is a one-row list such as `{'dynamic': [2.0]}`. For `predictN`, each component value must be a length-`N` sequence of per-day feature values, for example `{'dynamic': [[2.0], [3.0]]}`. If a `predictN` feature value is a NumPy `matrix`, it is converted with `.tolist()` before the per-day dispatch.

Public forecasting keeps the fitted `dlm` state isolated by forecasting on `self._predictModel`, a deep-copied prediction model. As an observable contract, after `predict()` or `predictN()`, later appends, feature updates, and refits on the original `dlm` behave as if prediction had not changed the original filtering state or component histories.

## Result extraction and decomposition

This ability covers extracting fitted observation summaries and decomposing fitted results into named component contributions or latent-state blocks after filtering, smoothing, or prediction.

### Component: Direct extraction helper `pydlm.access._dlmGet._dlmGet`

**Import Path**: `from pydlm.access._dlmGet import _dlmGet`

#### Class: `pydlm.access._dlmGet._dlmGet`

```python
class _dlmGet(_dlm):
    def __init__(self, data, **options): ...  # inherited constructor shape
```

`_dlmGet` is instantiable with the same constructor contract as the core DLM object: `data` is converted to a list, model options are accepted through `**options`, and the instance owns `builder`, `result`, `padded_data`, and fitting state. Its helper methods assume the model has been initialized and that the requested result arrays have already been populated.

#### `pydlm.access._dlmGet._dlmGet._getLatentState`

```python
def _getLatentState(self, name, filterType, start, end): ...
```

Returns a list for inclusive dates `start..end`, slicing each full latent state to the component span recorded in `self.builder.componentIndex[name]`. `filterType` selects `result.filteredState`, `result.smoothedState`, or `result.predictedState` for exactly `'forwardFilter'`, `'backwardSmoother'`, or `'predict'`. Each returned item is either `None` or a column matrix of shape `(component_dimension, 1)`. Invalid `filterType` raises `NameError('Incorrect filter type')`. Unknown component names are not normalized by this method and may surface from the component-index lookup.

#### `pydlm.access._dlmGet._dlmGet._getLatentCov`

```python
def _getLatentCov(self, name, filterType, start, end): ...
```

Returns the component covariance blocks for inclusive dates `start..end`, using the same `filterType` values as `_getLatentState`. Each returned item is either `None` or the square covariance submatrix for the named component. Invalid `filterType` raises `NameError('Incorrect filter type')`.

#### `pydlm.access._dlmGet._dlmGet._getComponentMean`

```python
def _getComponentMean(self, name, filterType, start, end): ...
```

Returns a Python list of scalar component contributions for inclusive dates `start..end`. For each date, the method projects that component’s local latent state through the component’s evaluation row. Static components use their fixed evaluation. Dynamic components update their evaluation with the date index before projection, and automatic components update with the date index plus `self.padded_data`. These updates mutate the component object’s current `evaluation`, so after the call a dynamic or automatic component may be left at the last processed date. Invalid `filterType` is propagated from `_getLatentState` after the component has been resolved; unknown component names are resolved through component lookup and raise `ValueError('No such component.')` on that path.

#### `pydlm.access._dlmGet._dlmGet._getComponentVar`

```python
def _getComponentVar(self, name, filterType, start, end): ...
```

Returns a Python list of scalar component observation variances for inclusive dates `start..end`. It projects each component covariance block through the component evaluation row, with the same static/dynamic/automatic evaluation behavior and side effect as `_getComponentMean`. Invalid `filterType` is propagated from `_getLatentCov` after component resolution.

### Component: Public access methods on `dlm`

**Import Paths**: canonical `from pydlm import dlm`; access mixin also supports `from pydlm.access.dlmAccessMod import dlmAccessModule`.

A `dlm` exposes the following result access methods through `dlmAccessModule`:

```python
def getAll(self): ...
def getMean(self, filterType='forwardFilter', name='main'): ...
def getVar(self, filterType='forwardFilter', name='main'): ...
def getResidual(self, filterType='forwardFilter'): ...
def getInterval(self, p=0.95, filterType='forwardFilter', name='main'): ...
def getLatentState(self, filterType='forwardFilter', name='all'): ...
def getLatentCov(self, filterType='forwardFilter', name='all'): ...
```

`getAll()` returns `deepcopy(self.result)`, not the live result object.

All other public getters first determine a working inclusive date range from the selected `filterType`. Public `filterType` values are exactly `'forwardFilter'`, `'backwardSmoother'`, and `'predict'`; invalid values raise `ValueError('Incorrect filter type.')`. Both `'forwardFilter'` and `'predict'` use `result.filteredSteps` as their working range, while `'backwardSmoother'` uses `result.smoothedSteps`. If that range is not the full series, the model logs an info message: `The fitlered dates are from <start> to <end>` for forward/predict access, or `The smoothed dates are from <start> to <end>` for smoother access.

For component-specific public access, unknown component names are rejected with `ValueError('No such component.')` before extraction. Public methods return only the working slice, not necessarily length `self.n`.

Return schemas:

- `getMean(..., name='main')`: Python list of scalar observation means from `filteredObs`, `smoothedObs`, or `predictedObs`.
- `getVar(..., name='main')`: Python list of scalar observation variances from the matching observation-variance arrays.
- `getMean` / `getVar` with a component name: scalar lists from `pydlm.access._dlmGet._dlmGet._getComponentMean` and `pydlm.access._dlmGet._dlmGet._getComponentVar`.
- `getResidual(filterType=...)`: Python list of `self.data[i] - fitted_observation[i]` over the working range. Missing observations are not skipped by this accessor; normal Python subtraction errors can occur if an observation is `None`.
- `getInterval(p=0.95, filterType='forwardFilter', name='main')`: `(upper_list, lower_list)` computed from the selected mean and variance lists using the repository interval helper.
- `getLatentState(..., name='all')`: list of flattened Python lists, one per stored full latent-state matrix; `None` slots remain `None`.
- `getLatentState(..., name='<component>')`: same flattened-per-date list shape after slicing to that component.
- `getLatentCov(..., name='all')`: the stored covariance matrices for the working range are returned directly.
- `getLatentCov(..., name='<component>')`: list of sliced NumPy matrix covariance blocks from `pydlm.access._dlmGet._dlmGet._getLatentCov`.

The scalar-list conversions use the repository convention that 1x1 matrix-like results become plain Python scalars, while latent covariance matrices remain matrix objects.

## Interactive data and feature updates

`pydlm` supports editing an existing `dlm` in place after construction or fitting: append observations, append dynamic-feature rows, remove a date, replace a value or feature row, or mark an observation as missing. These operations keep the model length, dynamic feature stores, and per-date result caches aligned so later filtering can continue or refit from the correct point.

### Component: Public update API on `dlm`

**Import Path**: `from pydlm import dlm`

#### Class: `pydlm.dlm.dlm`

```python
class dlm(...):
    def append(self, data, component='main'): ...
    def popout(self, date): ...
    def alter(self, date, data, component='main'): ...
    def ignore(self, date): ...
```

All four methods initialize the model first when needed, so the builder and result cache exist before any cache resizing or invalidation. They mutate the main model and `self.result`; they do not use or synchronize the forecasting copy stored in `_predictModel`.

#### `append(self, data, component='main')`

Appends new main-series observations or feature rows for one dynamic component.

- For `component == 'main'`, `data` must be a sized iterable of observations, even for one point (for example `[new_y]`). The method extends `self.data`, increments `self.n` by `len(data)`, and extends every per-date result list with trailing `None` slots. Existing `result.filteredSteps` and `result.smoothedSteps` are left unchanged; this preservation is what lets `fitForwardFilter()` resume after the previously filtered end.
- The padded series used by automatic components initially shares the same list as `self.data`, so main-data appends and alterations are visible to later automatic-component evaluation. Missing observations may later be overwritten in that padded sequence by filtering results.
- Main-data append calls `appendNewData(data)` on automatic components, but dynamic components are not auto-extended. If any dynamic components exist, callers must separately append matching feature rows.
- For `component` equal to a dynamic component name, `data` must be an outer iterable of feature rows, e.g. `[[1, 2]]` for one new row. The method delegates to that component’s feature-store append and does not resize the main series.
- **Raises**: `ValueError('Such dynamic component does not exist.')` when `component` is neither `'main'` nor a known dynamic component.

#### `popout(self, date)`

Deletes one date entirely.

- **Raises**: `NameError('The date should be between 0 and ' + str(self.n - 1))` if `date < 0` or `date > self.n - 1`.
- Removes `self.data[date]`, decrements `self.n`, removes the same row from every dynamic component, and removes the same slot from every per-date result list.
- No explicit pop/alter propagation is performed for automatic components; they regenerate their evaluations from the current main series during later filtering.
- Invalidates cached fitting from the edit point by setting `result.filteredSteps[1] = date - 1` and `result.smoothedSteps[1] = date - 1`. If the resulting filtered range is empty, both ranges become `[0, -1]`; if only the smoothed range is empty, only `smoothedSteps` becomes `[0, -1]`.

#### `alter(self, date, data, component='main')`

Replaces an existing main observation or one dynamic feature row.

- **Raises**: the same bad-date `NameError` as `popout` for out-of-range dates.
- For `component == 'main'`, assigns `self.data[date] = data`. Automatic components are not manually changed because they derive their future evaluation from the main series.
- For a dynamic component, delegates replacement to that component’s feature store.
- **Raises**: `NameError('Such dynamic component does not exist.')` for an unknown non-main component. This intentionally differs from `append`, which uses `ValueError` for the same unknown-component message.
- After either kind of alteration, cached filtering and smoothing are truncated exactly as in `popout`: both end dates are set to `date - 1`, followed by the same empty-range normalization.

#### `ignore(self, date)`

Marks an observation as missing without changing the series length.

```python
def ignore(self, date): ...
```

- Performs the same date validation as `popout` and `alter`.
- Equivalent to `alter(date=date, data=None, component='main')`: `self.data[date]` becomes `None`, `self.n` is unchanged, dynamic features are unchanged, and cached filtered/smoothed ranges are truncated to `date - 1` with the same normalization rules.

### Component: Dynamic component feature-store updates

**Import Path**: `from pydlm.modeler.dynamic import dynamic`

#### Class: `pydlm.modeler.dynamic.dynamic`

Dynamic components own their feature matrix, which the public `dlm` update methods manipulate when a component name is supplied.

```python
class dynamic(component):
    def appendNewData(self, newData): ...
    def popout(self, date): ...
    def alter(self, date, feature): ...
```

- `appendNewData(newData)` appends an outer sequence of feature rows and then recomputes `self.n = len(self.features)`. Missing values anywhere inside nested Python-list feature data are rejected with `ValueError('The current version does not support missing datain the features.')`.
- `popout(date)` removes the feature row with normal Python list `pop` behavior and decrements `self.n`; it defines no custom bounds exception.
- `alter(date, feature)` replaces one feature row. It applies the same recursive missing-value rejection and otherwise relies on normal Python list assignment behavior for bounds handling.

### Component: Cache and lifecycle invariants

The main data length `self.n`, dynamic feature lengths, and all per-date result arrays must remain aligned after updates. Appending main data only adds empty trailing result slots and preserves prior fitted ranges; deleting, altering, or ignoring an existing date invalidates cached filtered and smoothed results from that date forward. After these edits, refitting should produce the same fitted outputs as constructing an equivalent fresh model with the edited data and feature rows supplied up front.

## Visualization and diagnostic plots

`pydlm` exposes diagnostic plotting as methods on the public `dlm` class: fitted main-series plots, component contribution plots, latent coefficient plots, and forecast overlays. Plotting uses a matplotlib-backed layer that is imported lazily on the first plotting call, so importing and constructing models does not require loading the plotting backend until display is requested.

### Component: Public plotting entry points on `dlm`

**Import Path**: `from pydlm import dlm` or `from pydlm.dlm import dlm`

```python
class dlm(...):
    def __init__(self, data, **options): ...
    def turnOn(self, switch): ...
    def turnOff(self, switch): ...
    def setColor(self, switch, color): ...
    def setConfidence(self, p=0.95): ...
    def setIntervalType(self, intervalType): ...
    def resetPlotOptions(self): ...
    def plot(self, name='main'): ...
    def plotCoef(self, name, dimensions=None): ...
    def plotPredictN(self, N=1, date=None, featureDict=None): ...
```

#### Plot option state and defaults

Plotting options are stored on `self.options` and may be seeded through `dlm(data, **options)`. Plot-related constructor keys and defaults are:

- `plotOriginalData=True`, `plotFilteredData=True`, `plotSmoothedData=True`, `plotPredictedData=True`
- `showDataPoint=False`, `showFittedPoint=False`, `showConfidenceInterval=True`
- `dataColor='black'`, `filteredColor='blue'`, `predictedColor='green'`, `smoothedColor='red'`
- `confidence=0.95`, `intervalType='ribbon'`
- `seperatePlot=True` populates `options.separatePlot`; note the constructor key is misspelled as `seperatePlot`.

`resetPlotOptions()` restores those plotting defaults and returns `None`. Forward filtering turns on `'filtered plot'` and `'predict plot'`; backward smoothing turns on `'smoothed plot'`. Before each plotting operation, unavailable fitted views are disabled in place: if no forward-filtered results exist, `plotFilteredData` and `plotPredictedData` become `False`; if no smoothed results exist, `plotSmoothedData` becomes `False`. These mutations persist for later plotting calls until changed again.

#### Toggle and style methods

`turnOn(switch)` and `turnOff(switch)` set the matching boolean option and return `None`. Accepted switch aliases are exactly:

- filtered: `'filtered plot'`, `'filter'`, `'filtered results'`, `'filtering'`
- smoothed: `'smoothed plot'`, `'smooth'`, `'smoothed results'`, `'smoothing'`
- predicted: `'predict plot'`, `'predict'`, `'predicted results'`, `'prediction'`
- confidence interval: `'confidence interval'`, `'confidence'`, `'interval'`, `'CI'`, `'ci'`
- data points: `'data points'`, `'data point'`, `'points'`, `'data'`
- separate/multiple figures: `'multiple'`, `'multiple plots'`, `'separate plots'`, `'separate'`
- fitted markers: `'fitted dots'`, `'fitted results'`, `'fitted data'`, `'fitted'`

Unknown switches raise `NameError('no such options')`.

`setColor(switch, color)` accepts only the filtered, smoothed, predicted, and data switch groups above and stores `color` in the corresponding color option. Unsupported switches raise `NameError('no such options')`.

`setConfidence(p=0.95)` stores the confidence level used for intervals. It uses a Python assertion for validation, so out-of-range values fail with `AssertionError` when assertions are enabled.

`setIntervalType(intervalType)` accepts exactly `'ribbon'` and `'line'`; other values raise `NameError('No such type for confidence interval.')`.

### Component: Fitted-series and component plots

`plot(name='main')` displays a figure and returns `None`.

- It requires `self.initialized` to be true; otherwise it raises `NameError('The model must be constructed and fitted before ploting.')`. The figure backend is loaded, the x-axis is chosen, and a figure is initialized before this state check.
- If `self.time is None`, the x-axis is `range(len(self.data))`; otherwise `self.time` is used verbatim.
- `name='main'` plots the observed series with enabled filtered, predicted, and smoothed views. `options.separatePlot is True` draws the enabled views in separate subplots; any other value draws them together.
- For an existing component name, `plot` obtains component means and variances through the same `getMean(filterType=..., name=name)` and `getVar(filterType=..., name=name)` contracts used by result access. Enabled filter types are `'forwardFilter'`, `'predict'`, and `'backwardSmoother'`. If no component series remain enabled after option checks, it raises `NameError('Nothing is going to be drawn, due to user choices.')`.
- For an invalid non-`'main'` component name, component validation raises `ValueError('No such component.')`.

### Component: Latent coefficient plots

`plotCoef(name, dimensions=None)` displays latent-state trajectories for one component and returns `None`.

- It has the same initialized-state error as `plot`.
- `name` must be a registered component; invalid names raise `ValueError('No such component.')`.
- `dimensions` are component-local latent-state indexes. They are translated through the component’s slice in the full latent-state vector before plotting. If `dimensions is None` and the component has more than five latent coordinates, only the first five component-local coordinates are plotted.
- The displayed filtered, predicted, and smoothed coefficient series follow the current plot toggles after unavailable results have been disabled in place.

### Component: Forecast diagnostic plots

`plotPredictN(N=1, date=None, featureDict=None)` overlays an `N`-step forecast on the observed series, displays the figure, and returns `None`.

- `date` defaults to `self.n - 1`.
- It has the same initialized-state error as `plot`.
- It delegates forecasting to `predictN(N=N, date=date, featureDict=featureDict)`, so validation and errors for `N`, filtered-date requirements, and missing future dynamic features propagate from `predictN` unchanged.
- `featureDict` follows the `predictN` multi-step contract: each dynamic component name maps to the required future feature rows.
- Although `predictN(date=d)` forecasts days `d + 1` through `d + N`, the plotted forecast x positions are `range(d, d + N)`.

### Component: Rendering behavior

The internal renderer computes confidence intervals using the configured `confidence` value. Interval mode `'line'` draws dashed upper/lower bounds; mode `'ribbon'` draws a shaded band. Public plotting methods are display-oriented: each completed plotting call shows the figure rather than returning plot data.

## Discount-factor tuning

`pydlm` tunes component discount factors by minimizing one-day-ahead prediction mean squared error (MSE). The public workflow is available on `dlm` instances for in-place tuning and through `modelTuner` for producing a tuned copy; the lower-level `_dlmTune` hooks provide the directly exercised discount and MSE operations.

### Component: Public tuning on `dlm`

**Import Path**: `from pydlm import dlm` or `from pydlm.dlm import dlm`

Instances of `pydlm.dlm.dlm` expose:
```python
def getMSE(self): ...
def tune(self, maxit=100): ...
```

- `getMSE()` returns the one-day-ahead prediction MSE by delegating to `pydlm.tuner._dlmTune._dlmTune._getMSE`; it inherits the same requirement that the model be initialized and have forward-filter results.
- `tune(maxit=100)` tunes the existing model in place. It constructs a default `modelTuner`, tunes a copied working model, then permanently applies the tuned per-component discounts to the current model with component objects updated as well.
- Applying tuned discounts invalidates previous forward-filter results, so callers should run `fit()` or `fitForwardFilter()` before later analysis. When the model logger is enabled for `INFO`, `tune()` also runs forward filtering before and after tuning to log `The current mse is ...` and `The new mse is ...`; at higher logging levels those extra fitting/logging steps are skipped.
- `tune()` has no explicit return value.

### Component: Standalone public tuner `modelTuner`

**Import Path**: `from pydlm import modelTuner` (public package export) or `from pydlm.tuner.dlmTuner import modelTuner`

```python
class modelTuner:
    def __init__(self, method='gradient_descent', loss='mse'): ...
    def tune(self, untunedDLM, maxit=100, step=1.0): ...
    def getDiscounts(self): ...
    def find_gradient(self, discounts, DLM): ...
    def cutoff(self, a): ...
```

- `__init__` stores `method`, `loss`, initializes `current_mse=None`, `discounts=None`, and uses `err = 1e-4` for finite differences. The only implemented optimization behavior is `method == 'gradient_descent'`, and the only implemented loss is MSE; do not add validation or alternate algorithms for other strings.
- `tune(untunedDLM, maxit=100, step=1.0)` returns a deep-copied tuned DLM and leaves the original `untunedDLM` object unchanged. If the working copy is not initialized, it first runs `fitForwardFilter()`. The returned copy has updated component discount factors but should be treated as needing a later `fit()` or `fitForwardFilter()` before analysis.
- Gradient descent runs for `maxit` iterations; there is no early convergence check in the implemented behavior. During the optimization, the working copy is muted to `CRITICAL` logging and then restored to its previous level. If the loop exhausts, the tuner logs the warning `The algorithm stops without converging.` and may log an explanatory `INFO` message about discounts close to `1` or `0.7`.
- `getDiscounts()` returns `None` before tuning and the stored tuned per-component discount sequence afterward. The sequence may be list-like or NumPy-array-like.
- `find_gradient(discounts, DLM)` returns one finite-difference gradient value per component using `(new_mse - current_mse) / self.err`. It uses and mutates the supplied `DLM` during computation by setting discounts and forward-filtering it; mutable/array-like `discounts` inputs may also be modified as part of this calculation.
- `cutoff(a)` clips discount values: values below `0.7` return `0.7`, values greater than or equal to `1` return `0.99999`, and all other values are returned unchanged.

### Component: Direct discount hooks on `_dlmTune`

**Import Path**: `from pydlm.tuner._dlmTune import _dlmTune`

```python
class _dlmTune(_dlm): ...
```

`pydlm.tuner._dlmTune._dlmTune` is the internal tuning base class used by `dlm`, and is also importable directly. It must define `pydlm.tuner._dlmTune._dlmTune._getMSE`, `pydlm.tuner._dlmTune._dlmTune._getDiscounts`, and `pydlm.tuner._dlmTune._dlmTune._setDiscounts`.

```python
def _getMSE(self): ...
```
Returns a scalar numeric MSE (`mse[0, 0]`) over the inclusive range `self.result.filteredSteps[0]` through `self.result.filteredSteps[1]`, comparing `self.data[i]` to `self.result.predictedObs[i]`. Dates whose observation is `None` contribute no squared error, but the divisor remains the full filtered span length. Raises `NameError('need to fit the model first')` if uninitialized and `NameError('need to run forward filter first')` if no forward-filter results exist.

```python
def _getDiscounts(self): ...
```
Returns a Python list containing one discount value per component, ordered by iteration over `self.builder.componentIndex`. For a multi-dimensional component, the value from the first state in that component block is returned. Raises `NameError('need to fit the model before one canfetch the discount factors')` if the model is not initialized.

```python
def _setDiscounts(self, discounts, change_component=False): ...
```
Applies one supplied discount per component, broadcasting each value over that component’s latent-state block in `self.builder.discount` according to `self.builder.componentIndex`. It performs no explicit length or range validation beyond normal indexing behavior. It always updates the live filter’s discount vector and resets `self.result.filteredSteps` to `[0, -1]`. If `change_component=False`, component objects keep their previous `.discount` values; if `True`, each component object’s `.discount` is updated to the corresponding block. Raises `NameError('need to fit the model first')` if uninitialized.

## Model execution controls

`pydlm` exposes runtime controls that affect how a `dlm` is initialized and fitted: observation-noise priors, automatic noise initialization, component-independent versus joint innovation updates, renewal-based stable filtering, and logging verbosity.

### Component: Public execution-control methods on `dlm`

**Import Path**: `from pydlm import dlm` (package re-export) or `from pydlm.dlm import dlm`

```python
class dlm(...):
    def showOptions(self): ...
    def stableMode(self, use=True): ...
    def evolveMode(self, evoType='dependent'): ...
    def noisePrior(self, prior=0): ...
```

A new model has execution-related option fields with these effective defaults: `noise=1.0`, `stable=False`, `innovationType='component'`, `useAutoNoise=False`, and a logger named `pydlm` at `INFO` level. Option changes take effect when the model is next initialized or fitted; initialization rebuilds both the assembled model and the filtering backend from the current options.

#### `showOptions(self)`
Prints each current attribute stored on `self.options` as one line in the form `"<name>: <value>"`, iterating over `vars(self.options)`. It is display-only and returns `None`.

#### `stableMode(self, use=True)`
Enables or disables renewal-based stable filtering.

- Accepts only the literal booleans `True` and `False` (`is True` / `is False` semantics). Other values raise `ValueError('Incorrect option input')`.
- If the requested value differs from `self.options.stable`, sets `self.initialized = False` so the next fit starts from a rebuilt model.
- Sets `self.options.stable` to the requested boolean.
- Returns `None`.

When stable mode is enabled, `fitForwardFilter()` passes the stable flag into the internal forward-filter run. The renewal horizon is derived from the smallest component discount; if discounts are effectively `1`, renewal is disabled in practice.

#### `evolveMode(self, evoType='dependent')`
Controls whether state innovation is updated jointly across all latent states or independently by component block.

- `evoType='independent'` sets `self.options.innovationType = 'component'`.
- `evoType='dependent'` sets `self.options.innovationType = 'whole'`.
- Any other value raises `NameError('Incorrect option input')`.
- If the effective mode changes (`whole` ↔ `component`), sets `self.initialized = False` so a later initialization constructs the filter with the new mode.
- Returns `self` for chaining.

In component mode, innovation updates are confined to each component’s latent-state block; in whole mode, the full latent covariance is updated jointly.

#### `noisePrior(self, prior=0)`
Sets the observation-noise prior or enables automatic noise initialization.

- If `prior > 0`, sets `self.options.noise = prior`, sets `self.initialized = False`, and returns `self`. This does not clear `self.options.useAutoNoise`.
- If `prior <= 0`, sets `self.options.useAutoNoise = True`, sets `self.initialized = False`, and returns `self`. This does not immediately clear or overwrite the current numeric `self.options.noise`.

When `useAutoNoise` is true during initialization, the model first computes `self.options.noise = min(var(non_none_data), 1)` using observations that are not `None`; no additional special-case guard is part of the public contract.

### Component: Logging controls inherited from `_dlm`

**Import Path**: `from pydlm.core._dlm import _dlm` (also inherited by public `dlm` instances)

```python
class _dlm(object):
    def setLoggingLevel(self, level='INFO'): ...
    def getLoggingLevel(self): ...
```

#### `setLoggingLevel(self, level='INFO')`
Sets the internal logger level. Supported string values are exactly `'DEBUG'`, `'INFO'`, `'WARNING'`, and `'CRITICAL'`. Any other string raises `ValueError(f"Log at {level} is not supported.")`. The method mutates the logger and returns `None`.

#### `getLoggingLevel(self)`
Returns the effective logger level name as a string, such as `'INFO'` or `'CRITICAL'`.

### Component: Execution-time effects

During initialization, the builder receives the current observation-noise value and stores it as the model’s noise variance prior. The filtering backend receives the current innovation mode and the component index layout, which determines whether innovation is applied to the whole latent system or only within component blocks. During forward filtering, stable mode requests renewal/refitting over a recent window when a finite renewal horizon exists; otherwise filtering proceeds without renewal. Supporting builder and filter internals should preserve these observable option effects without exposing private helper methods as public API.
