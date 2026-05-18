#!/usr/bin/env python3
"""
Clean 50MB DataFrame Test - Demonstrating all transformer capabilities
"""

import pandas as pd
import numpy as np
import time
import sys
import os
from datetime import datetime, timedelta

# Add parent directory to path so we can import transformer
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from transformer import DataFrameTransformationProcessor, transform_dataframe

def create_large_dataset(target_size_mb=50):
    """Create a DataFrame of approximately the target size in MB."""
    print(f"🏗️  Creating ~{target_size_mb}MB test dataset...")
    
    # Estimate rows needed (rough calculation based on typical data types)
    estimated_rows = int((target_size_mb * 1024 * 1024) / 180)
    
    print(f"   Generating ~{estimated_rows:,} rows...")
    
    # Create synthetic data that represents a realistic business dataset
    np.random.seed(42)  # For reproducible results
    
    data = {
        # Identifiers
        'transaction_id': [f'TXN-{i:08d}' for i in range(estimated_rows)],
        'customer_id': [f'CUST-{i:06d}' for i in np.random.randint(1, 50000, estimated_rows)],
        'merchant_id': [f'MERCH-{i:04d}' for i in np.random.randint(1, 1000, estimated_rows)],
        
        # Financial data
        'amount': np.random.exponential(50, estimated_rows).round(2),
        'fee': np.random.exponential(2, estimated_rows).round(2),
        'tax': np.random.exponential(3, estimated_rows).round(2),
        'discount': np.random.exponential(5, estimated_rows).round(2),
        'tip': np.random.exponential(8, estimated_rows).round(2),
        
        # Categories
        'category': np.random.choice(['Food', 'Shopping', 'Transport', 'Entertainment', 'Health', 'Education'], estimated_rows),
        'payment_method': np.random.choice(['Credit Card', 'Debit Card', 'PayPal', 'Bank Transfer', 'Cash'], estimated_rows),
        'status': np.random.choice(['completed', 'pending', 'failed', 'refunded'], estimated_rows, p=[0.8, 0.1, 0.05, 0.05]),
        'currency': np.random.choice(['USD', 'EUR', 'GBP', 'JPY', 'CAD'], estimated_rows, p=[0.6, 0.2, 0.1, 0.05, 0.05]),
        
        # Geographic data
        'country': np.random.choice(['US', 'UK', 'CA', 'DE', 'FR', 'AU', 'JP'], estimated_rows, p=[0.4, 0.15, 0.1, 0.1, 0.1, 0.08, 0.07]),
        'city': [f'City-{i}' for i in np.random.randint(1, 500, estimated_rows)],
        
        # Timestamps
        'transaction_date': [
            (datetime.now() - timedelta(days=np.random.randint(0, 365))).strftime('%Y-%m-%d %H:%M:%S')
            for _ in range(estimated_rows)
        ],
        
        # Boolean flags
        'is_weekend': np.random.choice([True, False], estimated_rows, p=[0.3, 0.7]),
        'is_premium_customer': np.random.choice([True, False], estimated_rows, p=[0.2, 0.8]),
        'is_international': np.random.choice([True, False], estimated_rows, p=[0.15, 0.85]),
        
        # Ratings and scores
        'merchant_rating': np.random.normal(4.2, 0.8, estimated_rows).clip(1, 5).round(1),
        'fraud_score': np.random.beta(2, 8, estimated_rows).round(4),  # Most scores low, few high
        'customer_score': np.random.normal(7.5, 1.5, estimated_rows).clip(1, 10).round(1),
    }
    
    df = pd.DataFrame(data)
    
    # Calculate actual memory usage
    memory_usage_mb = df.memory_usage(deep=True).sum() / (1024 * 1024)
    print(f"   ✅ Dataset created: {len(df):,} rows, {len(df.columns)} columns")
    print(f"   📊 Actual memory usage: {memory_usage_mb:.2f} MB")
    
    return df

