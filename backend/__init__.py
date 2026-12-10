"""Plus100 backend.

The numeric libraries start one worker thread per processor they can see. On a
small shared host that is dozens of threads fighting over a sliver of one core
(and each takes memory), which turns a millisecond solve into seconds. One
thread is right for the small matrices this code solves; it must be set before
numpy is first imported, so it lives here.
"""
import os

for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")
