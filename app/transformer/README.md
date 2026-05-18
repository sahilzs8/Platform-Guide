# ExpressionTransformer

A powerful pandas DataFrame transformer that applies SQL-like expressions to create new columns based on JSON configuration.

## Features

### Supported Expression Types

1. **Arithmetic Operations**
   - Basic operations: `+`, `-`, `*`, `/`, `%`
   - Example: `amount - fee - tax + tip`

2. **Comparison Operations**
   - Operators: `>`, `<`, `>=`, `<=`, `==`, `!=`
   - Example: `amount > 100`

3. **String Functions**
   - `upper(column)` - Convert to uppercase
   - `lower(column)` - Convert to lowercase
   - `trim(column)` - Remove leading/trailing spaces
   - `length(column)` - Get string length
   - `replace(column, 'old', 'new')` - Replace substring

4. **Math Functions**
   - `sqrt(column)` - Square root
   - `round(column)` - Round to nearest integer
   - `abs(column)` - Absolute value
   - `floor(column)` - Floor function
   - `ceil(column)` - Ceiling function

5. **Date Functions**
   - `year(column)` - Extract year
   - `month(column)` - Extract month
   - `day(column)` - Extract day
   - `weekday(column)` - Extract weekday
   - `now()` - Current timestamp

6. **CASE Expressions**
   - SQL-like conditional logic
   - Example: `CASE WHEN amount <= 25 THEN 'Small' WHEN amount <= 100 THEN 'Medium' ELSE 'Large' END`

### Supported Data Types

- `double` - Floating point numbers
- `int` - Integers
- `boolean` - True/False values
- `string` - Text data
- `datetime` - Date and time values

## Usage

### Basic Usage

```python
from expression_transformer import ExpressionTransformer
import pandas as pd

# Create sample data
df = pd.DataFrame({
    'amount': [100, 200, 300],
    'fee': [5, 10, 15],
    'category': ['food', 'retail', 'gas']
})

# Define transformation config
config = {
    "columns": [
        {
            "targetName": "net_amount",
            "expression": "amount - fee",
            "dataType": "double"
        },
        {
            "targetName": "category_upper",
            "expression": "upper(category)",
            "dataType": "string"
        }
    ]
}

# Apply transformations
transformer = ExpressionTransformer()
result_df = transformer.apply_transformations(df, config)
```

### Using Config Files

```python
# Save config to JSON file
import json

with open('transformations.json', 'w') as f:
    json.dump(config, f, indent=2)

# Apply transformations from file
result_df = transformer.transform_from_config_file(df, 'transformations.json')
```

## Configuration Format

The configuration is a JSON object with a `columns` array:

```json
{
  "columns": [
    {
      "targetName": "new_column_name",
      "expression": "SQL-like expression",
      "dataType": "double|int|boolean|string|datetime"
    }
  ]
}
```

### Configuration Examples

#### Arithmetic Operations
```json
{
  "targetName": "net_amount",
  "expression": "amount - fee - tax + tip",
  "dataType": "double"
}
```

#### String Transformations
```json
{
  "targetName": "category_clean",
  "expression": "trim(upper(category))",
  "dataType": "string"
}
```

#### Boolean Conditions
```json
{
  "targetName": "is_high_value",
  "expression": "amount > 100",
  "dataType": "boolean"
}
```

#### CASE Expressions
```json
{
  "targetName": "transaction_size",
  "expression": "CASE WHEN amount <= 25 THEN 'Small' WHEN amount <= 100 THEN 'Medium' ELSE 'Large' END",
  "dataType": "string"
}
```

#### Date Extractions
```json
{
  "targetName": "transaction_year",
  "expression": "year(transaction_date)",
  "dataType": "int"
}
```

## Examples

### Running the Example
```bash
cd app/transformer
python example_usage.py
```

This will demonstrate:
- Creating sample transaction data
- Applying various transformations
- Showing before/after results
- Saving transformed data to CSV

### Sample Transformations

The example includes transformations like:

| Expression | Result | Description |
|------------|--------|-------------|
| `amount - fee - tax + tip` | 150.45 | Calculate net amount |
| `(fee + tax) / amount * 100` | 13.32 | Fee percentage |
| `upper(category)` | "FOOD" | Uppercase conversion |
| `amount > 100` | true | Boolean condition |
| `CASE WHEN amount <= 25 THEN 'Small'...` | "Large" | Categorization |
| `year(transaction_date)` | 2024 | Extract year |
| `sqrt(amount)` | 12.27 | Square root |
| `replace(customer_id, 'CUST-', 'C')` | "C12345" | String replacement |

## Files

- `expression_transformer.py` - Main transformer class
- `example_usage.py` - Comprehensive example
- `output/transformation_config.json` - Sample configuration
- `output/example_config.json` - Example configuration
- `output/transformed_data.csv` - Sample output

## Error Handling

The transformer includes robust error handling:

- **Invalid expressions**: Logged and skipped
- **Type conversion errors**: Handled gracefully
- **Missing columns**: Clear error messages
- **Malformed config**: Validation and warnings

## Performance Considerations

- Uses vectorized pandas operations where possible
- Efficient column name matching
- Memory-friendly for large datasets
- Parallel-friendly (can process multiple configs)

## Extending the Transformer

To add new functions:

1. Add to `supported_functions` dictionary in `__init__`
2. Handle special cases in `_evaluate_expression`
3. Update documentation

Example:
```python
self.supported_functions['custom_func'] = your_function
```

## Integration with Other Components

This transformer is designed to work with:
- File readers for data input
- Reconciliation engines for processed data
- Data pipelines for batch processing
- Configuration management systems

## Best Practices

1. **Test expressions** on small datasets first
2. **Use appropriate data types** for better performance
3. **Handle null values** in your expressions
4. **Keep expressions simple** for maintainability
5. **Document complex logic** in configuration comments 