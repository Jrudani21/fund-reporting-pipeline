# Excel steps (done by hand)

Open reports/Fund_Reporting_Output.xlsx (created by the run command) in Excel 365.

1. PivotTable 1 on a new sheet renamed `Pivot - Exposure`: source = the data on sheet `Fund Exposure` (click a cell in the data, Insert > PivotTable > From Table/Range, New Worksheet). Rows: advisor_name then fund_name. Columns: fund_type. Values: Sum of position_value.

2. PivotTable 2 on a new sheet `Pivot - Transactions`: source `Transaction Detail`. Rows: fund_name then month. Columns: txn_type. Values: Sum of amount.

3. XLOOKUP on sheet `Monthly Net Flows` (column A is fund_id, there is no fund name): insert a new column B, header `fund_name`, in B2 enter `=XLOOKUP(A2,'Reference Data'!A:A,'Reference Data'!B:B,"unknown fund")` and fill down to the last data row; insert another column C header `fund_type` with `=XLOOKUP(A2,'Reference Data'!A:A,'Reference Data'!C:C,"unknown fund")` and fill down.

4. Chart: new sheet `Pivot - Monthly`: a third PivotTable from `Transaction Detail` with Rows: month, Columns: txn_type, Values: Sum of amount. With a cell in it selected, PivotTable Analyze > PivotChart > Clustered Column. Title it "Monthly purchases vs redemptions (synthetic)". Note: do not chart Pivot 2 — fund then month rows make far too many clusters.

5. File > Save As > Excel Workbook, name `sample_output.xlsx` in the `reports` folder.

6. Check: sheets Pivot - Exposure, Pivot - Transactions and Pivot - Monthly exist, Monthly Net Flows has fund_name and fund_type filled (no "unknown fund"), the chart shows purchases and redemptions per month. Take a screenshot of each for the record.
