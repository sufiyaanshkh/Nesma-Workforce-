"""NESMA Workforce API (enhanced backend)."""
from datetime import datetime, timezone, date, timedelta
from math import radians, sin, cos, asin, sqrt
from pathlib import Path
import os, base64, hashlib, hmac, json, secrets
from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, PlainTextResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import create_engine, String, Integer, Float, DateTime, Date, Boolean, Text, ForeignKey, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

BASE=Path(__file__).resolve().parent.parent
DB_URL=os.getenv("DATABASE_URL",f"sqlite:///{BASE/'nesma.db'}").strip()
if DB_URL.startswith("postgres://"):
    DB_URL=DB_URL.replace("postgres://","postgresql://",1)
if DB_URL.startswith("postgresql://"):
    DB_URL=DB_URL.replace("postgresql://","postgresql+psycopg://",1)
# Prisma Postgres requires TLS. Its pooled hostname is intended for app traffic.
if ("prisma.io" in DB_URL or "supabase.com" in DB_URL) and "sslmode=" not in DB_URL:
    DB_URL += ("&" if "?" in DB_URL else "?") + "sslmode=require"
if DB_URL.startswith("sqlite"):
    engine=create_engine(DB_URL,connect_args={"check_same_thread":False})
else:
    # Prisma Postgres uses PgBouncer in transaction mode. Disable psycopg's
    # automatic server-side prepared statements for compatibility with it.
    engine=create_engine(
        DB_URL,
        pool_pre_ping=True,
        pool_size=3,
        max_overflow=2,
        pool_recycle=1800,
        connect_args={"prepare_threshold":0,"connect_timeout":10},
    )
SessionLocal=sessionmaker(bind=engine,autocommit=False,autoflush=False)
class Base(DeclarativeBase): pass
class CompanySettings(Base):
    __tablename__="company_settings"; id:Mapped[int]=mapped_column(Integer,primary_key=True); company_name:Mapped[str]=mapped_column(String(160),default="NESMA Event Productions"); timezone:Mapped[str]=mapped_column(String(64),default="Asia/Kolkata"); work_start:Mapped[str]=mapped_column(String(10),default="09:00"); work_end:Mapped[str]=mapped_column(String(10),default="18:00"); break_minutes:Mapped[int]=mapped_column(Integer,default=60); overtime_after_hours:Mapped[float]=mapped_column(Float,default=8.0)
class Employee(Base):
    __tablename__="employees"; id:Mapped[int]=mapped_column(Integer,primary_key=True); name:Mapped[str]=mapped_column(String(120)); phone:Mapped[str]=mapped_column(String(40),default=""); role:Mapped[str]=mapped_column(String(80),default="Employee"); active:Mapped[bool]=mapped_column(Boolean,default=True); created_at:Mapped[datetime]=mapped_column(DateTime,default=lambda:datetime.now(timezone.utc))
class Location(Base):
    __tablename__="locations"; id:Mapped[int]=mapped_column(Integer,primary_key=True); name:Mapped[str]=mapped_column(String(120)); lat:Mapped[float]=mapped_column(Float); lon:Mapped[float]=mapped_column(Float); radius_m:Mapped[float]=mapped_column(Float,default=50); active:Mapped[bool]=mapped_column(Boolean,default=True)
class Attendance(Base):
    __tablename__="attendance"; id:Mapped[int]=mapped_column(Integer,primary_key=True); employee_id:Mapped[int]=mapped_column(ForeignKey("employees.id")); clock_in:Mapped[datetime]=mapped_column(DateTime); clock_out:Mapped[datetime|None]=mapped_column(DateTime,nullable=True); in_lat:Mapped[float|None]=mapped_column(Float,nullable=True); in_lon:Mapped[float|None]=mapped_column(Float,nullable=True); in_accuracy:Mapped[float|None]=mapped_column(Float,nullable=True); out_lat:Mapped[float|None]=mapped_column(Float,nullable=True); out_lon:Mapped[float|None]=mapped_column(Float,nullable=True); out_accuracy:Mapped[float|None]=mapped_column(Float,nullable=True); verified:Mapped[bool]=mapped_column(Boolean,default=False); source:Mapped[str]=mapped_column(String(30),default="web")
class Break(Base):
    __tablename__="breaks"; id:Mapped[int]=mapped_column(Integer,primary_key=True); attendance_id:Mapped[int]=mapped_column(ForeignKey("attendance.id")); started_at:Mapped[datetime]=mapped_column(DateTime); ended_at:Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
class Project(Base):
    __tablename__="projects"
    id:Mapped[int]=mapped_column(Integer,primary_key=True)
    name:Mapped[str]=mapped_column(String(160))
    client:Mapped[str]=mapped_column(String(160),default="")
    project_type:Mapped[str]=mapped_column(String(30),default="project")
    event_type:Mapped[str]=mapped_column(String(100),default="")
    event_date:Mapped[date|None]=mapped_column(Date,nullable=True)
    start_time:Mapped[str]=mapped_column(String(10),default="")
    end_time:Mapped[str]=mapped_column(String(10),default="")
    venue:Mapped[str]=mapped_column(String(200),default="")
    setup_datetime:Mapped[str]=mapped_column(String(30),default="")
    dismantle_datetime:Mapped[str]=mapped_column(String(30),default="")
    location:Mapped[str]=mapped_column(String(200),default="")
    crew:Mapped[str]=mapped_column(Text,default="")
    equipment:Mapped[str]=mapped_column(Text,default="")
    led_required:Mapped[float]=mapped_column(Float,default=0)
    transportation:Mapped[str]=mapped_column(String(30),default="self")
    stand:Mapped[str]=mapped_column(String(30),default="self")
    checklist:Mapped[str]=mapped_column(Text,default="")
    event_status:Mapped[str]=mapped_column(String(40),default="planning")
    status:Mapped[str]=mapped_column(String(30),default="active")
    budget_hours:Mapped[float]=mapped_column(Float,default=0)
    notes:Mapped[str]=mapped_column(Text,default="")
    created_at:Mapped[datetime]=mapped_column(DateTime,default=lambda:datetime.now(timezone.utc))
