import os
import subprocess
import sys

target_dir = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.getcwd()
output_file = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else "failures.txt"
python_exe = sys.executable

print(f"Running pytest in {target_dir}...")
# Run pytest with -q -p no:cacheprovider --tb=no -rf
cmd = [
    python_exe,
    "-m",
    "pytest",
    "-q",
    "-p",
    "no:cacheprovider",
    "--tb=no",
    "-rf",
]

result = subprocess.run(cmd, cwd=target_dir, capture_output=True, text=True, encoding="utf-8")
print(f"Exit code: {result.returncode}")

failed_nodes = set()
for line in result.stdout.splitlines():
    line_clean = line.strip()
    if line_clean.startswith("FAILED "):
        # Format: FAILED tests/path/to/test.py::test_name - ...
        parts = line_clean.split(" ", 2)
        if len(parts) >= 2:
            node_id = parts[1]
            failed_nodes.add(node_id)

sorted_nodes = sorted(failed_nodes)
print(f"Total failed tests found: {len(sorted_nodes)}")

with open(output_file, "w", encoding="utf-8") as f:
    for node in sorted_nodes:
        f.write(f"{node}\n")

print(f"Saved {len(sorted_nodes)} failures to {output_file}")
