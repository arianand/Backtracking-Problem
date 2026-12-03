# SECTION 1: Import libraries and load experimental results

import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path

# Locate the main project folder
PROJECT_FOLDER = Path(__file__).resolve().parent

# Locate the master experimental results CSV
RESULTS_PATH = (
    PROJECT_FOLDER / "experiment_results" / "routing_results.csv"
)

# Create a folder for analysis outputs
ANALYSIS_FOLDER = PROJECT_FOLDER / "analysis_results"
ANALYSIS_FOLDER.mkdir(exist_ok=True)

# Load the experimental results
df = pd.read_csv(RESULTS_PATH)

# Check the dimensions of the dataset
print("Dataset loaded successfully.")
print("Total records:", len(df))
print("Total columns:", len(df.columns))

# Display the available column names
print("\nDataset columns:")

for column in df.columns:
    print(column)

# Display the first five records
print("\nFirst five records:")
print(df.head())

# SECTION 2: Validate and prepare the data

print("\n--- DATA VALIDATION ---")

# Check the number of unique scenario types
print("Unique scenario types:", df["case"].nunique())

# Check the number of scenario datasets
print(
    "Unique scenario datasets:",
    df[["case", "graph_size"]].drop_duplicates().shape[0]
)

# Check the available graph sizes
print("\nGraph sizes:")
print(df["graph_size"].value_counts())

# Check the number of results for each algorithm
print("\nAlgorithm counts:")
print(df["algorithm"].value_counts())

# Check whether each algorithm reached the destination
print("\nDestination reachability:")
print(
    df.groupby("algorithm")["reached_destination"].value_counts()
)

# Isolate the backtracking results
backtracking_results = df[
    df["algorithm"] == "backtracking"
].copy()

# Check whether backtracking completed its search
print("\nBacktracking completion status:")
print(backtracking_results["complete"].value_counts(dropna=False))

# Identify incomplete backtracking experiments
incomplete_backtracking = backtracking_results[
    backtracking_results["complete"] == False
]

print("\nIncomplete backtracking experiments:")
print(
    incomplete_backtracking[
        ["case", "graph_size", "recursive_calls",
         "reached_destination", "journey_time_min"]
    ].to_string(index=False)
)

# Check the small baseline results
baseline_small = df[
    (df["case"] == "baseline") &
    (df["graph_size"] == "small")
]

print("\nSmall baseline results:")
print(
    baseline_small[
        ["algorithm", "path", "journey_time_min",
         "runtime_median_ms"]
    ].to_string(index=False)
)

# SECTION 3: Analyze journey times

print("\n--- JOURNEY TIME ANALYSIS ---")

# Compare journey times across all scenarios and algorithms
journey_comparison = df.pivot(
    index=["case", "graph_size"],
    columns="algorithm",
    values="journey_time_min"
)

# Arrange algorithms in a consistent order
journey_comparison = journey_comparison[
    [
        "time_dependent_dijkstra",
        "static_dijkstra_replay",
        "backtracking"
    ]
]

# Display the journey time comparison
print("\nJourney time comparison (minutes):")
print(journey_comparison.round(3).to_string())

# Calculate the time saved by time-dependent Dijkstra
# compared with static Dijkstra
journey_comparison["time_saved_vs_static_min"] = (
    journey_comparison["static_dijkstra_replay"]
    - journey_comparison["time_dependent_dijkstra"]
)

# Calculate the time saved compared with backtracking
journey_comparison["time_saved_vs_backtracking_min"] = (
    journey_comparison["backtracking"]
    - journey_comparison["time_dependent_dijkstra"]
)

# Display the time differences
print("\nJourney time differences (minutes):")
print(
    journey_comparison[
        [
            "time_saved_vs_static_min",
            "time_saved_vs_backtracking_min"
        ]
    ].round(3).to_string()
)

# Export the journey time comparison
journey_comparison.to_csv(
    ANALYSIS_FOLDER / "journey_time_comparison.csv"
)

