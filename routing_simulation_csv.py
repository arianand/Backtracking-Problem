"""CSV-driven FIFO routing algorithms; this module does not generate data.

Expected input: one row per directed road and time-profile interval. The CSV
must contain from_node, to_node, profile_start_min, estimated_travel_min, and
is_closed. Times use the same units as --departure-minute (minutes after
midnight is recommended). A closed interval waits at the road entrance until
the next open interval; an edge with no later open row is unavailable.
"""

from __future__ import annotations

import argparse
import csv
import math
import time
from collections import Counter
from bisect import bisect_right
from heapq import heappop, heappush
from statistics import median
from typing import Any, Callable


# The CSV loader accepts a few different column names. Normalize each row once
# so later parsing can use lowercase headers consistently (for example,
# "Travel_Time_Min" becomes "travel_time_min").
def _normalized_row(row: dict[str, Any]) -> dict[str, str]:
    return {
        str(key).strip().lower(): ("" if value is None else str(value).strip())
        for key, value in row.items()
        if key is not None
    }


def _first_value(row: dict[str, str], names: tuple[str, ...]) -> str:
    """Return the first nonblank value among a set of accepted column names."""
    for name in names:
        value = row.get(name, "")
        if value != "":
            return value
    return ""


def _parse_closed(value: str) -> bool:
    """Interpret common CSV spellings of true/closed as a closed road."""
    return value.strip().lower() in {"1", "true", "yes", "y", "closed"}