class InventoryItem(Base):
    __tablename__="inventory_items"
    id:Mapped[int]=mapped_column(Integer,primary_key=True)
    name:Mapped[str]=mapped_column(String(160),unique=True)
    category:Mapped[str]=mapped_column(String(80),default="General")
    unit:Mapped[str]=mapped_column(String(30),default="nos")
    available_qty:Mapped[float]=mapped_column(Float,default=0)
    reorder_level:Mapped[float]=mapped_column(Float,default=0)
    notes:Mapped[str]=mapped_column(Text,default="")
    active:Mapped[bool]=mapped_column(Boolean,default=True)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=lambda:datetime.now(timezone.utc))
class EventInventory(Base):
    __tablename__="event_inventory"
    id:Mapped[int]=mapped_column(Integer,primary_key=True)
    project_id:Mapped[int]=mapped_column(ForeignKey("projects.id"))
    item_id:Mapped[int]=mapped_column(ForeignKey("inventory_items.id"))
    issued_qty:Mapped[float]=mapped_column(Float,default=0)
    returned_qty:Mapped[float]=mapped_column(Float,default=0)
    issued_checked:Mapped[bool]=mapped_column(Boolean,default=False)
    returned_checked:Mapped[bool]=mapped_column(Boolean,default=False)
    notes:Mapped[str]=mapped_column(Text,default="")
class TimeEntry(Base):
    __tablename__="time_entries"; id:Mapped[int]=mapped_column(Integer,primary_key=True); employee_id:Mapped[int]=mapped_column(ForeignKey("employees.id")); project_id:Mapped[int]=mapped_column(ForeignKey("projects.id")); started_at:Mapped[datetime]=mapped_column(DateTime); ended_at:Mapped[datetime|None]=mapped_column(DateTime,nullable=True); task:Mapped[str]=mapped_column(String(200),default=""); billable:Mapped[bool]=mapped_column(Boolean,default=True)
class Task(Base):
    __tablename__="tasks"; id:Mapped[int]=mapped_column(Integer,primary_key=True); project_id:Mapped[int|None]=mapped_column(ForeignKey("projects.id"),nullable=True); title:Mapped[str]=mapped_column(String(220)); description:Mapped[str]=mapped_column(Text,default=""); assignee_id:Mapped[int|None]=mapped_column(ForeignKey("employees.id"),nullable=True); priority:Mapped[str]=mapped_column(String(20),default="medium"); status:Mapped[str]=mapped_column(String(30),default="todo"); due_date:Mapped[date|None]=mapped_column(Date,nullable=True)
class Leave(Base):
    __tablename__="leaves"; id:Mapped[int]=mapped_column(Integer,primary_key=True); employee_id:Mapped[int]=mapped_column(ForeignKey("employees.id")); start_date:Mapped[date]=mapped_column(Date); end_date:Mapped[date]=mapped_column(Date); reason:Mapped[str]=mapped_column(Text,default=""); leave_type:Mapped[str]=mapped_column(String(40),default="Casual"); status:Mapped[str]=mapped_column(String(30),default="pending"); approved_by:Mapped[str]=mapped_column(String(120),default="")
class Holiday(Base):
    __tablename__="holidays"; id:Mapped[int]=mapped_column(Integer,primary_key=True); holiday_date:Mapped[date]=mapped_column(Date); name:Mapped[str]=mapped_column(String(160))
class WhatsAppSession(Base):
    __tablename__="whatsapp_sessions"; id:Mapped[int]=mapped_column(Integer,primary_key=True); phone:Mapped[str]=mapped_column(String(40),unique=True); pending_action:Mapped[str]=mapped_column(String(40),default=""); updated_at:Mapped[datetime]=mapped_column(DateTime,default=lambda:datetime.now(timezone.utc))
class User(Base):
    __tablename__="users"; id:Mapped[int]=mapped_column(Integer,primary_key=True); email:Mapped[str]=mapped_column(String(180),unique=True,index=True); password_hash:Mapped[str]=mapped_column(String(300)); role:Mapped[str]=mapped_column(String(20),default="employee"); employee_id:Mapped[int|None]=mapped_column(ForeignKey("employees.id"),nullable=True); active:Mapped[bool]=mapped_column(Boolean,default=True); can_create_tasks:Mapped[bool]=mapped_column(Boolean,default=False,nullable=False); can_create_projects:Mapped[bool]=mapped_column(Boolean,default=False,nullable=False); created_at:Mapped[datetime]=mapped_column(DateTime,default=lambda:datetime.now(timezone.utc))
class SystemEvent(Base):
    __tablename__="system_events"; id:Mapped[int]=mapped_column(Integer,primary_key=True); kind:Mapped[str]=mapped_column(String(60)); message:Mapped[str]=mapped_column(Text); created_at:Mapped[datetime]=mapped_column(DateTime,default=lambda:datetime.now(timezone.utc))
Base.metadata.create_all(engine)
def migrate_schema():
    tables=inspect(engine).get_table_names()
    if "projects" not in tables:return
    existing={x["name"] for x in inspect(engine).get_columns("projects")}
    additions={"project_type":"VARCHAR(30) DEFAULT 'project'","event_type":"VARCHAR(100) DEFAULT ''","venue":"VARCHAR(200) DEFAULT ''","setup_datetime":"VARCHAR(30) DEFAULT ''","dismantle_datetime":"VARCHAR(30) DEFAULT ''","crew":"TEXT DEFAULT ''","equipment":"TEXT DEFAULT ''","led_required":"FLOAT DEFAULT 0","transportation":"VARCHAR(30) DEFAULT 'self'","stand":"VARCHAR(30) DEFAULT 'self'","checklist":"TEXT DEFAULT ''","event_status":"VARCHAR(40) DEFAULT 'planning'"}
    with engine.begin() as conn:
        for name,definition in additions.items():
            if name not in existing:conn.execute(text("ALTER TABLE projects ADD COLUMN "+name+" "+definition))
        if "users" in tables:
            user_columns={x["name"] for x in inspect(engine).get_columns("users")}
            if "can_create_tasks" not in user_columns:conn.execute(text("ALTER TABLE users ADD COLUMN can_create_tasks BOOLEAN NOT NULL DEFAULT FALSE"))
            if "can_create_projects" not in user_columns:conn.execute(text("ALTER TABLE users ADD COLUMN can_create_projects BOOLEAN NOT NULL DEFAULT FALSE"))
