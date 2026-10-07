from datetime import datetime, timezone, date
from math import radians, sin, cos, asin, sqrt
from pathlib import Path
import os
from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, PlainTextResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, String, Integer, Float, DateTime, Date, Boolean, Text, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

BASE = Path(__file__).resolve().parent.parent
DB_URL = os.getenv('DATABASE_URL', f"sqlite:///{BASE/'nesma.db'}")
if DB_URL.startswith('postgres://'): DB_URL = DB_URL.replace('postgres://','postgresql://',1)
connect_args = {'check_same_thread': False} if DB_URL.startswith('sqlite') else {}
engine = create_engine(DB_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)

class Base(DeclarativeBase): pass
class Employee(Base):
    __tablename__='employees'
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    name: Mapped[str]=mapped_column(String(120))
    phone: Mapped[str]=mapped_column(String(40), default='')
    role: Mapped[str]=mapped_column(String(80), default='Employee')
    active: Mapped[bool]=mapped_column(Boolean, default=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
class Location(Base):
    __tablename__='locations'
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    name: Mapped[str]=mapped_column(String(120))
    lat: Mapped[float]=mapped_column(Float)
    lon: Mapped[float]=mapped_column(Float)
    radius_m: Mapped[float]=mapped_column(Float, default=150)
class Attendance(Base):
    __tablename__='attendance'
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int]=mapped_column(ForeignKey('employees.id'))
    clock_in: Mapped[datetime]=mapped_column(DateTime)
    clock_out: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    in_lat: Mapped[float|None]=mapped_column(Float, nullable=True)
    in_lon: Mapped[float|None]=mapped_column(Float, nullable=True)
    out_lat: Mapped[float|None]=mapped_column(Float, nullable=True)
    out_lon: Mapped[float|None]=mapped_column(Float, nullable=True)
    verified: Mapped[bool]=mapped_column(Boolean, default=False)
class Break(Base):
    __tablename__='breaks'
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    attendance_id: Mapped[int]=mapped_column(ForeignKey('attendance.id'))
    started_at: Mapped[datetime]=mapped_column(DateTime)
    ended_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
class Project(Base):
    __tablename__='projects'
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    name: Mapped[str]=mapped_column(String(160))
    client: Mapped[str]=mapped_column(String(160), default='')
    event_date: Mapped[date|None]=mapped_column(Date, nullable=True)
    location: Mapped[str]=mapped_column(String(200), default='')
    status: Mapped[str]=mapped_column(String(30), default='active')
    notes: Mapped[str]=mapped_column(Text, default='')
class TimeEntry(Base):
    __tablename__='time_entries'
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int]=mapped_column(ForeignKey('employees.id'))
    project_id: Mapped[int]=mapped_column(ForeignKey('projects.id'))
    started_at: Mapped[datetime]=mapped_column(DateTime)
    ended_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)
    task: Mapped[str]=mapped_column(String(200), default='')
class Leave(Base):
    __tablename__='leaves'
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int]=mapped_column(ForeignKey('employees.id'))
    start_date: Mapped[date]=mapped_column(Date)
    end_date: Mapped[date]=mapped_column(Date)
    reason: Mapped[str]=mapped_column(Text, default='')
    status: Mapped[str]=mapped_column(String(30), default='pending')
class WhatsAppSession(Base):
    __tablename__='whatsapp_sessions'
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    phone: Mapped[str]=mapped_column(String(40), unique=True)
    pending_action: Mapped[str]=mapped_column(String(40), default='')
    updated_at: Mapped[datetime]=mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class SystemEvent(Base):
    __tablename__='system_events'
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    kind: Mapped[str]=mapped_column(String(60))
    message: Mapped[str]=mapped_column(Text)
    created_at: Mapped[datetime]=mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(engine)

def now(): return datetime.now(timezone.utc).replace(tzinfo=None)
def dist_m(lat1,lon1,lat2,lon2):
    R=6371000; p1,p2=radians(lat1),radians(lat2); dp=radians(lat2-lat1); dl=radians(lon2-lon1)
    a=sin(dp/2)**2+cos(p1)*cos(p2)*sin(dl/2)**2
    return 2*R*asin(sqrt(a))
def seed(db):
    if not db.query(Employee).first(): db.add(Employee(name='NESMA Employee', role='Employee'))
    if not db.query(Location).first(): db.add(Location(name='NESMA Hubli Office',lat=15.3647,lon=75.1240,radius_m=150))
    if not db.query(Project).first(): db.add(Project(name='Office / General',client='NESMA',location='Hubli',status='active',notes='Default internal project'))
    db.commit()
