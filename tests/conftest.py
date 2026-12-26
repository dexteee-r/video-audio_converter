"""Keep the tests away from the real user data (settings, history, logs)."""

import os
import tempfile

# Set before anything imports youtube_converter, which opens its log file there.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ytc-tests-")
