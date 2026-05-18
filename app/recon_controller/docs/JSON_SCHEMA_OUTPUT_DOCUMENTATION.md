# ReconController JSON Schema Output Documentation

## Overview

The ReconController now returns reconciliation results in a standardized JSON schema format that provides structured access to result files and statistical information, including both count and sum metrics for each reconciliation status.

## JSON Schema Format

### Success Response Schema

```json
{
  "recon_result_path": "string",
  "recon_summary_path": "string", 
  "recon_result_count": {
    "total_count": "integer",
    "matched": {
      "count": "integer",
      "sum": "float"
    },
    "not_matched": {
      "count": "integer", 
      "sum": "float"
    },
    "not_found_sys_a": {
      "count": "integer",
      "sum": "float"
    },
    "not_found_sys_b": {
      "count": "integer",
      "sum": "float"
    }
  }
}
```

### Error Response Schema

```json
{
  "recon_result_path": null,
  "recon_summary_path": null,
  "recon_result_count": {
    "total_count": 0,
    "matched": {
      "count": 0,
      "sum": 0.0
    },
    "not_matched": {
      "count": 0,
      "sum": 0.0
    },
    "not_found_sys_a": {
      "count": 0,
      "sum": 0.0
    },
    "not_found_sys_b": {
      "count": 0,
      "sum": 0.0
    }
  },
  "error": "string"
}
```

## Field Descriptions

### Main Fields

- **`recon_result_path`**: Absolute or relative path to the detailed reconciliation result file (CSV format)
- **`recon_summary_path`**: Absolute or relative path to the summary report file (JSON format)
- **`recon_result_count`**: Object containing detailed count and sum metrics

### Count Metrics

- **`total_count`**: Total number of records processed in reconciliation
- **`matched`**: Records that matched exactly between systems
  - **`count`**: Number of matched records
  - **`sum`**: Total amount value for matched records
- **`not_matched`**: Records with differences between systems
  - **`count`**: Number of records with discrepancies
  - **`sum`**: Total amount value for records with discrepancies
- **`not_found_sys_a`**: Records present in System B but missing in System A
  - **`count`**: Number of records missing in System A
  - **`sum`**: Total amount value from System B for missing records
- **`not_found_sys_b`**: Records present in System A but missing in System B
  - **`count`**: Number of records missing in System B
  - **`sum`**: Total amount value from System A for missing records

## Generated Files

### 1. Detailed Result File (CSV)

**Location**: `recon_result_path`  
**Format**: CSV  
**Contents**: Complete reconciliation results with all record details

**Columns**:
- `join_key`: The key used for matching records
- `amount_df1`: Amount from System A
- `date_df1`: Date from System A
- `status_df1`: Status from System A
- `amount_df2`: Amount from System B
- `date_df2`: Date from System B
- `status_df2`: Status from System B
- `recon_status`: Reconciliation status (`Matched`, `Not Matched`, `Not Found-SysA`, `Not Found-SysB`)

### 2. Summary Report File (JSON)

**Location**: `recon_summary_path`  
**Format**: JSON  
**Contents**: Comprehensive summary with statistics and metadata

**Structure**:
```json
{
  "recon_job_id": "string",
  "processing_time": "ISO timestamp",
  "total_records_processed": "integer",
  "reconciliation_statistics": {
    "matched": {
      "count": "integer",
      "sum": "float"
    },
    "not_matched": {
      "count": "integer",
      "sum": "float"
    },
    "not_found_sys_a": {
      "count": "integer",
      "sum": "float"
    },
    "not_found_sys_b": {
      "count": "integer",
      "sum": "float"
    },
    "match_rate_percentage": "float"
  },
  "data_quality_metrics": {
    "sys_a_unique_records": "integer",
    "sys_b_unique_records": "integer",
    "duplicate_keys_detected": "boolean",
    "data_type_mismatches": "integer"
  },
  "reconciliation_breakdown": {
    "exact_matches": "integer",
    "amount_discrepancies": "integer",
    "missing_in_system_a": "integer",
    "missing_in_system_b": "integer"
  }
}
```

## Usage Examples

### Basic Usage

```python
from recon_controller import ReconController

# Initialize controller
controller = ReconController(temp_dir="tmp", enable_logging=True)

# Process reconciliation
config = {
    "recon_job_id": "EXAMPLE_001",
    "file_1": {
        "file_path": "data/payment.csv",
        "header_configuration": {...},
        "recon_configuration": {...}
    },
    "file_2": {
        "file_path": "data/settlement.csv", 
        "header_configuration": {...},
        "recon_configuration": {...}
    }
}

# Get results in JSON schema format
results = controller.process_reconciliation(config)

# Access result files
result_file = results["recon_result_path"]
summary_file = results["recon_summary_path"]

# Access statistics with count and sum
stats = results["recon_result_count"]
total_records = stats["total_count"]
matched_count = stats["matched"]["count"]
matched_sum = stats["matched"]["sum"]
match_rate = (matched_count / total_records) * 100

print(f"Matched: {matched_count} records totaling ${matched_sum:,.2f}")
```