with SessionLocal() as db: seed(db)

app=FastAPI(title='NESMA Workforce', version='1.0.0')
app.mount('/static', StaticFiles(directory=BASE/'static'), name='static')

class GPS(BaseModel): lat: float; lon: float; accuracy: float|None=None
class EmployeeIn(BaseModel): name: str; phone: str=''; role: str='Employee'
class ProjectIn(BaseModel): name: str; client: str=''; event_date: date|None=None; location: str=''; status: str='active'; notes: str=''
class TimeStart(BaseModel): employee_id:int; project_id:int; task:str=''
class LeaveIn(BaseModel): employee_id:int; start_date:date; end_date:date; reason:str=''



# ---------------- WhatsApp Cloud API ----------------
async def whatsapp_employee_for_phone(db, phone: str):
    phone = normalize_phone(phone)
    employees = db.query(Employee).filter(Employee.active == True).all()
    for employee in employees:
        if normalize_phone(employee.phone) == phone and phone:
            return employee
    return None


def _today_summary(db, employee: Employee | None = None) -> str:
    d = date.today(); start = datetime.combine(d, datetime.min.time()); end = datetime.combine(d, datetime.max.time())
    employees = [employee] if employee else db.query(Employee).filter(Employee.active == True).all()
    present = 0; working = 0; lines = []
    for e in employees:
        a = db.query(Attendance).filter(Attendance.employee_id == e.id, Attendance.clock_in >= start, Attendance.clock_in <= end).order_by(Attendance.id.desc()).first()
        if a:
            present += 1
            if not a.clock_out: working += 1
            lines.append(f"• {e.name}: {'🟢 Working' if not a.clock_out else '⚪ Finished'} — {a.clock_in.strftime('%I:%M %p')}")
    if employee:
        return "📊 *Your attendance today*\n\n" + ("\n".join(lines) or "No attendance recorded today.")
    total = len(employees)
    return f"🏢 *NESMA HUBLI — TODAY*\n\nEmployees: {total}\nPresent: {present}\nCurrently working: {working}\n\n" + ("\n".join(lines) or "No attendance recorded yet.")