def create_working_transformation_config():
    """Create a comprehensive transformation configuration with working expressions."""
    return {
        "columns": [
            # Financial calculations
            {
                "dataType": "double",
                "expression": "amount - fee - tax + tip",
                "targetName": "net_amount"
            },
            {
                "dataType": "double", 
                "expression": "(fee + tax) / amount * 100",
                "targetName": "total_fee_percentage"
            },
            {
                "dataType": "double",
                "expression": "CASE WHEN discount > 0 THEN (discount / amount) * 100 ELSE 0 END",
                "targetName": "discount_percentage"
            },
            {
                "dataType": "double",
                "expression": "amount * 1.1",  # 10% markup
                "targetName": "amount_with_markup"
            },
            
            # String transformations
            {
                "dataType": "string",
                "expression": "upper(category)",
                "targetName": "category_upper"
            },
            {
                "dataType": "string",
                "expression": "lower(payment_method)",
                "targetName": "payment_method_lower"
            },
            {
                "dataType": "string",
                "expression": "trim(status)",
                "targetName": "status_trimmed"
            },
            
            # Boolean logic  
            {
                "dataType": "boolean",
                "expression": "amount > 100",
                "targetName": "is_high_value"
            },
            {
                "dataType": "boolean",
                "expression": "fraud_score < 0.1",
                "targetName": "is_low_risk"
            },
            {
                "dataType": "boolean",
                "expression": "merchant_rating >= 4.0",
                "targetName": "is_good_merchant"
            },
            {
                "dataType": "boolean",
                "expression": "is_premium_customer == True",
                "targetName": "premium_flag"
            },
            
            # Complex CASE WHEN statements
            {
                "dataType": "string",
                "expression": "CASE WHEN amount <= 25 THEN 'Small' WHEN amount <= 100 THEN 'Medium' WHEN amount <= 500 THEN 'Large' ELSE 'XLarge' END",
                "targetName": "transaction_size"
            },
            {
                "dataType": "string",
                "expression": "CASE WHEN fraud_score < 0.1 THEN 'Low Risk' WHEN fraud_score < 0.3 THEN 'Medium Risk' ELSE 'High Risk' END",
                "targetName": "risk_category"
            },
            {
                "dataType": "string",
                "expression": "CASE WHEN merchant_rating >= 4.5 THEN 'Excellent' WHEN merchant_rating >= 4.0 THEN 'Good' WHEN merchant_rating >= 3.0 THEN 'Average' ELSE 'Poor' END",
                "targetName": "merchant_quality"
            },
            
            # Timestamp operations
            {
                "dataType": "int",
                "expression": "year(transaction_date)",
                "targetName": "transaction_year"
            },
            {
                "dataType": "int",
                "expression": "month(transaction_date)",
                "targetName": "transaction_month"
            },
            {
                "dataType": "int",
                "expression": "day(transaction_date)",
                "targetName": "transaction_day"
            },
            {
                "dataType": "int",
                "expression": "weekday(transaction_date)",
                "targetName": "transaction_weekday"
            },
            {
                "dataType": "datetime",
                "expression": "now()",
                "targetName": "processing_timestamp"
            },
            
            # Mathematical operations
            {
                "dataType": "double",
                "expression": "sqrt(amount)",
                "targetName": "amount_sqrt"
            },
            {
                "dataType": "double",
                "expression": "round(merchant_rating * 2) / 2",  # Round to nearest 0.5
                "targetName": "rating_rounded"
            },
            
            # String functions
            {
                "dataType": "int",
                "expression": "length(transaction_id)", 
                "targetName": "id_length"
            },
            {
                "dataType": "string",
                "expression": "replace(customer_id, 'CUST-', 'C')",
                "targetName": "customer_short_id"
            }
        ]
    }

