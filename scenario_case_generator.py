"""Generate deterministic, route-ready CSV cases for ambulance routing tests.

This is a rule-based synthetic travel-time generator, not a trained regression
model. Each output row describes one directed road at one profile start time;
the CSV can be passed directly to outputs/routing_simulation.py.

Run interactively:
    python outputs/scenario_case_generator.py

Times are minutes after midnight. The profile change at 485 is 08:05, and the
recommended routing departure time for these cases is 483 (08:03).
"""

from __future__ import annotations

import csv
import math
import random
from pathlib import Path
from typing import Any


# Synthetic travel-time model inputs. These are project assumptions, not
# empirically calibrated values. Keep them visible so they can be documented
# and changed consistently if the team revises its model.
BASE_SPEED_KMH = 50.0
TRAFFIC_COEFFICIENT = 0.015
WEATHER_MULTIPLIERS = {"sunny": 1.0, "fog": 1.25, "rain": 1.4, "snow": 2.0}
ACCIDENT_MULTIPLIERS = {0: 1.0, 1: 1.25, 2: 1.5, 3: 2.0, 4: 3.0}

PROFILE_START = 480  # 08:00; every edge gets a profile at or before departure
DEPARTURE_MINUTE = 483  # 08:03
CONDITION_CHANGE = 485  # 08:05

OUTPUT_DIRECTORY = Path(__file__).resolve().parent / "scenario_case_csvs"

# The small graph is useful for tracing routes by hand and for the near-tie
# experiment. Distances are in kilometers, matching the travel-time formula.
SMALL_ROADS: dict[tuple[str, str], float] = {
    ("S", "A"): 2.0,
    ("A", "D"): 4.0,
    ("S", "B"): 3.0,
    ("B", "D"): 2.0,
    ("S", "C"): 4.0,
    ("C", "D"): 2.0,
    ("A", "B"): 2.0,
    ("B", "C"): 1.0,
}

GRAPH_SIZES = ("small", "medium", "large")
# Keep the route query fixed within each network across every scenario. This
# mapping is written into every edge CSV row and the manifest so datasets do
# not accidentally get compared with different start/destination pairs.
GRAPH_ENDPOINTS = {
    "small": ("S", "D"),
    "medium": ("N0", "N35"),
    "large": ("N0", "N99"),
}

# A test case is a named, repeatable preset. Its base conditions and effect
# are declared together here, rather than being hidden in scenario-specific
# data-generation code. Some cases are small-graph-only so their expected route
# changes can be calculated by hand; scaling cases use the larger graphs.
CASE_CATALOG: dict[str, dict[str, Any]] = {
    "baseline": {
        "description": "Normal traffic, open roads, and constant edge profiles.",
        "sizes": GRAPH_SIZES,
        "conditions": {"traffic_density": 40.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "none"},
    },
    "uniform_light": {
        "description": "Low traffic on every road; tests an overall ETA change.",
        "sizes": ("small",),
        "conditions": {"traffic_density": 10.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "none"},
    },
    "uniform_heavy": {
        "description": "High traffic on every road; tests an overall ETA change.",
        "sizes": ("small",),
        "conditions": {"traffic_density": 100.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "none"},
    },
    "rain_only": {
        "description": "Rain multiplier on every road with normal traffic.",
        "sizes": ("small",),
        "conditions": {"traffic_density": 40.0, "weather": "rain", "accident_severity": 0},
        "effect": {"kind": "none"},
    },
    "threshold_below": {
        "description": "Severity-1 accident on B->D; affected route remains faster.",
        "sizes": ("small",),
        "conditions": {"traffic_density": 40.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "target_accident", "severity": 1},
    },
    "threshold_at": {
        "description": "Severity-2 accident on B->D; competing routes tie.",
        "sizes": ("small",),
        "conditions": {"traffic_density": 40.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "target_accident", "severity": 2},
    },
    "threshold_above": {
        "description": "Severity-3 accident on B->D; alternate route is faster.",
        "sizes": ("small",),
        "conditions": {"traffic_density": 40.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "target_accident", "severity": 3},
    },
    "dynamic_congestion": {
        "description": "A selected road's density rises at 08:05.",
        "sizes": ("small", "medium", "large"),
        "conditions": {"traffic_density": 40.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "target_congestion", "start": CONDITION_CHANGE, "traffic_density": 100.0},
    },
    "temporary_closure": {
        "description": "B->D closes at 08:05 and reopens at 08:09, while the ambulance is approaching it.",
        "sizes": ("small",),
        "conditions": {"traffic_density": 40.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "target_closure", "close_at": CONDITION_CHANGE, "reopen_at": CONDITION_CHANGE + 4},
    },
    "permanent_closure": {
        "description": "A selected road closes at 08:05 and stays closed.",
        "sizes": ("small",),
        "conditions": {"traffic_density": 40.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "target_closure", "close_at": CONDITION_CHANGE, "reopen_at": None},
    },
    "critical_closure": {
        "description": "A full one-way cut is closed, making the destination unreachable.",
        "sizes": GRAPH_SIZES,
        "conditions": {"traffic_density": 40.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "critical_cut"},
    },
    "combined_conditions": {
        "description": "Heavy traffic and rain throughout, plus a localized severe accident.",
        "sizes": ("small", "medium", "large"),
        "conditions": {"traffic_density": 100.0, "weather": "rain", "accident_severity": 0},
        "effect": {"kind": "target_accident", "severity": 3},
    },
    "scaling_baseline": {
        "description": "Constant normal conditions for larger-network scaling comparisons.",
        "sizes": ("medium", "large"),
        "conditions": {"traffic_density": 40.0, "weather": "sunny", "accident_severity": 0},
        "effect": {"kind": "none"},
    },
}