migrate_schema()
AUTH_SECRET=os.getenv("AUTH_SECRET","change-this-secret-before-production").encode()
def pw_hash(p):
    salt=secrets.token_hex(16); digest=hashlib.pbkdf2_hmac("sha256",p.encode(),salt.encode(),180000).hex(); return salt+"$"+digest
def pw_verify(p,h):
    try:
        salt,d=h.split("$",1); return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256",p.encode(),salt.encode(),180000).hex(),d)
    except Exception:return False
def make_token(u):
    payload={"uid":u.id,"role":u.role,"employee_id":u.employee_id,"exp":int(datetime.now(timezone.utc).timestamp())+86400}
    raw=base64.urlsafe_b64encode(json.dumps(payload,separators=(",",":")).encode()).decode().rstrip("=")
    sig=hmac.new(AUTH_SECRET,raw.encode(),hashlib.sha256).hexdigest(); return raw+"."+sig
def read_token(tok):
    try:
        raw,sig=tok.split(".",1); expected=hmac.new(AUTH_SECRET,raw.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig,expected): return None
        payload=json.loads(base64.urlsafe_b64decode(raw+"="*((4-len(raw)%4)%4)))
        return payload if payload["exp"]>=int(datetime.now(timezone.utc).timestamp()) else None
    except Exception:return None
def now(): return datetime.now(timezone.utc).replace(tzinfo=None)
def dist_m(a,b,c,d):
    r=6371000;p1,p2=radians(a),radians(c);dp=radians(c-a);dl=radians(d-b);x=sin(dp/2)**2+cos(p1)*cos(p2)*sin(dl/2)**2;return 2*r*asin(sqrt(x))
def current_att(db,eid): return db.query(Attendance).filter(Attendance.employee_id==eid,Attendance.clock_out==None).order_by(Attendance.id.desc()).first()
def active_break(db,aid): return db.query(Break).filter(Break.attendance_id==aid,Break.ended_at==None).first()
def seed(db):
    if not db.query(CompanySettings).first(): db.add(CompanySettings())
    if not db.query(Employee).first(): db.add(Employee(name="NESMA Employee",role="Event Technician"))
    db.flush()
    admin_email=os.getenv("ADMIN_EMAIL","admin@nesma.in").strip().lower()
    admin_pw=os.getenv("ADMIN_PASSWORD","ChangeMe@123")
    if not db.query(User).filter(User.email==admin_email).first(): db.add(User(email=admin_email,password_hash=pw_hash(admin_pw),role="admin"))
    emp=db.query(Employee).order_by(Employee.id).first()
    if emp and not db.query(User).filter(User.employee_id==emp.id).first(): db.add(User(email="employee@nesma.in",password_hash=pw_hash(os.getenv("EMPLOYEE_PASSWORD","Employee@123")),role="employee",employee_id=emp.id))
    loc=db.query(Location).first()
    if not loc: db.add(Location(name="NESMA Hubli Office",lat=15.3780529,lon=75.1413161,radius_m=50))
    else: loc.name="NESMA Hubli Office";loc.lat=15.3780529;loc.lon=75.1413161;loc.radius_m=50
    if not db.query(Project).first(): db.add(Project(name="Office / General",client="NESMA",location="Hubballi",status="active"))
    if not db.query(InventoryItem).first():
        items=[("LED Panels","LED / Display","panel",52,5),("Processor","LED / Display","nos",1,0),("Stabilizer","Power","nos",1,0),("Wi-Fi cable wire","Cables","box",1,0),("Connecting cables","Cables","set",1,0),("Honeywell cable wire","Cables","meter",20,5),("Nuts","Hardware","nos",0,0),("Plates","Hardware","nos",20,5),("Laptop (Lenovo)","IT","nos",1,0),("Charger wire","IT","nos",1,0),("Extra LED tile","LED / Display","nos",2,1),("Big stand","Staging","nos",2,1),("Plywood","Staging","nos",2,0),("Big ladder frame","Staging","nos",4,1),("Small ladder frame","Staging","nos",2,1),("Patti","Hardware","nos",0,0),("Patti 2","Hardware","nos",0,0),("Measuring tape","Tools","nos",1,0),("Huawei laptop bag","IT","nos",1,0),("Curtain Brown","Staging","piece",1,0),("Stools","Furniture","nos",2,0),("Water can (20 liter)","Utilities","nos",1,0),("Water dispenser","Utilities","nos",1,0),("Tool kit box","Tools","box",1,0),("Cleaning brush","Tools","nos",2,0)]
        for name,cat,unit,qty,reorder in items: db.add(InventoryItem(name=name,category=cat,unit=unit,available_qty=qty,reorder_level=reorder))
    db.commit()
with SessionLocal() as db: seed(db)
app=FastAPI(title="NESMA Workforce",version="3.0.0");app.mount("/static",StaticFiles(directory=BASE/"static"),name="static")
PUBLIC={"/","/api/health","/api/auth/login","/api/whatsapp/webhook","/api/whatsapp/status"}
ADMIN_PREFIX=("/api/settings","/api/employees","/api/report","/api/holidays","/api/events")
@app.middleware("http")
async def auth_middleware(request:Request,call_next):
    path=request.url.path
    if path.startswith("/static/") or path in PUBLIC: return await call_next(request)
    if not path.startswith("/api/"): return await call_next(request)
    auth=request.headers.get("Authorization",""); claims=read_token(auth[7:]) if auth.startswith("Bearer ") else None
    if not claims:return JSONResponse({"detail":"Authentication required"},status_code=401)
    with SessionLocal() as db:
        u=db.get(User,int(claims.get("uid") or 0))
        if not u or not u.active:return JSONResponse({"detail":"Account is inactive or no longer exists"},status_code=401)
        current={"uid":u.id,"role":u.role,"employee_id":u.employee_id,"can_create_tasks":bool(u.can_create_tasks),"can_create_projects":bool(u.can_create_projects)}
    request.state.user=current
    if current.get("role")=="employee":
        method=request.method.upper()
        allowed_task_create=path=="/api/tasks" and method=="POST" and current["can_create_tasks"]
        allowed_project_create=path=="/api/projects" and method=="POST" and current["can_create_projects"]
        employee_read=path=="/api/employees" and method=="GET" and (current["can_create_tasks"] or current["can_create_projects"])
        admin=(path.startswith(ADMIN_PREFIX) and not employee_read) or (path.startswith("/api/projects") and method!="GET" and not allowed_project_create) or (path.startswith("/api/tasks") and method=="POST" and not allowed_task_create) or (path.startswith("/api/tasks/") and method=="DELETE") or (path.startswith("/api/leaves/") and method=="PATCH")
        if admin:return JSONResponse({"detail":"You do not have permission to perform this action"},status_code=403)
        parts=path.strip("/").split("/")
        if len(parts)>=3 and parts[1]=="attendance":
            try:
                if int(parts[2])!=int(claims.get("employee_id") or 0):return JSONResponse({"detail":"Employee access restricted"},status_code=403)
            except ValueError: pass
        if path.startswith("/api/timesheet") and request.query_params.get("employee_id") and int(request.query_params["employee_id"])!=int(claims.get("employee_id") or 0):
            return JSONResponse({"detail":"Employee access restricted"},status_code=403)
    return await call_next(request)
