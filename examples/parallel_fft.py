# examples/parallel_fft.py
# --------------------------------------------------------------
#  EXACTLY like streaming_merge.py — but with TTExecTime
# --------------------------------------------------------------

from ticktalkpython.SQ import SQify, GRAPHify
import numpy as np

# ------------------------------------------------------------------
# 1. SQify with TTExecTime — ONE decorator, ONE argument
# ------------------------------------------------------------------
@SQify(TTExecTime={
    "pi_kitchen":  0.008,   # 8ms
    "pi_bedroom":  0.008,
    "server_main": 0.002    # 2ms
})
def generate_signal(freq, duration=1.0, sample_rate=1024):
    t = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
    signal = np.sin(2 * np.pi * freq * t) + 0.5 * np.random.randn(len(t))
    return signal.tolist()

@SQify(TTExecTime={
    "pi_kitchen":  0.120,   # 120ms
    "pi_bedroom":  0.120,
    "server_main": 0.012    # 12ms
})
def compute_fft(signal, n_fft=1024):
    for _ in range(50):
        fft = np.fft.fft(signal[:n_fft])
    return [abs(x) for x in fft[:n_fft//2]]

@SQify(TTExecTime={
    "pi_kitchen":  0.005,
    "pi_bedroom":  0.005,
    "server_main": 0.0005
})
def find_peak(fft_magnitude):
    return int(np.argmax(fft_magnitude))

@SQify(TTExecTime={
    "pi_kitchen":  0.001,
    "pi_bedroom":  0.001,
    "server_main": 0.0001
})
def merge_results(p1, p2, p3):
    return [p1, p2, p3]

# ------------------------------------------------------------------
# 2. GRAPHify — exactly like streaming_merge.py
# ------------------------------------------------------------------
@GRAPHify
def parallel_fft_analysis(trigger):
    s1 = generate_signal(440.0)
    s2 = generate_signal(523.25)
    s3 = generate_signal(659.25)

    f1 = compute_fft(s1)
    f2 = compute_fft(s2)
    f3 = compute_fft(s3)

    p1 = find_peak(f1)
    p2 = find_peak(f2)
    p3 = find_peak(f3)

    return merge_results(p1, p2, p3)