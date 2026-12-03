# This program runs the scenarios

import csv
import subprocess
import sys
from pathlib import Path

# Locate the main project folder
PROJECT_FOLDER = Path(__file__).resolve().parent

# Locate the scenario manifest
MANIFEST_PATH = PROJECT_FOLDER / "scenario_case_csvs" / "scenario_manifest.csv"

# Locate the routing algorithm script
ROUTING_SCRIPT = PROJECT_FOLDER / "routing_simulation_csv.py"

# Create a folder for experimental results
RESULTS_FOLDER = PROJECT_FOLDER / "experiment_results"
RESULTS_FOLDER.mkdir(exist_ok=True)

# Number of repetitions for each routing algorithm
REPEATS = 5

# Check that the required files exist
print("Scenario manifest exists:", MANIFEST_PATH.exists())
print("Routing script exists:", ROUTING_SCRIPT.exists())
print("Results folder exists:", RESULTS_FOLDER.exists())

# SECTION 2: Read the scenario manifest

# Create a list to store all scenarios
scenarios = []

# Open and read the scenario manifest
with open(MANIFEST_PATH, "r", newline="", encoding="utf-8") as file:
    reader = csv.DictReader(file)

    for row in reader:
        scenarios.append(row)

# Check the total number of scenarios
print("\nTotal scenario datasets:", len(scenarios))

# Display the information for each scenario
for scenario in scenarios:
    print(
        scenario["case"],
        scenario["graph_size"],
        scenario["start"],
        scenario["destination"],
        scenario["departure_minute"]
    )

    # SECTION 3: Execute the routing algorithms

# Loop through each scenario in the manifest
for scenario in scenarios:

    # Retrieve scenario information
    case = scenario["case"]
    graph_size = scenario["graph_size"]
    start = scenario["start"]
    destination = scenario["destination"]
    departure = scenario["departure_minute"]
    csv_path = scenario["csv_path"]

    # Define the output CSV file for this experiment
    results_path = RESULTS_FOLDER / f"{case}_{graph_size}_results.csv"

    print(f"\nRunning experiment: {case} - {graph_size}")

    # Build the command to execute the routing script
    command = [
        sys.executable,
        str(ROUTING_SCRIPT),
        csv_path,
        "--start", start,
        "--destination", destination,
        "--departure-minute", departure,
        "--scenario", case,
        "--repeats", str(REPEATS),
        "--results-csv", str(results_path)
    ]

    # Execute the routing algorithms
    subprocess.run(command, check=True)

print("\nAll routing experiments completed.")

# SECTION 4: Collect experimental measurements

# Create a list to store all algorithm results
all_results = []

# Loop through each scenario
for scenario in scenarios:

    case = scenario["case"]
    graph_size = scenario["graph_size"]

    # Locate the results CSV for this experiment
    results_path = RESULTS_FOLDER / f"{case}_{graph_size}_results.csv"

    # Read the algorithm results
    with open(results_path, "r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)

        for row in reader:

            # Add scenario information
            row["case"] = case
            row["graph_size"] = graph_size

            # Retrieve departure and arrival times
            departure = float(row["departure_minute"])
            arrival = float(row["arrival_minute"])

            # Check whether the destination was reached
            if arrival == float("inf"):
                row["reached_destination"] = False
                row["journey_time_min"] = ""
            else:
                row["reached_destination"] = True
                row["journey_time_min"] = round(arrival - departure, 3)

            # Convert runtime from seconds to milliseconds
            row["runtime_median_ms"] = (
                float(row["runtime_median_seconds"]) * 1000
            )

            # Store the result
            all_results.append(row)

# Check the total number of collected results
print("\nTotal algorithm results collected:", len(all_results))

# Display the first three results
for result in all_results[:3]:
    print(
        result["case"],
        result["graph_size"],
        result["algorithm"],
        result["journey_time_min"],
        result["runtime_median_ms"]
    )

    # SECTION 5: Combine and export results

# Define the master results CSV file
MASTER_RESULTS_PATH = RESULTS_FOLDER / "routing_results.csv"

# Collect all column names from the algorithm results
fieldnames = []

for result in all_results:
    for column in result:
        if column not in fieldnames:
            fieldnames.append(column)

# Write all algorithm results into one CSV file
with open(MASTER_RESULTS_PATH, "w", newline="", encoding="utf-8") as file:
    writer = csv.DictWriter(file, fieldnames=fieldnames)

    # Write the column headers
    writer.writeheader()

    # Write all algorithm result records
    writer.writerows(all_results)

# Confirm that the master results file was created
print("\nMaster results CSV created successfully.")
print("Total records exported:", len(all_results))
print("Total columns:", len(fieldnames))
print("File location:", MASTER_RESULTS_PATH)

# SECTION 6: Validate the experimental results

# Define the expected algorithms
expected_algorithms = [
    "time_dependent_dijkstra",
    "static_dijkstra_replay",
    "backtracking"
]

# Calculate the expected number of results
expected_results = len(scenarios) * len(expected_algorithms)

print("\n--- EXPERIMENT VALIDATION ---")

# Check the total number of results
print("Expected results:", expected_results)
print("Actual results:", len(all_results))

# Check the number of results for each algorithm
for algorithm in expected_algorithms:

    count = sum(
        1 for result in all_results
        if result["algorithm"] == algorithm
    )

    print(algorithm, ":", count)

# Check that each scenario has all three algorithms
validation_passed = len(all_results) == expected_results

for scenario in scenarios:

    matching_results = [
        result for result in all_results
        if result["case"] == scenario["case"]
        and result["graph_size"] == scenario["graph_size"]
    ]

    actual_algorithms = [
        result["algorithm"] for result in matching_results
    ]

    if sorted(actual_algorithms) != sorted(expected_algorithms):
        validation_passed = False
        print("Missing or duplicate results:",
              scenario["case"], scenario["graph_size"])

# Display the final validation status
if validation_passed:
    print("\nValidation passed: All experiments are accounted for.")
else:
    print("\nValidation failed: Check experimental results.")