def load_graph_from_csv(
    csv_path: str, scenario: str | None = None
) -> tuple[dict[str, dict[str, dict[str, Any]]], set[str]]:
    """Read edge profiles from CSV; no graph or traffic data is generated here.

    Accepted column aliases include road_id (for example S-A), time_of_day,
    travel_time_min, and Travel_Time_Min. If a scenario column contains more
    than one value, pass scenario=... to select one scenario.
    """
    # Read rows as text first. Parsing and validation below provide row-specific
    # errors instead of allowing malformed values to fail later in a search.
    raw_records: list[dict[str, str]] = []
    with open(csv_path, "r", newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames:
            raise ValueError("The CSV is empty or has no header row.")
        for raw in reader:
            raw_records.append(_normalized_row(raw))

    if not raw_records:
        raise ValueError("The CSV contains a header but no data rows.")

    # A CSV may contain several separately generated/tested scenarios. Filter
    # to one before building the graph, so the algorithms never mix profiles
    # from (for example) light and heavy traffic.
    scenario_values = {
        row.get("scenario", "") for row in raw_records if row.get("scenario", "")
    }
    if scenario is not None:
        if not scenario_values:
            raise ValueError("--scenario was supplied, but the CSV has no scenario column values.")
        raw_records = [row for row in raw_records if row.get("scenario", "") == scenario]
        if not raw_records:
            raise ValueError(f"No rows found for scenario {scenario!r}.")
    elif len(scenario_values) > 1:
        names = ", ".join(sorted(scenario_values))
        raise ValueError(
            f"CSV contains multiple scenarios ({names}); select one with --scenario."
        )

    # The key includes both endpoints: A->B and B->A are separate roads in a
    # directed graph and can have different travel times or closure schedules.
    profiles: dict[tuple[str, str], list[dict[str, Any]]] = {}
    seen_points: set[tuple[str, str, float]] = set()

    for line_number, row in enumerate(raw_records, start=2):
        source = _first_value(row, ("from_node", "from", "source"))
        target = _first_value(row, ("to_node", "to", "target"))
        if not source or not target:
            road_id = row.get("road_id", "")
            if "-" not in road_id:
                raise ValueError(
                    f"CSV row {line_number} needs from_node/to_node columns "
                    "or a road_id formatted like S-A."
                )
            source, target = road_id.split("-", 1)

        start_text = _first_value(row, ("profile_start_min", "time_of_day", "time_min"))
        if not start_text:
            raise ValueError(
                f"CSV row {line_number} is missing profile_start_min/time_of_day."
            )
        try:
            start_min = float(start_text)
        except ValueError as error:
            raise ValueError(f"Invalid profile time on CSV row {line_number}.") from error

        # A closed row may have a blank travel-time cell because there is no
        # traversable edge during that interval. Open rows need a finite,
        # nonnegative estimated duration.
        closed = _parse_closed(_first_value(row, ("is_closed", "closed", "road_closed")))
        travel_text = _first_value(
            row,
            ("estimated_travel_min", "travel_time_min", "travel_min"),
        )
        # CSV headers are lowercased above, so the primary accepted name is
        # estimated_travel_min; Travel_Time_Min normalizes to travel_time_min.
        if not travel_text and not closed:
            raise ValueError(
                f"CSV row {line_number} is open but has no estimated travel time."
            )
        try:
            duration = float(travel_text) if travel_text else math.inf
        except ValueError as error:
            raise ValueError(f"Invalid travel time on CSV row {line_number}.") from error
        if not closed and (not math.isfinite(duration) or duration < 0):
            raise ValueError(
                f"Open-road travel time on CSV row {line_number} must be finite and nonnegative."
            )

        key = (source, target)
        point_key = (source, target, start_min)
        if point_key in seen_points:
            raise ValueError(
                f"Duplicate profile time {start_min} for directed road {source}->{target}."
            )
        seen_points.add(point_key)
        profiles.setdefault(key, []).append(
            {"start_min": start_min, "travel_min": duration, "closed": closed}
        )

    # Store adjacency lists as graph[source][target]. Each directed edge owns
    # its ordered time profile; profile points are sorted so time lookup works.
    graph: dict[str, dict[str, dict[str, Any]]] = {}
    nodes: set[str] = set()
    for (source, target), profile in profiles.items():
        profile.sort(key=lambda point: point["start_min"])
        graph.setdefault(source, {})[target] = {"profile": profile}
        graph.setdefault(target, {})
        nodes.update((source, target))

    # This project models every road as a one-way street. A road is permitted
    # only in the direction explicitly present in the CSV; if the reverse
    # direction is also present, reject the input rather than silently treating
    # the physical street as two-way. To model separate one-way streets in
    # opposite directions, provide distinct intermediate nodes in the graph.
    for source, outgoing in graph.items():
        for target in outgoing:
            if source in graph.get(target, {}):
                raise ValueError(
                    f"The CSV contains both {source}->{target} and "
                    f"{target}->{source}. One-way-only mode allows only one "
                    "direction per connected node pair. Remove the reverse "
                    "edge or represent physically separate roads with distinct nodes."
                )
    return graph, nodes


def edge_travel_time(edge: dict[str, Any], entry_min: float) -> float:
    """Estimated edge time at entry_min, including waiting for a closed edge.

    A closed interval means the vehicle queues at that edge's entrance until
    the first later open interval. The open interval's estimated travel time is
    then used. If no later open interval exists, the edge is unavailable.
    """
    # Find the interval that applies when the vehicle reaches this edge. The
    # first profile point also serves as the default before its timestamp, so
    # datasets should include a profile point at or before the departure time.
    profile = edge["profile"]
    starts = [point["start_min"] for point in profile]
    index = max(0, bisect_right(starts, entry_min) - 1)
    point = profile[index]
    if not point["closed"]:
        return point["travel_min"]

    # Closure convention for this project: a vehicle already at the road waits
    # at its entrance until the next listed open interval. It then incurs that
    # interval's estimated travel time. If it never reopens, return infinity.
    for next_point in profile[index + 1 :]:
        if not next_point["closed"]:
            return max(0.0, next_point["start_min"] - entry_min) + next_point["travel_min"]
    return math.inf


def fifo_violations(graph: dict[str, dict[str, dict[str, Any]]]) -> list[str]:
    """Check each piecewise profile immediately before and after its boundaries."""
    """Check FIFO near profile changes for every directed road.

    FIFO means that entering the same road later cannot produce an earlier
    arrival. This condition is required for ordinary time-dependent Dijkstra
    to be correct. Sampling just before, at, and just after each boundary
    checks the jumps created by our piecewise-constant input profiles.
    """
    violations: list[str] = []
    epsilon = 1e-6
    for source, outgoing in graph.items():
        for target, edge in outgoing.items():
            profile = edge["profile"]
            events = {point["start_min"] for point in profile}
            samples = set(events)
            for event in events:
                samples.add(event - epsilon)
                samples.add(event + epsilon)
            previous_arrival = -math.inf
            previous_time = -math.inf
            for entry in sorted(samples):
                duration = edge_travel_time(edge, entry)
                if duration < 0:
                    violations.append(f"Negative travel time on {source}->{target}.")
                    break
                arrival = entry + duration
                if arrival + 1e-8 < previous_arrival:
                    violations.append(
                        f"FIFO violation on {source}->{target} between "
                        f"entry times {previous_time:.6f} and {entry:.6f}."
                    )
                    break
                previous_arrival = arrival
                previous_time = entry
    return violations


def reconstruct_path(
    previous: dict[str, str | None], start: str, destination: str
) -> list[str]:
    """Follow predecessor links backward from destination to rebuild a route."""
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
) -> tuple[list[str], float, dict[str, int]]:
    """Find the earliest-arrival route under nonnegative FIFO edge profiles."""
    """Find the earliest-arrival route using each edge's current-time estimate.

    `arrival[node]` is the best known clock time for reaching a node. When a
    node is removed from the min-priority queue, its outgoing roads are tested
    using that actual arrival time. A better arrival updates the predecessor
    and adds a new queue entry. The returned stats count the work performed by
    the search, which supports empirical complexity comparisons.
    """
    arrival = {node: math.inf for node in graph}
    previous: dict[str, str | None] = {node: None for node in graph}
    arrival[start] = departure_min
    queue: list[tuple[float, str]] = [(departure_min, start)]
    # Heap operations and edge relaxations are algorithm-work indicators. They
    # are less machine-dependent than wall-clock runtime.
    stats = Counter(heap_pushes=1)

    while queue:
        current_time, current = heappop(queue)
        stats["heap_pops"] += 1
        if current_time > arrival[current]:
            stats["stale_heap_pops"] += 1
            continue
        stats["settled_nodes"] += 1
        if current == destination:
            break
        for neighbor, edge in graph[current].items():
            stats["edge_scans"] += 1
            duration = edge_travel_time(edge, current_time)
            if not math.isfinite(duration):
                stats["unavailable_edges"] += 1
                continue
            stats["feasible_edge_checks"] += 1
            candidate = current_time + duration
            if candidate < arrival[neighbor]:
                stats["successful_relaxations"] += 1
                arrival[neighbor] = candidate
                previous[neighbor] = current
                heappush(queue, (candidate, neighbor))
                stats["heap_pushes"] += 1

    path = reconstruct_path(previous, start, destination)
    return path, arrival[destination] if path else math.inf, dict(stats)