print("\nJourney time comparison CSV saved successfully.")

# SECTION 4: Analyze computational runtimes

print("\n--- COMPUTATIONAL RUNTIME ANALYSIS ---")

# Compare computational runtimes for every experiment
runtime_comparison = df.pivot(
    index=["case", "graph_size"],
    columns="algorithm",
    values="runtime_median_ms"
)

# Arrange algorithms in a consistent order
runtime_comparison = runtime_comparison[
    [
        "time_dependent_dijkstra",
        "static_dijkstra_replay",
        "backtracking"
    ]
]

# Display runtime comparison
print("\nRuntime comparison (milliseconds):")
print(runtime_comparison.round(4).to_string())

# Select baseline experiments for scalability analysis
scaling_results = df[df["case"] == "baseline"]

# Compare runtime as graph size increases
scaling_runtime = scaling_results.pivot(
    index="graph_size",
    columns="algorithm",
    values="runtime_median_ms"
)

# Arrange graph sizes from smallest to largest
scaling_runtime = scaling_runtime.reindex(
    ["small", "medium", "large"]
)

# Arrange algorithms in a consistent order
scaling_runtime = scaling_runtime[
    [
        "time_dependent_dijkstra",
        "static_dijkstra_replay",
        "backtracking"
    ]
]

print("\nBaseline runtime scalability (milliseconds):")
print(scaling_runtime.round(4).to_string())

# Calculate backtracking runtime relative to TD Dijkstra
scaling_runtime["backtracking_runtime_ratio"] = (
    scaling_runtime["backtracking"]
    / scaling_runtime["time_dependent_dijkstra"]
)

print("\nBacktracking runtime relative to TD Dijkstra:")
print(
    scaling_runtime["backtracking_runtime_ratio"]
    .round(2).to_string()
)

# Export runtime comparisons
runtime_comparison.to_csv(
    ANALYSIS_FOLDER / "runtime_comparison.csv"
)

scaling_runtime.to_csv(
    ANALYSIS_FOLDER / "runtime_scalability.csv"
)

print("\nRuntime analysis CSV files saved successfully.")

# SECTION 5: Analyze computational operation counts

print("\n--- COMPUTATIONAL OPERATION ANALYSIS ---")

# Compare the number of edges scanned by each algorithm
edge_scan_comparison = df.pivot(
    index=["case", "graph_size"],
    columns="algorithm",
    values="edge_scans"
)

# Arrange algorithms in a consistent order
edge_scan_comparison = edge_scan_comparison[
    [
        "time_dependent_dijkstra",
        "static_dijkstra_replay",
        "backtracking"
    ]
]

print("\nEdge scan comparison:")
print(edge_scan_comparison.to_string())

# Compare edge scans as graph size increases
scaling_edge_scans = scaling_results.pivot(
    index="graph_size",
    columns="algorithm",
    values="edge_scans"
)

# Arrange graph sizes
scaling_edge_scans = scaling_edge_scans.reindex(
    ["small", "medium", "large"]
)

# Arrange algorithms
scaling_edge_scans = scaling_edge_scans[
    [
        "time_dependent_dijkstra",
        "static_dijkstra_replay",
        "backtracking"
    ]
]

print("\nBaseline edge scan scalability:")
print(scaling_edge_scans.to_string())

# Calculate backtracking edge scans relative to TD Dijkstra
scaling_edge_scans["backtracking_edge_scan_ratio"] = (
    scaling_edge_scans["backtracking"]
    / scaling_edge_scans["time_dependent_dijkstra"]
)

print("\nBacktracking edge scans relative to TD Dijkstra:")
print(
    scaling_edge_scans["backtracking_edge_scan_ratio"]
    .round(2).to_string()
)

# Examine backtracking recursive calls
print("\nBacktracking recursive calls:")

print(
    backtracking_results[
        [
            "case",
            "graph_size",
            "recursive_calls",
            "complete"
        ]
    ].to_string(index=False)
)

