Implement a Python CLI at `/app/csv_to_json.py`.

Run it as `python3 /app/csv_to_json.py INPUT.csv`, where `INPUT.csv`
is the path to a UTF-8, comma-delimited CSV file.

The first row contains unique, nonempty column names. Each subsequent
row has the same number of fields and becomes one JSON object. Use
the column names as keys and preserve each field as a string, including
empty strings and numeric-looking values such as `007`. Handle standard
CSV quoting, including commas inside quoted fields and escaped double quotes.

Write one JSON array to stdout in input row order. A file containing
only the header produces an empty array. JSON whitespace and object key
order are unrestricted. Exit successfully for valid inputs. Use only
the Python standard library.

For example, given:

    name,code
    "Lee, Sam",007

the expected JSON is:

    [{"name":"Lee, Sam","code":"007"}]
