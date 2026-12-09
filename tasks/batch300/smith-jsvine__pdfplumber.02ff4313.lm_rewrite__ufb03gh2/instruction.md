`dedupe_chars` function fails to handle character extraction correctly

Description

It seems there's an issue with the `dedupe_chars` function where it doesn't properly handle the extraction of words. When processing a set of characters, the function fails to correctly identify and deduplicate characters based on their text and positioning attributes. This results in unexpected behavior during word extraction, where some words are not formed as expected.

To reproduce the issue, you can try the following:

1. Prepare a list of character objects with overlapping positions and similar text attributes.
2. Call the `dedupe_chars` function with this list.
3. Observe that the output does not correctly deduplicate characters, leading to incorrect word formation.

This issue is particularly noticeable when dealing with documents that have closely positioned text elements.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
