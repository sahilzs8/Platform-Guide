import re       
from app.services.configurations_service import ConfigurationsService
from app.repositories.configurations_repository import ConfigurationsRepository
from app.repositories.files_respoitory import FilesRepository
from app.core.database import get_db
from app.services.logging_service import get_logger
import yaml

logger = get_logger(__name__)


def generate_session_id_for_recon(user_id: str, job_id: str) -> str:
    """
    Generate a session/request identifier for reconciliation operations.
    Uses direct string concatenation since length won't exceed limits.
    
    Args:
        user_id: The user identifier (kept separate for auth/ownership elsewhere)
        job_id: The reconciliation job identifier
        
    Returns:
        str: Session ID using direct concatenation
    """
    return f"{user_id}_{job_id}"


def parse_sql_filter_to_yaml(sql_filter: str) -> dict:
    """
    Parse SQL-style filter condition to YAML filter format.
    
    Args:
        sql_filter: SQL-style filter string like "amount > 100" or "status IN ('active', 'paid')"
        
    Returns:
        dict: YAML filter format like {"column": "amount", "operator": ">", "value": 100}
    """
    try:
        sql_filter = sql_filter.strip()
        
        # Handle IS NOT NULL
        if re.search(r'\s+IS\s+NOT\s+NULL\s*$', sql_filter, re.IGNORECASE):
            column = re.sub(r'\s+IS\s+NOT\s+NULL\s*$', '', sql_filter, flags=re.IGNORECASE).strip()
            return {"column": column, "operator": "is_not_null", "value": True}
        
        # Handle IS NULL
        if re.search(r'\s+IS\s+NULL\s*$', sql_filter, re.IGNORECASE):
            column = re.sub(r'\s+IS\s+NULL\s*$', '', sql_filter, flags=re.IGNORECASE).strip()
            return {"column": column, "operator": "is_null", "value": True}
        
        # Handle IN operator
        in_match = re.match(r'(.+?)\s+IN\s*\((.+?)\)', sql_filter, re.IGNORECASE)
        if in_match:
            column = in_match.group(1).strip()
            values_str = in_match.group(2).strip()
            # Parse the values, handling quoted strings
            values = [v.strip().strip("'\"") for v in values_str.split(',')]
            return {"column": column, "operator": "in", "value": values}
        
        # Handle NOT IN operator
        not_in_match = re.match(r'(.+?)\s+NOT\s+IN\s*\((.+?)\)', sql_filter, re.IGNORECASE)
        if not_in_match:
            column = not_in_match.group(1).strip()
            values_str = not_in_match.group(2).strip()
            values = [v.strip().strip("'\"") for v in values_str.split(',')]
            return {"column": column, "operator": "not_in", "value": values}
        
        # Handle standard operators: =, !=, <>, >, <, >=, <=
        operators = ['>=', '<=', '!=', '<>', '=', '>', '<']
        for op in operators:
            if f' {op} ' in sql_filter:
                parts = sql_filter.split(f' {op} ', 1)
                if len(parts) == 2:
                    column = parts[0].strip()
                    value_str = parts[1].strip().strip("'\"")
                    
                    # Try to convert to appropriate type
                    value = value_str
                    if value_str.lower() == 'true':
                        value = True
                    elif value_str.lower() == 'false':
                        value = False
                    elif value_str.replace('.', '', 1).replace('-', '', 1).isdigit() and not '-' in value_str[1:]:
                        # Only convert to number if it's a valid number (not a date like 2025-01-01)
                        value = float(value_str) if '.' in value_str else int(value_str)
                    
                    # Map operators
                    op_map = {'=': 'eq', '!=': 'ne', '<>': 'ne', '>': 'gt', '<': 'lt', '>=': 'gte', '<=': 'lte'}
                    yaml_op = op_map.get(op, op)
                    
                    return {"column": column, "operator": yaml_op, "value": value}
        
        # Handle LIKE operator
        like_match = re.match(r'(.+?)\s+LIKE\s+(.+)', sql_filter, re.IGNORECASE)
        if like_match:
            column = like_match.group(1).strip()
            pattern = like_match.group(2).strip().strip("'\"")
            return {"column": column, "operator": "like", "value": pattern}
        
        # Handle NOT LIKE operator
        not_like_match = re.match(r'(.+?)\s+NOT\s+LIKE\s+(.+)', sql_filter, re.IGNORECASE)
        if not_like_match:
            column = not_like_match.group(1).strip()
            pattern = not_like_match.group(2).strip().strip("'\"")
            return {"column": column, "operator": "not_like", "value": pattern}
        
        # If no pattern matches, return as raw condition
        logger.warning(f"Could not parse filter condition: {sql_filter}")
        return {"condition": sql_filter}
        
    except Exception as e:
        logger.error(f"Error parsing SQL filter '{sql_filter}': {str(e)}")
        return {"condition": sql_filter}


