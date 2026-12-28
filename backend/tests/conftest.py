import os
import sys
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "2")  # tests run in parallel processes; more threads only compete
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))
