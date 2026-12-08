from importlib import import_module
from pathlib import Path
import sys

ROOT = Path(__file__).parent
DATA = ROOT / "vocabulary_data"
modules = sorted(p.stem for p in DATA.glob("*.py") if p.name != "__init__.py")
errors = []
for module_name in modules:
    module = import_module(f"vocabulary_data.{module_name}")
    words = module.WORDS
    if len(words) != 100:
        errors.append(f"{module_name}: expected 100, got {len(words)}")
    seen = set()
    for index, row in enumerate(words, 1):
        if len(row) != 6 or any(not str(value).strip() for value in (row[0], row[2], row[3], row[4], row[5])):
            errors.append(f"{module_name} row {index}: missing required field")
        key = str(row[0]).casefold()
        if key in seen:
            errors.append(f"{module_name}: duplicate word {row[0]}")
        seen.add(key)
if errors:
    print("VALIDATION FAILED")
    print("\n".join(errors))
    sys.exit(1)
print(f"VALIDATION PASSED: {len(modules)} topics, {len(modules) * 100} entries")
