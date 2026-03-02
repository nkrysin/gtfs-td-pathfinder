
# README – td_dijkstra_forward.py

This module implements the **time-dependent Dijkstra algorithm (TD-Dijkstra)** to compute minimum arrival times in a GTFS-based graph (`TDGraph`).

## Purpose of the Module
- Computes **minimum arrival times** from a source stop to all reachable stops.  
- Supports **path reconstruction** via stored predecessor information (`parents`).
- Uses data from the `TDGraph`, which is generated with `td_graph_builder.py`.


## Main Components

### `TDResult`
Contains the overall result of the algorithm:
- `arrivals_s`: Minimum arrival times per stop (index-based)
- `parents`: Predecessor information for path reconstruction (see `README_path.md`)
- `graph`: Reference to the underlying `TDGraph`
- `path_to(stop_id_or_idx)`: Reconstructs the optimal route (see `README_path.md`)

### `_relax_ride_edges_for_node()`
Performs the relaxation of **ride arcs**:
- **Stay-on-board**: If the passenger arrived via trip T and T continues (u→v), this trip is preferred **without slack**
- **Transfer**: Uses binary search (`bisect`) to find the first departure `dep ≥ current_time + slack`
- **First boarding**: At the first boarding (from the source) **no slack** is applied
- Updates `best_arrival[v]` when an earlier arrival is found
- Stores predecessor information for later path reconstruction

### `_relax_transfer_edges_for_node()`
Performs the relaxation of transfer arcs:
- Iterates over all possible transfers from the current stop using `TDGraph.transfers`.
- The arrival time $arr\_v$ is computed as $current\_time + min\_transfer\_time\_s$.
- Updates `best_arrival` when an earlier arrival is found and stores the predecessor as `kind="transfer"`.

### `td_dijkstra_forward()`
Executes the full algorithm:
1. Initializes the start time (`t0_s`) and all arrival times (`INF` for unreachable).
2. Processes nodes in ascending order of arrival time (Priority Queue).
3. Calls `_relax_ride_edges_for_node()` for each outgoing edge.
4. Returns a `TDResult` object and optionally saves a Parquet table with reachability information.

## Sequence Diagram
### TD-Dijkstra Algorithm (td_dijkstra_forward)
This diagram shows the main flow of the ```td_dijkstra_forward``` function, how it traverses the graph,
relaxes edges, and creates the result.
```mermaid
sequenceDiagram
    participant C as User/Caller
    participant TD as td_dijkstra_forward
    participant G as TDGraph
    participant PQ as PriorityQueue (heapq)
    participant BA as best_arrival (ndarray)
    participant P as parents (List)
    participant R_RELAX as _relax_ride_edges_for_node
    participant T_RELAX as _relax_transfer_edges_for_node
    participant PD as Pandas
    participant FS as Filesystem (OUTPUT_DIR)
    participant TR as TDResult

    C->>TD: td_dijkstra_forward(graph, src, t0, ...)
    activate TD

    TD->>BA: Initialization (INF, t0_s at src)
    TD->>P: Initialization (None)
    TD->>PQ: heapq.heappush((t0_s, src_idx))

    loop While PriorityQueue not empty
        TD->>PQ: (cur_arrival, u_idx) = heapq.heappop()
        opt Check for stale entry
            TD->>BA: Read best_arrival[u_idx]
            note right of TD: if cur_arrival != best_arrival[u_idx]: continue
        end
        
        note over TD: Relaxation of ride arcs
        TD->>G: rides_of_u = graph.rides.get(u_idx)
        TD->>R_RELAX: _relax_ride_edges_for_node(u_idx, cur_arrival, rides_of_u, ...)
        
        note over TD: Relaxation of transfer arcs
        TD->>G: transfers_of_u = graph.transfers.get(u_idx)
        TD->>T_RELAX: _relax_transfer_edges_for_node(u_idx, cur_arrival, transfers_of_u, ...)
        
        alt Relaxation Logic (generic)
            activate R_RELAX
            R_RELAX->>BA: Check/Update best_arrival[v]
            R_RELAX->>PQ: heapq.heappush((cand, v_idx))
            R_RELAX->>P: parents[v_idx] = (u_idx, "ride", meta)
            deactivate R_RELAX
            
            activate T_RELAX
            T_RELAX->>BA: Check/Update best_arrival[v]
            T_RELAX->>PQ: heapq.heappush((cand, v_idx))
            T_RELAX->>P: parents[v_idx] = (u_idx, "transfer", meta)
            deactivate T_RELAX
        end
        
    end

    TD->>BA: reachable_mask = (best_arrival < INF)
    TD->>TD: reached_count = sum(reachable_mask)

    TD->>G: stop_ids = graph.idx_to_stop_id
    TD->>PD: df = DataFrame(stop_id[mask], arrival_time_s[mask])
    TD->>PD: df['travel_time_s'] = df['arrival_time_s'] - t0_s

    opt if save_output
        TD->>TD: Generate filename (_sanitize_for_path, yyyymmdd_to_int, ...)
        TD->>FS: df.to_parquet(path)
        note right of TD: output_path = str(path)
    end

    TD->>TR: TDResult(arrivals_s, parents, graph, df, reached_count, ...)
    TD-->>C: return TDResult
    deactivate TD

```

### Path Reconstruction (TDResult.path_to)
The path reconstruction for the forward algorithm is documented in `README_path.md`.
See `README_path.md` for details on `reconstruct_path_forward()` and the `PathStep` data structure.
