"""Pure monitoring logic. No hardware access or GUI side effects."""
from collections import deque
import math

def parse_packet(line):
    fields = line.strip().split(',')
    if len(fields) != 6:
        raise ValueError('Expected six CSV fields')
    ms = int(fields[0]); valid = int(fields[4]); error = int(fields[5])
    if ms < 0 or valid not in (0, 1):
        raise ValueError('Invalid time or validity flag')
    values = None
    if valid:
        values = tuple(float(x) for x in fields[1:4])
        if not all(math.isfinite(x) for x in values):
            raise ValueError('Non-finite measurement')
        c, t, h = values
        if not (0 < c <= 40000 and -40 <= t <= 125 and 0 <= h <= 100) or error:
            raise ValueError('Invalid measurement or error flag')
    return ms, values, error

class Monitor:
    """Six-sample causal mean; alerts use the mean after a complete window.

    Missing data suspends indicators and resets continuous-condition timers.
    The ventilation latch survives interruptions but is not displayed as active
    until fresh analysis is available again.
    """
    def __init__(self):
        self.window = deque(maxlen=6)
        self.history = deque(maxlen=61)
        self.last_good = None
        self.last_valid_time = None
        self.bad = 0
        self.vent = False
        self.high_since = self.low_since = None
        self.status = 'UNAVAILABLE'
        self.mean = None
        self.comfort = None

    def invalidate(self):
        self.bad += 1
        self.status = 'OUTDATED' if self.bad == 1 and self.last_good else 'UNAVAILABLE'
        self.window.clear(); self.history.clear()
        self.mean = None; self.comfort = None
        self.high_since = self.low_since = None

    def accept(self, timestamp, values):
        if self.last_valid_time is not None and not 3.5 <= timestamp-self.last_valid_time <= 6.5:
            self.invalidate()
        self.last_valid_time = timestamp
        self.bad = 0; self.status = 'VALID'; self.last_good = values
        self.window.append(values)
        if len(self.window) < 6:
            self.mean = None; self.comfort = None
            return
        self.mean = tuple(sum(row[i] for row in self.window)/6 for i in range(3))
        c, t, h = self.mean
        self.history.append((timestamp, c))
        if c > 1000:
            self.low_since = None
            if self.high_since is None: self.high_since = timestamp
            if timestamp-self.high_since >= 60: self.vent = True
        elif c < 900:
            self.high_since = None
            if self.low_since is None: self.low_since = timestamp
            if timestamp-self.low_since >= 60: self.vent = False
        else:
            self.high_since = self.low_since = None
        self.comfort = (not 20 <= t <= 26, not 30 <= h <= 60)

    def features(self):
        if self.status != 'VALID' or len(self.history) < 61:
            return None
        rows = list(self.history)
        if not 285 <= rows[-1][0]-rows[0][0] <= 315:
            return None
        ts = [r[0]-rows[0][0] for r in rows]
        cs = [r[1] for r in rows]
        tm, cm = sum(ts)/61, sum(cs)/61
        slope = sum((t-tm)*(c-cm) for t,c in zip(ts,cs))/sum((t-tm)**2 for t in ts)
        return [cs[-1], cs[-13], cs[-37], cs[0], slope*60]

    def recommendation(self):
        if self.status != 'VALID': return 'Data interrupted; alerts suspended. Check USB and sensor connections.'
        if self.mean is None: return f'Collecting consecutive valid samples: {len(self.window)}/6.'
        actions = []
        if self.vent: actions.append('Check ventilation')
        elif self.mean[0] > 1000: actions.append('CO2 high; 60-second alert timer running')
        if self.comfort[0]: actions.append('Check temperature')
        if self.comfort[1]: actions.append('Check humidity')
        return ' / '.join(actions) or 'No active alerts under the project settings.'
