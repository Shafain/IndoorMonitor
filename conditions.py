"""Shared current-room assessment for desktop, web and iOS.

These project comfort ranges are not a health or safety certification.
The instantaneous assessment is separate from Monitor's timed alerts.
"""
import math

RANGES = {
    'co2': {'label': 'Carbon dioxide', 'unit': 'ppm', 'min': None, 'max': 1000},
    'temperature': {'label': 'Temperature', 'unit': '°C', 'min': 20, 'max': 26},
    'humidity': {'label': 'Relative humidity', 'unit': '%', 'min': 30, 'max': 60},
}

def assess(values=None, fresh=False):
    usable = (fresh and isinstance(values, (tuple, list)) and len(values) == 3
              and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                      and math.isfinite(v) for v in values))
    if usable:
        c, t, h = values
        usable = 0 < c <= 40000 and -40 <= t <= 125 and 0 <= h <= 100
    metrics = []
    for i, (key, rule) in enumerate(RANGES.items()):
        value = values[i] if usable else None
        state = 'unknown' if value is None else (
            'low' if rule['min'] is not None and value < rule['min'] else
            'high' if value > rule['max'] else 'good')
        metrics.append(dict(key=key, value=value, state=state, **rule))
    if not usable:
        return dict(state='unknown', title='Conditions unknown',
                    summary='Waiting for a fresh, valid reading from your monitor.',
                    actions=['Check the USB connection and sensor wiring.'], metrics=metrics)
    actions = []
    states = {m['key']: m['state'] for m in metrics}
    if states['co2'] == 'high': actions.append('Increase ventilation and watch whether CO₂ falls.')
    if states['temperature'] == 'high': actions.append('Cool the room toward 20–26°C.')
    if states['temperature'] == 'low': actions.append('Warm the room toward 20–26°C.')
    if states['humidity'] == 'high': actions.append('Reduce excess moisture; aim for 30–60% humidity.')
    if states['humidity'] == 'low': actions.append('Check whether the room needs more humidity; aim for 30–60%.')
    count = len(actions)
    return dict(state='bad' if count else 'good', title='Conditions need attention' if count else 'Conditions are good',
                summary=f'{count} of 3 readings outside your project ranges.' if count else 'All three readings are within your project ranges.',
                actions=actions or ['Keep your current room conditions and continue monitoring.'], metrics=metrics)