@app.post("/api/auth/login")
def login(payload:dict):
    email=str(payload.get("email","")).strip().lower(); password=str(payload.get("password",""))
    with SessionLocal() as db:
        u=db.query(User).filter(User.email==email,User.active==True).first()
        if not u or not pw_verify(password,u.password_hash):raise HTTPException(401,"Invalid email or password")
        e=db.get(Employee,u.employee_id) if u.employee_id else None
        return {"token":make_token(u),"user":{"id":u.id,"email":u.email,"role":u.role,"employee_id":u.employee_id,"employee_name":e.name if e else "Administrator","can_create_tasks":bool(u.can_create_tasks),"can_create_projects":bool(u.can_create_projects)}}
@app.get("/api/auth/me")
def me(request:Request):
    c=request.state.user
    with SessionLocal() as db:
        u=db.get(User,c["uid"]); e=db.get(Employee,u.employee_id) if u and u.employee_id else None
        return {"id":u.id,"email":u.email,"role":u.role,"employee_id":u.employee_id,"employee_name":e.name if e else "Administrator","can_create_tasks":bool(u.can_create_tasks),"can_create_projects":bool(u.can_create_projects)}
@app.post("/api/auth/change-password")
def change_password(request:Request,payload:dict):
    with SessionLocal() as db:
        u=db.get(User,request.state.user["uid"])
        if not u or not pw_verify(str(payload.get("current","")),u.password_hash):raise HTTPException(400,"Current password is incorrect")
        p=str(payload.get("new",""))
        if len(p)<8:raise HTTPException(400,"New password must be at least 8 characters")
        u.password_hash=pw_hash(p);db.commit();return {"ok":True}

class GPS(BaseModel): lat:float;lon:float;accuracy:float|None=None
class EmployeeIn(BaseModel): name:str;phone:str="";role:str="Employee";email:str="";password:str="Employee@123";can_create_tasks:bool=False;can_create_projects:bool=False
class ProjectIn(BaseModel): name:str;client:str="";project_type:str="project";event_type:str="";event_date:date|None=None;start_time:str="";end_time:str="";venue:str="";setup_datetime:str="";dismantle_datetime:str="";location:str="";crew:str="";equipment:str="";led_required:float=0;transportation:str="self";stand:str="self";checklist:str="";event_status:str="planning";status:str="active";budget_hours:float=0;notes:str=""
class TimeStart(BaseModel): employee_id:int;project_id:int;task:str="";billable:bool=True
class LeaveIn(BaseModel): employee_id:int;start_date:date;end_date:date;reason:str="";leave_type:str="Casual"
class TaskIn(BaseModel): title:str;description:str="";project_id:int|None=None;assignee_id:int|None=None;priority:str="medium";status:str="todo";due_date:date|None=None
class AttendanceEdit(BaseModel): clock_in:datetime|None=None;clock_out:datetime|None=None;note:str=""
@app.get("/")
def home(): return FileResponse(BASE/"static/index.html")
@app.get("/api/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status":"online","database":"connected","service":"nesma-workforce","version":"3.1.0","time":now().isoformat()}
    except Exception:
        return JSONResponse({"status":"degraded","database":"unavailable","service":"nesma-workforce","version":"3.1.0","time":now().isoformat()},status_code=503)
@app.get("/api/bootstrap")
def bootstrap():
    with SessionLocal() as db:
        s=db.query(CompanySettings).first();loc=db.query(Location).filter(Location.active==True).first()
        return {"company":s.company_name,"timezone":s.timezone,"work_start":s.work_start,"work_end":s.work_end,"break_minutes":s.break_minutes,"overtime_after_hours":s.overtime_after_hours,"employees":[{"id":e.id,"name":e.name,"phone":e.phone,"role":e.role} for e in db.query(Employee).filter(Employee.active==True).order_by(Employee.name).all()],"projects":[{"id":p.id,"name":p.name,"client":p.client,"event_date":p.event_date.isoformat() if p.event_date else None,"start_time":p.start_time,"end_time":p.end_time,"location":p.location,"status":p.status,"budget_hours":p.budget_hours,"notes":p.notes} for p in db.query(Project).order_by(Project.id.desc()).all()],"location":{"name":loc.name,"lat":loc.lat,"lon":loc.lon,"radius_m":loc.radius_m}}
@app.put("/api/settings")
def update_settings(payload:dict):
    with SessionLocal() as db:
        s=db.query(CompanySettings).first();loc=db.query(Location).first()
        for k in ["company_name","timezone","work_start","work_end","break_minutes","overtime_after_hours"]:
            if k in payload:setattr(s,k,payload[k])
        for k in ["name","lat","lon","radius_m"]:
            if k in payload.get("office",{}):setattr(loc,k,payload["office"][k])
        db.commit();return {"ok":True}
@app.get("/api/me/summary")
def my_summary(request:Request):
    eid=request.state.user.get("employee_id")
    if not eid:return {"role":"admin"}
    d=date.today();start=datetime.combine(d,datetime.min.time());end=datetime.combine(d,datetime.max.time())
    with SessionLocal() as db:
        e=db.get(Employee,eid);a=db.query(Attendance).filter(Attendance.employee_id==eid,Attendance.clock_in>=start,Attendance.clock_in<=end).order_by(Attendance.id.desc()).first()
        return {"employee_id":eid,"name":e.name,"clock_in":a.clock_in.isoformat() if a else None,"clock_out":a.clock_out.isoformat() if a and a.clock_out else None,"working":bool(a and not a.clock_out),"verified":bool(a and a.verified),"break_active":bool(a and active_break(db,a.id))}
