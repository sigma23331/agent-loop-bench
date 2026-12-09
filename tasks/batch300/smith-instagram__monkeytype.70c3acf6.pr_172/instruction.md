Special-cases in `render_annotations` are not recursively applied in generics
In our `render_annotations` function, we defer to the `__repr__` methods in the `typing` module for rendering generic types in annotations. But this means that the _other_ special cases in `render_annotations` are not applied to types within a generic. For a simple example, consider the type `Dict[str, Optional[int]`. We will render this as `Dict[str, Union[int, NoneType]]` instead, because neither our special case for `Optional` nor our special case for `NoneType -> None` will be applied within the `Dict`.

Some of our other special cases (e.g. for `NewType` or for `builtins`) are also implemented in some form by the `typing` module itself, so they don't appear to break inside a generic.

But basically we have two versions of type-repr, one inside `typing`, and one in our own `render_annotations`; the latter applies only to top level types, the former to everything inside a generic. So we can't add new cases to `render_annotations` and expect them to apply universally. These should be unified in some form, though I'm not sure exactly how to do so; we might need to do our own recursive-descent rendering for generics (though there's probably some private methods/functions in `typing` we can use to avoid reimplementing too much).

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