async def handle_whatsapp_message(msg: dict) -> dict:
    sender = normalize_phone(msg.get("from", ""))
    text = (msg.get("text") or "").strip().lower()
    location = msg.get("location")
    with SessionLocal() as db:
        employee = await whatsapp_employee_for_phone(db, sender)
        is_owner = bool(OWNER_PHONE and sender == normalize_phone(OWNER_PHONE))

        session = db.query(WhatsAppSession).filter(WhatsAppSession.phone == sender).first()
        if not session:
            session = WhatsAppSession(phone=sender, pending_action='')
            db.add(session); db.commit(); db.refresh(session)

        if location:
            if not employee:
                return await send_text(sender, "❌ This WhatsApp number is not registered with NESMA Workforce.")
            loc = db.query(Location).first()
            d = dist_m(float(location["lat"]), float(location["lon"]), loc.lat, loc.lon)
            action = session.pending_action or 'clock_in'
            if d > loc.radius_m:
                session.pending_action = '' ; db.commit()
                return await send_text(sender, f"❌ Location rejected. You are about {d:.0f}m from {loc.name}; the allowed radius is {loc.radius_m:.0f}m.")
            if action == 'clock_out':
                a = current_att(db, employee.id)
                if not a:
                    session.pending_action = ''; db.commit()
                    return await send_text(sender, "⚠️ You are not currently clocked in.")
                a.clock_out=now(); a.out_lat=float(location["lat"]); a.out_lon=float(location["lon"])
                session.pending_action=''; db.add(SystemEvent(kind='whatsapp', message=f'{employee.name} clocked out through WhatsApp GPS')); db.commit()
                return await send_text(sender, f"🔴 *Clock-out successful*\n\n{employee.name}\n🕘 {a.clock_out.strftime('%I:%M %p')}\n📍 {loc.name}")
            if current_att(db, employee.id):
                session.pending_action=''; db.commit()
                return await send_text(sender, "📍 Location received. You are already clocked in.")
            a = Attendance(employee_id=employee.id, clock_in=now(), in_lat=float(location["lat"]), in_lon=float(location["lon"]), verified=True)
            session.pending_action=''; db.add(a); db.add(SystemEvent(kind="whatsapp", message=f"{employee.name} clocked in through WhatsApp GPS")); db.commit()
            return await send_text(sender, f"✅ *Clock-in successful*\n\n{employee.name}\n🕘 {a.clock_in.strftime('%I:%M %p')}\n📍 {loc.name}\n📏 {d:.0f}m from office")

        if text in {"hi", "hello", "menu", "start", "help", "home"}:
            return await send_text(sender, menu_text())

        if text in {"status", "today", "attendance", "my attendance"}:
            if employee:
                return await send_text(sender, _today_summary(db, employee))
            if is_owner:
                return await send_text(sender, _today_summary(db))
            return await send_text(sender, "❌ Your number is not registered. Ask the NESMA admin to add you.")

        if text in {"clock in", "clockin", "in", "🟢 clock in"}:
            if not employee: return await send_text(sender, "❌ Your number is not registered with NESMA Workforce.")
            if current_att(db, employee.id): return await send_text(sender, "⚠️ You are already clocked in.")
            session.pending_action='clock_in'; db.commit(); return await send_text(sender, "📍 *Clock In*\n\nPlease send your current WhatsApp location. Your GPS position will be checked against the NESMA Hubli geofence.")

        if text in {"clock out", "clockout", "out", "🔴 clock out"}:
            if not employee: return await send_text(sender, "❌ Your number is not registered with NESMA Workforce.")
            a = current_att(db, employee.id)
            if not a: return await send_text(sender, "⚠️ You are not currently clocked in.")
            session.pending_action='clock_out'; db.commit(); return await send_text(sender, "📍 Please send your current WhatsApp location to complete clock-out.")

        if text in {"break", "start break", "☕ break"}:
            if not employee: return await send_text(sender, "❌ Your number is not registered.")
            a = current_att(db, employee.id)
            if not a: return await send_text(sender, "⚠️ Clock in first.")
            active = db.query(Break).filter(Break.attendance_id == a.id, Break.ended_at == None).first()
            if active: active.ended_at = now(); db.commit(); return await send_text(sender, "▶️ Break ended. Your work session is active again.")
            b = Break(attendance_id=a.id, started_at=now()); db.add(b); db.commit(); return await send_text(sender, "☕ Break started. Send *break* again to end it.")

        if text in {"hours", "my hours", "timesheet", "⏱️ my hours"}:
            if not employee: return await send_text(sender, "❌ Your number is not registered.")
            entries = db.query(TimeEntry).filter(TimeEntry.employee_id == employee.id).order_by(TimeEntry.started_at.desc()).limit(10).all()
            if not entries: return await send_text(sender, "⏱️ No project time has been recorded yet.")
            total = sum(((t.ended_at or now()) - t.started_at).total_seconds() for t in entries) / 3600
            lines = [f"• {db.get(Project,t.project_id).name if db.get(Project,t.project_id) else 'Unknown'} — {((t.ended_at or now())-t.started_at).total_seconds()/3600:.2f}h" for t in entries]
            return await send_text(sender, f"⏱️ *Your project hours*\n\nTotal: *{total:.2f}h*\n\n" + "\n".join(lines))

        if text in {"projects", "project", "🎪 projects"}:
            projects = db.query(Project).filter(Project.status == "active").order_by(Project.id.desc()).limit(10).all()
            body = "🎪 *Active NESMA projects*\n\n" + ("\n".join(f"• {p.name}" + (f" — {p.client}" if p.client else "") for p in projects) or "No active projects.")
            return await send_text(sender, body)

        if text.startswith("leave"):
            return await send_text(sender, "🏖️ Leave requests are supported in the dashboard. WhatsApp leave workflow will accept dates/reason in the next command format: `leave YYYY-MM-DD YYYY-MM-DD reason`.")

        if is_owner and text in {"health", "system", "office"}:
            return await send_text(sender, "🟢 *NESMA Workforce*\n\nCloud API: Online\nDatabase: Online\nWhatsApp integration: " + ("Connected" if whatsapp_configured() else "Mock mode — add Meta credentials"))

        return await send_text(sender, "I didn't understand that. Send *menu* to see NESMA Workforce commands.")


@app.get('/api/whatsapp/webhook')
def whatsapp_verify(hub_mode: str | None = Query(None, alias='hub.mode'), hub_challenge: str | None = Query(None, alias='hub.challenge'), hub_verify_token: str | None = Query(None, alias='hub.verify_token')):
    # Meta sends dotted query parameters. FastAPI aliases keep the public API compatible.
    if hub_mode == 'subscribe' and hub_verify_token == VERIFY_TOKEN:
        return PlainTextResponse(hub_challenge or '')
    raise HTTPException(status_code=403, detail='WhatsApp verification failed')