# Examine Dijkstra-specific operation counts
dijkstra_results = df[
    df["algorithm"] != "backtracking"
].copy()

print("\nDijkstra operation counts:")

print(
    dijkstra_results[
        [
            "case",
            "graph_size",
            "algorithm",
            "settled_nodes",
            "edge_scans",
            "successful_relaxations"
        ]
    ].to_string(index=False)
)

# Export operation count analysis
edge_scan_comparison.to_csv(
    ANALYSIS_FOLDER / "edge_scan_comparison.csv"
)

scaling_edge_scans.to_csv(
    ANALYSIS_FOLDER / "edge_scan_scalability.csv"
)

backtracking_results[
    ["case", "graph_size", "recursive_calls", "complete"]
].to_csv(
    ANALYSIS_FOLDER / "backtracking_operations.csv",
    index=False
)

dijkstra_results[
    [
        "case",
        "graph_size",
        "algorithm",
        "settled_nodes",
        "edge_scans",
        "successful_relaxations"
    ]
].to_csv(
    ANALYSIS_FOLDER / "dijkstra_operations.csv",
    index=False
)

print("\nOperation analysis CSV files saved successfully.")

# SECTION 6: Analyze individual experimental objectives

print("\n--- EXPERIMENTAL OBJECTIVE ANALYSIS ---")

# Define the scenarios associated with each objective
objectives = {
    "1_baseline": [
        "baseline"
    ],

    "2_condition_sensitivity": [
        "baseline",
        "uniform_light",
        "uniform_heavy",
        "rain_only"
    ],

    "3_route_choice_threshold": [
        "baseline",
        "threshold_below",
        "threshold_at",
        "threshold_above"
    ],

    "4_dynamic_congestion": [
        "baseline",
        "dynamic_congestion"
    ],

    "5_temporary_closure": [
        "baseline",
        "temporary_closure"
    ],

    "6_permanent_closure": [
        "baseline",
        "permanent_closure"
    ],

    "7_critical_closure": [
        "critical_closure"
    ],

    "8_network_scalability": [
        "baseline",
        "scaling_baseline"
    ],

    "9_combined_conditions": [
        "baseline",
        "combined_conditions"
    ]
}

# Create a folder for objective-specific results
OBJECTIVES_FOLDER = ANALYSIS_FOLDER / "objectives"
OBJECTIVES_FOLDER.mkdir(exist_ok=True)

# Select the measurements needed for objective analysis
objective_columns = [
    "case",
    "graph_size",
    "algorithm",
    "path",
    "journey_time_min",
    "reached_destination",
    "runtime_median_ms",
    "edge_scans",
    "recursive_calls",
    "complete"
]

# Analyze each experimental objective
for objective, cases in objectives.items():

    # Select the relevant scenario results
    objective_results = df[
        df["case"].isin(cases)
    ].copy()

    # Restrict small-network objectives to the small graph
    if objective in [
        "2_condition_sensitivity",
        "3_route_choice_threshold",
        "5_temporary_closure",
        "6_permanent_closure"
    ]:
        objective_results = objective_results[
            objective_results["graph_size"] == "small"
        ]

    # Select the relevant measurements
    objective_results = objective_results[objective_columns]

    # Display the objective results
    print(f"\n--- {objective.upper()} ---")
    print(objective_results.to_string(index=False))

    # Export the objective-specific results
    objective_results.to_csv(
        OBJECTIVES_FOLDER / f"{objective}.csv",
        index=False
    )

print("\nAll nine experimental objectives exported successfully.")

# SECTION 7: Generate experimental graphs

print("\n--- GRAPH GENERATION ---")

# Create a folder for the generated graphs
GRAPHS_FOLDER = ANALYSIS_FOLDER / "graphs"
GRAPHS_FOLDER.mkdir(exist_ok=True)

# Define readable algorithm names
algorithm_names = {
    "time_dependent_dijkstra": "Time-dependent Dijkstra",
    "static_dijkstra_replay": "Static Dijkstra",
    "backtracking": "Backtracking"
}

