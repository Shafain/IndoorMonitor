"""Local desktop dashboard. Run with Python 3, tkinter, numpy, matplotlib.

pyserial is bundled in vendor/. All measurements stay on this laptop.
"""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'vendor'))
import argparse, csv, json, queue, threading, time
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import serial
from serial.tools import list_ports
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from core import Monitor, parse_packet
from conditions import assess
from model import predict, train_and_evaluate

FIELDS=['timestamp','elapsed_s','device_ms','co2_ppm','temp_c','rh_pct','valid','error','status','mean_co2','mean_temp','mean_rh','ventilation_alert','comfort_temperature','comfort_humidity','forecast_5min_ppm','forecast_alert','occupants','ventilation']

def now_iso(): return datetime.now().astimezone().isoformat(timespec='milliseconds')

class Recorder:
    def __init__(self,kind,room,occupants,ventilation):
        stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        self.folder=ROOT/'data'/f'{stamp}_{kind}'
        self.folder.mkdir(parents=True)
        self.started=time.monotonic(); self.closed=False
        self.meta=dict(kind=kind,room=room,started_at=now_iso(),completed=False,duration_s=0,
                       initial_occupants=occupants,initial_ventilation=ventilation,
                       hardware='Arduino Uno R3 + SCD41',reference_device='Not recorded; add details in events',
                       thresholds='Project settings, not universal safety limits',analysis='Six-sample causal averages drive rule alerts')
        self.save_meta()
        self.file=(self.folder/'readings.csv').open('w',newline='',encoding='utf-8')
        self.writer=csv.DictWriter(self.file,fieldnames=FIELDS); self.writer.writeheader(); self.file.flush()
        self.raw=(self.folder/'serial_raw.txt').open('w',encoding='utf-8')
        self.event_file=(self.folder/'events.csv').open('w',newline='',encoding='utf-8')
        self.events=csv.writer(self.event_file); self.events.writerow(['timestamp','elapsed_s','occupants','ventilation','note'])
        self.note(occupants,ventilation,'Session started')
    def save_meta(self):
        (self.folder/'session.json').write_text(json.dumps(self.meta,indent=2),encoding='utf-8')
    def note(self,occupants,ventilation,note):
        self.events.writerow([now_iso(),round(time.monotonic()-self.started,3),occupants,ventilation,note]); self.event_file.flush()
    def write_raw(self,line):
        self.raw.write(now_iso()+' '+line+'\n'); self.raw.flush()
    def append(self,row): self.writer.writerow(row); self.file.flush()
    def close(self):
        if self.closed:return
        self.closed=True
        self.meta.update(completed=True,ended_at=now_iso(),duration_s=round(time.monotonic()-self.started,3))
        self.save_meta(); self.file.close(); self.raw.close(); self.event_file.close()

