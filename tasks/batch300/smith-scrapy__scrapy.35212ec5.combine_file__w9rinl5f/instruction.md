### Issue: Exporter Methods Not Executing Properly

#### Description

After the recent changes, it seems that the exporter methods `start_exporting` and `finish_exporting` are not being executed as expected. This is causing issues when trying to export multiple items using the `PickleItemExporter`.

#### Steps to Reproduce

1. Create two items using the `item_class` with different attributes.
2. Initialize a `PickleItemExporter` with a `BytesIO` object.
3. Call `start_exporting` on the exporter.
4. Export the items using `export_item`.
5. Call `finish_exporting` on the exporter.
6. Attempt to load the items back from the `BytesIO` object and compare them to the original items.

#### Expected Outcome

The items should be exported and re-imported correctly, maintaining their original attributes.

#### Actual Outcome

The items are not being exported correctly, leading to discrepancies when attempting to load them back. This suggests that the `start_exporting` and `finish_exporting` methods are not functioning as intended.

#### Additional Information

- The issue is observed when using the `PickleItemExporter`.
- The problem might be related to the recent changes in the exporter configuration logic.

Please look into this as it affects the ability to export and import items reliably.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
