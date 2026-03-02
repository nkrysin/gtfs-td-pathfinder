# README – path.py

This module provides shared utilities for **path reconstruction** in TD-Dijkstra algorithms (Forward and Backward).

## Purpose of the Module
- Defines `PathStep` as a unified data structure for path steps
- Implements `reconstruct_path_forward()` for the forward algorithm
- Implements `reconstruct_path_backward()` for the backward algorithm
- Avoids code duplication between the forward and backward algorithms

## Main Components

### `PathStep`
Represents a single step on an optimal path.

```python
@dataclass
class PathStep:
    from_stop_id: str              # Starting stop of the step
    to_stop_id: str                # Target stop of the step
    kind: str                      # "ride" or "transfer"
    dep_time_s: Optional[int]      # Departure time (seconds, for rides)
    arr_time_s: Optional[int]      # Arrival time (seconds)
    trip_id: Optional[str]         # GTFS trip_id (for rides)
    route_id: Optional[str]        # GTFS route_id (for rides)
    dt_s: Optional[int]            # Duration in seconds (for transfers)
```

**Two types of steps:**

1. **Ride**: A journey by a transit vehicle
   - Has `dep_time_s`, `arr_time_s`, `trip_id`, `route_id`
   - Example: Trip from "Hauptbahnhof" to "Flughafen" at 08:00 → 08:45

2. **Transfer**: A walking transfer between two stops
   - Has `dt_s` (duration), `arr_time_s`
   - Example: Walk from "Station_A" to "Station_B" (5 minutes)

### `reconstruct_path_forward()`
Reconstructs the path for the **forward algorithm** (Forward TD-Dijkstra).

```python
def reconstruct_path_forward(
    target_idx: int,              # Target stop (index)
    source_idx: int,              # Source stop (index)
    parents: List[...],           # Parent array from the algorithm
    arrivals_s: np.ndarray,       # Arrival times array
    graph: TDGraph,               # Graph for index-to-stop_id conversion
) -> List[PathStep]:
    # Returns path from source to target
```

**How it works:**
1. Checks whether the target is reachable (`arrivals_s[target_idx] < INF`)
2. Traverses `parents` **backwards** from target to source
3. Creates `PathStep` for each step (ride or transfer)
4. Reverses the list to get the source → target direction

**Parents structure for Forward:**
- `parents[v] = (u, kind, meta)` means: "From u to v via kind"
- To reconstruct the path, we go from v to u, then from u to its parent, etc.

### `reconstruct_path_backward()`
Reconstructs the path for the **backward algorithm** (Backward TD-Dijkstra).

```python
def reconstruct_path_backward(
    source_idx: int,              # Source stop (index)
    target_idx: int,              # Target stop (index)
    parents: List[...],           # Parent array from the backward algorithm
    departures_s: np.ndarray,     # Departure times array
    graph: TDGraph,               # Graph for index-to-stop_id conversion
) -> List[PathStep]:
    # Returns path from source to target
```

**How it works:**
1. Checks whether the source is reachable (`departures_s[source_idx] > -INF`)
2. Builds a **children index**: for each node u, where can one go from u?
3. Traverses the path **forward** from source to target
4. Creates `PathStep` for each step

**Parents structure for Backward:**
- `parents[u] = (v, kind, meta)` means: "From u one can go to v"
- To reconstruct the path, we must first build a children index
- Then traverse from source, following the children to the target

**Why the difference?**
- Forward algorithm stores "where did I come from" → traverse backwards
- Backward algorithm stores "where am I going" → traverse forwards
- Both ultimately deliver a path from source → target

## Differences: Forward vs. Backward Reconstruction

| Aspect | Forward | Backward |
|--------|---------|----------|
| **Parents meaning** | `parents[v] = (u, ...)`: from u to v | `parents[u] = (v, ...)`: from u to v |
| **Traversal direction** | Backwards (target → source) | Forwards (source → target) |
| **Additional step** | None | Build children index |
| **Reverse list?** | Yes (reversed) | No |
| **Reachability check** | `arrivals_s[target] < INF` | `departures_s[source] > -INF` |
| **Time computation** | Uses arrivals_s | Uses departures_s |

## Usage Examples

### Forward Algorithm with Path Reconstruction

```python
from src.algo.td_dijkstra import td_dijkstra_forward
from src.model.td_graph_builder import build_td_graph_for_date
from src.model.timeutil import seconds_to_hhmmss

# Create graph
graph = build_td_graph_for_date("2025-01-15")

# Run forward search
result = td_dijkstra_forward(
    graph=graph,
    source_stop_id="Hauptbahnhof",
    t0_s=8*3600,  # 08:00
    date_like="2025-01-15",
)

# Reconstruct path to a specific stop
target_stop = "Flughafen"
path = result.path_to(target_stop)

# Print path
print(f"Route from Hauptbahnhof to {target_stop}:")
for i, step in enumerate(path, 1):
    if step.kind == "ride":
        print(f"{i}. RIDE: {step.from_stop_id} → {step.to_stop_id}")
        print(f"   Dep: {seconds_to_hhmmss(step.dep_time_s)}")
        print(f"   Arr: {seconds_to_hhmmss(step.arr_time_s)}")
        print(f"   Trip: {step.trip_id}")
    elif step.kind == "transfer":
        print(f"{i}. TRANSFER: {step.from_stop_id} → {step.to_stop_id}")
        print(f"   Duration: {step.dt_s // 60} min")
```