# Define consistent colors for the algorithms
algorithm_colors = [
    "seagreen",
    "steelblue",
    "darkorange"
]


# GRAPH 1: Uniform condition sensitivity

condition_cases = [
    "uniform_light",
    "baseline",
    "uniform_heavy",
    "rain_only"
]

condition_results = journey_comparison.loc[
    [(case, "small") for case in condition_cases],
    "time_dependent_dijkstra"
]

condition_results.index = [
    "Light traffic",
    "Normal traffic",
    "Heavy traffic",
    "Rain"
]

plt.figure(figsize=(9, 5))

condition_results.plot(
    kind="bar",
    color="steelblue",
    rot=0
)

plt.title("Effect of Road Conditions on Ambulance Journey Time")
plt.xlabel("Road condition")
plt.ylabel("Estimated journey time (minutes)")
plt.grid(axis="y", alpha=0.3)
plt.tight_layout()

plt.savefig(
    GRAPHS_FOLDER / "01_condition_sensitivity.png",
    dpi=300
)

plt.close()


# GRAPH 2: Route-choice threshold

threshold_cases = [
    "baseline",
    "threshold_below",
    "threshold_at",
    "threshold_above"
]

threshold_results = journey_comparison.loc[
    [(case, "small") for case in threshold_cases],
    "time_dependent_dijkstra"
]

plt.figure(figsize=(9, 5))

plt.plot(
    [0, 1, 2, 3],
    threshold_results.values,
    marker="o",
    color="seagreen"
)

plt.axvline(
    x=2,
    linestyle="--",
    color="gray",
    label="Route-choice threshold"
)

plt.title("Effect of Accident Severity on Route Selection")
plt.xlabel("Accident severity")
plt.ylabel("Estimated journey time (minutes)")
plt.xticks([0, 1, 2, 3])
plt.grid(alpha=0.3)
plt.legend()
plt.tight_layout()

plt.savefig(
    GRAPHS_FOLDER / "02_route_choice_threshold.png",
    dpi=300
)

plt.close()


# GRAPH 3: Dynamic congestion

dynamic_results = journey_comparison.loc[
    ("dynamic_congestion", "small"),
    list(algorithm_names.keys())
]

dynamic_results.index = [
    algorithm_names[algorithm]
    for algorithm in dynamic_results.index
]

plt.figure(figsize=(9, 5))

dynamic_results.plot(
    kind="bar",
    color=algorithm_colors,
    rot=0
)

plt.title("Algorithm Comparison Under Dynamic Congestion")
plt.ylabel("Estimated journey time (minutes)")
plt.grid(axis="y", alpha=0.3)
plt.tight_layout()

plt.savefig(
    GRAPHS_FOLDER / "03_dynamic_congestion.png",
    dpi=300
)

plt.close()


# GRAPH 4: Road closure reachability

closure_results = df[
    (df["graph_size"] == "small") &
    (df["case"].isin([
        "baseline",
        "temporary_closure",
        "permanent_closure",
        "critical_closure"
    ]))
]

closure_comparison = closure_results.pivot(
    index="case",
    columns="algorithm",
    values="reached_destination"
)

closure_comparison = closure_comparison.reindex([
    "baseline",
    "temporary_closure",
    "permanent_closure",
    "critical_closure"
])

closure_comparison = closure_comparison[
    list(algorithm_names.keys())
]

closure_comparison = closure_comparison.astype(int)

closure_comparison = closure_comparison.rename(
    columns=algorithm_names
)

closure_comparison.index = [
    "Baseline",
    "Temporary closure",
    "Permanent closure",
    "Critical closure"
]

closure_comparison.plot(
    kind="bar",
    figsize=(11, 6),
    color=algorithm_colors,
    rot=0
)

plt.title("Destination Reachability Under Road Closures")
plt.xlabel("Scenario")
plt.ylabel("Destination reachability")
plt.yticks([0, 1], ["Unreachable", "Reached"])
plt.ylim(0, 1.2)
plt.legend()
plt.tight_layout()

