"""Every test run gets its own empty AFH folder.

AFH opens its database and settings when its modules load (the shared engine the API serves), so without this a test
that goes through the API would write into the real ~/.afh of whoever runs the suite. Set before any test imports afh."""
import os
import tempfile

os.environ["AFH_HOME"] = tempfile.mkdtemp(prefix="afh-tests-")
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