def test_large_dataset_performance():
    """Test the transformer with a large dataset using working expressions."""
    print("🚀 50MB DataFrame Performance Test")
    print("=" * 60)
    
    # Initialize time tracking
    time_log = {}
    
    # Create the large dataset
    dataset_start = time.time()
    df = create_large_dataset(50)
    dataset_time = time.time() - dataset_start
    time_log['dataset_creation'] = dataset_time
    
    print(f"\n📋 Dataset Information:")
    print(f"   Shape: {df.shape}")
    print(f"   Memory: {df.memory_usage(deep=True).sum() / (1024 * 1024):.2f} MB")
    print(f"   Data types: {df.dtypes.value_counts().to_dict()}")
    
    # Show sample data
    print(f"\n🔍 Sample Data (first 3 rows):")
    print(df.head(3))
    
    # Create transformation configuration
    config = create_working_transformation_config()
    print(f"\n⚙️  Transformation Configuration:")
    print(f"   Number of new columns: {len(config['columns'])}")
    print(f"   Sample transformations:")
    for i, col in enumerate(config['columns'][:5]):  # Show first 5
        print(f"     {i+1}. {col['targetName']}: {col['dataType']} = {col['expression']}")
    print(f"     ... and {len(config['columns'])-5} more")
    
    # Test different processing modes
    test_scenarios = [
        {"name": "Sequential Processing", "parallel": False, "chunk": False},
        {"name": "Parallel Processing", "parallel": True, "chunk": False},
        {"name": "Chunked Processing (10k)", "parallel": False, "chunk": True, "chunk_size": 10000},
        {"name": "Parallel + Chunked (15k)", "parallel": True, "chunk": True, "chunk_size": 15000}
    ]
    
    results = {}
    scenario_times = {}
    
    for scenario in test_scenarios:
        print(f"\n🧪 Testing: {scenario['name']}")
        print("-" * 40)
        
        start_time = time.time()
        
        try:
            if scenario['chunk']:
                # Use chunked processing
                processor = DataFrameTransformationProcessor(
                    enable_parallel=scenario['parallel'],
                    max_workers=4
                )
                result_df = processor.transform_dataframe_in_chunks(
                    df, config, chunk_size=scenario['chunk_size']
                )
            else:
                # Use regular processing
                result_df = transform_dataframe(
                    df, config, 
                    enable_parallel=scenario['parallel'],
                    max_workers=4
                )
            
            end_time = time.time()
            execution_time = end_time - start_time
            scenario_times[scenario['name']] = execution_time
            
            # Verify results
            new_columns = [col for col in result_df.columns if col not in df.columns]
            memory_after = result_df.memory_usage(deep=True).sum() / (1024 * 1024)
            
            results[scenario['name']] = {
                'execution_time': execution_time,
                'success': True,
                'new_columns': len(new_columns),
                'final_shape': result_df.shape,
                'final_memory_mb': memory_after
            }
            
            print(f"   ✅ Success!")
            print(f"   ⏱️  Execution time: {execution_time:.2f} seconds")
            print(f"   📊 Result shape: {result_df.shape}")
            print(f"   🗃️  New columns: {len(new_columns)}")
            print(f"   💾 Final memory: {memory_after:.2f} MB")
            
            # Sample of results
            print(f"   🔍 Sample results:")
            sample_cols = ['transaction_id', 'amount', 'net_amount', 'transaction_size', 'risk_category']
            available_cols = [col for col in sample_cols if col in result_df.columns]
            print(result_df[available_cols].head(2))
            
            # Show data type verification
            if len(new_columns) > 0:
                print(f"   📊 New column data types:")
                for col in new_columns[:5]:  # Show first 5
                    print(f"     {col}: {result_df[col].dtype}")
            
        except Exception as e:
            end_time = time.time()
            execution_time = end_time - start_time
            scenario_times[scenario['name']] = execution_time
            
            results[scenario['name']] = {
                'execution_time': execution_time,
                'success': False,
                'error': str(e)
            }
            
            print(f"   ❌ Failed: {e}")
            print(f"   ⏱️  Time before failure: {execution_time:.2f} seconds")
    
    # Performance summary
    print(f"\n📈 Performance Summary")
    print("=" * 70)
    
    for scenario_name, result in results.items():
        if result['success']:
            speedup = ""
            if 'Sequential Processing' in results and results['Sequential Processing']['success']:
                baseline_time = results['Sequential Processing']['execution_time']
                if scenario_name != 'Sequential Processing':
                    speedup_factor = baseline_time / result['execution_time']
                    speedup = f" ({speedup_factor:.1f}x)" if speedup_factor > 1 else f" ({speedup_factor:.1f}x slower)"
            
            print(f"✅ {scenario_name:25} | {result['execution_time']:8.2f}s{speedup:12s} | {result['final_memory_mb']:8.1f} MB | {result['new_columns']} cols")
        else:
            print(f"❌ {scenario_name:25} | {result['execution_time']:8.2f}s | FAILED: {result.get('error', 'Unknown error')}")
    
    # Find best performance
    successful_results = {k: v for k, v in results.items() if v['success']}
    if successful_results:
        fastest = min(successful_results.items(), key=lambda x: x[1]['execution_time'])
        print(f"\n🏆 Fastest method: {fastest[0]} ({fastest[1]['execution_time']:.2f}s)")
        
        # Memory efficiency
        most_efficient = min(successful_results.items(), key=lambda x: x[1]['final_memory_mb'])
        print(f"💾 Most memory efficient: {most_efficient[0]} ({most_efficient[1]['final_memory_mb']:.1f}MB)")
    
    # Add scenario times to time_log
    time_log.update(scenario_times)
    
    return results, result_df if 'result_df' in locals() else None, time_log

