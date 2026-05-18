# ReconController Module

A comprehensive reconciliation controller for end-to-end file ingestion, transformation, and reconciliation.

## Directory Structure

```
app/recon_controller/
├── __init__.py                 # Module initialization
├── recon_controller.py         # Main ReconController class
├── recon_engine/               # 📁 Embedded reconciliation engine
│   ├── __init__.py            # Engine module initialization
│   └── engine.py              # Core reconciliation logic
├── docs/                       # 📁 Documentation files
│   ├── README.md              # This file
│   ├── IMPLEMENTATION_SUMMARY.md
│   └── JSON_SCHEMA_OUTPUT_DOCUMENTATION.md
├── test/                       # 📁 All testing and demo files
│   ├── test_recon_controller.py         # Basic functionality tests
│   ├── example_usage.py                 # Usage examples and demos
│   ├── demo_recon_scenarios.py          # Realistic demo scenarios
│   ├── run_comprehensive_tests.py       # Full test suite
│   ├── generate_test_data.py            # Test data generator
│   ├── fix_test_data.py                 # CSV format fixer
│   ├── test_transformer_expressions.py  # Expression testing
│   ├── test_transformer_focused.py      # Focused transformer tests
│   ├── transformer_demo.py              # Transformer demonstrations
│   ├── enhanced_schema_test.py          # Enhanced schema tests
│   ├── simple_schema_test.py            # Simple schema tests
│   ├── test_schema_output.py            # Schema output tests
│   ├── working_schema_test.py           # Working schema tests
│   ├── test_data_simple/               # Simple test data
│   └── test_data_enhanced/             # Enhanced test data
└── tmp/                        # Temporary files and output
```

## Quick Start

### Basic Usage

```python
from app.recon_controller.recon_controller import ReconController

# Create controller
controller = ReconController(temp_dir="tmp", enable_logging=True)

# Define configuration
config = {
    "recon_job_id": "MY_RECON_JOB",
    "file_1": {
        "file_path": "data/file1.csv",
        "header_configuration": {...},
        "transformation_configuration": {...},
        "recon_configuration": {...}
    },
    "file_2": {
        "file_path": "data/file2.csv", 
        "header_configuration": {...},
        "transformation_configuration": {...},
        "recon_configuration": {...}
    }
}

# Process reconciliation
results = controller.process_reconciliation(config)
```

### Running Tests

```bash
# Run basic functionality test
cd test
python test_recon_controller.py

# Run comprehensive test suite
python run_comprehensive_tests.py

# Run example usage demos
python example_usage.py

# Run realistic demo scenarios
python demo_recon_scenarios.py
```

## Features

- ✅ **File Reading**: Support for CSV and Excel files with complex header configurations
- ✅ **Data Transformation**: Column-level transformations with expression support
- ✅ **Reconciliation**: Advanced matching and comparison logic
- ✅ **Comprehensive Logging**: Detailed logging throughout the process
- ✅ **Error Handling**: Robust error handling and recovery
- ✅ **Statistical Reporting**: Detailed statistics and analysis
- ✅ **Flexible Configuration**: JSON-based configuration with validation
- ✅ **Dictionary Input**: Direct dictionary input for programmatic usage

## Configuration Schema

The ReconController accepts configuration in the following format:

```json
{
  "recon_job_id": "string",
  "file_1": {
    "file_path": "string",
    "header_configuration": {
      "header_row_index": "integer",
      "headers_columns": ["array of strings"],
      "repeated_headers": {
        "has_repeated_headers": "boolean",
        "repeated_header_indices": ["array"],
        "total_repeated_rows": "integer",
        "data_quality_warning": "string or null"
      }
    },
    "transformation_configuration": {
      "columns": [
        {
          "dataType": "string|double|date",
          "columnName": "string",
          "targetName": "string",
          "expression": "string (optional)",
          "date_format": ["array (for dates)"]
        }
      ]
    },
    "recon_configuration": {
      "date": "string",
      "amount": "string", 
      "unique_key": "string"
    }
  },
  "file_2": {
    "..." : "same structure as file_1"
  }
}
```

## Output Schema

The controller returns results in the following format:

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

## Dependencies

- pandas: Data manipulation and analysis
- numpy: Numerical computing
- pathlib: Path handling
- json: JSON processing
- datetime: Date/time operations
- logging: Logging functionality

## Integration

The ReconController integrates with:

- **FileReader**: For reading files with header configurations
- **Transformer**: For applying column-level transformations
- **ReconEngine**: Embedded reconciliation engine for performing reconciliation operations

## Testing

The test suite includes:

- **Unit Tests**: Individual component testing
- **Integration Tests**: End-to-end workflow testing
- **Expression Tests**: Transformer expression validation
- **Performance Tests**: Large dataset handling
- **Edge Case Tests**: Error scenarios and boundary conditions

## Documentation

- `IMPLEMENTATION_SUMMARY.md`: Technical implementation details
- `JSON_SCHEMA_OUTPUT_DOCUMENTATION.md`: Complete schema documentation
- `README.md`: This overview document

## Author

Sethupathi S  
Date: 2024

## License

This module is part of the zen-ai-hub project. 