@app.get("/api/employees")
def employees(request:Request):
    with SessionLocal() as db:
        out=[]
        for e in db.query(Employee).order_by(Employee.name).all():
            u=db.query(User).filter(User.employee_id==e.id).first()
            item={"id":e.id,"name":e.name,"phone":e.phone,"role":e.role,"active":e.active}
            if request.state.user.get("role")=="admin":item.update({"email":u.email if u else "","can_create_tasks":bool(u.can_create_tasks) if u else False,"can_create_projects":bool(u.can_create_projects) if u else False})
            out.append(item)
        return out
@app.post("/api/employees")
def add_employee(x:EmployeeIn):
    with SessionLocal() as db:
        email=(x.email or (x.phone+"@employee.local")).strip().lower()
        if db.query(User).filter(User.email==email).first():raise HTTPException(400,"Email already exists")
        e=Employee(name=x.name,phone=x.phone,role=x.role);db.add(e);db.flush()
        db.add(User(email=email,password_hash=pw_hash(x.password),role="employee",employee_id=e.id,can_create_tasks=x.can_create_tasks,can_create_projects=x.can_create_projects))
        db.commit();db.refresh(e);return {"id":e.id,"name":e.name,"email":email}
@app.delete("/api/employees/{eid}")
def delete_employee(eid:int):
    # Archive rather than hard-delete: attendance, timesheets and project history
    # retain their employee foreign keys, while the account immediately loses access.
    with SessionLocal() as db:
        e=db.get(Employee,eid)
        if not e:raise HTTPException(404,"Employee not found")
        e.active=False
        u=db.query(User).filter(User.employee_id==eid).first()
        if u:u.active=False
        db.commit()
        return {"ok":True,"archived":True,"message":"Employee removed and login access disabled"}

@app.patch("/api/employees/{eid}")
def update_employee(eid:int,payload:dict):
    with SessionLocal() as db:
        e=db.get(Employee,eid)
        if not e:raise HTTPException(404,"Employee not found")
        for k in ["name","phone","role","active"]:
            if k in payload:setattr(e,k,payload[k])
        u=db.query(User).filter(User.employee_id==eid).first()
        if u:
            for k in ["can_create_tasks","can_create_projects"]:
                if k in payload:setattr(u,k,bool(payload[k]))
            if "active" in payload:u.active=bool(payload["active"])
        db.commit();return {"ok":True}
@app.get("/api/attendance/today")
def attendance_today():
    d=date.today();start=datetime.combine(d,datetime.min.time());end=datetime.combine(d,datetime.max.time())
    with SessionLocal() as db:
        out=[]
        for e in db.query(Employee).filter(Employee.active==True).order_by(Employee.name).all():
            a=db.query(Attendance).filter(Attendance.employee_id==e.id,Attendance.clock_in>=start,Attendance.clock_in<=end).order_by(Attendance.id.desc()).first();gross=br=0
            if a:
                gross=((a.clock_out or now())-a.clock_in).total_seconds()/3600;br=sum(((b.ended_at or now())-b.started_at).total_seconds() for b in db.query(Break).filter(Break.attendance_id==a.id).all())/3600
            out.append({"employee_id":e.id,"name":e.name,"clock_in":a.clock_in.isoformat() if a else None,"clock_out":a.clock_out.isoformat() if a and a.clock_out else None,"working":bool(a and not a.clock_out),"verified":bool(a and a.verified),"source":a.source if a else None,"total_hours":round(gross,2),"break_hours":round(br,2),"effective_hours":round(max(gross-br,0),2)})
        return out
def validate_geofence(g,loc):
    d=dist_m(g.lat,g.lon,loc.lat,loc.lon);allow=min(max(g.accuracy or 0,0),30)
    if d>loc.radius_m+allow:raise HTTPException(400,f"Outside geofence: {d:.0f}m from {loc.name}; strict radius {loc.radius_m:.0f}m")
    return d
@app.post("/api/attendance/{eid}/clock-in")
def clock_in(eid:int,g:GPS):
    with SessionLocal() as db:
        e=db.get(Employee,eid);loc=db.query(Location).filter(Location.active==True).first()
        if not e:raise HTTPException(404,"Employee not found")
        if current_att(db,eid):raise HTTPException(400,"Already clocked in")
        d=validate_geofence(g,loc);a=Attendance(employee_id=eid,clock_in=now(),in_lat=g.lat,in_lon=g.lon,in_accuracy=g.accuracy,verified=True,source="web");db.add(a);db.commit();db.refresh(a);return {"ok":True,"attendance_id":a.id,"clock_in":a.clock_in.isoformat(),"distance_m":round(d,1),"accuracy_m":g.accuracy,"verified":True}
@app.post("/api/attendance/{eid}/clock-out")
def clock_out(eid:int,g:GPS):
    with SessionLocal() as db:
        e=db.get(Employee,eid);a=current_att(db,eid);loc=db.query(Location).filter(Location.active==True).first()
        if not e or not a:raise HTTPException(400,"No active attendance")
        d=validate_geofence(g,loc);a.clock_out=now();a.out_lat=g.lat;a.out_lon=g.lon;a.out_accuracy=g.accuracy;db.commit();return {"ok":True,"clock_out":a.clock_out.isoformat(),"distance_m":round(d,1)}
@app.post("/api/attendance/{eid}/break-start")
def break_start(eid:int):
    with SessionLocal() as db:
        a=current_att(db,eid)
        if not a:raise HTTPException(400,"Clock in first")
        if active_break(db,a.id):raise HTTPException(400,"Break already active")
        b=Break(attendance_id=a.id,started_at=now());db.add(b);db.commit();return {"ok":True,"started_at":b.started_at.isoformat()}
@app.post("/api/attendance/{eid}/break-end")
def break_end(eid:int):
    with SessionLocal() as db:
        a=current_att(db,eid);b=active_break(db,a.id) if a else None
        if not a or not b:raise HTTPException(400,"No active break")
        b.ended_at=now();db.commit();return {"ok":True,"ended_at":b.ended_at.isoformat()}