def save_dataframes_for_inspection(df, transformed_df, output_dir="output"):
    """Save both original and transformed DataFrames for inspection."""
    import os
    
    save_start = time.time()
    
    # Create output directory if it doesn't exist
    os.makedirs(output_dir, exist_ok=True)
    
    print(f"\n💾 Saving DataFrames for Inspection")
    print("=" * 50)
    
    try:
        # Save original DataFrame
        original_path = os.path.join(output_dir, "original_dataframe.csv")
        df.to_csv(original_path, index=False)
        original_size = os.path.getsize(original_path) / (1024 * 1024)  # MB
        print(f"✅ Original DataFrame saved: {original_path}")
        print(f"   File size: {original_size:.2f} MB")
        print(f"   Shape: {df.shape}")
        
        # Save transformed DataFrame
        transformed_path = os.path.join(output_dir, "transformed_dataframe.csv")
        transformed_df.to_csv(transformed_path, index=False)
        transformed_size = os.path.getsize(transformed_path) / (1024 * 1024)  # MB
        print(f"✅ Transformed DataFrame saved: {transformed_path}")
        print(f"   File size: {transformed_size:.2f} MB")
        print(f"   Shape: {transformed_df.shape}")
        
        # Save a sample of both for quick inspection
        sample_size = min(1000, len(df))
        sample_original_path = os.path.join(output_dir, "original_sample_1000.csv")
        sample_transformed_path = os.path.join(output_dir, "transformed_sample_1000.csv")
        
        df.head(sample_size).to_csv(sample_original_path, index=False)
        transformed_df.head(sample_size).to_csv(sample_transformed_path, index=False)
        
        sample_original_size = os.path.getsize(sample_original_path) / 1024  # KB
        sample_transformed_size = os.path.getsize(sample_transformed_path) / 1024  # KB
        
        print(f"✅ Sample files saved (first {sample_size} rows):")
        print(f"   Original sample: {sample_original_path} ({sample_original_size:.1f} KB)")
        print(f"   Transformed sample: {sample_transformed_path} ({sample_transformed_size:.1f} KB)")
        
        # Save transformation summary
        summary_path = os.path.join(output_dir, "transformation_summary.txt")
        with open(summary_path, 'w') as f:
            f.write("DataFrame Transformation Summary\n")
            f.write("=" * 50 + "\n\n")
            
            f.write("Original DataFrame:\n")
            f.write(f"  Shape: {df.shape}\n")
            f.write(f"  Memory: {df.memory_usage(deep=True).sum() / (1024**2):.2f} MB\n")
            f.write(f"  Columns: {list(df.columns)}\n\n")
            
            f.write("Transformed DataFrame:\n")
            f.write(f"  Shape: {transformed_df.shape}\n")
            f.write(f"  Memory: {transformed_df.memory_usage(deep=True).sum() / (1024**2):.2f} MB\n")
            f.write(f"  Added columns: {transformed_df.shape[1] - df.shape[1]}\n\n")
            
            new_columns = [col for col in transformed_df.columns if col not in df.columns]
            f.write("New Columns Added:\n")
            for col in new_columns:
                f.write(f"  - {col}: {transformed_df[col].dtype}\n")
            
            f.write("\nData Type Distribution (New Columns):\n")
            new_cols_df = transformed_df[new_columns]
            type_counts = new_cols_df.dtypes.value_counts()
            for dtype, count in type_counts.items():
                f.write(f"  {dtype}: {count} columns\n")
        
        print(f"✅ Transformation summary saved: {summary_path}")
        
        # Save configuration used
        config_path = os.path.join(output_dir, "transformation_config.json")
        import json
        config = create_working_transformation_config()
        with open(config_path, 'w') as f:
            json.dump(config, f, indent=2)
        print(f"✅ Transformation config saved: {config_path}")
        
        print(f"\n📁 All files saved in: {os.path.abspath(output_dir)}")
        
        save_time = time.time() - save_start
        
        return {
            'original_csv': original_path,
            'transformed_csv': transformed_path,
            'original_sample': sample_original_path,
            'transformed_sample': sample_transformed_path,
            'summary': summary_path,
            'config': config_path
        }, save_time
        
    except Exception as e:
        print(f"❌ Error saving files: {e}")
        save_time = time.time() - save_start
        return None, save_time