@app.post('/api/whatsapp/webhook')
async def whatsapp_webhook(request: Request):
    payload = await request.json()
    messages = extract_messages(payload)
    results = []
    for msg in messages:
        try:
            results.append(await handle_whatsapp_message(msg))
        except Exception as exc:
            results.append({'ok': False, 'error': str(exc)})
    return JSONResponse({'ok': True, 'received': len(messages), 'results': results})


@app.get('/api/whatsapp/status')
def whatsapp_status():
    return {
        'configured': whatsapp_configured(),
        'phone_number_id_set': bool(os.getenv('META_WHATSAPP_PHONE_NUMBER_ID')),
        'token_set': bool(os.getenv('META_WHATSAPP_TOKEN')),
        'verify_token_set': bool(os.getenv('META_WHATSAPP_VERIFY_TOKEN')),
        'owner_phone_set': bool(OWNER_PHONE),
        'webhook': '/api/whatsapp/webhook',
    }


@app.get('/')
def home(): return FileResponse(BASE/'static/index.html')
@app.get('/api/health')
def health(): return {'status':'online','service':'nesma-workforce','time':datetime.now(timezone.utc).isoformat()}
@app.get('/api/bootstrap')
def bootstrap():
    with SessionLocal() as db:
        employees=db.query(Employee).filter(Employee.active==True).all(); projects=db.query(Project).order_by(Project.id.desc()).all(); loc=db.query(Location).first()
        return {'employees':[{'id':e.id,'name':e.name,'phone':e.phone,'role':e.role} for e in employees], 'projects':[{'id':p.id,'name':p.name,'client':p.client,'event_date':p.event_date.isoformat() if p.event_date else None,'location':p.location,'status':p.status,'notes':p.notes} for p in projects], 'location':{'id':loc.id,'name':loc.name,'lat':loc.lat,'lon':loc.lon,'radius_m':loc.radius_m}}
@app.post('/api/employees')
def add_employee(x:EmployeeIn):
    with SessionLocal() as db: e=Employee(name=x.name,phone=x.phone,role=x.role); db.add(e); db.commit(); db.refresh(e); return {'id':e.id,'name':e.name}

def current_att(db,eid): return db.query(Attendance).filter(Attendance.employee_id==eid, Attendance.clock_out==None).order_by(Attendance.id.desc()).first()
@app.post('/api/attendance/{eid}/clock-in')
def clock_in(eid:int,g:GPS):
    with SessionLocal() as db:
        e=db.get(Employee,eid); loc=db.query(Location).first()
        if not e: raise HTTPException(404,'Employee not found')
        if current_att(db,eid): raise HTTPException(400,'Already clocked in')
        d=dist_m(g.lat,g.lon,loc.lat,loc.lon); verified=d<=loc.radius_m
        if not verified: raise HTTPException(400,f'Outside geofence: {d:.0f}m from {loc.name}; limit {loc.radius_m:.0f}m')
        a=Attendance(employee_id=eid,clock_in=now(),in_lat=g.lat,in_lon=g.lon,verified=True); db.add(a); db.add(SystemEvent(kind='attendance',message=f'{e.name} clocked in at {loc.name}')); db.commit(); db.refresh(a)
        return {'ok':True,'attendance_id':a.id,'clock_in':a.clock_in.isoformat(),'distance_m':round(d,1),'verified':True}
@app.post('/api/attendance/{eid}/clock-out')
def clock_out(eid:int,g:GPS):
    with SessionLocal() as db:
        a=current_att(db,eid)
        if not a: raise HTTPException(400,'No active attendance')
        a.clock_out=now(); a.out_lat=g.lat; a.out_lon=g.lon; db.add(SystemEvent(kind='attendance',message=f'Employee {eid} clocked out')); db.commit()
        return {'ok':True,'clock_out':a.clock_out.isoformat(),'attendance_id':a.id}
@app.post('/api/attendance/{eid}/break-start')
def break_start(eid:int):
    with SessionLocal() as db:
        a=current_att(db,eid)
        if not a: raise HTTPException(400,'Clock in first')
        active=db.query(Break).filter(Break.attendance_id==a.id,Break.ended_at==None).first()
        if active: raise HTTPException(400,'Break already active')
        b=Break(attendance_id=a.id,started_at=now()); db.add(b); db.commit(); return {'ok':True,'started_at':b.started_at.isoformat()}