class App:
    def __init__(self,root,port):
        self.root=root; self.monitor=Monitor(); self.recorder=None; self.model=None
        self.queue=queue.Queue(); self.stop_event=threading.Event(); self.worker=None
        self.connected=False; self.deadline=None; self.last_device=None; self.points=[]; self.last_draw=0
        self.last_forecast=None; self.last_alert_state=None; self.load_model()
        root.title('Indoor Monitor | Uno + SCD41'); root.geometry('1180x850'); root.minsize(1000,760)
        root.configure(bg='#eef2f7'); style=ttk.Style(); style.theme_use('clam')
        style.configure('TFrame',background='#eef2f7'); style.configure('TLabel',background='#eef2f7',font=('Segoe UI',10))
        style.configure('TButton',font=('Segoe UI',10),padding=6)
        header=ttk.Frame(root,padding=14);header.pack(fill='x')
        ttk.Label(header,text='INDOOR MONITOR',font=('Segoe UI',20,'bold')).pack(side='left')
        ttk.Label(header,text='Real SCD41 measurements  |  Local storage').pack(side='right')
        bar=ttk.Frame(root,padding=(14,0));bar.pack(fill='x')
        ttk.Label(bar,text='Port').pack(side='left'); self.port=tk.StringVar(value=port)
        self.ports=ttk.Combobox(bar,textvariable=self.port,values=[p.device for p in list_ports.comports()],width=10);self.ports.pack(side='left',padx=6)
        ttk.Button(bar,text='Connect',command=self.connect).pack(side='left')
        ttk.Button(bar,text='Disconnect',command=self.disconnect).pack(side='left',padx=6)
        self.connection=tk.StringVar(value='Disconnected');ttk.Label(bar,textvariable=self.connection).pack(side='left',padx=10)
        cards=ttk.Frame(root,padding=14);cards.pack(fill='x');self.cards=[]
        for label in ('CO2 (ppm)','Temperature (C)','Relative humidity (%)'):
            frame=tk.Frame(cards,bg='white',padx=18,pady=12);frame.pack(side='left',expand=True,fill='both',padx=4)
            tk.Label(frame,text=label,bg='white',font=('Segoe UI',11)).pack(anchor='w')
            value=tk.StringVar(value='—');tk.Label(frame,textvariable=value,bg='white',fg='#15243a',font=('Segoe UI',27,'bold')).pack(anchor='w')
            self.cards.append(value)
        states=ttk.Frame(root,padding=(18,0));states.pack(fill='x')
        self.state=tk.StringVar(value='Waiting for sensor');ttk.Label(states,textvariable=self.state,font=('Segoe UI',11,'bold')).pack(anchor='w')
        self.advice=tk.StringVar();ttk.Label(states,textvariable=self.advice).pack(anchor='w',pady=3)
        self.forecast=tk.StringVar(value='Forecast: not trained — six completed study sessions required')
        ttk.Label(states,textvariable=self.forecast).pack(anchor='w')
        self.fig=Figure(figsize=(10,3.8),dpi=100,facecolor='#eef2f7')
        self.axes=self.fig.subplots(3,1,sharex=True)
        self.canvas=FigureCanvasTkAgg(self.fig,master=root);self.canvas.get_tk_widget().pack(fill='both',expand=True,padx=14,pady=8)
        form=ttk.Frame(root,padding=(14,4));form.pack(fill='x')
        self.kind=tk.StringVar(value='trial'); self.room=tk.StringVar(value='Room'); self.occupants=tk.StringVar(value='unknown');self.ventilation=tk.StringVar(value='unknown')
        for label,var,width,options in [('Session',self.kind,8,['trial','study']),('Room',self.room,14,None),('People',self.occupants,9,None),('Ventilation',self.ventilation,17,['unknown','window closed','window open','door open','mechanical'])]:
            ttk.Label(form,text=label).pack(side='left',padx=(4,3))
            (ttk.Combobox(form,textvariable=var,values=options,width=width,state='readonly') if options else ttk.Entry(form,textvariable=var,width=width)).pack(side='left')
        ttk.Button(form,text='Start session',command=self.start_session).pack(side='left',padx=6)
        ttk.Button(form,text='Finish session',command=self.finish_session).pack(side='left')
        notes=ttk.Frame(root,padding=(14,4));notes.pack(fill='x')
        self.note_text=tk.StringVar();ttk.Entry(notes,textvariable=self.note_text).pack(side='left',fill='x',expand=True)
        ttk.Button(notes,text='Save conditions / note',command=self.save_note).pack(side='left',padx=6)
        actions=ttk.Frame(root,padding=(14,4));actions.pack(fill='x')
        ttk.Button(actions,text='Open historical CSV',command=self.history).pack(side='left')
        ttk.Button(actions,text='Train + evaluate forecast',command=self.train).pack(side='left',padx=6)
        ttk.Button(actions,text='Open data folder',command=self.open_data).pack(side='left')
        self.session_status=tk.StringVar(value='No active session');ttk.Label(actions,textvariable=self.session_status).pack(side='right')
        self.detail=tk.StringVar(value='Project thresholds are configurable research settings, not a room-safety certification.')
        ttk.Label(root,textvariable=self.detail,wraplength=1150,padding=14).pack(fill='x')
        root.protocol('WM_DELETE_WINDOW',self.close); root.after(200,self.tick)
        self.draw(); self.start_session(); self.connect()

    def load_model(self):
        path=ROOT/'model.json'
        if path.exists(): self.model=json.loads(path.read_text(encoding='utf-8'))

    def connect(self):
        if self.worker and self.worker.is_alive():return
        self.stop_event.clear(); port=self.port.get().strip()
        def run():
            try:
                with serial.Serial(port,115200,timeout=0.5,write_timeout=1) as device:
                    self.queue.put(('connected',port,time.monotonic()))
                    while not self.stop_event.is_set():
                        data=device.readline()
                        if data:self.queue.put(('line',data.decode('utf-8',errors='replace').strip(),time.monotonic()))
            except (serial.SerialException,OSError) as e:self.queue.put(('error',str(e),time.monotonic()))
            finally:self.queue.put(('disconnected','',time.monotonic()))
        self.worker=threading.Thread(target=run,daemon=True);self.worker.start()

    def disconnect(self):
        self.stop_event.set();self.connection.set('Disconnecting...')

    def start_session(self):
        if self.recorder:
            messagebox.showinfo('Session active','Finish the current session before starting another.');return
        self.recorder=Recorder(self.kind.get(),self.room.get(),self.occupants.get(),self.ventilation.get())
        self.monitor=Monitor();self.points=[];self.last_alert_state=None; self.last_forecast=None
        self.detail.set('Recording to '+str(self.recorder.folder))

    def finish_session(self):
        if self.recorder:
            folder=self.recorder.folder;self.recorder.close();self.recorder=None
            self.detail.set('Saved session: '+str(folder))
        self.session_status.set('No active session')

    def save_note(self):
        if not self.recorder:
            messagebox.showinfo('No session','Start a session first.');return
        self.recorder.note(self.occupants.get(),self.ventilation.get(),self.note_text.get() or 'Conditions updated')
        self.note_text.set('');self.detail.set('Conditions saved with a timestamp.')

    def sample(self,arrival,device_ms,values,error):
        if values is None:self.monitor.invalidate()
        else:self.monitor.accept(arrival,values)
        feature=self.monitor.features()
        self.last_forecast=predict(self.model,feature) if self.model and feature else None
        forecast_alert=self.last_forecast is not None and self.last_forecast>1000 and self.monitor.mean[0]<1000
        analysis=self.monitor.mean is not None and self.monitor.status=='VALID'
        mean=self.monitor.mean or ('','','')
        comfort=self.monitor.comfort if analysis else ('','')
        if self.recorder:
            r=self.recorder
            row=dict(zip(FIELDS,[now_iso(),round(arrival-r.started,3),device_ms,* (values or ('','','')),int(values is not None),error,self.monitor.status,*mean,
                                int(self.monitor.vent) if analysis else '',int(comfort[0]) if analysis else '',int(comfort[1]) if analysis else '',
                                round(self.last_forecast,2) if self.last_forecast is not None else '',int(forecast_alert) if self.last_forecast is not None else '',self.occupants.get(),self.ventilation.get()]))
            r.append(row)
            alert_state=(self.monitor.status,self.monitor.vent if analysis else None,comfort,forecast_alert)
            if alert_state!=self.last_alert_state:
                r.note(self.occupants.get(),self.ventilation.get(),self.monitor.recommendation())
                self.last_alert_state=alert_state
        self.points.append((arrival,values,self.monitor.mean));self.points=self.points[-720:]

    def tick(self):
        try:
            while True:
                event,text,arrival=self.queue.get_nowait()
                if event=='connected':
                    self.connected=True;self.deadline=arrival+9;self.last_device=None
                    self.monitor=Monitor();self.connection.set('Connected to '+text+' | 115200 baud')
                elif event=='disconnected':
                    self.connected=False;self.deadline=None
                    if not self.connection.get().startswith('Connection error'): self.connection.set('Disconnected')
                    self.sample(arrival,'',None,'DISCONNECTED');self.monitor.invalidate()
                elif event=='error':self.connection.set('Connection error: '+text);self.detail.set('Close Arduino Serial Monitor if it is using this port, then Connect again.')
                elif event=='line':
                    if self.recorder:self.recorder.write_raw(text)
                    if not text or text.startswith('#') or text.startswith('device_ms,'):continue
                    try:ms,values,error=parse_packet(text)
                    except (ValueError,OverflowError):
                        self.sample(arrival,'',None,'MALFORMED');self.deadline=arrival+7;continue
                    if self.last_device is not None and ms<self.last_device:
                        self.monitor=Monitor()
                        if self.recorder:self.recorder.note(self.occupants.get(),self.ventilation.get(),'Arduino restarted; analysis history reset')
                    self.last_device=ms;self.deadline=arrival+7
                    self.sample(arrival,ms,values,error)
        except queue.Empty:pass
        now=time.monotonic()
        if self.connected and self.deadline and now>=self.deadline:
            self.sample(now,'',None,'MISSING');self.deadline+=5
        values=self.monitor.last_good if self.monitor.status!='UNAVAILABLE' else None
        for i,var in enumerate(self.cards):var.set(f'{values[i]:.0f}' if values and i==0 else f'{values[i]:.1f}' if values else '—')
        if self.monitor.status!='VALID':
            self.state.set(self.monitor.status+' | Ventilation and comfort alerts suspended')
        elif self.monitor.mean is None:self.state.set('LIVE | Building six-sample average')
        else:self.state.set('LIVE | Ventilation: '+('ALERT' if self.monitor.vent else 'no active alert')+' | Comfort: '+('ALERT' if any(self.monitor.comfort) else 'within project range'))
        current=assess(values, self.connected and self.monitor.status=='VALID')
        self.advice.set(current['title']+' — '+' '.join(current['actions'])+' | Timed analysis: '+self.monitor.recommendation())
        if self.last_forecast is not None and self.monitor.status=='VALID':
            warning=self.last_forecast>1000 and self.monitor.mean[0]<1000
            self.forecast.set(f'5-minute forecast: {self.last_forecast:.0f} ppm'+(' | Forecast warning' if warning else ''))
        elif self.model:self.forecast.set('Forecast: waiting for complete valid history (about 5.5 minutes)')
        else:self.forecast.set('Forecast: not trained — six completed study sessions required')
        if self.recorder:
            duration=int(now-self.recorder.started)
            self.session_status.set(f'{self.recorder.meta["kind"].upper()} recording {duration//60:02}:{duration%60:02}')
        if now-self.last_draw>2:self.draw();self.last_draw=now
        self.root.after(200,self.tick)

    def draw(self):
        titles=['CO2 (ppm)','Temperature (C)','Humidity (%)']
        base=self.points[0][0] if self.points else 0
        for j,ax in enumerate(self.axes):
            ax.clear();ax.set_facecolor('white');ax.set_ylabel(titles[j],fontsize=9);ax.grid(alpha=.15)
            if self.points:
                x=[(p[0]-base)/60 for p in self.points]
                ax.plot(x,[p[1][j] if p[1] else float('nan') for p in self.points],color='#94a3b8',lw=1,label='Raw')
                ax.plot(x,[p[2][j] if p[2] else float('nan') for p in self.points],color=['#147d92','#ca7444','#7462b7'][j],lw=1.8,label='6-sample mean')
            for threshold in ([900,1000] if j==0 else [20,26] if j==1 else [30,60]):ax.axhline(threshold,color='#c17b4c',ls='--',lw=.7,alpha=.6)
            ax.tick_params(labelsize=8)
        if self.points:self.axes[0].legend(loc='upper left',fontsize=8,ncol=2)
        self.axes[-1].set_xlabel('Minutes (latest 60 minutes shown)',fontsize=9)
        self.fig.tight_layout(pad=1);self.canvas.draw_idle()

    def history(self):
        path=filedialog.askopenfilename(initialdir=ROOT/'data',filetypes=[('Session readings','*.csv')])
        if not path:return
        try:
            with open(path,encoding='utf-8',newline='') as f:rows=list(csv.DictReader(f))
            window=tk.Toplevel(self.root);window.title('Historical data: '+Path(path).parent.name);window.geometry('1000x650')
            fig=Figure(figsize=(10,6));axes=fig.subplots(3,1,sharex=True)
            for ax,key,label in zip(axes,['co2_ppm','temp_c','rh_pct'],['CO2 ppm','Temperature C','Humidity %']):
                ax.plot([float(r['elapsed_s'])/60 for r in rows],[float(r[key]) if r['valid']=='1' else float('nan') for r in rows]);ax.set_ylabel(label);ax.grid(alpha=.2)
            axes[-1].set_xlabel('Session minutes');fig.tight_layout();canvas=FigureCanvasTkAgg(fig,window);canvas.get_tk_widget().pack(fill='both',expand=True);canvas.draw();window.canvas=canvas
        except Exception as e:messagebox.showerror('Could not open session',str(e))

    def train(self):
        try:
            report=train_and_evaluate();self.load_model()
            messagebox.showinfo('Evaluation saved',f'Model RMSE: {report["model_rmse_ppm"]:.1f} ppm\nPersistence RMSE: {report["persistence_rmse_ppm"]:.1f} ppm\nFull results are in reports/evaluation.json.')
        except Exception as e:messagebox.showinfo('Forecast not trained',str(e))

    def open_data(self):
        import os
        (ROOT/'data').mkdir(exist_ok=True);os.startfile(str(ROOT/'data'))

    def close(self):
        self.stop_event.set()
        if self.worker:self.worker.join(timeout=2)
        self.finish_session();self.root.destroy()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',default='COM6');args=parser.parse_args()
    root=tk.Tk();app=App(root,args.port);root.mainloop()