@app.post("/api/attendance/{eid}/amend")
def amend(eid:int,payload:AttendanceEdit):
    with SessionLocal() as db:
        a=db.query(Attendance).filter(Attendance.employee_id==eid).order_by(Attendance.id.desc()).first()
        if not a:raise HTTPException(404,"Attendance not found")
        if payload.clock_in:a.clock_in=payload.clock_in
        if payload.clock_out:a.clock_out=payload.clock_out
        db.add(SystemEvent(kind="amendment",message=f"Employee {eid}: {payload.note}"));db.commit();return {"ok":True}
@app.get("/api/projects")
def projects():
    with SessionLocal() as db:
        return [{"id":p.id,"name":p.name,"client":p.client,"project_type":p.project_type,"event_type":p.event_type,"event_date":p.event_date.isoformat() if p.event_date else None,"start_time":p.start_time,"end_time":p.end_time,"venue":p.venue,"setup_datetime":p.setup_datetime,"dismantle_datetime":p.dismantle_datetime,"location":p.location,"crew":p.crew,"equipment":p.equipment,"led_required":p.led_required,"transportation":p.transportation,"stand":p.stand,"checklist":p.checklist,"event_status":p.event_status,"status":p.status,"budget_hours":p.budget_hours,"notes":p.notes} for p in db.query(Project).order_by(Project.id.desc()).all()]
@app.post("/api/projects")
def add_project(x:ProjectIn):
    with SessionLocal() as db:
        p=Project(**x.model_dump());db.add(p);db.commit();db.refresh(p);return {"id":p.id,"name":p.name}
@app.patch("/api/projects/{pid}")
def update_project(pid:int,payload:dict):
    with SessionLocal() as db:
        p=db.get(Project,pid)
        if not p:raise HTTPException(404,"Project not found")
        for k in ["name","client","project_type","event_type","event_date","start_time","end_time","venue","setup_datetime","dismantle_datetime","location","crew","equipment","led_required","transportation","stand","checklist","event_status","status","budget_hours","notes"]:
            if k in payload:setattr(p,k,payload[k])
        db.commit();return {"ok":True}
@app.get("/api/inventory")
def inventory():
    with SessionLocal() as db:
        return [{"id":i.id,"name":i.name,"category":i.category,"unit":i.unit,"available_qty":i.available_qty,"reorder_level":i.reorder_level,"notes":i.notes,"low_stock":i.available_qty<=i.reorder_level} for i in db.query(InventoryItem).filter(InventoryItem.active==True).order_by(InventoryItem.category,InventoryItem.name).all()]
@app.post("/api/inventory")
def add_inventory(payload:dict):
    with SessionLocal() as db:
        i=InventoryItem(name=str(payload.get("name","")).strip(),category=str(payload.get("category","General")),unit=str(payload.get("unit","nos")),available_qty=float(payload.get("available_qty",0)),reorder_level=float(payload.get("reorder_level",0)),notes=str(payload.get("notes","")))
        if not i.name:raise HTTPException(400,"Inventory name is required")
        db.add(i);db.commit();db.refresh(i);return {"id":i.id}
@app.patch("/api/inventory/{iid}")
def update_inventory(iid:int,payload:dict):
    with SessionLocal() as db:
        i=db.get(InventoryItem,iid)
        if not i:raise HTTPException(404,"Inventory item not found")
        for k in ["name","category","unit","available_qty","reorder_level","notes","active"]:
            if k in payload:setattr(i,k,payload[k])
        db.commit();return {"ok":True}
@app.get("/api/projects/{pid}/inventory")
def project_inventory(pid:int):
    with SessionLocal() as db:
        out=[]
        for r in db.query(EventInventory).filter(EventInventory.project_id==pid).all():
            i=db.get(InventoryItem,r.item_id)
            out.append({"id":r.id,"item_id":r.item_id,"name":i.name if i else "Unknown","unit":i.unit if i else "nos","issued_qty":r.issued_qty,"returned_qty":r.returned_qty,"issued_checked":r.issued_checked,"returned_checked":r.returned_checked})
        return out
@app.put("/api/projects/{pid}/inventory")
def save_project_inventory(pid:int,payload:list):
    with SessionLocal() as db:
        if not db.get(Project,pid):raise HTTPException(404,"Project not found")
        for r in db.query(EventInventory).filter(EventInventory.project_id==pid).all():db.delete(r)
        db.flush()
        for x in payload:
            item=db.get(InventoryItem,int(x.get("item_id",0)))
            if not item:continue
            qty=max(float(x.get("issued_qty",0)),0)
            if qty>item.available_qty:raise HTTPException(400,f"Only {item.available_qty:g} {item.unit} of {item.name} available")
            db.add(EventInventory(project_id=pid,item_id=item.id,issued_qty=qty,returned_qty=max(float(x.get("returned_qty",0)),0),issued_checked=bool(x.get("issued_checked",False)),returned_checked=bool(x.get("returned_checked",False))))
        db.commit();return {"ok":True}
@app.get("/api/time/active/{eid}")
def active_time(eid:int):
    with SessionLocal() as db:
        t=db.query(TimeEntry).filter(TimeEntry.employee_id==eid,TimeEntry.ended_at==None).first()
        if not t:return None
        p=db.get(Project,t.project_id);return {"id":t.id,"project_id":t.project_id,"project":p.name if p else "Unknown","task":t.task,"started_at":t.started_at.isoformat(),"billable":t.billable}
@app.post("/api/time/start")
def start_time(x:TimeStart):
    with SessionLocal() as db:
        if not current_att(db,x.employee_id):raise HTTPException(400,"Clock in before starting project time")
        if db.query(TimeEntry).filter(TimeEntry.employee_id==x.employee_id,TimeEntry.ended_at==None).first():raise HTTPException(400,"Already tracking a project")
        p=db.get(Project,x.project_id)
        if not p:raise HTTPException(404,"Project not found")
        t=TimeEntry(**x.model_dump(),started_at=now());db.add(t);db.commit();db.refresh(t);return {"ok":True,"id":t.id}
@app.post("/api/time/{tid}/stop")
def stop_time(tid:int):
    with SessionLocal() as db:
        t=db.get(TimeEntry,tid)
        if not t or t.ended_at:raise HTTPException(404,"Active time entry not found")
        t.ended_at=now();db.commit();return {"ok":True}
