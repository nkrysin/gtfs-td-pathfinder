# src/model
This directory contains models and helper classes for EMILIA.

## Modules
- **td_graph_builder.py** – builds time-dependent graphs from GTFS data.  
  => See detailed description in [README_td_graph_builder.md](./README_td_graph_builder.md)
- **timeutil.py** – time conversions (hh:mm:ss ↔ seconds, date ↔ int)
- **service_filter.py** – filters active `service_id` for a specific date
- **loader.py** – loads GTFS Parquet files and adds derived fields