def replay_route(
    graph: dict[str, dict[str, dict[str, Any]]], path: list[str], departure_min: float
) -> float:
    """Calculate arrival time if a fixed route is driven under changing costs."""
    current_time = departure_min
    for source, target in zip(path, path[1:]):
        duration = edge_travel_time(graph[source][target], current_time)
        if not math.isfinite(duration):
            return math.inf
        current_time += duration
    return current_time


def static_dijkstra(
    graph: dict[str, dict[str, dict[str, Any]]],
    start: str,
    destination: str,
    departure_min: float,
) -> tuple[list[str], float, float, dict[str, int]]:
    """Choose by departure-time edge estimates, then replay in changing time."""
    """Choose a route with frozen departure-time costs, then replay it.

    This is the static comparison baseline: every edge cost is evaluated at
    the original departure time while Dijkstra chooses a path. Replay then
    applies the time profile as the vehicle progresses. The chosen route is
    not guaranteed to be the earliest-arrival route.
    """
    distance = {node: math.inf for node in graph}
    previous: dict[str, str | None] = {node: None for node in graph}
    distance[start] = 0.0
    queue: list[tuple[float, str]] = [(0.0, start)]
    stats = Counter(heap_pushes=1)

    while queue:
        cost, current = heappop(queue)
        stats["heap_pops"] += 1
        if cost > distance[current]:
            stats["stale_heap_pops"] += 1
            continue
        stats["settled_nodes"] += 1
        if current == destination:
            break
        for neighbor, edge in graph[current].items():
            stats["edge_scans"] += 1
            frozen_cost = edge_travel_time(edge, departure_min)
            if not math.isfinite(frozen_cost):
                stats["unavailable_edges"] += 1
                continue
            stats["feasible_edge_checks"] += 1
            candidate = cost + frozen_cost
            if candidate < distance[neighbor]:
                stats["successful_relaxations"] += 1
                distance[neighbor] = candidate
                previous[neighbor] = current
                heappush(queue, (candidate, neighbor))
                stats["heap_pushes"] += 1

    path = reconstruct_path(previous, start, destination)
    if not path:
        return [], math.inf, math.inf, dict(stats)
    return path, distance[destination], replay_route(graph, path, departure_min), dict(stats)


