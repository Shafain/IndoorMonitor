"""Train on four completed sessions; evaluate on the next two, chronologically."""
import csv
import json
from pathlib import Path
import numpy as np
from core import Monitor

ROOT = Path(__file__).resolve().parent

def examples(path):
    monitor = Monitor(); rows = []
    with open(path, encoding='utf-8', newline='') as stream:
        for row in csv.DictReader(stream):
            t = float(row['elapsed_s'])
            if row['valid'] != '1':
                monitor.invalidate(); rows.append((t, None, None)); continue
            values = tuple(float(row[k]) for k in ('co2_ppm','temp_c','rh_pct'))
            monitor.accept(t, values)
            rows.append((t, monitor.features(), values[0]))
    x, y, times, current = [], [], [], []
    for i, (t, feature, c) in enumerate(rows):
        if feature is None or i+60 >= len(rows): continue
        future = rows[i+1:i+61]
        if any(r[2] is None for r in future): continue
        if any(not 3.5 <= rows[j][0]-rows[j-1][0] <= 6.5 for j in range(i+1,i+61)): continue
        if abs(future[-1][0]-t-300) > 10: continue
        x.append(feature); y.append(future[-1][2]); times.append(t); current.append(c)
    return np.array(x), np.array(y), np.array(times), np.array(current), rows

def event_metrics(rows, times, predicted, current):
    # An event begins at the first above-threshold sample of a >=60s run.
    events=[]; start=None; confirmed=False; previous=None; valid_seconds=0
    for t, _, co2 in rows:
        contiguous = previous is not None and 3.5 <= t-previous <= 6.5
        if contiguous and co2 is not None: valid_seconds += t-previous
        if co2 is None or not contiguous:
            start=None; confirmed=False
        if co2 is not None and co2 > 1000:
            if start is None: start=t
            if t-start >= 60 and not confirmed:
                events.append(start); confirmed=True
        else: start=None; confirmed=False
        previous=t if co2 is not None else None
    # Group contiguous forecast-warning samples into warning episodes.
    warnings=[]; was_warning=False; previous=None
    for t,p,c in zip(times,predicted,current):
        active=p>1000 and c<1000
        if active and (not was_warning or previous is None or t-previous>6.5): warnings.append(float(t))
        was_warning=active; previous=t
    matched={}; false=0
    for warning in warnings:
        candidates=[e for e in events if 0 < e-warning <= 300]
        if candidates:
            event=min(candidates)
            matched.setdefault(event, event-warning)
        else: false+=1
    tp=len(matched)
    return dict(events=len(events),true_warnings=tp,missed_events=len(events)-tp,
                false_warnings=false,valid_hours=valid_seconds/3600,
                lead_times_s=list(matched.values()))

def train_and_evaluate():
    candidates=[]
    for path in (ROOT/'data').glob('*/session.json'):
        meta=json.loads(path.read_text(encoding='utf-8'))
        if meta.get('kind')=='study' and meta.get('completed') and meta.get('duration_s',0)>=2700:
            candidates.append((meta['started_at'],path.parent,meta))
    candidates.sort(key=lambda item:item[0])
    if len(candidates)<6:
        raise ValueError(f'Need six completed study sessions of at least 45 minutes; found {len(candidates)}. Trial sessions are excluded.')
    selected=candidates[:6]
    datasets=[examples(folder/'readings.csv') for _,folder,_ in selected]
    if any(len(d[0])<20 for d in datasets):
        raise ValueError('A session has too few complete valid forecast windows. Review missing data before training.')
    x=np.concatenate([d[0] for d in datasets[:4]])
    y=np.concatenate([d[1] for d in datasets[:4]])
    mean=x.mean(axis=0); scale=x.std(axis=0); scale[scale<1e-9]=1
    z=(x-mean)/scale
    beta=np.linalg.lstsq(np.column_stack([np.ones(len(z)),z]),y,rcond=None)[0]
    errors=[]; base_errors=[]; metrics=[]; predictions=[]
    for j,d in enumerate(datasets[4:],start=4):
        xx, yy, times, current, rows=d
        pred=beta[0]+((xx-mean)/scale)@beta[1:]
        errors.extend((pred-yy).tolist()); base_errors.extend((current-yy).tolist())
        metrics.append(event_metrics(rows,times,pred,xx[:,0]))
        predictions.extend((selected[j][1].name,float(t),float(a),float(p),float(b)) for t,a,p,b in zip(times,yy,pred,current))
    tp=sum(m['true_warnings'] for m in metrics); fp=sum(m['false_warnings'] for m in metrics)
    n_events=sum(m['events'] for m in metrics); hours=sum(m['valid_hours'] for m in metrics)
    leads=[v for m in metrics for v in m['lead_times_s']]
    report=dict(training_sessions=[p.name for _,p,_ in selected[:4]],
                test_sessions=[p.name for _,p,_ in selected[4:]],training_samples=len(y),test_samples=len(errors),
                model_rmse_ppm=float(np.sqrt(np.mean(np.square(errors)))),
                persistence_rmse_ppm=float(np.sqrt(np.mean(np.square(base_errors)))),
                precision=tp/(tp+fp) if tp+fp else None,recall=tp/n_events if n_events else None,
                false_alerts_per_valid_hour=fp/hours if hours else None,
                mean_warning_lead_s=float(np.mean(leads)) if leads else None,
                session_event_metrics=metrics,
                notes='Chronological split; no cross-session windows. Scaling fitted on training data only. Target is raw CO2 300 seconds ahead. Undefined metrics are null. Warning episodes are grouped; repeats for one event count once. Reference-device accuracy and rule latency require separate validation.')
    (ROOT/'reports').mkdir(exist_ok=True)
    (ROOT/'reports'/'evaluation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    with (ROOT/'reports'/'test_predictions.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.writer(f); writer.writerow(['session','elapsed_s','actual_future_co2','predicted_co2','persistence_co2']); writer.writerows(predictions)
    artifact=dict(mean=mean.tolist(),scale=scale.tolist(),beta=beta.tolist(),report=report)
    (ROOT/'model.json').write_text(json.dumps(artifact,indent=2),encoding='utf-8')
    return report

def predict(artifact, features):
    return float(artifact['beta'][0]+sum((v-m)/s*b for v,m,s,b in zip(features,artifact['mean'],artifact['scale'],artifact['beta'][1:])))

if __name__=='__main__':
    try: print(json.dumps(train_and_evaluate(),indent=2))
    except ValueError as error: raise SystemExit(str(error))