plt.savefig(
    GRAPHS_FOLDER / "04_closure_reachability.png",
    dpi=300
)

plt.close()


# GRAPH 5: Computational runtime scalability

runtime_graph = scaling_runtime[
    list(algorithm_names.keys())
].rename(columns=algorithm_names)

runtime_graph.plot(
    kind="line",
    marker="o",
    figsize=(9, 5),
    color=algorithm_colors
)

plt.yscale("log")
plt.title("Computational Runtime Scalability")
plt.xlabel("Network size")
plt.ylabel("Median runtime (ms, logarithmic scale)")
plt.grid(alpha=0.3)
plt.legend()
plt.figtext(
    0.5, 0.01,
    "Large-network backtracking reached its recursive-call limit.",
    ha="center",
    fontsize=9
)
plt.tight_layout(rect=[0, 0.04, 1, 1])

plt.savefig(
    GRAPHS_FOLDER / "05_runtime_scalability.png",
    dpi=300
)

plt.close()


# GRAPH 6: Edge scan scalability

edge_scan_graph = scaling_edge_scans[
    list(algorithm_names.keys())
].rename(columns=algorithm_names)

edge_scan_graph.plot(
    kind="bar",
    figsize=(9, 5),
    color=algorithm_colors,
    rot=0
)

plt.yscale("log")
plt.title("Edge Scan Scalability")
plt.xlabel("Network size")
plt.ylabel("Edge scans (logarithmic scale)")
plt.grid(axis="y", alpha=0.3)
plt.legend()
plt.figtext(
    0.5, 0.01,
    "Large-network backtracking reached its recursive-call limit.",
    ha="center",
    fontsize=9
)
plt.tight_layout(rect=[0, 0.04, 1, 1])

plt.savefig(
    GRAPHS_FOLDER / "06_edge_scan_scalability.png",
    dpi=300
)

plt.close()


# GRAPH 7: Experimental results visualization

combined_results = df[
    (df["algorithm"] == "time_dependent_dijkstra") &
    (df["case"].isin([
        "baseline",
        "combined_conditions"
    ]))
]

combined_comparison = combined_results.pivot(
    index="graph_size",
    columns="case",
    values="journey_time_min"
)

combined_comparison = combined_comparison.reindex(
    ["small", "medium", "large"]
)

combined_comparison = combined_comparison[
    ["baseline", "combined_conditions"]
]

combined_comparison.columns = [
    "Baseline",
    "Combined adverse conditions"
]

combined_comparison.plot(
    kind="bar",
    figsize=(9, 5),
    color=["steelblue", "darkorange"],
    rot=0
)

plt.title("Impact of Combined Adverse Road Conditions")
plt.xlabel("Network size")
plt.ylabel("Estimated journey time (minutes)")
plt.grid(axis="y", alpha=0.3)
plt.legend()
plt.tight_layout()

plt.savefig(
    GRAPHS_FOLDER / "07_combined_conditions.png",
    dpi=300
)

plt.close()


# GRAPH 8: Backtracking search completion

completion_counts = (
    backtracking_results["complete"]
    .value_counts()
    .reindex([True, False], fill_value=0)
)

plt.figure(figsize=(7, 6))

plt.pie(
    completion_counts.values,
    labels=["Completed", "Incomplete"],
    autopct="%1.1f%%",
    colors=["seagreen", "darkorange"],
    startangle=90
)

plt.title("Backtracking Search Completion Across 22 Datasets")
plt.tight_layout()

plt.savefig(
    GRAPHS_FOLDER / "08_backtracking_completion.png",
    dpi=300
)

plt.close()


# Confirm that graph generation is complete

print("\nGenerated graph files:")

for graph_file in sorted(GRAPHS_FOLDER.glob("*.png")):
    print(graph_file.name)

print("\nAll experimental graphs generated successfully.")