@app.post('/api/attendance/{eid}/break-end')
def break_end(eid:int):
    with SessionLocal() as db:
        a=current_att(db,eid)
        if not a: raise HTTPException(400,'No active attendance')
        b=db.query(Break).filter(Break.attendance_id==a.id,Break.ended_at==None).first()
        if not b: raise HTTPException(400,'No active break')
        b.ended_at=now(); db.commit(); return {'ok':True,'ended_at':b.ended_at.isoformat()}
@app.get('/api/attendance/today')
def today():
    d=date.today(); start=datetime.combine(d,datetime.min.time()); end=datetime.combine(d,datetime.max.time())
    with SessionLocal() as db:
        rows=[]
        for e in db.query(Employee).filter(Employee.active==True).all():
            a=db.query(Attendance).filter(Attendance.employee_id==e.id,Attendance.clock_in>=start,Attendance.clock_in<=end).order_by(Attendance.id.desc()).first()
            rows.append({'employee_id':e.id,'name':e.name,'clock_in':a.clock_in.isoformat() if a else None,'clock_out':a.clock_out.isoformat() if a and a.clock_out else None,'working':bool(a and not a.clock_out),'verified':bool(a and a.verified)})
        return rows
@app.post('/api/projects')
def add_project(x:ProjectIn):
    with SessionLocal() as db: p=Project(**x.model_dump()); db.add(p); db.commit(); db.refresh(p); return {'id':p.id,'name':p.name}
@app.post('/api/time/start')
def start_time(x:TimeStart):
    with SessionLocal() as db:
        active=db.query(TimeEntry).filter(TimeEntry.employee_id==x.employee_id,TimeEntry.ended_at==None).first()
        if active: raise HTTPException(400,'Already tracking a project')
        p=db.get(Project,x.project_id)
        if not p: raise HTTPException(404,'Project not found')
        t=TimeEntry(employee_id=x.employee_id,project_id=x.project_id,started_at=now(),task=x.task); db.add(t); db.commit(); db.refresh(t); return {'ok':True,'id':t.id,'started_at':t.started_at.isoformat()}
@app.post('/api/time/{tid}/stop')
def stop_time(tid:int):
    with SessionLocal() as db:
        t=db.get(TimeEntry,tid)
        if not t or t.ended_at: raise HTTPException(404,'Active time entry not found')
        t.ended_at=now(); db.commit(); return {'ok':True,'ended_at':t.ended_at.isoformat()}
@app.get('/api/time/active/{eid}')
def active_time(eid:int):
    with SessionLocal() as db:
        t=db.query(TimeEntry).filter(TimeEntry.employee_id==eid,TimeEntry.ended_at==None).first()
        if not t:return None
        p=db.get(Project,t.project_id); return {'id':t.id,'project_id':t.project_id,'project':p.name,'task':t.task,'started_at':t.started_at.isoformat()}
@app.get('/api/timesheet')
def timesheet(employee_id:int=1):
    with SessionLocal() as db:
        ts=db.query(TimeEntry).filter(TimeEntry.employee_id==employee_id).order_by(TimeEntry.started_at.desc()).limit(100).all(); out=[]
        for t in ts:
            p=db.get(Project,t.project_id); sec=((t.ended_at or now())-t.started_at).total_seconds(); out.append({'id':t.id,'project':p.name if p else 'Unknown','task':t.task,'started_at':t.started_at.isoformat(),'ended_at':t.ended_at.isoformat() if t.ended_at else None,'hours':round(sec/3600,2),'active':t.ended_at is None})
        return out
@app.post('/api/leaves')
def leave(x:LeaveIn):
    with SessionLocal() as db: l=Leave(**x.model_dump()); db.add(l); db.commit(); db.refresh(l); return {'id':l.id,'status':l.status}
@app.get('/api/leaves')
def leaves():
    with SessionLocal() as db:
        ls=db.query(Leave).order_by(Leave.id.desc()).limit(100).all(); return [{'id':l.id,'employee_id':l.employee_id,'start_date':l.start_date.isoformat(),'end_date':l.end_date.isoformat(),'reason':l.reason,'status':l.status} for l in ls]
@app.get('/api/events')
def events():
    with SessionLocal() as db: return [{'id':x.id,'kind':x.kind,'message':x.message,'created_at':x.created_at.isoformat()} for x in db.query(SystemEvent).order_by(SystemEvent.id.desc()).limit(50).all()]
