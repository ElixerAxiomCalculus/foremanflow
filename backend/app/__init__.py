import os

# Read by the maths library when it loads; each thread would reserve memory in every worker.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