def backtracking(
    graph: dict[str, dict[str, dict[str, Any]]],
    start: str,
    destination: str,
    departure_min: float,
    max_calls: int | None = None,
) -> tuple[list[str], float, dict[str, Any]]:
    """Exhaustively search simple routes; optional cap is for larger networks."""
    """Enumerate simple routes and keep the one with the earliest arrival.

    `seen` prevents cycles, so a node can appear at most once in a candidate
    route. This exhaustive approach can grow exponentially with network size;
    max_calls is a safety cap. If the cap is reached, `complete` is false and
    the best route found so far is not a certified optimum.
    """
    best_path: list[str] = []
    best_arrival = math.inf
    calls = 0
    complete = True
    stats = Counter()

    def search(current: str, current_time: float, path: list[str], seen: set[str]) -> None:
        # Each call represents reaching one partial route. At a destination,
        # compare its arrival against the best complete route seen so far.
        nonlocal best_path, best_arrival, calls, complete
        if max_calls is not None and calls >= max_calls:
            complete = False
            return
        calls += 1
        stats["recursive_calls"] = calls
        if current == destination:
            if current_time < best_arrival:
                best_arrival = current_time
                best_path = path.copy()
            return
        for neighbor, edge in graph[current].items():
            if not complete:
                return
            if neighbor in seen:
                stats["cycle_prevented"] += 1
                continue
            stats["edge_scans"] += 1
            duration = edge_travel_time(edge, current_time)
            if not math.isfinite(duration):
                stats["unavailable_edges"] += 1
                continue
            stats["feasible_edge_checks"] += 1
            stats["recursive_calls_attempted"] += 1
            seen.add(neighbor)
            path.append(neighbor)
            search(neighbor, current_time + duration, path, seen)
            path.pop()
            seen.remove(neighbor)

    search(start, departure_min, [start], {start})
    return best_path, best_arrival, {**dict(stats), "recursive_calls": calls, "complete": complete}


def _format_clock(minutes_after_midnight: float) -> str:
    """Render a minute-of-day value for readable console output."""
    if not math.isfinite(minutes_after_midnight):
        return "unreachable"
    whole_minutes = int(round(minutes_after_midnight))
    return f"{(whole_minutes // 60) % 24:02d}:{whole_minutes % 60:02d}"


def _timed_repeated(
    function: Callable[..., Any], repeats: int, *args: Any, **kwargs: Any
) -> tuple[Any, float, list[float]]:
    """Run an algorithm several times and summarize timing with the median.

    Median is less affected by one unusually slow run than the mean. The
    returned output is from the final run; the algorithms are deterministic
    for a fixed CSV and query, so its operation counts are representative.
    """
    outputs: list[Any] = []
    durations: list[float] = []
    for _ in range(max(1, repeats)):
        before = time.perf_counter()
        outputs.append(function(*args, **kwargs))
        durations.append(time.perf_counter() - before)
    return outputs[-1], median(durations), durations


