# README – td_dijkstra_back.py

This module implements the **time-dependent backward Dijkstra algorithm (TD-Dijkstra Backward)** to compute the latest departure times in a GTFS-based graph (`TDGraph`).

## Purpose of the Module
- Computes **latest departure times** from all reachable stops to a target stop.
- Answers the question: "When do I need to **depart at the latest** to arrive on time?"
- Supports **path reconstruction** via stored predecessor information (`parents`).
- Uses data from the `TDGraph`, which is generated with `td_graph_builder.py`.

## Use Case

**Question:** "I need to be at the airport at 18:00. From which stops can I still depart, and when at the latest?"

**Answer:** The backward algorithm returns the latest departure time for each stop.

**Example:**
- From `Stadt_A` depart at the latest at `17:00` → 60 minutes travel time
- From `Stadt_B` depart at the latest at `17:40` → 20 minutes travel time

## Main Components

### `TDBackwardResult`
Contains the overall result of the backward algorithm:
- `departures_s`: Latest departure times per stop (index-based)
- `parents`: Predecessor information for path reconstruction (see `README_path.md`)
- `graph`: Reference to the underlying `TDGraph`
- `target_idx`: Index of the target stop
- `target_time_s`: Target arrival time
- `path_to(stop_id_or_idx)`: Reconstructs the optimal route (see `README_path.md`)

### `_build_reverse_graph()`
Creates reversed graph structures for the backward search:
- **Reverse Rides**: For each trip `u → v`, a reverse edge `v ← u` is created
  - Sorted by **arrival time** (arr_s) instead of departure time
  - Enables binary search for the last trip that arrives on time
- **Reverse Transfers**: For each transfer `u → v`, `v ← u` is created
  - Same transfer time, but reversed direction

### `_relax_reverse_ride_edges()`
Performs relaxation of **reversed ride edges**:
- **Stay-on-board**: If the next step (forward) uses trip T and T departs from u, this trip is preferred **without slack**
- **Transfer**: Computes `latest_arrival = current_time_s - transfer_slack_s` and uses binary search (`bisect_right`) to find the latest trip arriving ≤ `latest_arrival`
- **Last arrival**: At the last arrival at the target **no slack** is applied
- Updates `best_depart[u]` when a later departure is found
- Stores predecessor information for later path reconstruction

### `_relax_reverse_transfer_edges()`
Performs relaxation of reversed transfer edges:
- Iterates over all possible transfers backwards using `reverse_transfers`
- The departure time $depart\_u$ is computed as $current\_time\_s - min\_transfer\_time\_s$
- Updates `best_depart` when a later departure is found and stores the predecessor as `kind="transfer"`

### `td_dijkstra_backward()`
Executes the full backward algorithm:
1. Initializes the target time (`target_time_s`) and all departure times (`-INF` for unreachable)
2. Processes nodes in descending order of departure time (Max-Heap via negative values)
3. Calls `_relax_reverse_ride_edges()` and `_relax_reverse_transfer_edges()` for each node
4. Returns a `TDBackwardResult` object and optionally saves a Parquet table with reachability information

## Sequence Diagram
### TD-Dijkstra Backward Algorithm (td_dijkstra_backward)
This diagram shows the main flow of the `td_dijkstra_backward` function, how it traverses the graph backwards,
relaxes edges, and creates the result.
```mermaid
sequenceDiagram
    participant C as User/Caller
    participant TD as td_dijkstra_backward
    participant G as TDGraph
    participant BRG as _build_reverse_graph
    participant PQ as PriorityQueue (heapq, Max-Heap)
    participant BD as best_depart (ndarray)
    participant P as parents (List)
    participant R_RELAX as _relax_reverse_ride_edges
    participant T_RELAX as _relax_reverse_transfer_edges
    participant PD as Pandas
    participant FS as Filesystem (OUTPUT_DIR)
    participant TR as TDBackwardResult

    C->>TD: td_dijkstra_backward(graph, target, target_time, ...)
    activate TD

    TD->>BRG: _build_reverse_graph(graph)
    activate BRG
    BRG->>G: Read graph.rides
    BRG->>BRG: Create reverse_rides (sorted by arr_s)
    BRG->>G: Read graph.transfers
    BRG->>BRG: Create reverse_transfers
    BRG-->>TD: (reverse_rides, reverse_transfers)
    deactivate BRG

    TD->>BD: Initialization (-INF, target_time_s at target)
    TD->>P: Initialization (None)
    TD->>PQ: heapq.heappush((-target_time_s, target_idx))

    loop While PriorityQueue not empty
        TD->>PQ: (neg_time, u_idx) = heapq.heappop()
        TD->>TD: cur_time_s = -neg_time
        opt Check for stale entry
            TD->>BD: Read best_depart[u_idx]
            note right of TD: if cur_time_s != best_depart[u_idx]: continue
        end

        note over TD: Relaxation of reversed ride arcs
        TD->>BRG: reverse_rides_of_u = reverse_rides.get(u_idx)
        TD->>R_RELAX: _relax_reverse_ride_edges(u_idx, cur_time_s, reverse_rides_of_u, ...)

        note over TD: Relaxation of reversed transfer arcs
        TD->>BRG: reverse_transfers_of_u = reverse_transfers.get(u_idx)
        TD->>T_RELAX: _relax_reverse_transfer_edges(u_idx, cur_time_s, reverse_transfers_of_u, ...)

        alt Relaxation Logic (generic)
            activate R_RELAX
            R_RELAX->>BD: Check/Update best_depart[v]
            R_RELAX->>PQ: heapq.heappush((-cand, v_idx))
            R_RELAX->>P: parents[v_idx] = (u_idx, "ride", meta)
            deactivate R_RELAX

            activate T_RELAX
            T_RELAX->>BD: Check/Update best_depart[v]
            T_RELAX->>PQ: heapq.heappush((-cand, v_idx))
            T_RELAX->>P: parents[v_idx] = (u_idx, "transfer", meta)
            deactivate T_RELAX
        end

    end

    TD->>BD: reachable_mask = (best_depart > -INF)
    TD->>TD: reached_count = sum(reachable_mask)

    TD->>G: stop_ids = graph.idx_to_stop_id
    TD->>PD: df = DataFrame(stop_id[mask], latest_departure_s[mask])
    TD->>PD: df['remaining_time_s'] = target_time_s - df['latest_departure_s']

    opt if save_output
        TD->>TD: Generate filename (_sanitize_for_path, yyyymmdd_to_int, ...)
        TD->>FS: df.to_parquet(path)
        note right of TD: output_path = str(path)
    end

    TD->>TR: TDBackwardResult(departures_s, parents, graph, df, reached_count, ...)
    TD-->>C: return TDBackwardResult
    deactivate TD

```

### Path Reconstruction (TDBackwardResult.path_to)
The path reconstruction for the backward algorithm is documented in `README_path.md`.
See `README_path.md` for details on `reconstruct_path_backward()`.
