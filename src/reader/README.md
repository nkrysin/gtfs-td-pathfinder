# loader.py
This module is the central interface for efficient processing and provision of GTFS data. The primary goal is to dramatically improve performance during data analysis by performing the time-consuming steps (reading TXT, type conversion, data enrichment) only once and saving the results as a fast Parquet cache.

## 1. How it Works and Efficiency
The core logic of the loader is based on a "cache-first" approach:
1. **Cache Check:** When a table is requested (`read_table`), it first checks whether an up-to-date `.parquet` file exists.
2. **Small Tables:** For small files (`routes`, `trips`, etc.), if the cache is missing, the entire TXT file is loaded once and immediately saved as Parquet.
3. **Large Tables** (`stop_times`): To avoid out-of-memory issues (RAM bottlenecks), the largest file (`stop_times.txt`) is processed in a chunking approach (piece by piece). The metadata (`route_id`, `service_id`) from trips is merged directly into each data chunk and the result is streamed into the final Parquet file.
## 2. loader.py Structure

### Class Diagram
```mermaid
classDiagram
    direction LR

    %% Definition of functions (methods) as classes in Mermaid
    class load_all
    class read_table
    class _materialize_stop_times_parquet
    class _read_small_table
    class _validate_required_columns
    
    %% Relationship arrows (dependencies/calls)
    
    %% load_all (entry point)
    load_all --> read_table : calls

    %% read_table (central dispatch function)
    read_table --> _materialize_stop_times_parquet : for "stop_times"
    read_table --> _read_small_table : for small tables
    read_table --> _validate_required_columns : checks cache/reload
    
    %% _materialize_stop_times_parquet (complex case)
    _materialize_stop_times_parquet --> _read_small_table : calls for "trips"
    _materialize_stop_times_parquet --> _validate_required_columns : checks chunk 1
    
    %% _read_small_table (helper function)
    _read_small_table --> _validate_required_columns : checks (usecols=None)
```

### Sequence Diagram – General Case
```mermaid
sequenceDiagram
    participant L as load_all
    participant RT as read_table
    participant RST as _read_small_table
    participant M as _materialize_stop_times_parquet
    participant PQ as FILE_PARQUET
    participant TXT as FILE_TXT
    participant VC as _validate_required_columns

    %% Loop for loading small tables
    loop For each small table N (stops, trips, ...)
        L->>RT: read_table(N)
        RT->>PQ: Check cache

        alt Cache exists
            RT->>PQ: read_parquet(cache)
            RT->>VC: _validate_required_columns(DF)
        else Cache missing
            RT->>RST: _read_small_table(N)
            RST->>TXT: Read TXT file
            RST->>VC: _validate_required_columns(DF)
            RST-->>RT: DataFrame
            RT->>PQ: Write cache (DF.to_parquet)
        end
        RT-->>L: DataFrame N
    end

    %% Load main table stop_times
    L->>RT: read_table("stop_times")
    RT->>PQ: Check cache

    alt Cache missing
        RT->>M: _materialize_stop_times_parquet()
        note right of M: (Performs chunking, merge, write)
        M-->>RT: Path to cache
        RT->>PQ: Read newly created cache
    end

    RT->>VC: _validate_required_columns(DF)
    RT-->>L: DataFrame stop_times

    %% Completion
    L-->>L: Return complete data dictionary
```

### Sequence Diagram – Case "stop_times does not exist"
```mermaid
sequenceDiagram
    participant L as load_all
    participant RT as read_table
    participant M as _materialize_stop_times_parquet
    participant RST as _read_small_table
    participant STTXT as stop_times.txt
    participant TRTXT as trips.txt
    participant VC as _validate_required_columns
    participant PW as ParquetWriter
    participant PQ as stop_times.parquet

    L->>RT: read_table("stop_times")

    alt stop_times.parquet does not exist
        RT->>M: _materialize_stop_times_parquet()

        %% Load metadata
        M->>RST: _read_small_table("trips", usecols=...)
        RST->>TRTXT: read trips.txt
        RST-->>M: DataFrame trips
        note over M: Creates trip_map

        %% Chunking and writing process
        M->>STTXT: read stop_times.txt (chunk 1)
        M->>VC: _validate_required_columns(chunk 1)
        M->>PW: ParquetWriter (new)

        loop For each chunk N
            M->>M: Merge with trip_map
            M->>PW: write_table(Arrow Table)
        end

        M->>PW: close()
        M-->>RT: path to cache (pq_path)
        
        %% Read newly created cache
        RT->>PQ: pd.read_parquet(pq_path)
        RT->>VC: _validate_required_columns (check cache)
    end
    
    RT-->>L: DataFrame stop_times
```