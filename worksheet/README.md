# Supplier verification worksheet

Byte-identical copies of the files in the
[supplier legal entity verification gist](https://gist.github.com/sorsabot/f479d76085e25a5dfc50e7ccc79a6c3f),
which also explains how to fill the worksheet by hand:

| File | What it is |
| --- | --- |
| [`supplier-entity-check-template.csv`](supplier-entity-check-template.csv) | The empty worksheet: one row per document or supplier record. |
| [`supplier-entity-check-examples.csv`](supplier-entity-check-examples.csv) | Four worked examples: TESCO STORES LIMITED and TESCO PLC in the UK, and Marimekko Oyj in Finland. |
| [`supplier-legal-entity-verification.xlsx`](supplier-legal-entity-verification.xlsx) | The same as an Excel workbook, with the number columns formatted as text and a decision dropdown. |

The columns are `document_ref`, `supplied_name`, `jurisdiction`,
`identifier_scheme`, `supplied_number`, `register_name`, `register_number`,
`register_record_url`, `checked_on`, `decision` and `notes`. A decision is
**matched** (the register supports the supplied name and number),
**unresolved** (the document lacks enough identifying evidence) or
**conflict** (the supplied fields point to different entities). A bare name
is never enough to record a match.

To fill the register columns for a whole file, run the
[bulk matcher](../python/):

```bash
python3 ../python/bulk_match.py supplier-entity-check-examples.csv -o checked.csv
```

When you open a CSV in a spreadsheet, keep the number columns as text so
`00519500` keeps its leading zeros; the gist describes how in Excel and
Google Sheets.