def _write_analysis_csv(path: str, rows: list[dict[str, Any]]) -> None:
    """Write one comparable analysis record per algorithm for this run."""
    """Write one comparable analysis record per algorithm for this run.

    Columns are the union of fields because each method has its own useful
    counters (for example, Dijkstra heap operations versus backtracking calls).
    """
    if not rows:
        return
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with open(path, "w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    # Command-line options define the experiment query. The CSV supplies the
    # road graph and estimated travel-time profiles; it does not generate them.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_csv", help="CSV produced by the travel-time estimator")
    parser.add_argument("--start", required=True, help="start intersection ID")
    parser.add_argument("--destination", required=True, help="destination intersection ID")
    parser.add_argument(
        "--departure-minute",
        type=float,
        required=True,
        help="departure time in the CSV's units; use minutes after midnight, e.g. 483 for 08:03",
    )
    parser.add_argument("--scenario", help="select a scenario if the CSV contains several")
    parser.add_argument("--skip-backtracking", action="store_true")
    parser.add_argument("--backtracking-call-limit", type=int, default=100_000)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument(
        "--results-csv",
        help="optional path for a CSV containing one algorithm-analysis row per method",
    )
    args = parser.parse_args()

    graph, nodes = load_graph_from_csv(args.input_csv, scenario=args.scenario)
    if args.start not in nodes:
        raise ValueError(f"Start node {args.start!r} is not in the selected CSV graph.")
    if args.destination not in nodes:
        raise ValueError(f"Destination {args.destination!r} is not in the selected CSV graph.")

    # Validate the model assumption before comparing methods. Without FIFO,
    # time-dependent Dijkstra's label-setting guarantee does not hold.
    violations = fifo_violations(graph)
    if violations:
        raise ValueError(
            "Input profiles violate the FIFO assumption required by time-dependent "
            "Dijkstra:\n- " + "\n- ".join(violations)
        )

    print(f"Loaded {len(nodes)} intersections and "
          f"{sum(len(edges) for edges in graph.values())} directed roads.")
    print(f"Departure: {_format_clock(args.departure_minute)}")
    print("FIFO profile check: passed")

    # Common context is repeated in every results row, making the output useful
    # when results from multiple scenarios and network sizes are combined.
    analysis_rows: list[dict[str, Any]] = []
    common_record = {
        "input_csv": args.input_csv,
        "scenario": args.scenario or "",
        "start": args.start,
        "destination": args.destination,
        "departure_minute": args.departure_minute,
        "node_count": len(nodes),
        "directed_edge_count": sum(len(edges) for edges in graph.values()),
        "repeats": max(1, args.repeats),
    }

    # Each method receives exactly the same graph and route query. This keeps
    # the comparison focused on the routing method rather than different data.
    (path, arrival, stats), seconds, samples = _timed_repeated(
        time_dependent_dijkstra,
        args.repeats,
        graph,
        args.start,
        args.destination,
        args.departure_minute,
    )
    print(
        f"Time-dependent Dijkstra: {' -> '.join(path) if path else 'no route'}; "
        f"arrival {_format_clock(arrival)}; median runtime {seconds:.6f}s; "
        f"settled {stats.get('settled_nodes', 0)} nodes; "
        f"scanned {stats.get('edge_scans', 0)} edges; "
        f"relaxations {stats.get('successful_relaxations', 0)}"
    )
    analysis_rows.append({**common_record, "algorithm": "time_dependent_dijkstra",
                          "path": "->".join(path), "arrival_minute": arrival,
                          "runtime_median_seconds": seconds,
                          "runtime_samples_seconds": ";".join(f"{x:.9f}" for x in samples), **stats})

    (path, snapshot_cost, arrival, stats), seconds, samples = _timed_repeated(
        static_dijkstra,
        args.repeats,
        graph,
        args.start,
        args.destination,
        args.departure_minute,
    )
    print(
        f"Static Dijkstra: {' -> '.join(path) if path else 'no route'}; "
        f"replayed arrival {_format_clock(arrival)}; "
        f"snapshot route cost {snapshot_cost:.2f} min; median runtime {seconds:.6f}s; "
        f"settled {stats.get('settled_nodes', 0)} nodes; "
        f"scanned {stats.get('edge_scans', 0)} edges; "
        f"relaxations {stats.get('successful_relaxations', 0)}"
    )
    analysis_rows.append({**common_record, "algorithm": "static_dijkstra_replay",
                          "path": "->".join(path), "arrival_minute": arrival,
                          "snapshot_route_cost_min": snapshot_cost,
                          "runtime_median_seconds": seconds,
                          "runtime_samples_seconds": ";".join(f"{x:.9f}" for x in samples), **stats})

    if not args.skip_backtracking:
        (path, arrival, stats), seconds, samples = _timed_repeated(
            backtracking,
            args.repeats,
            graph,
            args.start,
            args.destination,
            args.departure_minute,
            max_calls=args.backtracking_call_limit,
        )
        status = "complete" if stats["complete"] else "call limit reached; optimum not certified"
        print(
            f"Backtracking: {' -> '.join(path) if path else 'no route found'}; "
            f"arrival {_format_clock(arrival)}; {status}; "
            f"{stats['recursive_calls']} recursive calls; "
            f"scanned {stats.get('edge_scans', 0)} edges; median runtime {seconds:.6f}s"
        )
        analysis_rows.append({**common_record, "algorithm": "backtracking",
                              "path": "->".join(path), "arrival_minute": arrival,
                              "runtime_median_seconds": seconds,
                              "runtime_samples_seconds": ";".join(f"{x:.9f}" for x in samples), **stats})

    if args.results_csv:
        _write_analysis_csv(args.results_csv, analysis_rows)
        print(f"Algorithm analysis records saved to {args.results_csv}")


if __name__ == "__main__":
    main()