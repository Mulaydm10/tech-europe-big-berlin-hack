import os

os.environ.setdefault("FIXFLOW_DATA", "synthetic")  # unit tests run on the small synthetic world
os.environ.setdefault("OPENJEV", "0")  # unit tests never call the live OpenJev service