def generate_yaml_config(recon_config: dict) -> str:
    """
    Generate YAML configuration based on the recon configuration data.
    
    Args:
        recon_config: Complete reconciliation configuration containing file configs and join pairs
        
    Returns:
        str: YAML configuration string
    """
    try:
        # Extract configurations from the recon config
        file_1_config = recon_config.get('file_1_config', {})
        file_2_config = recon_config.get('file_2_config', {})
        join_pairs = recon_config.get('join_pairs', [])
        dataframe1_filters = recon_config.get('dataframe1_filters', [])
        dataframe2_filters = recon_config.get('dataframe2_filters', [])
        
        # Extract file names (remove extensions and sanitize for use as identifiers)
        file_1_name = file_1_config.get('original_filename', 'file1').replace('.csv', '').replace('.xlsx', '').replace(' ', '_').lower()
        file_2_name = file_2_config.get('original_filename', 'file2').replace('.csv', '').replace('.xlsx', '').replace(' ', '_').lower()
        
        # Extract join keys from join_pairs
        sysa_join_key = join_pairs[0]['dataframe1_column'] if join_pairs else 'item_id'
        sysb_join_key = join_pairs[0]['dataframe2_column'] if join_pairs else 'item_id'
        
        # Extract amount and date columns
        sysa_amount = file_1_config.get('amount_columns', 'charged_amount')
        sysb_amount = file_2_config.get('amount_columns', 'charged_amount')
        sysa_date = file_1_config.get('date_columns', 'created_date')
        sysb_date = file_2_config.get('date_columns', 'created_date')
        
        # Parse filter conditions
        sysa_filters = []
        for filter_condition in dataframe1_filters:
            sysa_filters.append(parse_sql_filter_to_yaml(filter_condition))
        
        sysb_filters = []
        for filter_condition in dataframe2_filters:
            sysb_filters.append(parse_sql_filter_to_yaml(filter_condition))
        
        # Build sysA source config
        sysa_source = {
            'name': file_1_name,
            'source_type': 'sysA',
            'table': f'zes.zs_recon_processor.{file_1_name}',
            'alias': 'nsr'
        }
        
        # Add filters only if they exist
        if sysa_filters:
            sysa_source['filters'] = sysa_filters
        
        sysa_source.update({
            'group_by': [sysa_join_key],
            'aggregations': {
                'order_id': sysa_join_key,
                'charged_amount': f'sum(abs({sysa_amount}))',
                'created_date': f'max({sysa_date})',
                'group_id': 'max(group_id)',
                'tenant_id': 'max(tenant_id)',
                'group_level_id': 'max(group_level_id)',
                'currency_type': 'max(currency_type)'
            },
            'add_columns': {
                'source_id': ':source_id'
            }
        })
        
        # Build sysB source config
        sysb_source = {
            'name': file_2_name,
            'source_type': 'sysB',
            'table': f'zes.zs_recon_processor.{file_2_name}',
            'alias': 'ms'
        }
        
        # Add filters only if they exist
        if sysb_filters:
            sysb_source['filters'] = sysb_filters
        
        sysb_source.update({
            'group_by': [sysb_join_key],
            'aggregations': {
                'unique_id': sysb_join_key,
                'charged_amount': f'sum(abs({sysb_amount}))',
                'created_date': f'max({sysb_date})',
                'group_id': 'max(group_id)',
                'tenant_id': 'max(tenant_id)',
                'group_level_id': 'max(group_level_id)',
                'currency_type': 'max(currency_type)'
            },
            'add_columns': {
                'source_id': ':source_id'
            }
        })
        
        # Generate the YAML config based on the provided template
        yaml_config = {
            'name': f'{file_1_name}_vs_{file_2_name}_recon',
            'source_type': 'iceberg',
            'description': f'Reconciles {file_1_name} (sysA) with {file_2_name} (sysB); supports delta-loads based on recon status and date offset.',
            'sources': [sysa_source, sysb_source],
            'reconciliation_steps': [
                {
                    'name': 'join_sources',
                    'type': 'join',
                    'left': file_1_name,
                    'right': file_2_name,
                    'left_on': 'order_id',
                    'right_on': 'unique_id',
                    'how': 'full_outer',
                    'output': 'joined_df'
                },
                {
                    'name': 'recon_status',
                    'type': 'case_when',
                    'input': 'joined_df',
                    'output': 'recon_status_df',
                    'column': 'recon_status',
                    'rules': [
                        {'condition': 'order_id = unique_id AND abs(charged_amount_sysA - charged_amount_sysB) < 1', 'result': '{_1}'},
                        {'condition': 'order_id is null or unique_id is null', 'result': '{_3}'},
                        {'else': '{_2}'}
                    ]
                },
                {
                    'name': 'amount_status',
                    'type': 'case_when',
                    'input': 'recon_status_df',
                    'output': 'recon_status_df',
                    'column': 'amount_status',
                    'rules': [
                        {'condition': 'order_id = unique_id AND abs(charged_amount_sysA - charged_amount_sysB) < 1', 'result': '{_1}'},
                        {'condition': 'order_id = unique_id AND abs(charged_amount_sysA - charged_amount_sysB) >= 1', 'result': '{_2}'},
                        {'condition': 'order_id is null', 'result': '{_3}'},
                        {'condition': 'unique_id is null', 'result': '{_4}'},
                        {'else': '{_2}'}
                    ]
                },
                {
                    'name': 'combine_amount_status',
                    'type': 'combine_columns',
                    'input': 'recon_status_df',
                    'columns': ['amount_status'],
                    'output_column': 'recon_sub_status',
                    'output': 'recon_status_df'
                },
                {
                    'name': 'register_temp',
                    'type': 'register_temp_table',
                    'dataframe': 'recon_status_df',
                    'table_name': 'final_recon_df'
                },
                {
                    'name': 'generate_final_df',
                    'type': 'generate_final_df',
                    'input': 'final_recon_df',
                    'output': 'final_recon_df_1',
                    'columns': {
                        'sys_a_id': sysa_join_key,
                        'sys_b_id': sysb_join_key,
                        'txn_ref_id': 'coalesce(order_id, unique_id)',
                        'client_id': 'coalesce(group_id_sysA, group_id_sysB)',
                        'tenant_id': 'coalesce(tenant_id_sysA, tenant_id_sysB)',
                        'group_level_id': 'coalesce(group_level_id_sysA, group_level_id_sysB)',
                        'ancestry': 'coalesce(ancestry_sysA, ancestry_sysB)',
                        'sys_a_date': 'cast(created_date_sysA as date)',
                        'sys_a_amount_attribute_1': 'charged_amount_sysA',
                        'sys_b_date': 'cast(created_date_sysB as date)',
                        'sys_b_amount_attribute_1': 'charged_amount_sysB',
                        'source_id': 'coalesce(source_id_sysA, source_id_sysB)',
                        'status_sys_a': "case when order_id  is not null then 'SUCCESS' end",
                        'status_sys_b': "case when unique_id is not null then 'SUCCESS' end",
                        'txn_type': 'coalesce(transaction_type_sysA, transaction_type_sysB)',
                        'recon_status': 'recon_status',
                        'recon_sub_status': 'recon_sub_status',
                        'recon_created_at': 'now()',
                        'recon_updated_at': 'now()',
                        'currency_type': 'coalesce(currency_type_sysA, currency_type_sysB)',
                        'txn_id': 'coalesce(order_id, unique_id)'
                    }
                },
                {
                    'name': 'load_to_recon',
                    'type': 'load',
                    'input': 'final_recon_df_1',
                    'target': 'recon'
                }
            ]
        }
        
        # Convert to YAML string with proper formatting
        yaml_str = yaml.dump(yaml_config, default_flow_style=False, sort_keys=False, allow_unicode=True, indent=2)
        return yaml_str
        
    except Exception as e:
        logger.error(f"Error generating YAML config: {str(e)}")
        raise 