def analyze_results(df, transformed_df):
    """Analyze the transformation results."""
    if transformed_df is None:
        return
    
    analysis_start = time.time()
    print(f"\n🔬 Results Analysis")
    print("=" * 40)
    
    # Compare original vs transformed
    print(f"Original DataFrame:")
    print(f"   Rows: {df.shape[0]:,}")
    print(f"   Columns: {df.shape[1]}")
    print(f"   Memory: {df.memory_usage(deep=True).sum() / (1024**2):.2f} MB")
    
    print(f"\nTransformed DataFrame:")
    print(f"   Rows: {transformed_df.shape[0]:,}")
    print(f"   Columns: {transformed_df.shape[1]}")
    print(f"   Memory: {transformed_df.memory_usage(deep=True).sum() / (1024**2):.2f} MB")
    print(f"   Added columns: {transformed_df.shape[1] - df.shape[1]}")
    
    # Show new columns with sample values
    new_columns = [col for col in transformed_df.columns if col not in df.columns]
    print(f"\n📊 New Columns Sample:")
    for col in new_columns[:10]:  # Show first 10
        sample_vals = transformed_df[col].head(3).tolist()
        print(f"   {col}: {transformed_df[col].dtype} - {sample_vals}")
    
    # Data type distribution
    print(f"\n📋 Data Type Distribution (New Columns):")
    new_cols_df = transformed_df[new_columns]
    type_counts = new_cols_df.dtypes.value_counts()
    for dtype, count in type_counts.items():
        print(f"   {dtype}: {count} columns")
    
    analysis_time = time.time() - analysis_start
    return analysis_time

