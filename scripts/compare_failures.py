with open("baseline_failures.txt", encoding="utf-8") as f:
    baseline = set(line.strip() for line in f if line.strip())

with open("current_failures.txt", encoding="utf-8") as f:
    current = set(line.strip() for line in f if line.strip())

both = sorted(baseline & current)
new_failures = sorted(current - baseline)
fixed = sorted(baseline - current)

print(f"Total baseline failures: {len(baseline)}")
print(f"Total current failures: {len(current)}")
print(f"\n(a) Failures in both: {len(both)}")
print(f"(b) New failures (only in current): {len(new_failures)}")
print(f"(c) Fixed failures (only in baseline): {len(fixed)}")

if fixed:
    print("\n--- (c) FIXED IN CURRENT ---")
    for t in fixed:
        print(f"  [FIXED] {t}")

if new_failures:
    print("\n--- (b) NEW FAILURES IN CURRENT ---")
    for t in new_failures:
        print(f"  [NEW FAIL] {t}")