CSV_FIELDS = [
    "scenario",
    "start_node",
    "destination_node",
    "departure_minute",
    "from_node",
    "to_node",
    "distance_km",
    "profile_start_min",
    "traffic_density",
    "weather",
    "accident_severity",
    "is_closed",
    "estimated_travel_min",
]


def make_grid(size: str) -> tuple[dict[tuple[str, str], float], str, str, int]:
    """Create a deterministic one-way grid and return roads and endpoints.

    Horizontal roads point east and vertical roads point south. The grid is a
    directed acyclic network: it provides many route alternatives while
    keeping the allowed direction of each road explicit.
    """
    if size == "small":
        return SMALL_ROADS.copy(), "S", "D", 0
    dimensions = {"medium": 6, "large": 10}
    if size not in dimensions:
        raise ValueError(f"Unknown graph size: {size}")
    width = dimensions[size]
    rng = random.Random(42 + width)
    roads: dict[tuple[str, str], float] = {}
    for row in range(width):
        for col in range(width):
            index = row * width + col
            here = f"N{index}"
            if col < width - 1:
                roads[(here, f"N{index + 1}")] = round(rng.uniform(1.0, 4.0), 2)
            if row < width - 1:
                roads[(here, f"N{index + width}")] = round(rng.uniform(1.0, 4.0), 2)
    return roads, "N0", f"N{width * width - 1}", width


def estimate_travel_time(
    distance_km: float,
    traffic_density: float,
    weather: str,
    accident_severity: int,
) -> float:
    """Apply the project rule-based formula to one open directed road."""
    if not math.isfinite(distance_km) or distance_km <= 0:
        raise ValueError("Road distance must be positive and finite.")
    if not math.isfinite(traffic_density) or traffic_density < 0:
        raise ValueError("Traffic density must be nonnegative and finite.")
    if weather not in WEATHER_MULTIPLIERS:
        raise ValueError(f"Unsupported weather condition: {weather}")
    if accident_severity not in ACCIDENT_MULTIPLIERS:
        raise ValueError(f"Unsupported accident severity: {accident_severity}")

    ideal_minutes = distance_km / BASE_SPEED_KMH * 60.0
    traffic_multiplier = 1.0 + TRAFFIC_COEFFICIENT * traffic_density
    estimate = (
        ideal_minutes
        * traffic_multiplier
        * WEATHER_MULTIPLIERS[weather]
        * ACCIDENT_MULTIPLIERS[accident_severity]
    )
    return round(estimate, 3)


def choose_target_edge(
    size: str, roads: dict[tuple[str, str], float], width: int
) -> tuple[str, str]:
    """Choose the edge used for localized changes in the scenario cases."""
    if size == "small":
        return ("B", "D")
    # Select a middle edge on the top-row eastbound corridor. On the prescribed
    # N0-to-bottom-right query, the vehicle reaches it after the 08:05 change.
    col = width // 2 - 1
    edge = (f"N{col}", f"N{col + 1}")
    if edge not in roads:
        raise ValueError(f"Chosen scenario edge {edge} is not in the graph.")
    return edge


