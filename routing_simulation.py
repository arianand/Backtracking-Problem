"""Shared FIFO traffic scenarios and route-finding algorithms.

Run from the workspace with:
    python outputs/routing_simulation.py

The script uses only the Python standard library. Times are minutes after
08:00. Road profiles are evaluated at the time the vehicle enters each road.
The closure scenario models a forced queue at the closed road's entrance until
reopening; it does not permit discretionary waiting at arbitrary vertices.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from statistics import median
import time
from heapq import heappop, heappush
from pathlib import Path
from typing import Any


START = "S"
DESTINATION = "D"
DEPARTURE_MINUTE = 3.0  # 08:03
PROFILE_CHANGE_MINUTE = 5.0  # 08:05
FIFO_CHECK_HORIZON = 30.0
EPSILON = 1e-6

# This small directed graph is deliberately shared by every traffic scenario.
# Extra links provide several simple routes for the backtracking comparison.
BASE_ROADS = [
    ("S", "A", 2.0),
    ("A", "D", 4.0),
    ("S", "B", 3.0),
    ("B", "D", 2.0),
    ("S", "C", 4.0),
    ("C", "D", 2.0),
    ("A", "B", 2.0),
    ("B", "C", 1.0),
]
GRID_SIZE = 5
GRID_START = "I0_0"
GRID_DESTINATION = f"I{GRID_SIZE - 1}_{GRID_SIZE - 1}"
GRID_PEAK_EDGES = {
    ("I2_1", "I2_2"),
    ("I2_2", "I2_1"),
    ("I2_2", "I2_3"),
    ("I2_3", "I2_2"),
}
GRID_SPECIAL_EDGE = ("I2_2", "I2_3")


def rounded(value: float) -> float:
    """Keep generated minute values easy to read and serialize."""
    return round(float(value), 3)


def make_step_profile(start_value: float, later_value: float | None = None) -> list[dict[str, float]]:
    """Make a piecewise-constant profile that can only stay level or rise."""
    profile = [{"start_min": 0.0, "travel_min": rounded(start_value)}]
    if later_value is not None and not math.isclose(start_value, later_value):
        profile.append(
            {
                "start_min": PROFILE_CHANGE_MINUTE,
                "travel_min": rounded(later_value),
            }
        )
    return profile


def make_scenario(
    name: str,
    description: str,
    scale: float,
    peak_extra: float = 0.0,
    mid_trip_only: bool = False,
    closure: bool = False,
    roads: list[tuple[str, str, float]] | None = None,
    start: str = START,
    destination: str = DESTINATION,
    network_name: str = "small_demo",
    peak_edges: set[tuple[str, str]] | None = None,
    special_edge: tuple[str, str] = ("B", "D"),
) -> dict[str, Any]:
    """Build one scenario on the common graph, changing only edge profiles."""
    """Build one traffic scenario on a supplied, fixed road topology."""
    roads = BASE_ROADS if roads is None else roads
    peak_edges = {("B", "D"), ("C", "D")} if peak_edges is None else peak_edges
    edges: list[dict[str, Any]] = []
    for source, target, free_flow in BASE_ROADS:
    for source, target, free_flow in roads:
        base = rounded(free_flow * scale)
        edge: dict[str, Any] = {
            "from": source,
            "to": target,
            "profile": make_step_profile(base),
        }

        # The peak scenario changes travel time on selected roads after 08:05.
        if not mid_trip_only and not closure and target == "D" and source in {"B", "C"}:
        if not mid_trip_only and not closure and (source, target) in peak_edges:
            edge["profile"] = make_step_profile(base, base + peak_extra)

        if mid_trip_only and (source, target) == ("B", "D"):
            # The main illustrative change: B->D rises from 2 to 8 minutes.
            edge["profile"] = make_step_profile(2.0, 8.0)
        if mid_trip_only and (source, target) == special_edge:
            # The selected corridor rises from 2 to 8 minutes at 08:05.
            edge["profile"] = make_step_profile(free_flow, 8.0)

        if closure and (source, target) == ("B", "D"):
            # A vehicle reaching B->D during the closure queues at its entrance.
            edge["profile"] = make_step_profile(2.0)
        if closure and (source, target) == special_edge:
            # A vehicle reaching the affected road during closure queues there.
            edge["profile"] = make_step_profile(free_flow)
            edge["closure"] = {
                "closed_from_min": 5.0,
                "reopens_at_min": 9.0,
                "free_flow_min": 2.0,
                "free_flow_min": free_flow,
                "behavior": "wait_at_edge_entrance_until_open",
            }

        edges.append(edge)

    return {
        "scenario": name,
        "description": description,
        "network": network_name,
        "time_units": "minutes after 08:00",
        "start": START,
        "destination": DESTINATION,
        "start": start,
        "destination": destination,
        "departure_min": DEPARTURE_MINUTE,
        "nodes": sorted({node for edge in edges for node in (edge["from"], edge["to"])}),
        "edges": edges,
    }


def build_scenarios() -> list[dict[str, Any]]:
    """Create the shared low, normal, heavy, changing, and closure inputs."""
    return [
        make_scenario(
            "light_traffic",
            "Low overall travel times; a small increase begins at 08:05 on B->D and C->D.",
            scale=0.75,
            peak_extra=0.5,
        ),
        make_scenario(
            "normal_traffic",
            "Baseline travel times; B->D and C->D become slower at 08:05.",
            scale=1.0,
            peak_extra=2.0,
        ),
        make_scenario(
            "heavy_traffic",
            "Higher baseline travel times and a larger 08:05 increase on B->D and C->D.",
            scale=1.5,
            peak_extra=4.0,
        ),
        make_scenario(
            "mid_trip_congestion",
            "B->D rises from 2 to 8 minutes at 08:05 while alternate roads remain stable.",
            scale=1.0,
            mid_trip_only=True,
        ),
        make_scenario(
            "fifo_road_closure",
            "B->D is closed from 08:05 to 08:09; vehicles reaching it queue until reopening.",
            scale=1.0,
            closure=True,
        ),
    ]


def make_grid_roads(size: int) -> list[tuple[str, str, float]]:
    """Make a bidirectional square grid; horizontal roads take 2, vertical 2.5 min."""
    roads: list[tuple[str, str, float]] = []
    for row in range(size):
        for col in range(size):
            here = f"I{row}_{col}"
            if col + 1 < size:
                right = f"I{row}_{col + 1}"
                roads.extend([(here, right, 2.0), (right, here, 2.0)])
            if row + 1 < size:
                below = f"I{row + 1}_{col}"
                roads.extend([(here, below, 2.5), (below, here, 2.5)])
    return roads


def build_grid_scenarios(size: int = GRID_SIZE) -> list[dict[str, Any]]:
    """Create larger-network counterparts to the small correctness scenarios."""
    roads = make_grid_roads(size)
    start = "I0_0"
    destination = f"I{size - 1}_{size - 1}"
    peak_edges = {
        (f"I{size // 2}_{size // 2 - 1}", f"I{size // 2}_{size // 2}"),
        (f"I{size // 2}_{size // 2}", f"I{size // 2}_{size // 2 - 1}"),
        (f"I{size // 2}_{size // 2}", f"I{size // 2}_{size // 2 + 1}"),
        (f"I{size // 2}_{size // 2 + 1}", f"I{size // 2}_{size // 2}"),
    }
    special_edge = (
        f"I{size // 2}_{size // 2}",
        f"I{size // 2}_{size // 2 + 1}",
    )
    shared = {
        "roads": roads,
        "start": start,
        "destination": destination,
        "network_name": f"grid_{size}x{size}",
        "peak_edges": peak_edges,
        "special_edge": special_edge,
    }
    return [
        make_scenario(
            "light_traffic",
            "Low overall travel times with a small increase on central roads at 08:05.",
            scale=0.75,
            peak_extra=0.5,
            **shared,
        ),
        make_scenario(
            "normal_traffic",
            "Baseline travel times with moderate congestion beginning on central roads at 08:05.",
            scale=1.0,
            peak_extra=2.0,
            **shared,
        ),
        make_scenario(
            "heavy_traffic",
            "Higher travel times with a larger congestion increase on central roads at 08:05.",
            scale=1.5,
            peak_extra=4.0,
            **shared,
        ),
        make_scenario(
            "mid_trip_congestion",
            "One central road rises from 2 to 8 minutes at 08:05; alternate grid routes remain available.",
            scale=1.0,
            mid_trip_only=True,
            **shared,
        ),
        make_scenario(
            "fifo_road_closure",
            "One central road is closed from 08:05 to 08:09; arrivals queue at its entrance.",
            scale=1.0,
            closure=True,
            **shared,
        ),
    ]


def build_graph(dataset: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """Convert serialized edge records into adjacency-list form."""
    graph: dict[str, dict[str, dict[str, Any]]] = {
        node: {} for node in dataset["nodes"]
    }
    for edge in dataset["edges"]:
        graph[edge["from"]][edge["to"]] = edge
    return graph


def travel_time(edge: dict[str, Any], entry_min: float) -> float:
    """Return edge travel time at entry_min, including modeled closure delay."""
    closure = edge.get("closure")
    if closure:
        close_at = float(closure["closed_from_min"])
        reopen_at = float(closure["reopens_at_min"])
        free_flow = float(closure["free_flow_min"])

        # It can clear before the closure begins.
        if entry_min + free_flow <= close_at:
            return free_flow
        # Otherwise it reaches the closure and waits for reopening, then drives.
        if entry_min < reopen_at:
            return reopen_at + free_flow - entry_min
        return free_flow

    profile = edge["profile"]
    duration = float(profile[0]["travel_min"])
    for point in profile:
        if entry_min < float(point["start_min"]):
            break
        duration = float(point["travel_min"])
    return duration


def fifo_violations(
    dataset: dict[str, Any], horizon: float = FIFO_CHECK_HORIZON
) -> list[str]:
    """Numerically inspect profile breakpoints and nearby times for FIFO drops."""
    errors: list[str] = []
    event_times = {0.0, horizon}
    for edge in dataset["edges"]:
        for point in edge["profile"]:
            event_times.add(float(point["start_min"]))
        closure = edge.get("closure")
        if closure:
            close_at = float(closure["closed_from_min"])
            reopen_at = float(closure["reopens_at_min"])
            free_flow = float(closure["free_flow_min"])
            event_times.update({close_at - free_flow, close_at, reopen_at})

    samples = set(event_times)
    for point in event_times:
        if point - EPSILON >= 0:
            samples.add(point - EPSILON)
        if point + EPSILON <= horizon:
            samples.add(point + EPSILON)

    ordered = sorted(samples)
    for edge in dataset["edges"]:
        previous_arrival = -math.inf
        previous_time = 0.0
        for entry in ordered:
            if entry < 0.0 or entry > horizon:
                continue
            duration = travel_time(edge, entry)
            if duration < 0:
                errors.append(f"Negative travel time on {edge['from']}->{edge['to']}.")
                break
            arrival = entry + duration
            if arrival + 1e-8 < previous_arrival:
                errors.append(
                    f"FIFO violation on {edge['from']}->{edge['to']} between "
                    f"entry {previous_time:.6f} and {entry:.6f} minutes."
                )
                break
            previous_arrival = arrival
            previous_time = entry
    return errors


def reconstruct_path(
    previous: dict[str, str | None], start: str, destination: str
) -> list[str]:
    if start == destination:
        return [start]
    if previous.get(destination) is None:
        return []
    path = [destination]
    while path[-1] != start:
        parent = previous.get(path[-1])
        if parent is None:
            return []
        path.append(parent)
    return list(reversed(path))


def time_dependent_dijkstra(
    graph: dict[str, dict[str, dict[str, Any]]],
    start: str,
    destination: str,
    departure_min: float,
) -> tuple[list[str], float]:
    """Earliest-arrival Dijkstra; requires nonnegative, FIFO edge profiles."""
    arrival = {node: math.inf for node in graph}
    previous: dict[str, str | None] = {node: None for node in graph}
    arrival[start] = departure_min
    queue: list[tuple[float, str]] = [(departure_min, start)]

    while queue:
        current_time, current = heappop(queue)
        if current_time > arrival[current]:
            continue
        if current == destination:
            break
        for neighbor, edge in graph[current].items():
            candidate = current_time + travel_time(edge, current_time)
            if candidate < arrival[neighbor]:
                arrival[neighbor] = candidate
                previous[neighbor] = current
                heappush(queue, (candidate, neighbor))

    path = reconstruct_path(previous, start, destination)
    return path, arrival[destination] if path else math.inf


def replay_route(
    graph: dict[str, dict[str, dict[str, Any]]],
    path: list[str],
    departure_min: float,
) -> float:
    current_time = departure_min
    for source, target in zip(path, path[1:]):
        current_time += travel_time(graph[source][target], current_time)
    return current_time


def static_dijkstra(
    graph: dict[str, dict[str, dict[str, Any]]],
    start: str,
    destination: str,
    departure_min: float,
) -> tuple[list[str], float, float]:
    """Choose with frozen departure-time weights; return snapshot and replay costs."""
    distance = {node: math.inf for node in graph}
    previous: dict[str, str | None] = {node: None for node in graph}
    distance[start] = 0.0
    queue: list[tuple[float, str]] = [(0.0, start)]

    while queue:
        cost, current = heappop(queue)
        if cost > distance[current]:
            continue
        if current == destination:
            break
        for neighbor, edge in graph[current].items():
            frozen_cost = travel_time(edge, departure_min)
            candidate = cost + frozen_cost
            if candidate < distance[neighbor]:
                distance[neighbor] = candidate
                previous[neighbor] = current
                heappush(queue, (candidate, neighbor))

    path = reconstruct_path(previous, start, destination)
    if not path:
        return [], math.inf, math.inf
    return path, distance[destination], replay_route(graph, path, departure_min)


def backtracking(
    graph: dict[str, dict[str, dict[str, Any]]],
    start: str,
    destination: str,
    departure_min: float,
    max_calls: int | None = None,
) -> tuple[list[str], float, dict[str, Any]]:
    """Enumerate simple routes; max_calls optionally caps a scale experiment."""
    best_path: list[str] = []
    best_arrival = math.inf
    calls = 0
    complete = True

    def search(current: str, current_time: float, path: list[str], seen: set[str]) -> None:
        nonlocal best_path, best_arrival, calls, complete
        if max_calls is not None and calls >= max_calls:
            complete = False
            return
        calls += 1
        if current == destination:
            if current_time < best_arrival:
                best_arrival = current_time
                best_path = path.copy()
            return
        for neighbor, edge in graph[current].items():
            if not complete:
                return
            if neighbor in seen:
                continue
            next_time = current_time + travel_time(edge, current_time)
            seen.add(neighbor)
            path.append(neighbor)
            search(neighbor, next_time, path, seen)
            path.pop()
            seen.remove(neighbor)

    search(start, departure_min, [start], {start})
    return best_path, best_arrival, {"recursive_calls": calls, "complete": complete}


def layered_stress_graph(layers: int = 10, width: int = 4) -> dict[str, Any]:
    """Create a branching DAG with width**layers simple routes from S to D."""
    nodes = ["S"]
    layer_nodes: list[list[str]] = []
    for layer in range(layers):
        current_layer = [f"L{layer + 1}_{i}" for i in range(width)]
        layer_nodes.append(current_layer)
        nodes.extend(current_layer)
    nodes.append("D")

    pairs: list[tuple[str, str]] = []
    pairs.extend(("S", node) for node in layer_nodes[0])
    for left, right in zip(layer_nodes, layer_nodes[1:]):
        pairs.extend((u, v) for u in left for v in right)
    pairs.extend((node, "D") for node in layer_nodes[-1])

def grid_stress_graph(size: int = 8) -> dict[str, Any]:
    """Create a larger bidirectional grid with many possible simple routes."""
    roads = make_grid_roads(size)
    nodes = [f"I{row}_{col}" for row in range(size) for col in range(size)]
    edges = [
        {"from": source, "to": target, "profile": make_step_profile(1.0)}
        for source, target in pairs
        {"from": source, "to": target, "profile": make_step_profile(minutes)}
        for source, target, minutes in roads
    ]
    return {
        "scenario": f"scale_layers_{layers}_width_{width}",
        "description": "Layered DAG for a controlled backtracking scale comparison.",
        "scenario": "backtracking_grid_scale_test",
        "description": f"{size}x{size} bidirectional grid for a capped backtracking comparison.",
        "network": f"grid_{size}x{size}",
        "time_units": "minutes after 08:00",
        "start": "S",
        "destination": "D",
        "start": "I0_0",
        "destination": f"I{size - 1}_{size - 1}",
        "departure_min": DEPARTURE_MINUTE,
        "nodes": nodes,
        "edges": edges,
    }


def format_clock(minute: float) -> str:
    if not math.isfinite(minute):
        return "unreachable"
    total = int(round(minute))
    hour = (8 + total // 60) % 24
    return f"{hour:02d}:{total % 60:02d}"


def timed_call(function: Any, *args: Any, **kwargs: Any) -> tuple[Any, float]:
    started = time.perf_counter()
    value = function(*args, **kwargs)
    elapsed = time.perf_counter() - started
    return value, elapsed


def repeated_call(
    function: Any, repeats: int, *args: Any, **kwargs: Any
) -> tuple[Any, float]:
    """Return the final deterministic result and median measured runtime."""
    outputs: list[Any] = []
    durations: list[float] = []
    for _ in range(repeats):
        output, seconds = timed_call(function, *args, **kwargs)
        outputs.append(output)
        durations.append(seconds)
    return outputs[-1], median(durations)


def run_scenario(dataset: dict[str, Any], repeats: int = 5) -> list[dict[str, Any]]:
def run_scenario(
    dataset: dict[str, Any], repeats: int = 5, include_backtracking: bool = True
) -> list[dict[str, Any]]:
    errors = fifo_violations(dataset)
    if errors:
        raise ValueError(f"{dataset['scenario']} failed FIFO validation: {errors}")

    graph = build_graph(dataset)
    start = dataset["start"]
    destination = dataset["destination"]
    departure = float(dataset["departure_min"])
    rows: list[dict[str, Any]] = []

    (td_path, td_arrival), td_seconds = repeated_call(
        time_dependent_dijkstra, repeats, graph, start, destination, departure
    )
    td_row = result_row(dataset, "time_dependent_dijkstra", td_path, td_arrival, td_seconds)
    td_row["timing_repeats"] = repeats
    rows.append(td_row)

    static_results = [
        timed_call(static_dijkstra, graph, start, destination, departure)
        for _ in range(repeats)
    ]
    (static_path, snapshot_cost, static_arrival) = static_results[-1][0]
    static_seconds = median(run[1] for run in static_results)
    static_row = result_row(
        dataset, "static_dijkstra", static_path, static_arrival, static_seconds
    )
    static_row["snapshot_cost_min"] = snapshot_cost if math.isfinite(snapshot_cost) else ""
    static_row["timing_repeats"] = repeats
    rows.append(static_row)

    if include_backtracking:
    (bt_path, bt_arrival, bt_stats), bt_seconds = repeated_call(
        backtracking, repeats, graph, start, destination, departure
    )
    bt_row = result_row(dataset, "backtracking", bt_path, bt_arrival, bt_seconds)
    bt_row["recursive_calls"] = bt_stats["recursive_calls"]
    bt_row["complete"] = bt_stats["complete"]
    bt_row["timing_repeats"] = repeats
    rows.append(bt_row)
        (bt_path, bt_arrival, bt_stats), bt_seconds = repeated_call(
            backtracking, repeats, graph, start, destination, departure
        )
        bt_row = result_row(dataset, "backtracking", bt_path, bt_arrival, bt_seconds)
        bt_row["recursive_calls"] = bt_stats["recursive_calls"]
        bt_row["complete"] = bt_stats["complete"]
        bt_row["timing_repeats"] = repeats
        rows.append(bt_row)

    return rows


def result_row(
    dataset: dict[str, Any], algorithm: str, path: list[str], arrival: float, seconds: float
) -> dict[str, Any]:
    return {
        "scenario": dataset["scenario"],
        "network": dataset.get("network", "unspecified"),
        "algorithm": algorithm,
        "path": "->".join(path),
        "arrival_min": arrival if math.isfinite(arrival) else "",
        "arrival_clock": format_clock(arrival),
        "travel_min": arrival - float(dataset["departure_min"])
        if math.isfinite(arrival)
        else "",
        "runtime_seconds": seconds,
        "vertices": len(dataset["nodes"]),
        "edges": len(dataset["edges"]),
        "max_profile_points": max(len(edge["profile"]) for edge in dataset["edges"]),
        "snapshot_cost_min": "",
        "recursive_calls": "",
        "complete": True,
        "timing_repeats": 1,
    }


def write_csv(rows: list[dict[str, Any]], destination: Path) -> None:
    if not rows:
        return
    with destination.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--generate-only",
        action="store_true",
        help="write the shared scenario JSON without running route algorithms",
    )
    parser.add_argument(
        "--scale-test",
        action="store_true",
        help="also run Dijkstra and capped backtracking on a branching larger graph",
        help="also run Dijkstra and capped backtracking on an 8x8 road grid",
    )
    parser.add_argument(
        "--backtracking-call-limit",
        type=int,
        default=100_000,
        help="maximum recursive calls for the optional larger-network backtracking run",
    )
    parser.add_argument(
        "--repeats",
        type=int,
        default=5,
        help="number of timing repetitions per algorithm; CSV stores the median",
    )
    args = parser.parse_args()

    output_dir = Path(__file__).resolve().parent
    scenarios = build_scenarios()
    small_scenarios = build_scenarios()
    grid_scenarios = build_grid_scenarios()
    scale_dataset = grid_stress_graph(size=8)
    all_datasets = {
        "small_reference_scenarios": small_scenarios,
        "larger_grid_scenarios": grid_scenarios,
        "backtracking_scale_test": scale_dataset,
    }
    data_path = output_dir / "scenario_datasets.json"
    data_path.write_text(json.dumps(scenarios, indent=2), encoding="utf-8")
    data_path.write_text(json.dumps(all_datasets, indent=2), encoding="utf-8")
    print(f"Wrote shared scenario inputs: {data_path}")

    if args.generate_only:
        return

    rows: list[dict[str, Any]] = []
    for dataset in scenarios:
        rows.extend(run_scenario(dataset, repeats=max(1, args.repeats)))
        print(f"\n{dataset['scenario']}: {dataset['description']}")
        print("  FIFO profile check: passed")
        for row in rows[-3:]:
            print(
                f"  {row['algorithm']}: {row['path'] or 'no route'}; "
                f"arrival {row['arrival_clock']}; "
                f"runtime {row['runtime_seconds']:.6f}s"
    repeats = max(1, args.repeats)
    for group_name, group_scenarios in (
        ("small_reference_scenarios", small_scenarios),
        ("larger_grid_scenarios", grid_scenarios),
    ):
        for dataset in group_scenarios:
            include_backtracking = group_name == "small_reference_scenarios"
            scenario_rows = run_scenario(
                dataset, repeats=repeats, include_backtracking=include_backtracking
            )
            rows.extend(scenario_rows)
            print(f"\n{dataset['network']} / {dataset['scenario']}: {dataset['description']}")
            print("  FIFO profile check: passed")
            for row in scenario_rows:
                print(
                    f"  {row['algorithm']}: {row['path'] or 'no route'}; "
                    f"arrival {row['arrival_clock']}; "
                    f"median runtime {row['runtime_seconds']:.6f}s"
                )

    if args.scale_test:
        large = layered_stress_graph()
        large = scale_dataset
        scale_path = output_dir / "scale_test_graph.json"
        scale_path.write_text(json.dumps(large, indent=2), encoding="utf-8")
        graph = build_graph(large)
        repeats = max(1, args.repeats)
        td_result, td_seconds = repeated_call(
            time_dependent_dijkstra,
            repeats,
            graph,
            large["start"],
            large["destination"],
            float(large["departure_min"]),
        )
        static_result, static_seconds = repeated_call(
            static_dijkstra,
            repeats,
            graph,
            large["start"],
            large["destination"],
            float(large["departure_min"]),
        )
        bt_result, bt_seconds = repeated_call(
            backtracking,
            repeats,
            graph,
            large["start"],
            large["destination"],
            float(large["departure_min"]),
            max_calls=args.backtracking_call_limit,
        )
        scale_rows = [
            result_row(large, "time_dependent_dijkstra", *td_result, td_seconds),
            result_row(large, "static_dijkstra", static_result[0], static_result[2], static_seconds),
        ]
        bt_row = result_row(large, "backtracking", bt_result[0], bt_result[1], bt_seconds)
        bt_row["recursive_calls"] = bt_result[2]["recursive_calls"]
        bt_row["complete"] = bt_result[2]["complete"]
        for scale_row in scale_rows:
            scale_row["timing_repeats"] = repeats
        bt_row["timing_repeats"] = repeats
        scale_rows.append(bt_row)
        rows.extend(scale_rows)
        print(f"\nScale test graph: {len(large['nodes'])} vertices, {len(large['edges'])} edges")
        print(f"\nScale test graph: {len(large['nodes'])} vertices, {len(large['edges'])} directed roads")
        print(f"  Backtracking explored {bt_result[2]['recursive_calls']} recursive calls.")
        print(f"  Backtracking complete: {bt_result[2]['complete']}")

    results_path = output_dir / "routing_results.csv"
    write_csv(rows, results_path)
    print(f"\nWrote algorithm results: {results_path}")


if __name__ == "__main__":
    main()