### Financial Analysis

```python
results = controller.process_reconciliation(config)
stats = results["recon_result_count"]

# Calculate total amounts by category
matched_amount = stats["matched"]["sum"]
discrepancy_amount = stats["not_matched"]["sum"]
missing_sys_a_amount = stats["not_found_sys_a"]["sum"]
missing_sys_b_amount = stats["not_found_sys_b"]["sum"]

# Financial reconciliation summary
total_amount = matched_amount + discrepancy_amount + missing_sys_a_amount + missing_sys_b_amount
reconciled_percentage = (matched_amount / total_amount) * 100

print(f"Financial Reconciliation Summary:")
print(f"Total Amount: ${total_amount:,.2f}")
print(f"Reconciled Amount: ${matched_amount:,.2f} ({reconciled_percentage:.1f}%)")
print(f"Discrepancies: ${discrepancy_amount:,.2f}")
print(f"Missing in System A: ${missing_sys_a_amount:,.2f}")
print(f"Missing in System B: ${missing_sys_b_amount:,.2f}")
```

### Error Handling

```python
results = controller.process_reconciliation(config)

if "error" in results:
    print(f"Reconciliation failed: {results['error']}")
    # All paths will be None and counts/sums will be 0
else:
    print("Reconciliation successful!")
    matched = results['recon_result_count']['matched']
    print(f"Match rate: {matched['count']}/{results['recon_result_count']['total_count']} records")
    print(f"Matched amount: ${matched['sum']:,.2f}")
```

### Reading Result Files

```python
import pandas as pd
import json

# Read detailed results
if results["recon_result_path"]:
    df = pd.read_csv(results["recon_result_path"])
    print(f"Detailed results: {len(df)} records")
    print(df['recon_status'].value_counts())

# Read summary report
if results["recon_summary_path"]:
    with open(results["recon_summary_path"], 'r') as f:
        summary = json.load(f)
    print(f"Match rate: {summary['reconciliation_statistics']['match_rate_percentage']}%")
    print(f"Matched amount: ${summary['reconciliation_statistics']['matched']['sum']:,.2f}")
```

## Test Results Example

```json
{
  "recon_result_path": "tmp/reconciliation_result_WORKING_SCHEMA_TEST_20250707_001117.csv",
  "recon_summary_path": "tmp/reconciliation_summary_WORKING_SCHEMA_TEST_20250707_001117.json",
  "recon_result_count": {
    "total_count": 6,
    "matched": {
      "count": 5,
      "sum": 1500.0
    },
    "not_matched": {
      "count": 0,
      "sum": 0.0
    },
    "not_found_sys_a": {
      "count": 1,
      "sum": 600.0
    },
    "not_found_sys_b": {
      "count": 0,
      "sum": 0.0
    }
  }
}
```

**Analysis**:
- 6 total records processed
- 5 records matched exactly (83.3% match rate) with $1,500.00 total value
- 0 records had amount discrepancies
- 1 record was missing in System A with $600.00 value from System B
- 0 records were missing in System B

## File Naming Convention

### Result Files
- Pattern: `reconciliation_result_{recon_job_id}_{timestamp}.csv`
- Example: `reconciliation_result_WORKING_SCHEMA_TEST_20250707_001117.csv`

### Summary Files
- Pattern: `reconciliation_summary_{recon_job_id}_{timestamp}.json`
- Example: `reconciliation_summary_WORKING_SCHEMA_TEST_20250707_001117.json`

## Benefits

1. **Financial Analysis**: Count and sum metrics enable comprehensive financial reconciliation
2. **Standardized Output**: Consistent JSON schema across all reconciliation operations
3. **File References**: Direct paths to detailed and summary files
4. **Statistical Summary**: Immediate access to key metrics without file parsing
5. **Error Handling**: Consistent error format with schema compliance
6. **Programmatic Access**: Easy integration with downstream systems
7. **Audit Trail**: Timestamped files with job IDs for tracking
8. **Amount Tracking**: Sum values for each reconciliation category

## Migration Notes

- Previous versions returned simple count metrics only
- New schema includes both count and sum for each reconciliation status
- All amount calculations handle NaN values appropriately
- Error cases maintain the same schema structure with zero values

## Testing

Use the provided test scripts to verify schema compliance:

```bash
# Test with working data
python working_schema_test.py

# Test with error scenarios  
python simple_schema_test.py
```

Both tests verify:
- ✅ Schema field presence (count and sum)
- ✅ File generation
- ✅ Statistical accuracy
- ✅ Financial calculations
- ✅ Error handling compliance 