def build_case(
    size: str, case: str
) -> tuple[list[dict[str, Any]], str, str, dict[str, Any]]:
    """Build route-ready time profiles for one graph and one test case."""
    if case not in CASE_CATALOG:
        raise ValueError(f"Unknown case: {case}")
    if size not in CASE_CATALOG[case]["sizes"]:
        allowed = ", ".join(CASE_CATALOG[case]["sizes"])
        raise ValueError(f"Case {case!r} supports graph sizes: {allowed}.")

    roads, start, destination, width = make_grid(size)
    for source, target_node in roads:
        if (target_node, source) in roads:
            raise ValueError(
                f"Graph {size!r} contains both {source}->{target_node} and "
                f"{target_node}->{source}; scenario graphs must be one-way."
            )
    expected_start, expected_destination = GRAPH_ENDPOINTS[size]
    if (start, destination) != (expected_start, expected_destination):
        raise ValueError(
            f"Endpoint mismatch for {size}: expected "
            f"{expected_start}->{expected_destination}, got {start}->{destination}."
        )
    target = choose_target_edge(size, roads, width)
    preset = CASE_CATALOG[case]
    base = {**preset["conditions"], "is_closed": False}
    effect = preset["effect"]
    affected_edges = {target}
    profiles: dict[tuple[str, str], list[dict[str, Any]]] = {}

    # Most cases begin with one profile point at 08:00 for every road.
    for edge in roads:
        conditions = dict(base)
        if effect["kind"] == "target_accident" and edge == target:
            conditions["accident_severity"] = effect["severity"]
        profiles[edge] = [{"start": PROFILE_START, **conditions}]

    # Conditions that change during a trip add later rows for only the roads
    # they affect. These rows become the edge's subsequent time intervals.
    if effect["kind"] == "target_congestion":
        profiles[target].append(
            {
                "start": effect["start"],
                **base,
                "traffic_density": effect["traffic_density"],
            }
        )
    elif effect["kind"] == "target_closure":
        profiles[target].append(
            {
                "start": effect["close_at"],
                **base,
                "is_closed": True,
            }
        )
        if effect["reopen_at"] is not None:
            profiles[target].append(
                {
                    # For the small graph, the ambulance reaches B->D at about
                    # 08:08:46 when departing at 08:03. Reopening at 08:09
                    # makes it actually encounter and wait through the closure.
                    "start": effect["reopen_at"],
                    **base,
                    "is_closed": False,
                }
            )
    elif effect["kind"] == "critical_cut":
        # Close every eastbound road crossing the middle column. With only
        # east/south arcs, this disconnects the start from the destination.
        if size == "small":
            cut_edges = [("A", "D"), ("B", "D"), ("C", "D")]
        else:
            cut_col = width // 2 - 1
            cut_edges = [
                (f"N{row * width + cut_col}", f"N{row * width + cut_col + 1}")
                for row in range(width)
            ]
        for edge in cut_edges:
            profiles[edge] = [{"start": PROFILE_START, **base, "is_closed": True}]
        affected_edges = set(cut_edges)

    # Convert condition records into the CSV format used by the routing code.
    rows: list[dict[str, Any]] = []
    for (source, target_node), distance in roads.items():
        for point in profiles[(source, target_node)]:
            closed = point["is_closed"]
            row = {
                "scenario": case,
                "start_node": start,
                "destination_node": destination,
                "departure_minute": DEPARTURE_MINUTE,
                "from_node": source,
                "to_node": target_node,
                "distance_km": distance,
                "profile_start_min": point["start"],
                "traffic_density": point["traffic_density"],
                "weather": point["weather"],
                "accident_severity": point["accident_severity"],
                "is_closed": closed,
                # The router reads this field. Closed intervals intentionally
                # have a blank estimate; the closure flag controls availability.
                "estimated_travel_min": "" if closed else estimate_travel_time(
                    distance,
                    point["traffic_density"],
                    point["weather"],
                    point["accident_severity"],
                ),
            }
            rows.append(row)

    validate_fifo(rows)
    metadata = {
        "case": case,
        "description": CASE_CATALOG[case]["description"],
        "graph_size": size,
        "node_count": len({n for edge in roads for n in edge}),
        "directed_edge_count": len(roads),
        "start": start,
        "destination": destination,
        "departure_minute": DEPARTURE_MINUTE,
        "affected_edges": ";".join(
            f"{source}->{target_node}" for source, target_node in sorted(affected_edges)
        ),
    }
    return rows, start, destination, metadata


def edge_arrival(rows: list[dict[str, Any]], entry_time: float) -> float:
    """Evaluate one edge profile using the router's closure-wait convention."""
    ordered = sorted(rows, key=lambda row: row["profile_start_min"])
    active_index = max(
        0,
        next(
            (i for i, row in enumerate(ordered) if row["profile_start_min"] > entry_time),
            len(ordered),
        ) - 1,
    )
    active = ordered[active_index]
    if not active["is_closed"]:
        return entry_time + float(active["estimated_travel_min"])
    for future in ordered[active_index + 1 :]:
        if not future["is_closed"]:
            return float(future["profile_start_min"]) + float(future["estimated_travel_min"])
    return math.inf


