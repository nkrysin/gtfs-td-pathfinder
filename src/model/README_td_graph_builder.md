# README – td_graph_builder.py
This module is used **exclusively for generating the `TDGraph`**.  
It forms the foundation for all time-dependent computations in the project.  

## Purpose of the Module
- Builds a **time-dependent graph (TDGraph)** based on GTFS data (`stops`, `stop_times`, `calendar`, `calendar_dates`).
- Links stops according to their order in each trip (`trip_id`) and creates directed edges *(u → v)* with departure and arrival times.
- Saves the result as a compact Pickle object in the cache.

## Important Notes
- This module **should not import heavy libraries** such as `QGIS`, `geopandas`, etc.
- The result is **cached** under `OUTPUT_DIR/td_graph_YYYYMMDD.pkl`
- The function `build_td_graph_for_date(date_like)` creates the graph for a specific date.
- The graph can then be saved with `save_td_graph()` or reloaded with `load_td_graph_if_exists()`.


## Structure of the TDGraph Object
A `TDGraph` consists of the following fields:

| Field | Type | Description |
|-------|------|-------------|
| `stop_id_to_idx` | `Dict[str, int]` | Mapping of `stop_id` (String) → numeric index |
| `idx_to_stop_id` | `List[str]` | Reverse mapping: index → `stop_id` |
| `rides` | `Dict[int, Dict[int, Dict[str, np.ndarray]]]` | Main structure: for each `(from_idx → to_idx)`, sorted arrays with departure and arrival times as well as associated `trip_id` and `route_id` fields are stored |

---

##  Example Graph
```python
TDGraph(
    stop_id_to_idx={
        "A": 0,
        "B": 1,
        "C": 2,
        "D": 3,
    },
    idx_to_stop_id=["A", "B", "C", "D"],

    rides={
        # From A you can travel to B and D
        0: {
            # A -> B: two trips
            1: {
                "dep_s":  np.array([36000, 37200], dtype=np.int64),   # 10:00:00, 10:20:00
                "arr_s":  np.array([36600, 37800], dtype=np.int64),   # 10:10:00, 10:30:00
                "trip_id": np.array(["t_AB_1", "t_AB_2"], dtype=object),
                "route_id": np.array(["R1", "R1"], dtype=object),
            },
            # A -> D: one trip
            3: {
                "dep_s":  np.array([36120], dtype=np.int64),          # 10:02:00
                "arr_s":  np.array([36600], dtype=np.int64),          # 10:10:00
                "trip_id": np.array(["t_AD_1"], dtype=object),
                "route_id": np.array(["R2"], dtype=object),
            },
        },

        # From B you can travel to C
        1: {
            2: {
                "dep_s":  np.array([37200, 37500], dtype=np.int64),   # 10:20:00, 10:25:00
                "arr_s":  np.array([37800, 38100], dtype=np.int64),   # 10:30:00, 10:35:00
                "trip_id": np.array(["t_BC_1", "t_BC_2"], dtype=object),
                "route_id": np.array(["R1", "R3"], dtype=object),
            }
        },

        # From D you can travel to C
        3: {
            2: {
                "dep_s":  np.array([36600, 37200], dtype=np.int64),   # 10:10:00, 10:20:00
                "arr_s":  np.array([37200, 37800], dtype=np.int64),   # 10:20:00, 10:30:00
                "trip_id": np.array(["t_DC_1", "t_DC_2"], dtype=object),
                "route_id": np.array(["R2", "R2"], dtype=object),
            }
        },

        # From C (2) there are currently no departures
        # 2: {}   # normally the key is simply missing if there are no departures
    }
)
```
##  Sequence Diagram
```mermaid
  sequenceDiagram
    participant C as User/Caller
    participant B as build_td_graph_for_date
    participant L as read_table (Loader)
    participant GAS as get_active_services
    participant PD as Pandas (st / edges DF)
    participant PG as pack_group
    participant R as rides (Dict)
    participant TDG as TDGraph (Class)

    C->>B: build_td_graph_for_date(date_like)
    activate B

    note left of B: 1. Load GTFS data (Extract)
    B->>L: read_table("stops")
    B->>L: read_table("stop_times")
    B->>L: read_table("calendar")
    B->>L: read_table("calendar_dates")
    B-->>PD: Data loaded into 'st' (stop_times) DataFrame

    note left of B: 2. Filter by date
    B->>GAS: get_active_services(cal, cal_dates, date_like)
    GAS-->>B: active_services (Set)
    B->>PD: Filter 'st' by active_services

    note left of B: 3. Create edges (u->v) (Transform)
    B->>PD: 3a. Convert times (hhmmss_to_seconds)
    B->>PD: 3b. Sort (trip_id, stop_sequence)
    
    note right of PD: The 'shift' trick
    B->>PD: 3c. groupby("trip_id").shift(-1) (for next_stop_id, arr_uv)
    B->>PD: 3d. dropna() -> 'edges' DataFrame

    note left of B: 4. Create index mapping
    B->>B: Create stop_id_to_idx (Dict)
    B->>B: Create idx_to_stop_id (List)

    B->>PD: 4a. Map 'stop_id' -> 'from_idx'
    B->>PD: 4b. Map 'next_stop_id' -> 'to_idx'
    B->>PD: 4c. dropna() (for invalid indices)
    
    note right of PD: IMPORTANT: Sort before aggregation
    B->>PD: 5. sort_values(from_idx, to_idx, dep_s)

    B->>R: Initialize rides = {}
    
    note left of B: 6. Build 'rides' structure (Load)
    B->>PD: groupby(["from_idx", "to_idx"])
    
    loop For each (u, v) group 'g'
        B->>PG: pack_group(g)
        activate PG
        note right of PG: Converts columns to numpy arrays
        PG-->>B: pack_data (Dict[str, np.ndarray])
        deactivate PG
        
        B->>R: rides.setdefault(u, {})[v] = pack_data
    end

    B->>TDG: Create TDGraph instance(...)
    
    B-->>C: return TDGraph instance
    deactivate B
```