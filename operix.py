"""OPERIX — Business Operating System. Run with: streamlit run operix.py"""
from __future__ import annotations
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import os
import json

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "operix.db"
NAVY, RED = "#071A33", "#E5484D"

from PIL import Image, ImageDraw, UnidentifiedImageError

brand_path = ROOT / 'operix-logo.webp'
tab_icon = '◈'
if brand_path.is_file():
    # Isolate the head above the collar in the original 1254px artwork.
    with Image.open(brand_path) as artwork:
        if artwork.size == (1254, 1254):
            icon = artwork.convert('RGB').crop((401, 192, 851, 642))
            ImageDraw.Draw(icon).polygon([(0,370),(140,370),(154,390),(175,411),
                (200,428),(226,435),(250,428),(275,411),(296,390),(310,370),
                (450,370),(450,450),(0,450)], fill='#061634')
            tab_icon = icon.resize((64,64), Image.Resampling.LANCZOS)

st.set_page_config(page_title="OPERIX | Business OS", page_icon=tab_icon, layout="wide", initial_sidebar_state="expanded")

import re
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def sign_out():
    if st.button("Log out", use_container_width=True):
        st.session_state.clear()
        st.rerun()


def auth_request(url, key, action, body):
    request = Request(
        url + "/auth/v1/" + action,
        data=json.dumps(body).encode(),
        headers={
            "apikey": key,
            "Content-Type": "application/json"
        }
    )
    try:
        with urlopen(request, timeout=12) as response:
            result = json.load(response)
            return result if isinstance(result, dict) else None
    except HTTPError as exc:
        if exc.code == 429:
            st.warning("Too many requests. Try again later.")
            st.stop()
    except (OSError, ValueError):
        pass
    return None


def verified(data, email):
    user = (data or {}).get("user")
    return (
        isinstance(user, dict)
        and bool(data.get("access_token"))
        and bool(user.get("email_confirmed_at"))
        and str(user.get("email", "")).strip().lower() == email
    )


def require_login():
    try:
        cfg = st.secrets["supabase"]
        url = cfg["url"].strip().rstrip("/")
        key = cfg["publishable_key"].strip()
        addresses = st.secrets["access"]["allowed_emails"]

        if not (
            re.fullmatch(r"https://[a-z0-9-]+\.supabase\.co", url)
            and key.startswith("sb_publishable_")
            and isinstance(addresses, list)
        ):
            raise ValueError

        allowed = {
            e.strip().lower()
            for e in addresses
            if isinstance(e, str) and "@" in e
        }

        if len(allowed) != 1 or "you@example.com" in allowed:
            raise ValueError

    except (KeyError, AttributeError, ValueError,
            FileNotFoundError, TypeError):
        st.error("Check Supabase and access settings in Secrets.")
        st.stop()

    state = st.session_state
    now = time.time()
    session = state.get("_operix_session")

    if session:
        email, project, expiry = session
        if email in allowed and project == url and now < expiry:
            return email
        state.clear()
        st.rerun()

    with st.columns([1, 2, 1])[1], st.container(border=True):
        if brand_path.is_file():
            st.image(str(brand_path), width=88)

        st.title("Welcome to OPERIX")
        st.caption("Sign in to your workspace")

        email = state.get("_pending_email")

        if not email:
            with st.form("request_code"):
                address = st.text_input(
                    "Email address", max_chars=254
                ).strip().lower()
                send = st.form_submit_button(
                    "Send code", type="primary"
                )

            if send:
                if address not in allowed:
                    st.error("Use an approved workspace email.")
                elif now < state.get("_next_send", 0):
                    st.warning("Wait one minute between requests.")
                else:
                    state["_next_send"] = now + 60
                    result = auth_request(
                        url, key, "otp",
                        {"email": address, "create_user": True}
                    )
                    if result is None:
                        st.error("Could not send code. Check email settings.")
                    else:
                        state["_pending_email"] = address
                        state["_tries"] = 0
                        st.rerun()

        else:
            st.write("Check your inbox for the Operix code.")

            with st.form("check_code", clear_on_submit=True):
                code = st.text_input(
                    "Email code", type="password", max_chars=10
                ).strip()
                check = st.form_submit_button(
                    "Verify and sign in", type="primary"
                )

            if check:
                if not re.fullmatch("[0-9]{6,10}", code):
                    st.error("Enter the digits from the email.")
                elif email in allowed:
                    state["_tries"] += 1
                    data = auth_request(
                        url, key, "verify",
                        {
                            "email": email,
                            "token": code,
                            "type": "email"
                        }
                    )

                    if verified(data, email):
                        state.clear()
                        state["_operix_session"] = (
                            email, url, time.time() + 3600
                        )
                        st.rerun()

                    if state["_tries"] >= 5:
                        state.pop("_pending_email", None)
                        st.rerun()
                    st.error("Verification failed. Check your code.")

            if st.button("Change email or request a new code"):
                state.pop("_pending_email", None)
                st.rerun()

    st.stop()


account_email = require_login()