def validate_fifo(rows: list[dict[str, Any]]) -> None:
    """Reject a generated profile if its arrival function violates FIFO."""
    by_edge: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        by_edge.setdefault((row["from_node"], row["to_node"]), []).append(row)
    epsilon = 1e-7
    for edge, profile in by_edge.items():
        profile.sort(key=lambda row: row["profile_start_min"])
        starts = [row["profile_start_min"] for row in profile]
        if len(starts) != len(set(starts)):
            raise ValueError(f"Duplicate profile start for road {edge}.")
        for boundary in starts[1:]:
            arrival_before = edge_arrival(profile, boundary - epsilon)
            arrival_at = edge_arrival(profile, boundary)
            if arrival_at + 1e-8 < arrival_before:
                raise ValueError(
                    f"Generated FIFO violation on {edge} at minute {boundary}: "
                    f"arrival changes from {arrival_before} to {arrival_at}."
                )


def write_case_csv(size: str, case: str) -> tuple[Path, dict[str, Any]]:
    """Generate one case and save its route-ready edge-profile CSV."""
    rows, _start, _destination, metadata = build_case(size, case)
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIRECTORY / f"{case}_{size}.csv"
    with output_path.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    metadata["csv_path"] = str(output_path)
    metadata["profile_rows"] = len(rows)
    return output_path, metadata


def write_manifest(records: list[dict[str, Any]]) -> Path:
    """Save a compact index of generated files and their fixed route queries."""
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    manifest_path = OUTPUT_DIRECTORY / "scenario_manifest.csv"
    fields = [
        "case", "description", "graph_size", "node_count",
        "directed_edge_count", "start", "destination", "departure_minute",
        "affected_edges", "profile_rows", "csv_path",
    ]
    with manifest_path.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=fields)
        writer.writeheader()
        for record in records:
            writer.writerow({key: record.get(key, "") for key in fields})
    return manifest_path


def choose_from_menu(title: str, options: list[str]) -> str:
    """Display a numbered menu and return a validated option."""
    print(f"\n{title}")
    for index, option in enumerate(options, start=1):
        print(f"  {index}. {option}")
    while True:
        answer = input("Enter number: ").strip()
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        print(f"Please enter a number from 1 to {len(options)}.")


def show_generated(path: Path, metadata: dict[str, Any]) -> None:
    """Print the generated dataset summary and matching router command."""
    print(f"\nCreated: {path}")
    print(f"Case: {metadata['case']} — {metadata['description']}")
    print(
        f"Graph: {metadata['graph_size']}, {metadata['node_count']} intersections, "
        f"{metadata['directed_edge_count']} one-way roads"
    )
    print(f"Start/destination: {metadata['start']} -> {metadata['destination']}")
    print(f"Affected edge(s): {metadata['affected_edges']}; profile rows: {metadata['profile_rows']}")
    print("Run the routing algorithms with:")
    print(
        "python outputs/routing_simulation.py "
        f'"{path}" --start {metadata["start"]} '
        f'--destination {metadata["destination"]} '
        f'--departure-minute {metadata["departure_minute"]} '
        f'--results-csv outputs/algorithm_analysis_{metadata["case"]}_{metadata["graph_size"]}.csv'
    )


def run_single() -> None:
    """Ask for one named test case and a compatible graph size."""
    case = choose_from_menu("Select a test case:", list(CASE_CATALOG))
    size = choose_from_menu(
        "Select a graph size:", list(CASE_CATALOG[case]["sizes"])
    )
    path, metadata = write_case_csv(size, case)
    manifest = write_manifest([metadata])
    show_generated(path, metadata)
    print(f"Scenario manifest: {manifest}")


def run_all() -> None:
    """Generate the curated experiment matrix defined by each case's sizes."""
    generated = 0
    manifest_records: list[dict[str, Any]] = []
    for case, specification in CASE_CATALOG.items():
        for size in specification["sizes"]:
            path, metadata = write_case_csv(size, case)
            manifest_records.append(metadata)
            print(f"Created {path.name}: {metadata['node_count']} nodes, "
                  f"{metadata['directed_edge_count']} roads, {metadata['profile_rows']} profile rows; "
                  f"query {metadata['start']}->{metadata['destination']} "
                  f"at minute {metadata['departure_minute']}")
            generated += 1
    manifest = write_manifest(manifest_records)
    print(f"\nGenerated {generated} case CSV files in {OUTPUT_DIRECTORY}")
    print(f"Scenario manifest: {manifest}")
    print(
        "Run the routing script on each CSV with its printed start/destination "
        "and departure minute; generation and algorithm analysis are separate steps."
    )


def main() -> None:
    print("Ambulance routing test-case CSV generator")
    print("1. Generate one case")
    print("2. Generate the full curated case set")
    mode = input("Choose 1 or 2: ").strip()
    if mode == "1":
        run_single()
    elif mode == "2":
        run_all()
    else:
        raise ValueError("Choose 1 for one case or 2 for the full case set.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}")
        raise SystemExit(1)