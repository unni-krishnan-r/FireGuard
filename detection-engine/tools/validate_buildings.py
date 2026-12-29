"""Validate an offline inventory. Output only counts, never configuration or credentials."""
import sys
from pathlib import Path
from detection_engine.building_bridge import routes

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Supply one public binding inventory JSON file.")
    try:
        bindings = routes(Path(sys.argv[1]).read_bytes())
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        sys.exit("Invalid or inconsistent offline inventory. No action taken.")
    print(f"Valid offline inventory. {len({b.site for b in bindings.values()})} buildings, "
          f"{len(bindings)} independent gateways. Publication disabled. Push dry-run only.")