@app.get("/api/timesheet")
def timesheet(employee_id:int=1,days:int=31):
    since=now()-timedelta(days=max(days,1));out=[]
    with SessionLocal() as db:
        for t in db.query(TimeEntry).filter(TimeEntry.employee_id==employee_id,TimeEntry.started_at>=since).order_by(TimeEntry.started_at.desc()).limit(300).all():
            p=db.get(Project,t.project_id);sec=((t.ended_at or now())-t.started_at).total_seconds();out.append({"id":t.id,"project":p.name if p else "Unknown","task":t.task,"started_at":t.started_at.isoformat(),"ended_at":t.ended_at.isoformat() if t.ended_at else None,"hours":round(sec/3600,2),"active":t.ended_at is None,"billable":t.billable})
        return out
@app.get("/api/tasks")
def tasks(request:Request,status:str|None=None):
    with SessionLocal() as db:
        q=db.query(Task).order_by(Task.id.desc())
        if request.state.user.get("role")=="employee": q=q.filter(Task.assignee_id==request.state.user.get("employee_id"))
        if status:q=q.filter(Task.status==status)
        out=[]
        for t in q.limit(300).all():
            p=db.get(Project,t.project_id);e=db.get(Employee,t.assignee_id) if t.assignee_id else None;out.append({"id":t.id,"title":t.title,"description":t.description,"project_id":t.project_id,"project":p.name if p else "","assignee_id":t.assignee_id,"assignee":e.name if e else "","priority":t.priority,"status":t.status,"due_date":t.due_date.isoformat() if t.due_date else None})
        return out
@app.post("/api/tasks")
def create_task(x:TaskIn):
    with SessionLocal() as db:t=Task(**x.model_dump());db.add(t);db.commit();db.refresh(t);return {"id":t.id}
@app.patch("/api/tasks/{tid}")
def update_task(tid:int,payload:dict,request:Request):
    with SessionLocal() as db:
        t=db.get(Task,tid)
        if not t:raise HTTPException(404,"Task not found")
        if request.state.user.get("role")=="employee" and t.assignee_id!=request.state.user.get("employee_id"): raise HTTPException(403,"You can only update your own tasks")
        allowed=["status"] if request.state.user.get("role")=="employee" else ["title","description","project_id","assignee_id","priority","status","due_date"]
        for k in allowed:
            if k in payload:setattr(t,k,payload[k])
        db.commit();return {"ok":True}
@app.get("/api/leaves")
def leaves(status:str|None=None):
    with SessionLocal() as db:
        q=db.query(Leave).order_by(Leave.id.desc())
        if status:q=q.filter(Leave.status==status)
        return [{"id":l.id,"employee_id":l.employee_id,"employee":db.get(Employee,l.employee_id).name if db.get(Employee,l.employee_id) else "","start_date":l.start_date.isoformat(),"end_date":l.end_date.isoformat(),"reason":l.reason,"leave_type":l.leave_type,"status":l.status,"approved_by":l.approved_by} for l in q.limit(300).all()]
@app.post("/api/leaves")
def leave(x:LeaveIn,request:Request):
    if x.end_date<x.start_date:raise HTTPException(400,"End date must be after start date")
    if request.state.user.get("role")=="employee": x.employee_id=int(request.state.user.get("employee_id") or 0)
    with SessionLocal() as db:l=Leave(**x.model_dump());db.add(l);db.commit();db.refresh(l);return {"id":l.id,"status":l.status}
@app.patch("/api/leaves/{lid}")
def update_leave(lid:int,payload:dict):
    with SessionLocal() as db:
        l=db.get(Leave,lid)
        if not l:raise HTTPException(404,"Leave not found")
        if payload.get("status"):l.status=payload["status"];l.approved_by=payload.get("approved_by","Admin")
        db.commit();return {"ok":True}
@app.get("/api/holidays")
def holidays():
    with SessionLocal() as db:return [{"id":h.id,"date":h.holiday_date.isoformat(),"name":h.name} for h in db.query(Holiday).order_by(Holiday.holiday_date).all()]
@app.post("/api/holidays")
def add_holiday(payload:dict):
    with SessionLocal() as db:h=Holiday(holiday_date=date.fromisoformat(payload["date"]),name=payload["name"]);db.add(h);db.commit();return {"ok":True}
@app.get("/api/report/summary")
def report_summary(days:int=30):
    start=datetime.combine(date.today()-timedelta(days=max(days,1)-1),datetime.min.time());out=[]
    with SessionLocal() as db:
        for e in db.query(Employee).filter(Employee.active==True).all():
            hours=ot=0;records=db.query(Attendance).filter(Attendance.employee_id==e.id,Attendance.clock_in>=start).all()
            for a in records:
                gross=((a.clock_out or now())-a.clock_in).total_seconds()/3600;br=sum(((b.ended_at or now())-b.started_at).total_seconds() for b in db.query(Break).filter(Break.attendance_id==a.id).all())/3600;eff=max(gross-br,0);hours+=eff;ot+=max(eff-8,0)
            out.append({"employee_id":e.id,"employee":e.name,"days_present":len(records),"hours":round(hours,2),"overtime":round(ot,2)})
        return out
try:
    from .whatsapp import send_text,send_buttons,extract_messages,menu_text,configured as whatsapp_configured,normalize_phone as wa_normalize_phone
except ImportError:
    from whatsapp import send_text,send_buttons,extract_messages,menu_text,configured as whatsapp_configured,normalize_phone as wa_normalize_phone
def wa_employee(db,phone):
    phone=wa_normalize_phone(phone)
    for e in db.query(Employee).filter(Employee.active==True).all():
        if phone and wa_normalize_phone(e.phone)==phone:return e
    return None
