# GTFS Time-Dependent Pathfinder

A Python tool for computing **shortest paths on public transit networks** using GTFS data. The core of the project is **Time-Dependent Dijkstra** — an algorithm that respects real timetables: departures, arrivals, transfers, and overnight trips (>24:00:00).

## What This Project Does

Given a set of standard [GTFS](https://gtfs.org/) files, the tool:

1. **Loads and caches** GTFS data efficiently (TXT → Parquet with type optimization).
2. **Builds a time-dependent graph** where edges carry full timetable arrays (all departures/arrivals per stop pair).
3. **Computes reachability** via two Dijkstra variants:
   - **Forward** — earliest arrival at every stop from a given source and departure time.
   - **Backward** — latest possible departure from every stop to arrive at a target by a given time.
4. **Reconstructs optimal paths** step by step (rides + walking transfers).
5. **Calculates walking transfers** between nearby stops using Euclidean distance or real walking routes (GraphHopper / OSM API).

---

## Project Structure

```
gtfs-td-pathfinder/
│
├── main.py                  # Main entry point for real GTFS feeds
├── main_sample.py           # Entry point using the bundled toy dataset (gtfs_sample/)
├── environment.yml          # Conda environment definition
├── requirements.txt         # pip dependencies
│
├── gtfs_sample/             # Small hand-crafted GTFS feed (7 stops, 2 trips)
│   ├── stops.txt, trips.txt, stop_times.txt, ...
│   └── README_gtfs_sample.md
│
├── src/
│   ├── config.py            # All paths, constants, GTFS schemas, transfer settings
│   │
│   ├── reader/
│   │   └── loader.py        # Cache-first GTFS loader (TXT → Parquet, chunked for stop_times)
│   │
│   ├── model/
│   │   ├── td_graph_builder.py   # Builds TDGraph from GTFS (rides + transfers)
│   │   ├── service_filter.py     # Determines active service_ids for a date
│   │   └── timeutil.py           # HH:MM:SS ↔ seconds, date utilities
│   │
│   ├── algo/
│   │   ├── td_dijkstra.py        # Forward TD-Dijkstra (earliest arrival)
│   │   ├── td_dijkstra_back.py   # Backward TD-Dijkstra (latest departure)
│   │   └── path.py               # Path reconstruction (PathStep dataclass)
│   │
│   └── transfers/
│       ├── transfers.py     # Pairwise transfer calculation with caching
│       ├── direct_dist.py   # Euclidean distance (EPSG:3035)
│       └── api_dist.py      # GraphHopper / OSM walking routes
│
└── tests/
    ├── conftest.py                         # Pytest fixtures, auto-cleanup of test outputs
    ├── test_timeutil.py                    # Unit tests for time/date utilities
    ├── test_service_filter.py              # Unit tests for service filtering logic
    ├── test_service_filter_integration.py  # Integration test with real Parquet data
    ├── test_td_dijkstra_simple.py          # Basic forward Dijkstra tests (reachability, transfers)
    ├── test_td_dijkstra_path.py            # Forward path reconstruction tests
    ├── test_td_dijkstra_back_simple.py     # Basic backward Dijkstra tests
    └── test_td_dijkstra_back_path.py       # Backward path reconstruction tests
```

---

## `main.py` vs `main_sample.py`

| | `main.py` | `main_sample.py` |
|---|---|---|
| **Purpose** | Run on a **real GTFS feed** (e.g. DELFI) | Run on the **bundled toy dataset** (`gtfs_sample/`) |
| **Data source** | `gtfs_data/` (you provide) | `gtfs_sample/` (included in repo) |
| **Use case** | Production analysis | Quick demo, development, debugging |

Both scripts share the same workflow:
1. Load GTFS data (with Parquet caching).
2. Build the time-dependent graph for a configured date.
3. Run forward or backward TD-Dijkstra (configurable via `MODE`).
4. Print the discovered paths in a human-readable format.

> **Tip:** To switch `main_sample.py` to use the sample dataset, make sure `GTFS_DIR` in `src/config.py` points to `gtfs_sample` instead of `gtfs_data`.

---

## Tests

The `tests/` directory contains both **unit tests** and **integration tests**, structured by module:

- **`test_timeutil.py`** — verifies time parsing (`HH:MM:SS` ↔ seconds) including GTFS edge cases like `26:00:00`.
- **`test_service_filter.py`** — tests calendar logic: base services, exceptions (add/remove), conflict resolution.
- **`test_td_dijkstra_simple.py`** — tests forward Dijkstra reachability: basic graph, max travel time, transfers, transfer chaining prevention, initial transfer toggle, ride vs. transfer comparison.
- **`test_td_dijkstra_path.py`** — tests forward path reconstruction including determinism and multi-transfer paths.
- **`test_td_dijkstra_back_simple.py`** — tests backward Dijkstra: reverse graph construction, unreachable stops, transfer slack.
- **`test_td_dijkstra_back_path.py`** — tests backward path reconstruction including determinism and multi-transfer paths.
- **`test_service_filter_integration.py`** — runs against real cached Parquet data (skips if not available).

All Dijkstra tests use a synthetic date (`1800-01-01`) so test artifacts don't collide with real outputs. The `conftest.py` fixture auto-cleans these files after each test session.

Run all tests:
```bash
pytest tests/ -v
```

---

## Getting Started

### 1. Create the Conda environment

```bash
conda env create -f environment.yml
conda activate gtfs-td-pathfinder
```

### 2. Add your GTFS data

Place your GTFS `.txt` files into:
```
gtfs_data/
```
Or use the included sample dataset by pointing `GTFS_DIR` in `src/config.py` to `gtfs_sample`.

### 3. Run

```bash
# With real data
python main.py

# With sample data (after updating config)
python main_sample.py
```

### 4. Configuration

Edit the constants at the top of `main.py` / `main_sample.py`:

| Parameter | Description |
|---|---|
| `MODE` | `"FORWARD"` or `"BACKWARD"` |
| `DATE_STR` | Service date (`YYYY-MM-DD`) |
| `MAX_TRAVEL_TIME` | Max travel time in seconds (or `None`) |
| `TRANSFER_SLACK` | Buffer time for transfers (seconds) |
| `FORWARD_START_STOP_ID` | Source stop for forward search |
| `BACKWARD_TARGET_STOP_ID` | Target stop for backward search |

---

## Key Concepts

### Time-Dependent Graph (TDGraph)

Unlike a static graph, each edge stores **arrays of departures and arrivals** — all trips on that connection for the given date. The Dijkstra algorithm uses binary search to find the first feasible departure at each step.

### Stay-on-Board vs. Transfer

When relaxing ride edges, the algorithm first checks if the passenger can **stay on the same trip** (no slack needed). If not, it finds the next departure with the configured transfer slack applied.

### Transfer Chain Prevention

Walking transfers are only allowed **after a ride**, never in chains (walk → walk). This avoids unrealistic paths.

### Backward Search

The backward variant finds the **latest departure** from every stop to reach a target on time. It works on a reversed graph and uses a max-heap (via negated priorities) to process stops by latest departure first.

---

## Sequence Diagram — Data Loading & Validation

```mermaid
sequenceDiagram
    participant P as __main__ (_load)
    participant L as loader.load_all
    participant Data as Data Dictionary
    
    note over P: Starts the loading process
    P->>P: print("[INFO] Loading GTFS...")
    
    P->>L: load_all()
    
    note over L: Internally: checks cache, calls read_table(N)
    L-->>P: data: Dict[name, DataFrame]

    note over P: Output of loading results
    P->>P: print("Loading results:")
    loop For each table in data dict
        P->>P: print(f"- {name}: {len(df)} rows")
    end
    
    P->>Data: Fetch required tables (stops, routes, trips, stop_times)
    
    alt Checking relationships (if all tables loaded)
        
        P->>P: Compute missing_trips (stop_times.trip_id - trips.trip_id)
        alt missing_trips exist
            P->>P: print("[WARN] Missing trip_id in trips")
        end
        
        P->>P: Compute missing_routes (trips.route_id - routes.route_id)
        alt missing_routes exist
            P->>P: print("[WARN] Missing route_id in routes")
        end
        
        P->>P: Compute missing_stops (stop_times.stop_id - stops.stop_id)
        alt missing_stops exist
            P->>P: print("[WARN] Missing stop_id in stops")
        end
        
    end
    
    P->>P: print("[INFO] Done.")
```