def normalize_column_name(col_name: str) -> str:
    """Convert column name to lowercase and replace special chars with underscores"""
    normalized = re.sub(r'[^a-zA-Z0-9]', '_', col_name).lower()
    normalized = re.sub(r'_+', '_', normalized)
    return normalized.strip('_')

def build_normalized_column_mapping(columns):
    """
    Given a list of column names, returns a dictionary in the format:
    {
        "name": {
            "brand_name": "Brand Name",
            ...
        },
        "file_read_config": {
            "format": "csv",
            "delimiter": ",",
            "iceberg_only": True
        }
    }
    """
    mapping = {}
    norm_counts = {}
    name = 'sales'  # or any default name, can be changed as needed
    for col in columns:
        norm = normalize_column_name(col)
        count = norm_counts.get(norm, 0)
        if count == 0:
            mapping[norm] = col
        else:
            mapping[f"{norm}_{count}"] = col
        norm_counts[norm] = count + 1
    file_read_config = {
        "format": "csv",
        "delimiter": ",",
        "iceberg_only": True
    }
    return {
        name: mapping,
        "file_read_config": file_read_config
    }

async def get_columns_from_file_config(
    file_uuid: str,
    user_id: str,
    group_level_id: str,
    db=None,
):
    """
    Fetches the columns list from the file config for a specific file.
    Args:
        file_uuid: Database UUID of the file to get config for.
        user_id: Requesting user ID for ownership validation.
        group_level_id: Requesting group level for ownership validation.
        db: Optional database session.
    Returns a list of columns or None if not found.
    """
    if not file_uuid:
        raise ValueError("file_uuid is required - cannot use fallback to avoid multi-user conflicts")

    if not user_id or not group_level_id:
        raise ValueError("user_id and group_level_id are required for scoped config access")

    config_repo = ConfigurationsRepository()
    file_repo = FilesRepository()
    service = ConfigurationsService(config_repo)

    async def _fetch_columns(active_db):
        file_record = await file_repo.find_file_by_id_scoped({
            "file_id": file_uuid,
            "user_id": user_id,
            "group_level_id": group_level_id,
        }, active_db)
        if not file_record:
            return None

        config = await service._get_file_read_config_internal(file_uuid, active_db)
        if not config or not config.config_data:
            return None
        columns = config.config_data.get("columns")
        if not columns:
            # Try to get columns from the new file_read_configuration structure
            file_read_config = config.config_data.get("file_read_configuration", {})
            if file_read_config and file_read_config.get("table_data"):
                table_data = file_read_config["table_data"][0]
                columns = [header["name"] for header in table_data.get("header", [])]
            else:
                # Legacy fallback
                columns = config.config_data.get("headers_columns")
        return columns

    if db is not None:
        return await _fetch_columns(db)

    async with get_db() as scoped_db:
        return await _fetch_columns(scoped_db)

