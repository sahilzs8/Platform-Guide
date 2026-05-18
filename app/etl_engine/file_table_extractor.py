import csv
import json
import re
from typing import List, Dict, Any, Optional, Tuple

        
class FileTableExtractor:
    """Extract tables from a (near-)structured file using the read-config schema.

    Major features implemented:
    - encoding fallback (root encoding -> latin-1)
    - data_area start/end boundary detection (header_match, search, regex, empty_line, fixed_lines, next_table, eof)
    - header mapping using header[].map_to (backwards compatible with string header entries)
    - header_row_offset and skip_rows_after_header
    - allow_repeated_headers handling
    - metadata extraction for position=above/below (regex extraction supported)
    - attaching metadata values as columns repeated for all rows in the segment
    """

    def __init__(self, file_path: str, config: Dict[str, Any]):
        self.file_path = file_path
        self.config = config

    def get_table_config(self, table_name: str) -> Optional[Dict[str, Any]]:
        for table in self.config.get("table_data", []):
            if table.get("name") == table_name:
                return table
        return None

    def get_all_table_headers(self) -> Dict[str, List[str]]:
        """Return a list of header-name lists for all tables (used for `next_table` detection)."""
        result: Dict[str, List[str]] = {}
        for t in self.config.get("table_data", []):
            hdr = t.get("header", [])
            hdr_names = []
            for h in hdr:
                if isinstance(h, str):
                    hdr_names.append(h)
                elif isinstance(h, dict):
                    hdr_names.append(h.get("name"))
            # drop Nones
            result[t.get("name")] = [n for n in hdr_names if n is not None]
        return result

    # ---------- File reading / encoding ----------
    def _read_rows(self, delimiter: str, encodings: List[str]) -> List[List[str]]:
        """Read the file using first-working encoding and return list of rows (list of cells).
        newline=''
        is used to prevent universal newline translation surprises when reading CSVs.
        """
        last_exc = None
        for enc in encodings:
            try:
                with open(self.file_path, encoding=enc, newline="") as f:
                    reader = csv.reader(f, delimiter=delimiter, quotechar='"')
                    return [list(row) for row in reader]
            except UnicodeDecodeError as e:
                last_exc = e
                continue
        if last_exc:
            # re-raise last decoding error
            raise last_exc
        return []

    # ---------- Helpers ----------
    def _normalize_cell(self, cell: Any) -> str:
        clean_cell = str(cell).strip() if cell is not None else ""
        
        
        import string
        clean_cell = "".join(char for char in clean_cell if (char.isalnum() or char in string.punctuation or char.isspace()))
        return clean_cell

    def _row_to_str(self, row: List[Any]) -> str:
        return " ".join(str(cell).strip() if cell else "" for cell in row)

    def _is_header_match(self, row: List[Any], match_columns: List[str]) -> bool:
        """Return True if all match_columns are present among the string values of row (case-insensitive)."""
        row_clean = [self._normalize_cell(c).lower() for c in row]
        match_columns_clean = [self._normalize_cell(mc).lower() for mc in match_columns if mc]  # filter out None
        for c1,c2 in zip(match_columns,match_columns_clean):
            if c1 not in row and c2 not in row_clean:
                return False
        
        return True

    # ---------- Boundary matching ----------
    def _match_boundary(self, rows: List[List[str]], boundary_cfg: Dict[str, Any], start_index: int, table_name:str) -> Optional[int]:
        """Find the first index >= start_index where boundary matches.

        Returns the index of the matching row (0-based) or None if not found.
        """
        print("boundary_cfg", boundary_cfg)
        btype = boundary_cfg.get("type")
        if btype == 'eof':
            return len(rows)  # one past last index so slice [start:end] includes last row 
        
        if btype == "fixed_lines":
            if  boundary_cfg.get("absolute_offset"):
                abs_row = boundary_cfg.get("absolute_offset", {}).get("row")
                if abs_row is not None:
                    return abs_row
                else:
                    # If abs_row is None, return None instead of continuing
                    return None
            
        
        for i, row in enumerate(rows[start_index:], start=start_index):
            line_str = self._row_to_str(row)
            if btype == "header_match":
                match_columns = boundary_cfg.get("match_columns", [])
                # match_columns = self.get_all_table_headers()[table_name]
                if match_columns and self._is_header_match(row, match_columns):
                    return i
            elif btype == "search":
                needle = boundary_cfg.get("search")
                if needle and needle.lower() in line_str.lower():
                    return i
            elif btype == "regex":
                pattern = boundary_cfg.get("regex")
                if pattern and re.search(pattern, line_str):
                    return i
            elif btype == "empty_line":
                if all(not self._normalize_cell(c) for c in row):
                    return i
            elif btype == "next_table":
                # treat as 'row looks like a header for any other table' — use config headers
                for hdr_table_name, hdr in self.get_all_table_headers().items():
                    if hdr and hdr_table_name != table_name and self._is_header_match(row, hdr):
                        return i
            elif btype == "eof":
                if i == len(rows) - 1:
                    return len(rows)  # exclusive end so slice includes last row
        return None

    def _get_area_idx(self, rows: List[List[str]], area_cfg: Dict[str, Any],table_name:str) -> Tuple[int, int]:
        """Return (start_index, end_index) for the data area.

        start_index is the index of the matched start boundary row. end_index is the index of the matched
        end boundary row. The caller typically uses rows[start_index .. end_index) as the data block
        (end_index is not included).
        """
        start_index = None
        
        for start_boundary in area_cfg.get("start_boundary", []):
            idx = self._match_boundary(rows, start_boundary, 0,table_name=table_name)
            if idx is not None:
                start_index = idx
                break
        
        if start_index is None:
            raise ValueError("Could not determine start of data area")

        end_index = None
        # search end boundary starting after the start boundary (to avoid matching the same row)
        for end_boundary in area_cfg.get("end_boundary", []):
            # Ensure start_index is not None before adding 1
            search_start = start_index + 1 if start_index is not None else 0
            idx = self._match_boundary(rows, end_boundary, search_start, table_name=table_name)
            print("end_boundary",end_boundary)
            if idx is not None:
                end_index = idx
                break
        if end_index is None:
            raise ValueError("Could not determine end of data area")

        return start_index, end_index

    # ---------- Metadata helpers ----------
    def _parse_header_config(self, header_cfg: List[Any]) -> List[tuple[str, str]]:
        """Normalize header config items to tuples of (name, map_to).

        Supports both the old format (list of strings) and new format (list of objects).
        Returns list of tuples to preserve order and allow duplicates.
        """
        parsed: List[tuple[str, str]] = []
        for h in header_cfg:
            if isinstance(h, str):
                parsed.append((h, h))
            elif isinstance(h, dict):
                name = h.get("name")
                map_to = h.get("map_to", name)
                parsed.append((name, map_to))
        return parsed

    def _extract_meta_value(self, rows: List[List[str]], meta_cfg: Dict[str, Any], field: Dict[str, Any], start_idx: int, end_idx: int) -> Optional[str]:
        """Extract a single metadata field value based on position and relative_offset.

        Returns extracted string or None if not found.
        """
        if field.get("capture_logic"):
            field = field.get("capture_logic", {})
        if field.get("relative_offset"):
            rel = field.get("relative_offset", {}) or {}
            row_idx = start_idx + rel.get("row", 0)
            col_idx = rel.get("column", 0)
            if row_idx < 0 or row_idx >= len(rows):
                return None
            row = rows[row_idx]
            if col_idx >= len(row):
                return None
            value = row[col_idx]
            if value is None:
                return None
            value = str(value)
            return value
        
        if field.get("regex_capture"):
            print("Extracting regex capture for field:")
            for row in rows[start_idx:end_idx]:
                value = self._row_to_str(row)
                if not value:
                    continue
                try:
                    m = re.search(field.get("regex_capture"), value)
                    if  m:
                        cap_value = "".join(m.groupdict().values()) if m.groupdict() else None
                        print("Regex capture:", cap_value)
                        if cap_value:
                            return cap_value
                except Exception as e:
                    print(f"Error extracting regex capture: {e}")
                    continue
        
        return None  # no match found

    # ---------- Main extraction ----------
    def extract_tables(self) -> Dict[str, List[Dict[str, Any]]]:
        table_data = {}
        prev_end = 0
        for t in self.config.get("table_data", []):
            table_name = t.get("name")
            table_cfg = self.get_table_config(table_name)
            if not table_cfg:
                raise ValueError(f"No configuration found for table: {table_name}")
            else:
                print(f"Got Table config for {table_name}: {table_cfg}. Starting Extraction")

            # delimiter precedence: data_area.delimiter -> root delimiter
            delimiter = table_cfg.get("data_area", {}).get("delimiter") or self.config.get("delimiter", ",")
            encodings = [self.config.get("encoding", "utf-8-sig"), "latin-1"]

            # read file into rows (we need random access for metadata + boundaries)
            rows = self._read_rows(delimiter, encodings)
            rows = rows[prev_end:]  # continue after previous table end

            # find start/end of data area
            start_idx, end_idx = self._get_area_idx(rows, table_cfg["data_area"],table_name)
            print(f"Extracting table '{table_name}': start_idx={start_idx+prev_end}, end_idx={end_idx+prev_end}")


            # header row and mapping
            header_offset = table_cfg.get("header_row_offset", {}).get("row", 0)
            header_row_idx = start_idx + header_offset
            if header_row_idx < 0 or header_row_idx >= len(rows):
                raise ValueError("Calculated header row index is out of file bounds")
            header_cfg_parsed = self._parse_header_config(table_cfg.get("header", []))
            source_headers = [source for source, _ in header_cfg_parsed if source]

            # Guard against off-by-one configs: if configured header row does not look like a
            # header but the previous row does, shift back by one row.
            if source_headers and header_row_idx > 0:
                current_row = rows[header_row_idx]
                previous_row = rows[header_row_idx - 1]
                if (
                    not self._is_header_match(current_row, source_headers)
                    and self._is_header_match(previous_row, source_headers)
                ):
                    header_row_idx -= 1

            headers_raw = rows[header_row_idx]

            # Simply extract map_to values in order - assumes config matches file column order
            mapped_headers = [map_to for source, map_to in header_cfg_parsed]
            
            print("\n\nHeader config parsed:", header_cfg_parsed)

            print("Mapped headers:", mapped_headers)
            print("header_raw:", headers_raw)

            skip_after_header = table_cfg.get("skip_rows_after_header", 0)
            # Ensure skip_after_header is a number, not None
            if skip_after_header is None:
                skip_after_header = 0
            data_start_idx = header_row_idx + 1 + skip_after_header

            allow_repeated = True # table_cfg.get("allow_repeated_headers", True) 

            # TODO: Add parameter for column overflow and column missing
            #allow_mismatch = table_cfg.get("allow_column_mismatch", False)

            # --- collect data rows (rows from data_start_idx up to end_idx - exclusive) ---
            data_rows: List[Dict[str, Any]] = []
            expected_cols = table_cfg.get("num_columns")
            for r in rows[data_start_idx:end_idx]:
                # skip fully empty lines
                if not any(self._normalize_cell(c) for c in r):
                    continue
                # repeated header rows may appear inside data; skip if not allowed
                if allow_repeated and [self._normalize_cell(c) for c in r] == [self._normalize_cell(c) for c in headers_raw]:
                    continue
                # column count validation
                # if expected_cols is not None and not allow_mismatch and len(r) != expected_cols:
                #     continue
                # build dict: zip with header names, missing cells -> None
                row_dict: Dict[str, Any] = {}
                for i, h in enumerate(mapped_headers):
                    row_dict[h] = r[i] if i < len(r) else None
                data_rows.append(row_dict)

            # --- extract metadata  ---
            meta_end_idx = 0
            metadata_values: Dict[str, Any] = {}
            for meta_cfg in table_cfg.get("meta_data", []) or []:
                print("Searching for meta boundary", meta_cfg)
                if meta_cfg.get("source",{}).get("start_boundary"):
                    try:
                        start_idx, end_idx = self._get_area_idx(rows, meta_cfg["source"],table_name)
                    except Exception as e:
                        print("Error finding meta boundary:", e)
                        continue
                    print("Meta data index:", start_idx, end_idx)
                    for field in meta_cfg.get("fields", []):
                        val = self._extract_meta_value(rows, meta_cfg, field, start_idx, end_idx+1)
                        metadata_values[field["column_name"]] = val
                elif meta_cfg.get("source",{}).get("file_path"):
                    for field in meta_cfg.get("fields", []):
                        val = self._extract_meta_value([[self.file_path]],field, meta_cfg, 0, 1)
                        metadata_values[field["column_name"]] = val
                meta_end_idx = max(meta_end_idx,end_idx)

                prev_end = max(meta_end_idx,end_idx)

            # attach metadata (values repeated across all rows in the segment)
            for row in data_rows:
                row.update(metadata_values)
            table_data[table_name] = data_rows
        
        return table_data

    def extract_all_tables(self) -> Dict[str, List[Dict[str, Any]]]:
        all_headers = self.get_all_table_headers()
        extracted_tables = self.extract_tables()

        #TODO: Add a config option to enable/disable merging
        # Merge tables with identical headers
        from collections import defaultdict
        like_tables = defaultdict(list)
        for name,header in all_headers.items():
            tuple_header = tuple(header)
            like_tables[tuple_header].append(name)

        tables_merged: Dict[str, List[Dict[str, Any]]] = {}
        for header,table_name in like_tables.items():
            if len(table_name) == 1:
                tables_merged[table_name[0]] = extracted_tables.get(table_name[0], [])
            else:
                merged_rows = []
                for tn in table_name:
                    merged_rows.extend(extracted_tables.get(tn, []))
                tables_merged["_".join(table_name)] = merged_rows

        """Extract all tables from the file and return them as a dictionary."""

        return tables_merged
