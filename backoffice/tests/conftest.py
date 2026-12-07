import os

# The web app refuses to start without a session secret; set one before app.main is imported.
os.environ.setdefault("SESSION_SECRET", "test-session-secret")
