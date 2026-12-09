SkipTo parser returns wrong tuple order and incorrect results

#### Description

The SkipTo parser is returning results in the wrong order and producing incorrect parsing behavior. When using SkipTo with various configurations, the parser returns a tuple with swapped positions and incorrect content.

#### Steps/Code to Reproduce

```python
import pyparsing as pp

# Simple SkipTo example
text = "start middle end"
skipto = pp.SkipTo("end")
result = skipto.parseString(text)
print("Result:", result)
print("Type:", type(result))

# SkipTo with includeMatch
skipto_include = pp.SkipTo("end", include=True)
result_include = skipto_include.parseString(text)
print("With include:", result_include)

# SkipTo with ignore expressions
comment = pp.Suppress("//" + pp.restOfLine)
skipto_ignore = pp.SkipTo("end", ignore=comment)
text_with_comment = "start // comment\nmiddle end"
result_ignore = skipto_ignore.parseString(text_with_comment)
print("With ignore:", result_ignore)
```

The parser is producing unexpected results and may raise TypeError or return incorrect tuple ordering.

#### Expected Behavior

SkipTo should return a ParseResults object containing the skipped text, and when includeMatch=True, it should also include the matched terminating expression. The return values should be in the correct order and format.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
