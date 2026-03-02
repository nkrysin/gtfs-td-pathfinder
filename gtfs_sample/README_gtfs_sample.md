# Example GTFS Graph with Seven Stops

This directory contains a **simplified, purely didactic example graph** to demonstrate the basic structure of stops, trips, and transfers within a GTFS dataset. The data shown is completely *"toy-like"* (toy example) and serves solely for illustration purposes.

## Overview

The graph includes a total of **seven stops (A–G)** and models two simple trip routes as well as an optional walking transfer between two nodes.

The two modeled trips are:

1. **Trip 1:** A → B → C → D
2. **Trip 2:** A → E → F → G

Between nodes **C** and **F** there is an additional defined **walking transfer**, enabling a connection between both lines.

## Walking Transfer between C and F

A hypothetical walking transfer is assumed between stops **C** and **F**:

* Distance: **49 meters**
* Speed: **1.4 m/s** (typical average walking speed)
* Resulting walking time: **36 seconds**

This value is represented in the graph as an edge-weighted connection.

## Edge Weights

All edge weights in the graph correspond to **time values in seconds**, representing the travel or walking time between two stops.

## Graph

```mermaid
graph LR
    A((A))
    B((B))
    C((C))
    D((D))
    E((E))
    F((F))
    G((G))

    A -- "60" --> B
    B -- "240" --> C
    C -- "180" --> D

    A -- "60" --> E
    E -- "120" --> F
    F -- "120" --> G

    C <-. "36" .-> F
```