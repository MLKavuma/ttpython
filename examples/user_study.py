from ticktalkpython.SQ import STREAMify, GRAPHify
from ticktalkpython.Clock import TTClock
from ticktalkpython.Instructions import *


@SQify
def sample_magnetometer(A, f, phi):
    from math import cos, pi
    global sq_state
    if sq_state.get('step', None) == None:
        sq_state['camera'] = 0
    else:
        sq_state['camera'] += 1

    return A - (A * cos(sq_state['camera'] * 2 * f / pi + phi))


@GRAPHify
def main(trigger):
    A = 1
    f = 0.25
    phi = 0
    with TTClock.root() as root_clock:
        return sample_magnetometer(A, f, phi)