# Note: get_most_recent_uuid function removed to prevent multi-user conflicts
# All functions now require explicit file UUID to ensure user isolation


def generate_s3_reconciliation_result_key(group_name: str, group_id: str, 
                                       group_level_name: str, group_level_id: str, 
                                       user_id: str, job_id: str) -> str:
    """
    Generate structured S3 key for reconciliation result files.
    
    Args:
        group_name: Name of the group
        group_id: ID of the group
        group_level_name: Name of the group level
        group_level_id: ID of the group level
        user_id: ID of the user
        job_id: ID of the reconciliation job
        
    Returns:
        str: S3 key for reconciliation result
    """
    return f"ai_self_serv/{group_name}_{group_id}/{group_level_name}_{group_level_id}/{user_id}/recon_reports/{job_id}/recon_result.csv"


def generate_s3_reconciliation_summary_key(group_name: str, group_id: str, 
                                         group_level_name: str, group_level_id: str, 
                                         user_id: str, job_id: str) -> str:
    """
    Generate structured S3 key for reconciliation summary files.
    
    Args:
        group_name: Name of the group
        group_id: ID of the group
        group_level_name: Name of the group level
        group_level_id: ID of the group level
        user_id: ID of the user
        job_id: ID of the reconciliation job
        
    Returns:
        str: S3 key for reconciliation summary
    """
    return f"ai_self_serv/{group_name}_{group_id}/{group_level_name}_{group_level_id}/{user_id}/recon_reports/{job_id}/recon_summary.csv"


def get_local_reconciliation_result_path(job_id: str) -> str:
    """
    Get local path for reconciliation result file.
    
    Args:
        job_id: The reconciliation job ID
        
    Returns:
        str: Local reconciliation result path
    """
    from pathlib import Path
    project_root = Path(__file__).parent.parent.parent
    return str(project_root / "tmp" / f"reconciliation_result_{job_id}.csv")


def get_local_reconciliation_summary_path(job_id: str) -> str:
    """
    Get local path for reconciliation summary file.
    
    Args:
        job_id: The reconciliation job ID
        
    Returns:
        str: Local reconciliation summary path
    """
    from pathlib import Path
    project_root = Path(__file__).parent.parent.parent
    return str(project_root / "tmp" / f"reconciliation_summary_{job_id}.csv")