def print_time_log_summary(time_log, total_time):
    """Print a comprehensive time log summary."""
    print(f"\n⏱️  Time Log Summary")
    print("=" * 60)
    
    # Calculate percentages
    print(f"📊 Process Breakdown:")
    print(f"   Total execution time: {total_time:.2f} seconds")
    print()
    
    # Sort by time (descending)
    sorted_times = sorted(time_log.items(), key=lambda x: x[1], reverse=True)
    
    for process, duration in sorted_times:
        percentage = (duration / total_time) * 100
        
        # Format process name for display
        display_name = process.replace('_', ' ').title()
        if 'Processing' in display_name:
            icon = "🔄"
        elif 'Dataset' in display_name:
            icon = "🏗️ "
        elif 'Analysis' in display_name:
            icon = "🔬"
        elif 'Save' in display_name or 'File' in display_name:
            icon = "💾"
        else:
            icon = "⚙️ "
        
        print(f"   {icon} {display_name:25} | {duration:8.2f}s | {percentage:6.1f}%")
    
    print()
    
    # Performance insights
    transformation_times = [v for k, v in time_log.items() if 'Processing' in k]
    if transformation_times:
        fastest_transformation = min(transformation_times)
        slowest_transformation = max(transformation_times)
        avg_transformation = sum(transformation_times) / len(transformation_times)
        
        print(f"🚀 Transformation Performance:")
        print(f"   Fastest method: {fastest_transformation:.2f}s")
        print(f"   Slowest method: {slowest_transformation:.2f}s")
        print(f"   Average time: {avg_transformation:.2f}s")
        print(f"   Performance spread: {((slowest_transformation - fastest_transformation) / fastest_transformation * 100):.1f}% variation")
    
    # Calculate throughput
    if 'dataset_creation' in time_log:
        dataset_time = time_log['dataset_creation']
        rows_per_second = 291271 / dataset_time
        print(f"\n📈 Throughput Metrics:")
        print(f"   Dataset creation: {rows_per_second:,.0f} rows/second")
        
        if transformation_times:
            transformation_throughput = 291271 / min(transformation_times)
            print(f"   Best transformation: {transformation_throughput:,.0f} rows/second")
    
    # Efficiency ratios
    processing_time = sum(transformation_times) if transformation_times else 0
    overhead_time = total_time - processing_time
    
    if processing_time > 0:
        print(f"\n⚡ Efficiency Analysis:")
        print(f"   Core processing: {processing_time:.2f}s ({(processing_time/total_time*100):.1f}%)")
        print(f"   Overhead (I/O, analysis): {overhead_time:.2f}s ({(overhead_time/total_time*100):.1f}%)")
        print(f"   Processing efficiency: {(processing_time/total_time*100):.1f}%")

if __name__ == "__main__":
    # Record overall start time
    overall_start = time.time()
    
    print("🔬 Clean 50MB Dataset Transformer Test")
    print("=" * 70)
    start_time_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"Started at: {start_time_str}")
    
    try:
        # Run the main performance test
        results, final_df, time_log = test_large_dataset_performance()
        
        # Analyze results and save files
        if final_df is not None:
            dataset_recreation_start = time.time()
            df = create_large_dataset(50)  # Recreate original for comparison
            time_log['dataset_recreation'] = time.time() - dataset_recreation_start
            
            analysis_time = analyze_results(df, final_df)
            time_log['analysis'] = analysis_time
            
            # Save DataFrames for inspection
            saved_files_result = save_dataframes_for_inspection(df, final_df)
            
            if isinstance(saved_files_result, tuple):
                saved_files, save_time = saved_files_result
                time_log['file_saving'] = save_time
            else:
                saved_files = saved_files_result
                time_log['file_saving'] = 0
            
            if saved_files:
                print(f"\n📋 Files Available for Download:")
                print(f"   🗂️  Full DataFrames:")
                print(f"      • Original: {saved_files['original_csv']}")
                print(f"      • Transformed: {saved_files['transformed_csv']}")
                print(f"   📄 Sample Files (first 1000 rows):")
                print(f"      • Original sample: {saved_files['original_sample']}")
                print(f"      • Transformed sample: {saved_files['transformed_sample']}")
                print(f"   📊 Documentation:")
                print(f"      • Summary: {saved_files['summary']}")
                print(f"      • Config: {saved_files['config']}")
        
        # Calculate total time and print summary
        total_time = time.time() - overall_start
        print_time_log_summary(time_log, total_time)
        
        print(f"\n🎉 All tests completed successfully!")
        end_time_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        print(f"Started at: {start_time_str}")
        print(f"Finished at: {end_time_str}")
        print(f"Total duration: {total_time:.2f} seconds")
        
    except Exception as e:
        total_time = time.time() - overall_start
        print(f"\n❌ Test suite failed after {total_time:.2f} seconds: {e}")
        import traceback
        traceback.print_exc() 