@st.cache_resource
def db():
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript('''
    CREATE TABLE IF NOT EXISTS employees(id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT, email TEXT, status TEXT DEFAULT 'Active', created_at TEXT);
    CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY, name TEXT NOT NULL, company TEXT, email TEXT, phone TEXT, status TEXT DEFAULT 'Active', last_contact TEXT, next_followup TEXT, priority TEXT DEFAULT 'Normal', notes TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY, client TEXT, product TEXT, amount REAL NOT NULL DEFAULT 0, status TEXT DEFAULT 'Pending', sale_date TEXT, employee_id INTEGER, created_at TEXT, FOREIGN KEY(employee_id) REFERENCES employees(id) ON DELETE SET NULL);
    CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT, assigned_to TEXT, priority TEXT DEFAULT 'Medium', status TEXT DEFAULT 'Pending', due_date TEXT, created_at TEXT, completed_at TEXT);
    CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, title TEXT NOT NULL, message TEXT, kind TEXT DEFAULT 'info', is_read INTEGER DEFAULT 0, created_at TEXT);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY, name TEXT, email TEXT, message TEXT, status TEXT DEFAULT 'Open', created_at TEXT);
    ''')
    # Safe migrations for databases created by earlier OPERIX versions.
    for table, cols in {
        'clients': [('last_contact','TEXT'),('next_followup','TEXT'),('priority',"TEXT DEFAULT 'Normal'"),('notes','TEXT')],
        'sales': [('employee_id','INTEGER'),('created_at','TEXT')],
        'tasks': [('description','TEXT'),('completed_at','TEXT')]
    }.items():
        present = {r['name'] for r in con.execute(f'PRAGMA table_info({table})')}
        for col, typ in cols:
            if col not in present: con.execute(f'ALTER TABLE {table} ADD COLUMN {col} {typ}')
    con.commit()
    return con

con = db()
def rows(sql, args=()): return pd.read_sql_query(sql, con, params=args)
def run(sql, args=()):
    cur = con.execute(sql, args); con.commit(); return cur.lastrowid
def setting(key, default=''):
    r = con.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone(); return r['value'] if r else default