async def handle_whatsapp_message(msg):
    sender=wa_normalize_phone(msg.get("from",""));text=(msg.get("text") or "").strip().lower();location=msg.get("location")
    with SessionLocal() as db:
        e=wa_employee(db,sender);owner=wa_normalize_phone(os.getenv("NESMA_OWNER_PHONE",""));is_owner=bool(owner and sender==owner);session=db.query(WhatsAppSession).filter(WhatsAppSession.phone==sender).first()
        if not session:session=WhatsAppSession(phone=sender,pending_action="");db.add(session);db.commit();db.refresh(session)
        if location:
            if not e:return await send_text(sender,"❌ Number not registered with NESMA Workforce.")
            loc=db.query(Location).filter(Location.active==True).first();d=dist_m(float(location["lat"]),float(location["lon"]),loc.lat,loc.lon)
            if d>loc.radius_m:return await send_text(sender,f"❌ Location rejected. You are about {d:.0f}m away. Allowed radius: {loc.radius_m:.0f}m.")
            if session.pending_action=="clock_out":
                a=current_att(db,e.id)
                if not a:return await send_text(sender,"⚠️ You are not clocked in.")
                a.clock_out=now();a.out_lat=float(location["lat"]);a.out_lon=float(location["lon"]);a.source="whatsapp";session.pending_action="";db.commit();return await send_text(sender,f"🔴 *Clock-out successful*\n{e.name}\n📍 {loc.name}\n📏 {d:.0f}m")
            if current_att(db,e.id):return await send_text(sender,"⚠️ You are already clocked in.")
            a=Attendance(employee_id=e.id,clock_in=now(),in_lat=float(location["lat"]),in_lon=float(location["lon"]),verified=True,source="whatsapp");session.pending_action="";db.add(a);db.commit();return await send_text(sender,f"✅ *Clock-in successful*\n{e.name}\n📍 {loc.name}\n📏 {d:.0f}m")
        if text in {"hi","hello","menu","start","help","home"}:return await send_text(sender,menu_text())
        if text in {"clock in","clockin","in"}:
            if not e:return await send_text(sender,"❌ Number not registered.")
            if current_att(db,e.id):return await send_text(sender,"⚠️ Already clocked in.")
            session.pending_action="clock_in";db.commit();return await send_text(sender,"📍 Share your current WhatsApp location to clock in.")
        if text in {"clock out","clockout","out"}:
            if not e:return await send_text(sender,"❌ Number not registered.")
            if not current_att(db,e.id):return await send_text(sender,"⚠️ You are not clocked in.")
            session.pending_action="clock_out";db.commit();return await send_text(sender,"📍 Share your current location to complete clock-out.")
        if text in {"break","start break"}:
            if not e:return await send_text(sender,"❌ Number not registered.")
            a=current_att(db,e.id)
            if not a:return await send_text(sender,"⚠️ Clock in first.")
            b=active_break(db,a.id)
            if b:b.ended_at=now();db.commit();return await send_text(sender,"▶️ Break ended.")
            db.add(Break(attendance_id=a.id,started_at=now()));db.commit();return await send_text(sender,"☕ Break started. Send *break* again to end it.")
        if text in {"today","attendance","status"}:
            target=e if e else None
            if not e and not is_owner:return await send_text(sender,"❌ Number not registered.")
            d=date.today();start=datetime.combine(d,datetime.min.time());end=datetime.combine(d,datetime.max.time());emps=[target] if target else db.query(Employee).filter(Employee.active==True).all();lines=[]
            for x in emps:
                a=db.query(Attendance).filter(Attendance.employee_id==x.id,Attendance.clock_in>=start,Attendance.clock_in<=end).order_by(Attendance.id.desc()).first()
                if a:lines.append(f"• {x.name}: {'🟢 Working' if not a.clock_out else '⚪ Finished'} — {a.clock_in.strftime('%I:%M %p')}")
            return await send_text(sender,"📊 *NESMA Attendance*\n\n"+("\n".join(lines) or "No attendance recorded today."))
        if text in {"projects","project"}:
            ps=db.query(Project).filter(Project.status=="active").order_by(Project.id.desc()).limit(10).all();return await send_text(sender,"🎪 *Active projects*\n\n"+("\n".join("• "+p.name for p in ps) or "No active projects."))
        if text.startswith("leave") and e:
            parts=text.split(maxsplit=3)
            if len(parts)>=4:
                try:
                    sd,ed=date.fromisoformat(parts[1]),date.fromisoformat(parts[2]);
                    if ed<sd:raise ValueError
                    db.add(Leave(employee_id=e.id,start_date=sd,end_date=ed,reason=parts[3]));db.commit();return await send_text(sender,f"🏖️ Leave submitted: {sd} → {ed}. Pending approval.")
                except ValueError:pass
            return await send_text(sender,"🏖️ Use: leave YYYY-MM-DD YYYY-MM-DD reason")
        if is_owner and text in {"health","system","office"}:return await send_text(sender,"🟢 NESMA Workforce is online. WhatsApp: "+("Connected" if whatsapp_configured() else "Mock mode"))
        return await send_text(sender,"I didn't understand that. Send *menu*.")
@app.get("/api/whatsapp/webhook")
def whatsapp_verify(hub_mode:str|None=Query(None,alias="hub.mode"),hub_challenge:str|None=Query(None,alias="hub.challenge"),hub_verify_token:str|None=Query(None,alias="hub.verify_token")):
    if hub_mode=="subscribe" and hub_verify_token==os.getenv("META_WHATSAPP_VERIFY_TOKEN","nesma-verify-change-me").strip():return PlainTextResponse(hub_challenge or "")
    raise HTTPException(403,"WhatsApp verification failed")
@app.post("/api/whatsapp/webhook")
async def whatsapp_webhook(request:Request):
    payload=await request.json();results=[]
    for msg in extract_messages(payload):
        try:results.append(await handle_whatsapp_message(msg))
        except Exception as exc:results.append({"ok":False,"error":str(exc)})
    return JSONResponse({"ok":True,"received":len(results),"results":results})
@app.get("/api/whatsapp/status")
def whatsapp_status():return {"configured":whatsapp_configured(),"phone_number_id_set":bool(os.getenv("META_WHATSAPP_PHONE_NUMBER_ID")),"token_set":bool(os.getenv("META_WHATSAPP_TOKEN")),"verify_token_set":bool(os.getenv("META_WHATSAPP_VERIFY_TOKEN")),"owner_phone_set":bool(os.getenv("NESMA_OWNER_PHONE")),"webhook":"/api/whatsapp/webhook"}
@app.get("/api/events")
def events():
    with SessionLocal() as db:return [{"id":x.id,"kind":x.kind,"message":x.message,"created_at":x.created_at.isoformat()} for x in db.query(SystemEvent).order_by(SystemEvent.id.desc()).limit(150).all()]