**Example output:**
```
Route from Hauptbahnhof to Flughafen:
1. RIDE: Hauptbahnhof → Stadt_Zentrum
   Dep: 08:05:00
   Arr: 08:20:00
   Trip: trip_123
2. TRANSFER: Stadt_Zentrum → Stadt_Zentrum_Nord
   Duration: 3 min
3. RIDE: Stadt_Zentrum_Nord → Flughafen
   Dep: 08:30:00
   Arr: 08:50:00
   Trip: trip_456
```

### Backward Algorithm with Path Reconstruction

```python
from src.algo.td_dijkstra_back import td_dijkstra_backward
from src.model.td_graph_builder import build_td_graph_for_date
from src.model.timeutil import seconds_to_hhmmss

# Create graph
graph = build_td_graph_for_date("2025-01-15")

# Run backward search
result = td_dijkstra_backward(
    graph=graph,
    target_stop_id="Flughafen",
    target_time_s=18*3600,  # 18:00
    date_like="2025-01-15",
)

# Reconstruct path from a specific source stop
source_stop = "Hauptbahnhof"
path = result.path_to(source_stop)

# Print path (identical format to forward)
print(f"Route from {source_stop} to Flughafen (arriving by 18:00):")
for i, step in enumerate(path, 1):
    if step.kind == "ride":
        print(f"{i}. RIDE: {step.from_stop_id} → {step.to_stop_id}")
        print(f"   Dep: {seconds_to_hhmmss(step.dep_time_s)}")
        print(f"   Arr: {seconds_to_hhmmss(step.arr_time_s)}")
        print(f"   Trip: {step.trip_id}")
    elif step.kind == "transfer":
        print(f"{i}. TRANSFER: {step.from_stop_id} → {step.to_stop_id}")
        print(f"   Duration: {step.dt_s // 60} min")

# Show latest departure time
source_idx = graph.stop_id_to_idx[source_stop]
latest_dep = result.departures_s[source_idx]
print(f"\nLatest departure from {source_stop}: {seconds_to_hhmmss(latest_dep)}")
```

**Important:** Both algorithms return a path in the same format (source → target), even though the internal reconstruction works differently.

## Implementation Details

### Forward Path Reconstruction (Step by Step)

```python
# Given:
# - target_idx = 5 (Flughafen)
# - source_idx = 0 (Hauptbahnhof)
# - parents = [None, (0, "ride", {...}), (1, "transfer", {...}), ...]

# Step 1: Start at target
current_idx = 5  # Flughafen

# Step 2: Traverse backwards
path_reversed = []
while current_idx != source_idx:
    u_idx, kind, meta = parents[current_idx]
    # parents[5] = (3, "ride", {...}) → came from station 3 via ride
    # parents[3] = (1, "transfer", {...}) → came from station 1 via transfer
    # parents[1] = (0, "ride", {...}) → came from station 0 via ride

    step = PathStep(...)
    path_reversed.append(step)
    current_idx = u_idx

# Step 3: Reverse the list
path = list(reversed(path_reversed))
# Result: [Step(0→1, ride), Step(1→3, transfer), Step(3→5, ride)]
```

### Backward Path Reconstruction (Step by Step)

```python
# Given:
# - source_idx = 0 (Hauptbahnhof)
# - target_idx = 5 (Flughafen)
# - parents = [
#     (1, "ride", {...}),      # from 0 one can go to 1
#     (3, "transfer", {...}),  # from 1 one can go to 3
#     None,
#     (5, "ride", {...}),      # from 3 one can go to 5
#     None,
#     None,
#   ]

# Step 1: Build children index
children = {
    0: [(1, "ride", {...})],
    1: [(3, "transfer", {...})],
    3: [(5, "ride", {...})],
}

# Step 2: Traverse forward from source to target
current_idx = 0
path = []
while current_idx != target_idx:
    next_idx, kind, meta = children[current_idx][0]
    step = PathStep(...)
    path.append(step)
    current_idx = next_idx

# Result: [Step(0→1, ride), Step(1→3, transfer), Step(3→5, ride)]
# (same as forward, but directly in the correct order)
```

### Handling Edge Cases

**Case 1: Target not reachable (Forward)**
```python
if arrivals_s[target_idx] >= INF:
    return []  # Empty list
```

**Case 2: Source not reachable (Backward)**
```python
if departures_s[source_idx] <= -INF:
    return []  # Empty list
```

**Case 3: Source = Target**
```python
# Both algorithms return []
# (no path needed, already at the destination)
```

**Case 4: Parent chain interrupted**
```python
if parent_info is None:
    return []  # Inconsistent state, should not happen
```

## Integration with main.py

`main.py` uses the path reconstruction automatically:

```python
# main.py (MODE = "BACKWARD")
result = td_dijkstra_backward(...)

for _, row in result.df.head(PRINT_LIMIT).iterrows():
    source_stop_id = row["stop_id"]
    path = result.path_to(source_stop_id)  # Uses reconstruct_path_backward

    _print_path(path)  # Uniform output for both forward and backward
```

The `_print_path()` function works identically with both algorithms, since both return a `List[PathStep]`.

## Testing Path Reconstruction

Tests for both functions are located in:
- `tests/test_td_dijkstra_path.py` (Forward)
- `tests/test_td_dijkstra_back_path.py` (Backward)

**Tested scenarios:**
- Simple paths (rides only)
- Paths with transfers
- Paths with multiple transfers
- Determinism (same input → same path)
- Unreachable targets
- Alternative paths with equal costs

## Summary

**PathStep** is the common data structure for both algorithms.

**reconstruct_path_forward():**
- Uses `arrivals_s` and traverses parents backwards
- Reverses the list at the end

**reconstruct_path_backward():**
- Uses `departures_s` and builds a children index
- Traverses forward from source to target

**Both return:** A `List[PathStep]` from source → target in the same format.

**Advantage of separation:** No code duplication, unified tests, clear separation of responsibilities.