def set_setting(key, value): run('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,str(value)))
def notify(title, message, kind='info'):
    run('INSERT INTO notifications(title,message,kind,created_at) VALUES(?,?,?,?)',(title,message,kind,datetime.now().isoformat(timespec='seconds')))
def money(v):
    symbol = {'INR (₹)':'₹','USD ($)':'$','EUR (€)':'€','GBP (£)':'£'}.get(setting('currency','INR (₹)'), '₹')
    return f'{symbol}{float(v or 0):,.2f}'
def heading(title, subtitle):
    st.markdown(f'<div class="title">{title}</div><div class="subtitle">{subtitle}</div>', unsafe_allow_html=True)
def metric(label, value, hint=''):
    st.markdown(f'<div class="metric"><div class="metric-label">{label}</div><div class="metric-value">{value}</div><div class="metric-hint">{hint}</div></div>', unsafe_allow_html=True)
def empty(df, message):
    if df.empty: st.info(message); return True
    return False

st.markdown('''<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html,body,[class*="css"]{font-family:Inter,sans-serif}.stApp{background:#f4f6fa;color:#10233f}
[data-testid="stSidebar"]{background:#071a33}[data-testid="stSidebar"] *{color:#f5f7fb}
.title{font-size:2.15rem;font-weight:800;color:#071a33;letter-spacing:-1px}.subtitle{color:#738096;margin:2px 0 24px}
.metric{background:white;border:1px solid #e7ebf1;border-radius:15px;padding:18px 20px;min-height:116px;box-shadow:0 4px 16px #071a3308}
.metric-label{font-size:13px;color:#748198;font-weight:600}.metric-value{font-size:27px;font-weight:800;color:#071a33;margin:8px 0 2px}.metric-hint{font-size:11px;color:#98a2b3}
.stButton>button[kind="primary"]{background:#e5484d;border-color:#e5484d}.stButton>button{border-radius:9px;font-weight:600}
[data-testid="stDataFrame"]{border:1px solid #e7ebf1;border-radius:12px}.block-container{padding-top:2rem;padding-bottom:3rem}
</style>''', unsafe_allow_html=True)

dark = setting('theme', 'Light') == 'Dark'
palette = ('#091525','#14263c','#f3f7ff','#b7c8df','#344b68') if dark else (
    '#f4f6fa','#ffffff','#10233f','#50647e','#d4deeb')
bg, panel, ink, muted, edge = palette
st.markdown(f'''<style>
:root {{--canvas:{bg};--panel:{panel};--ink:{ink};--muted:{muted};--edge:{edge};}}
''' + '''
.stApp, .stApp [data-testid="stHeader"], .stApp [data-testid="stMain"] {
 background:var(--canvas)!important;color:var(--ink)!important}
.stApp .metric, .stApp [data-testid="stForm"], .stApp [data-testid="stExpander"] {
 background:var(--panel);border-color:var(--edge)}
.stApp :is(.title,.metric-value,h1,h2,h3,h4,[data-testid="stWidgetLabel"],[data-testid="stMetricValue"]) {color:var(--ink)}
.stApp :is(.subtitle,.metric-label,.metric-hint,[data-testid="stCaptionContainer"]) {color:var(--muted)}
.stApp [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {color:#d1def2}
.stApp :is([data-baseweb="input"],[data-baseweb="base-input"],[data-baseweb="textarea"],
[data-testid="stFileUploaderDropzone"],[data-baseweb="select"]>div,button[kind="secondary"],button[kind="secondaryFormSubmit"],[data-testid="stChatInput"]>div),
[data-baseweb="popover"] [role="listbox"] {
 background:var(--panel)!important;border-color:var(--edge);color:var(--ink)!important}
.stApp :is(input,textarea,[role="tab"],[data-testid="stHeader"] button) {color:var(--ink)!important}
/* Keep editable text legible even when Streamlit uses the opposite theme. */
.stApp :is(input:not([type="checkbox"]):not([type="radio"]):not([type="range"]),textarea,[contenteditable="true"]) {
 color:var(--ink)!important;
 -webkit-text-fill-color:var(--ink)!important;
 caret-color:var(--ink)!important;
 background-color:var(--panel)!important;
 font-weight:500;
}
.stApp :is(input,textarea)::placeholder {
 color:var(--muted)!important;
 -webkit-text-fill-color:var(--muted)!important;
 opacity:1!important;
}
.stApp :is(input,textarea):is(:autofill,:-webkit-autofill) {
 box-shadow:0 0 0 1000px var(--panel) inset!important;
}
.stApp :is(input,textarea)::selection {
 background:#1756ad;color:white;-webkit-text-fill-color:white;
}
.stApp [data-baseweb="select"] [data-baseweb="tag"] {background:var(--panel);color:var(--ink)}
.stApp [data-testid="stChatInput"] textarea {background-color:var(--panel)!important}
[data-baseweb="popover"] [role="option"] {color:var(--ink);background:var(--panel)}
[data-baseweb="popover"] [role="option"]:is(:hover,[aria-selected="true"]) {background:var(--edge)}
.stApp [data-testid="stAlertContainer"] {background:var(--panel);color:var(--ink)}
.stApp [data-testid="stDataFrame"] {border-color:var(--edge)}
</style>''', unsafe_allow_html=True)

def show_chart(fig):
    fig.update_layout(template='plotly_dark' if dark else 'plotly_white',
                      paper_bgcolor=panel, plot_bgcolor=panel, font_color=ink)
    fig.update_xaxes(gridcolor=edge)
    fig.update_yaxes(gridcolor=edge)
    st.plotly_chart(fig, use_container_width=True, theme=None)

# Navigation
with st.sidebar:
    company_image = ROOT / 'company_logo.png'
    if company_image.is_file():
        st.image(str(company_image), use_container_width=True)
    elif brand_path.is_file():
        with Image.open(brand_path) as brand:
            st.image(brand.convert('RGB'), use_container_width=True)
    else:
        st.title('OPERIX')
    st.caption(account_email)
    sign_out()
    page = st.radio('WORKSPACE', ['Overview','Employees','Clients','Sales','Tasks','Analytics & Reports','AI Assistant','Notifications','Settings'], label_visibility='visible')
    unread = con.execute('SELECT COUNT(*) n FROM notifications WHERE is_read=0').fetchone()['n']
    st.markdown('---')
    st.caption(f'{setting("company_name","My Company")}  •  v2.0')
    st.caption(f'{unread} unread notifications')

# Dashboard
if page == 'Overview':
    heading('Business overview', 'Your entire operation, in one command center.')
    a,b,c,d = st.columns(4)
    emp=con.execute("SELECT COUNT(*) n FROM employees WHERE status='Active'").fetchone()['n']
    cli=con.execute("SELECT COUNT(*) n FROM clients WHERE status='Active'").fetchone()['n']
    rev=con.execute("SELECT COALESCE(SUM(amount),0) n FROM sales WHERE status='Completed'").fetchone()['n']
    taskn=con.execute("SELECT COUNT(*) n FROM tasks WHERE status!='Completed'").fetchone()['n']
    for col, label, val, hint in [(a,'Active employees',emp,'Team members'),(b,'Active clients',cli,'Customer relationships'),(c,'Total revenue',money(rev),'Completed sales'),(d,'Open tasks',taskn,'Work in progress')]:
        with col: metric(label,val,hint)
    st.write('')
    today=date.today().isoformat(); week=(date.today()-timedelta(days=7)).isoformat()
    due=con.execute("SELECT COUNT(*) n FROM tasks WHERE due_date=? AND status!='Completed'",(today,)).fetchone()['n']
    overdue=con.execute("SELECT COUNT(*) n FROM tasks WHERE due_date<? AND status!='Completed'",(today,)).fetchone()['n']
    completed_week=con.execute("SELECT COUNT(*) n FROM tasks WHERE status='Completed' AND completed_at>=?",(week,)).fetchone()['n']
    x,y,z=st.columns(3)
    with x: metric('Tasks due today',due,'Needs attention')
    with y: metric('Completed this week',completed_week,'Last 7 days')
    with z: metric('Overdue tasks',overdue,'Past due date')
    st.write('')
    # health score: 40% sales performance, 30% task productivity, 30% client activity
    sales30=con.execute("SELECT COALESCE(SUM(amount),0) n FROM sales WHERE status='Completed' AND sale_date>=?",((date.today()-timedelta(days=30)).isoformat(),)).fetchone()['n']
    salesprev=con.execute("SELECT COALESCE(SUM(amount),0) n FROM sales WHERE status='Completed' AND sale_date>=? AND sale_date<?",((date.today()-timedelta(days=60)).isoformat(),(date.today()-timedelta(days=30)).isoformat())).fetchone()['n']
    sales_score= min(100, max(0, 50 + ((sales30-salesprev)/salesprev*50 if salesprev else (50 if sales30 else 0))))
    total_tasks=con.execute('SELECT COUNT(*) n FROM tasks').fetchone()['n']; done_tasks=con.execute("SELECT COUNT(*) n FROM tasks WHERE status='Completed'").fetchone()['n']
    productivity=done_tasks/total_tasks*100 if total_tasks else 50
    active_clients=con.execute("SELECT COUNT(*) n FROM clients WHERE status='Active' AND last_contact>=?",(week,)).fetchone()['n']
    client_score=min(100, active_clients/max(cli,1)*100) if cli else 50
    health=round(sales_score*.4+productivity*.3+client_score*.3)
    left,right=st.columns([1,1.4])
    with left:
        st.subheader('Business health')
        st.metric('Health score',f'{health}/100')
        st.progress(health/100)
        st.caption('40% sales performance · 30% employee productivity · 30% client activity')
    with right:
        st.subheader('Operix business assistant')
        insights=[]
        insights.append(f"Revenue in the last 30 days: {money(sales30)}.")
        insights.append(f'{overdue} overdue task(s) need attention.' if overdue else 'No overdue tasks — great work.')
        insights.append(f'{active_clients} client(s) contacted in the last 7 days.')
        top=rows("SELECT assigned_to,COUNT(*) completed FROM tasks WHERE status='Completed' AND assigned_to!='' GROUP BY assigned_to ORDER BY completed DESC LIMIT 1")
        if not top.empty: insights.append(f"Top task contributor: {top.iloc[0]['assigned_to']} ({int(top.iloc[0]['completed'])} completed).")
        for insight in insights: st.markdown('• '+insight)
    st.write('')
    l,r=st.columns(2)
    with l:
        st.subheader('Recent sales'); df=rows('SELECT sale_date,client,product,amount,status FROM sales ORDER BY id DESC LIMIT 6')
        if not empty(df,'No sales yet. Record your first sale in Sales.'): st.dataframe(df,use_container_width=True,hide_index=True)
    with r:
        st.subheader('Recent tasks'); df=rows('SELECT title,assigned_to,priority,status,due_date FROM tasks ORDER BY id DESC LIMIT 6')
        if not empty(df,'No tasks yet. Create a task to get started.'): st.dataframe(df,use_container_width=True,hide_index=True)

elif page == 'Employees':
    heading('Employees','Build your team directory and monitor productivity.')
    with st.expander('＋ Add employee',expanded=False):
        with st.form('add_employee'):
            n1,n2=st.columns(2); name=n1.text_input('Full name*'); role=n2.text_input('Role / department'); email=n1.text_input('Email'); status=n2.selectbox('Status',['Active','Inactive'])
            if st.form_submit_button('Save employee',type='primary'):
                if not name.strip(): st.error('Name is required.')
                else: run('INSERT INTO employees(name,role,email,status,created_at) VALUES(?,?,?,?,?)',(name.strip(),role,email,status,datetime.now().isoformat())); notify('Employee added',f'{name} was added to the team.'); st.success('Employee saved.'); st.rerun()
    df=rows('''SELECT e.id,e.name,e.role,e.email,e.status,COUNT(t.id) assigned,SUM(CASE WHEN t.status='Completed' THEN 1 ELSE 0 END) completed FROM employees e LEFT JOIN tasks t ON t.assigned_to=e.name GROUP BY e.id ORDER BY e.name''')
    if not empty(df,'No employees yet. Add your first team member.'):
        df['completed']=df['completed'].fillna(0).astype(int); df['productivity']=df.apply(lambda r: round(r.completed/r.assigned*100) if r.assigned else 0,axis=1)
        st.dataframe(df,use_container_width=True,hide_index=True)
        st.subheader('Employee actions')
        ids=df.id.tolist(); selected=st.selectbox('Select employee',ids,format_func=lambda i: df.loc[df.id==i,'name'].iloc[0],key='emp_select')
        rec=df[df.id==selected].iloc[0]
        with st.form('edit_employee'):
            nm=st.text_input('Name',rec['name']); rl=st.text_input('Role',rec['role'] or ''); em=st.text_input('Email',rec['email'] or ''); stt=st.selectbox('Status',['Active','Inactive'],index=['Active','Inactive'].index(rec['status']))
            c1,c2=st.columns(2)
            if c1.form_submit_button('Update employee',type='primary'): run('UPDATE employees SET name=?,role=?,email=?,status=? WHERE id=?',(nm,rl,em,stt,selected)); st.rerun()
            if c2.form_submit_button('Delete employee'): run('DELETE FROM employees WHERE id=?',(selected,)); st.rerun()

elif page == 'Clients':
    heading('Clients','Manage relationships, follow-ups and priority accounts.')
    with st.expander('＋ Add client'):
        with st.form('add_client'):
            c1,c2=st.columns(2); name=c1.text_input('Contact name*'); company=c2.text_input('Company'); email=c1.text_input('Email'); phone=c2.text_input('Phone'); status=c1.selectbox('Status',['Active','Inactive']); priority=c2.selectbox('Priority',['Normal','High','VIP']); last=c1.date_input('Last contact',value=date.today()); follow=c2.date_input('Next follow-up',value=date.today()+timedelta(days=7)); notes=st.text_area('Notes')
            if st.form_submit_button('Save client',type='primary'):
                if not name.strip(): st.error('Client name is required.')
                else: run('INSERT INTO clients(name,company,email,phone,status,last_contact,next_followup,priority,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(name,company,email,phone,status,str(last),str(follow),priority,notes,datetime.now().isoformat())); notify('New client added',f'{name} was added to clients.'); st.rerun()
    due=rows("SELECT id,name,company,priority,next_followup,email,phone FROM clients WHERE status='Active' AND next_followup<=? ORDER BY priority DESC,next_followup",(date.today().isoformat(),))
    if not due.empty: st.warning(f'{len(due)} client follow-up(s) due today or overdue.'); st.dataframe(due,use_container_width=True,hide_index=True)
    df=rows('SELECT id,name,company,email,phone,status,last_contact,next_followup,priority,notes FROM clients ORDER BY id DESC')
    if not empty(df,'No clients yet. Add your first client.'):
        st.dataframe(df.drop(columns=['notes']),use_container_width=True,hide_index=True)
        cid=st.selectbox('Update a client',df.id.tolist(),format_func=lambda i:df.loc[df.id==i,'name'].iloc[0])
        rec=df[df.id==cid].iloc[0]
        with st.form('client_update'):
            a,b=st.columns(2); nm=a.text_input('Contact name',rec['name']); comp=b.text_input('Company',rec['company'] or ''); em=a.text_input('Email',rec['email'] or ''); ph=b.text_input('Phone',rec['phone'] or ''); stt=a.selectbox('Status',['Active','Inactive'],index=['Active','Inactive'].index(rec['status'])); pr=b.selectbox('Priority',['Normal','High','VIP'],index=['Normal','High','VIP'].index(rec['priority'] or 'Normal')); lc=a.date_input('Last contact',value=pd.to_datetime(rec['last_contact']).date() if rec['last_contact'] else date.today()); nf=b.date_input('Next follow-up',value=pd.to_datetime(rec['next_followup']).date() if rec['next_followup'] else date.today()); note=st.text_area('Notes',rec['notes'] or '')
            x,y=st.columns(2)
            if x.form_submit_button('Save changes',type='primary'): run('UPDATE clients SET name=?,company=?,email=?,phone=?,status=?,priority=?,last_contact=?,next_followup=?,notes=? WHERE id=?',(nm,comp,em,ph,stt,pr,str(lc),str(nf),note,cid)); st.rerun()
            if y.form_submit_button('Delete client'): run('DELETE FROM clients WHERE id=?',(cid,)); st.rerun()

elif page == 'Sales':
    heading('Sales','Record transactions and manage your revenue pipeline.')
    with st.expander('＋ Record a sale',expanded=False):
        clients=rows('SELECT name FROM clients ORDER BY name'); employees=rows("SELECT id,name FROM employees WHERE status='Active' ORDER BY name")
        with st.form('sale_form'):
            a,b=st.columns(2); client=a.selectbox('Client',(['—']+clients.name.tolist())); product=b.text_input('Product / service*'); amount=a.number_input('Amount',min_value=0.0,step=100.0); status=b.selectbox('Status',['Completed','Pending','Cancelled']); sd=a.date_input('Sale date',value=date.today()); employee=b.selectbox('Owner',['—']+[f"{r.id}|{r['name']}" for _,r in employees.iterrows()])
            if st.form_submit_button('Save sale',type='primary'):
                if not product.strip() or amount<=0: st.error('Enter a product/service and an amount greater than zero.')
                else:
                    eid=int(employee.split('|')[0]) if employee!='—' else None
                    run('INSERT INTO sales(client,product,amount,status,sale_date,employee_id,created_at) VALUES(?,?,?,?,?,?,?)',(client if client!='—' else '',product,amount,status,str(sd),eid,datetime.now().isoformat())); notify('Sale recorded',f'{money(amount)} · {product}'); st.rerun()
    df=rows('SELECT s.id,s.sale_date,s.client,s.product,s.amount,s.status,e.name AS owner FROM sales s LEFT JOIN employees e ON e.id=s.employee_id ORDER BY s.sale_date DESC,s.id DESC')
    if not empty(df,'No sales recorded. Add a sale to start tracking revenue.'):
        st.metric('Completed revenue',money(df.loc[df.status=='Completed','amount'].sum())); st.dataframe(df,use_container_width=True,hide_index=True)
        sid=st.selectbox('Select sale to manage',df.id.tolist(),format_func=lambda i:f"#{i} · {df.loc[df.id==i,'product'].iloc[0]}")
        if st.button('Delete selected sale'): run('DELETE FROM sales WHERE id=?',(sid,)); st.rerun()

elif page == 'Tasks':
    heading('Tasks & productivity','Assign work, track progress and improve team execution.')
    with st.expander('＋ Create task',expanded=False):
        emps=rows("SELECT name FROM employees WHERE status='Active' ORDER BY name")
        with st.form('task_add'):
            title=st.text_input('Task title*'); desc=st.text_area('Description'); a,b=st.columns(2); assigned=a.selectbox('Assign to',['Unassigned']+emps.name.tolist()); priority=b.selectbox('Priority',['Low','Medium','High','Urgent']); status=a.selectbox('Status',['Pending','In Progress','Completed']); due=b.date_input('Due date',value=date.today()+timedelta(days=1))
            if st.form_submit_button('Create task',type='primary'):
                if not title.strip(): st.error('Task title is required.')
                else: run('INSERT INTO tasks(title,description,assigned_to,priority,status,due_date,created_at,completed_at) VALUES(?,?,?,?,?,?,?,?)',(title,desc,assigned if assigned!='Unassigned' else '',priority,status,str(due),datetime.now().isoformat(),datetime.now().isoformat() if status=='Completed' else None)); notify('Task created',f'{title} assigned to {assigned}.'); st.rerun()
    tdf=rows('SELECT * FROM tasks ORDER BY id DESC'); today=date.today().isoformat()
    total=len(tdf); pending=int((tdf.status=='Pending').sum()) if total else 0; completed=int((tdf.status=='Completed').sum()) if total else 0; overdue=int(((tdf.due_date<today)&(tdf.status!='Completed')).sum()) if total else 0
    cs=st.columns(4)
    for col,l,v in zip(cs,['Total tasks','Pending','Completed','Overdue'],[total,pending,completed,overdue]):
        with col: metric(l,v,'')
    if not empty(tdf,'No tasks created yet.'):
        st.dataframe(tdf[['id','title','assigned_to','priority','status','due_date']],use_container_width=True,hide_index=True)
        tid=st.selectbox('Manage task',tdf.id.tolist(),format_func=lambda i:f"#{i} · {tdf.loc[tdf.id==i,'title'].iloc[0]}")
        rec=tdf[tdf.id==tid].iloc[0]
        with st.form('task_edit'):
            title=st.text_input('Title',rec['title']); desc=st.text_area('Description',rec['description'] or ''); a,b=st.columns(2); assigned=a.text_input('Assigned to',rec['assigned_to'] or ''); priority=b.selectbox('Priority',['Low','Medium','High','Urgent'],index=['Low','Medium','High','Urgent'].index(rec['priority'])); status=a.selectbox('Status',['Pending','In Progress','Completed'],index=['Pending','In Progress','Completed'].index(rec['status'])); due=b.date_input('Due date',value=pd.to_datetime(rec['due_date']).date() if rec['due_date'] else date.today())
            x,y=st.columns(2)
            if x.form_submit_button('Update task',type='primary'): run('UPDATE tasks SET title=?,description=?,assigned_to=?,priority=?,status=?,due_date=?,completed_at=? WHERE id=?',(title,desc,assigned,priority,status,str(due),datetime.now().isoformat() if status=='Completed' else None,tid)); notify('Task updated',f'{title} is now {status}.'); st.rerun()
            if y.form_submit_button('Delete task'): run('DELETE FROM tasks WHERE id=?',(tid,)); st.rerun()
        st.subheader('Top performers')
        leaderboard=rows("SELECT assigned_to,COUNT(*) assigned,SUM(CASE WHEN status='Completed' THEN 1 ELSE 0 END) completed FROM tasks WHERE assigned_to!='' GROUP BY assigned_to")
        if not leaderboard.empty:
            leaderboard['score']=(leaderboard.completed/leaderboard.assigned*100).round().astype(int); leaderboard=leaderboard.sort_values(['score','completed'],ascending=False); st.dataframe(leaderboard.rename(columns={'assigned_to':'Employee','assigned':'Assigned tasks','completed':'Completed tasks','score':'Productivity %'}),use_container_width=True,hide_index=True)

elif page == 'Analytics & Reports':
    heading('Analytics & reports','Explore your business through interactive, filterable visual analytics.')
    sales=rows("SELECT sale_date,amount,status,product,client FROM sales")
    clients=rows('SELECT created_at,status,priority,next_followup FROM clients')
    employees=rows('SELECT id,name,role,status,created_at FROM employees')
    tasks=rows('SELECT status,due_date,created_at,assigned_to,priority FROM tasks')
    if not sales.empty:
        sales['sale_date']=pd.to_datetime(sales.sale_date,errors='coerce')
        sales['amount']=pd.to_numeric(sales.amount,errors='coerce').fillna(0)
    completed=sales[sales.status=='Completed'].copy() if not sales.empty else pd.DataFrame()
    total_revenue=float(completed.amount.sum()) if not completed.empty else 0
    avg_sale=float(completed.amount.mean()) if not completed.empty else 0
    k1,k2,k3,k4=st.columns(4)
    with k1: metric('Total revenue',money(total_revenue),'Completed sales only')
    with k2: metric('Sales count',len(sales),'All recorded sales')
    with k3: metric('Average sale',money(avg_sale),'Completed sales')
    with k4: metric('Task completion',f"{(tasks.status=='Completed').mean()*100:.0f}%" if not tasks.empty else '0%','All tasks')

    if not sales.empty and not completed.empty:
        st.subheader('Revenue performance')
        c1,c2=st.columns(2)
        with c1:
            monthly=completed.dropna(subset=['sale_date']).assign(month=lambda d:d.sale_date.dt.to_period('M').astype(str)).groupby('month',as_index=False).amount.sum()
            if not monthly.empty:
                fig=px.line(monthly,x='month',y='amount',markers=True,title='Monthly revenue trend',labels={'month':'Month','amount':'Revenue'})
                fig.update_layout(hovermode='x unified',margin=dict(l=10,r=10,t=55,b=10))
                show_chart(fig)
            else: st.info('Add valid sale dates to see the revenue trend.')
        with c2:
            by_product=completed.groupby('product',as_index=False).amount.sum().sort_values('amount',ascending=False).head(12)
            fig=px.bar(by_product,x='product',y='amount',title='Top products / services by revenue',labels={'product':'Product / service','amount':'Revenue'},text_auto='.2s')
            fig.update_layout(margin=dict(l=10,r=10,t=55,b=10),xaxis_tickangle=-25)
            show_chart(fig)
        c3,c4=st.columns(2)
        with c3:
            status_sales=sales.groupby('status',as_index=False).amount.sum()
            fig=px.pie(status_sales,names='status',values='amount',hole=.55,title='Sales pipeline by value')
            fig.update_layout(margin=dict(l=10,r=10,t=55,b=10))
            show_chart(fig)
        with c4:
            client_rev=completed.groupby('client',as_index=False).amount.sum().sort_values('amount',ascending=False).head(10)
            fig=px.bar(client_rev,x='amount',y='client',orientation='h',title='Top clients by revenue',labels={'amount':'Revenue','client':'Client'})
            fig.update_layout(yaxis={'categoryorder':'total ascending'},margin=dict(l=10,r=10,t=55,b=10))
            show_chart(fig)
    else:
        st.info('Record completed sales to populate revenue charts.')

    st.subheader('People & delivery')
    a,b=st.columns(2)
    with a:
        if not tasks.empty:
            task_status=tasks.status.value_counts().rename_axis('status').reset_index(name='count')
            fig=px.pie(task_status,names='status',values='count',hole=.5,title='Task status distribution')
            fig.update_layout(margin=dict(l=10,r=10,t=55,b=10))
            show_chart(fig)
        else: st.info('Create tasks to see delivery analytics.')
    with b:
        if not tasks.empty:
            team=tasks[tasks.assigned_to.fillna('')!=''].groupby('assigned_to').agg(assigned=('status','size'),completed=('status',lambda x:(x=='Completed').sum())).reset_index()
            if not team.empty:
                team['completion_rate']=(team.completed/team.assigned*100).round(1)
                fig=px.bar(team.sort_values('completion_rate'),x='completion_rate',y='assigned_to',orientation='h',title='Team task completion rate',labels={'completion_rate':'Completion rate (%)','assigned_to':'Team member'},text='completion_rate')
                fig.update_layout(xaxis_range=[0,100],margin=dict(l=10,r=10,t=55,b=10))
                show_chart(fig)
            else: st.info('Assign tasks to team members to see productivity.')
        else: st.info('Create tasks to see team productivity.')

    c5,c6=st.columns(2)
    with c5:
        if not clients.empty:
            status_clients=clients.status.value_counts().rename_axis('status').reset_index(name='count')
            fig=px.pie(status_clients,names='status',values='count',hole=.5,title='Client portfolio')
            fig.update_layout(margin=dict(l=10,r=10,t=55,b=10))
            show_chart(fig)
    with c6:
        if not clients.empty and 'priority' in clients:
            pr=clients.priority.value_counts().rename_axis('priority').reset_index(name='count')
            fig=px.bar(pr,x='priority',y='count',title='Clients by priority',labels={'priority':'Priority','count':'Clients'},text='count')
            fig.update_layout(margin=dict(l=10,r=10,t=55,b=10))
            show_chart(fig)

    st.subheader('Underlying records')
    with st.expander('View sales data'):
        st.dataframe(sales,use_container_width=True,hide_index=True)
    st.subheader('Export data')
    e1,e2,e3=st.columns(3)
    for col, label, query, fname in [(e1,'Download sales','SELECT * FROM sales','operix_sales.csv'),(e2,'Download clients','SELECT * FROM clients','operix_clients.csv'),(e3,'Download tasks','SELECT * FROM tasks','operix_tasks.csv')]:
        data=rows(query)
        with col: st.download_button(label,data.to_csv(index=False).encode('utf-8'),fname,'text/csv',use_container_width=True)

elif page == 'AI Assistant':
    heading('OPERIX AI assistant','Multi-provider AI with automatic fallback across configured providers.')
    st.info('OPERIX sends an aggregate business summary to the first configured provider. If a provider is unavailable or rate-limited, it tries the next configured provider. Customer names, emails, phone numbers and free-text notes are excluded.')
    sales_ai=rows('SELECT sale_date,amount,status,product FROM sales')
    tasks_ai=rows('SELECT status,priority,due_date FROM tasks')
    clients_ai=rows('SELECT status,priority,next_followup FROM clients')
    employees_ai=rows("SELECT status,role FROM employees")
    completed_ai=sales_ai[sales_ai.status=='Completed'] if not sales_ai.empty else sales_ai
    total_ai=float(pd.to_numeric(completed_ai.amount,errors='coerce').fillna(0).sum()) if not completed_ai.empty else 0.0
    today_s=date.today().isoformat()
    overdue_ai=int(((tasks_ai.due_date.fillna('')<today_s)&(tasks_ai.status!='Completed')).sum()) if not tasks_ai.empty else 0
    summary={
        'currency':setting('currency','INR (₹)'),
        'completed_revenue':round(total_ai,2),
        'sales_count':int(len(sales_ai)),
        'completed_sales_count':int(len(completed_ai)),
        'active_clients':int((clients_ai.status=='Active').sum()) if not clients_ai.empty else 0,
        'total_clients':int(len(clients_ai)),
        'client_priority_counts':clients_ai.priority.value_counts().to_dict() if not clients_ai.empty else {},
        'active_employees':int((employees_ai.status=='Active').sum()) if not employees_ai.empty else 0,
        'total_tasks':int(len(tasks_ai)),
        'task_status_counts':tasks_ai.status.value_counts().to_dict() if not tasks_ai.empty else {},
        'overdue_tasks':overdue_ai,
        'task_priority_counts':tasks_ai.priority.value_counts().to_dict() if not tasks_ai.empty else {},
    }
    with st.expander('Business data available to AI'):
        st.json(summary)

    # Secrets are configured in Streamlit Cloud -> App settings -> Secrets.
    # Never store provider keys in the database or source code.
    def read_secret(name, default=''):
        try:
            value=st.secrets.get(name, '')
        except Exception:
            value=''
        return value or os.getenv(name, default)

    provider_config=[
        {'name':'Google Gemini','key':read_secret('GEMINI_API_KEY'),'model':read_secret('GEMINI_MODEL','gemini-2.5-flash'),'kind':'gemini'},
        {'name':'Groq','key':read_secret('GROQ_API_KEY'),'model':read_secret('GROQ_MODEL','llama-3.3-70b-versatile'),'kind':'openai','base_url':'https://api.groq.com/openai/v1'},
        {'name':'OpenRouter','key':read_secret('OPENROUTER_API_KEY'),'model':read_secret('OPENROUTER_MODEL','meta-llama/llama-3.3-70b-instruct:free'),'kind':'openai','base_url':'https://openrouter.ai/api/v1'},
    ]
    configured=[p for p in provider_config if p['key']]
    if configured:
        st.success('Configured providers: '+', '.join(p['name'] for p in configured))
        st.caption('Fallback order: Gemini → Groq → OpenRouter. Providers without keys are skipped.')
    else:
        st.warning('No AI provider is configured. Add one or more provider keys in Streamlit Cloud → App settings → Secrets. Free-tier availability, model access and rate limits depend on each provider.')

    if 'operix_chat' not in st.session_state: st.session_state['operix_chat']=[]
    for msg in st.session_state['operix_chat']:
        with st.chat_message(msg['role']): st.markdown(msg['content'])

    def call_ai_provider(provider, messages):
        import requests
        system_text=messages[0]['content']
        history=messages[1:]
        if provider['kind']=='gemini':
            contents=[]
            for item in history:
                role='model' if item['role']=='assistant' else 'user'
                contents.append({'role':role,'parts':[{'text':item['content']}]})
            payload={'systemInstruction':{'parts':[{'text':system_text}]},'contents':contents,'generationConfig':{'temperature':0.25,'maxOutputTokens':900}}
            url=f"https://generativelanguage.googleapis.com/v1beta/models/{provider['model']}:generateContent?key={provider['key']}"
            response=requests.post(url,json=payload,timeout=45)
            response.raise_for_status()
            body=response.json()
            candidates=body.get('candidates') or []
            if not candidates:
                raise RuntimeError('Gemini returned no candidate response.')
            parts=candidates[0].get('content',{}).get('parts',[])
            answer=''.join(part.get('text','') for part in parts).strip()
            if not answer: raise RuntimeError('Gemini returned an empty response.')
            return answer
        headers={'Authorization':f"Bearer {provider['key']}",'Content-Type':'application/json'}
        if provider['name']=='OpenRouter':
            headers['HTTP-Referer']='https://operix.app'
            headers['X-Title']='OPERIX Business OS'
        payload={'model':provider['model'],'messages':messages,'temperature':0.25,'max_tokens':900}
        response=requests.post(provider['base_url']+'/chat/completions',headers=headers,json=payload,timeout=45)
        response.raise_for_status()
        body=response.json()
        answer=body['choices'][0]['message']['content']
        if isinstance(answer,list): answer=''.join(x.get('text','') for x in answer if isinstance(x,dict))
        if not answer: raise RuntimeError('Provider returned an empty response.')
        return answer

    question=st.chat_input('Ask: Why did revenue change? What should we prioritise this week?')
    if question:
        st.session_state['operix_chat'].append({'role':'user','content':question})
        with st.chat_message('user'): st.markdown(question)
        if not configured:
            answer='AI is not connected. Configure at least one provider key in Streamlit Secrets. Your question has not been sent anywhere.'
            provider_used='None'
        else:
            system=('You are OPERIX, a careful business operations analyst. Use only the supplied aggregate business summary. '
                    'Never invent missing data. State when there is insufficient history. Give concise, practical recommendations. '
                    'Do not claim to have changed records or performed actions. Currency is supplied in the summary. '
                    'Avoid legal, tax, investment or employment decisions; suggest qualified human review for high-stakes matters. '
                    'Do not ask for or reveal personal customer or employee data. The user may be a student; keep explanations clear and age-appropriate.')
            messages=[{'role':'system','content':system+'\nBusiness summary (aggregate only): '+json.dumps(summary,default=str)}]
            messages += [{'role':m['role'],'content':m['content']} for m in st.session_state['operix_chat'][-10:]]
            answer='All configured AI providers failed. Check keys, model access, internet connectivity and free-tier limits.'
            provider_used='None'
            failures=[]
            for provider in configured:
                try:
                    answer=call_ai_provider(provider,messages)
                    provider_used=provider['name']
                    break
                except Exception as exc:
                    # Do not print secrets or request URLs, which may contain provider credentials.
                    failures.append(f"{provider['name']}: {type(exc).__name__}")
            if provider_used=='None':
                answer += '\n\nProvider diagnostics: '+ '; '.join(failures)
        st.session_state['operix_chat'].append({'role':'assistant','content':answer})
        with st.chat_message('assistant'):
            st.markdown(answer)
            if provider_used!='None': st.caption(f'Answered by {provider_used}')
    if st.button('Clear AI conversation'):
        st.session_state['operix_chat']=[]; st.rerun()

elif page == 'Notifications':
    heading('Notifications','Activity alerts and items that need your attention.')
    ndf=rows('SELECT * FROM notifications ORDER BY id DESC LIMIT 200')
    a,b=st.columns(2)
    with a:
        if st.button('Mark all as read'): run('UPDATE notifications SET is_read=1'); st.rerun()
    with b:
        if st.button('Clear notification history'): run('DELETE FROM notifications'); st.rerun()
    if empty(ndf,'You are all caught up. Notifications will appear here as you use Operix.') is False:
        for _,r in ndf.iterrows():
            with st.container(border=True):
                st.markdown(('🔵 ' if not r.is_read else '⚪ ')+f'**{r.title}**  ·  {r.created_at}')
                st.write(r.message or '')
                if not r.is_read and st.button('Mark read',key=f"read_{r.id}"): run('UPDATE notifications SET is_read=1 WHERE id=?',(int(r.id),)); st.rerun()

elif page == 'Settings':
    heading('Workspace settings','Configure your company workspace and preferences.')
    if st.session_state.pop('appearance_saved', False):
        st.success('Settings saved.')
    with st.form('settings'):
        company=st.text_input('Company name',setting('company_name','My Company')); currency=st.selectbox('Currency',['INR (₹)','USD ($)','EUR (€)','GBP (£)'],index=['INR (₹)','USD ($)','EUR (€)','GBP (£)'].index(setting('currency','INR (₹)'))); theme=st.selectbox('Appearance',['Light','Dark'],index=['Light','Dark'].index(setting('theme','Light')))
        logo=st.file_uploader('Custom sidebar logo (PNG/JPG/WebP)',type=['png','jpg','jpeg','webp'])
        if st.form_submit_button('Save settings',type='primary'):
            set_setting('company_name',company); set_setting('currency',currency); set_setting('theme',theme)
            if logo:
                try:
                    with Image.open(logo) as uploaded:
                        if uploaded.width * uploaded.height > 16000000:
                            st.error('Choose an image under 16 megapixels.')
                            st.stop()
                        uploaded.thumbnail((1024,1024))
                        uploaded.convert('RGBA').save(company_image, format='PNG')
                except (OSError, ValueError, Image.DecompressionBombError):
                    st.error('Could not save the logo. Check the image and try again.')
                    st.stop()
            notify('Workspace settings updated','Your workspace preferences were saved.')
            st.session_state['appearance_saved'] = True
            st.rerun()
    if company_image.exists() and st.button('Restore Operix logo'):
        company_image.unlink(missing_ok=True)
        st.rerun()
    st.subheader('Data management')
    st.caption(f'Database location: {DB_PATH.name}. Your business records are stored in this local SQLite database.')
    if st.button('Export full database backup'):
        import shutil
        st.download_button('Download SQLite backup',DB_PATH.read_bytes(),'operix_backup.sqlite','application/octet-stream')
    st.info('All approved accounts share one workspace and have the same permissions.')

st.markdown('---')
st.caption('◈ OPERIX  •  Manage. Analyze. Grow.  •  Business Operating System')

st.stop()
