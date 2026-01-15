import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, time
import io
import hashlib
import uuid
import sqlite3
import os
import unicodedata

# --- 1. CONFIGURACIÓN Y ESTILOS ---
st.set_page_config(page_title="PROGAT 2026", layout="wide", page_icon="⚡")

st.markdown("""
    <style>
    .stApp { font-family: 'Segoe UI', sans-serif; font-size: 14px; }
    .date-separator { background-color: #2c3e50; color: #fff; padding: 8px 15px; border-radius: 4px; font-weight: 700; margin: 30px 0 10px 0; border-left: 6px solid #ffc107; }
    
    .col-header { font-size: 11px; font-weight: 800; color: #34495e; text-align: center; text-transform: uppercase; border-bottom: 2px solid #bdc3c7; margin-bottom: 5px; white-space: nowrap; overflow: hidden; height: 20px; line-height: 20px;}
    
    div[data-testid="stTextInput"] input { padding: 0 2px !important; font-size: 13px; font-weight: 500; height: 32px; min-height: 32px; text-align: center; color: #2c3e50; }
    div[data-testid="stTextInput"] input:disabled { background-color: #f8f9fa; color: #555; cursor: default; border: 1px solid #ddd; opacity: 1; }
    
    /* GANTT & TIMELINE HEADER */
    .gantt-wrapper { 
        width: 100%; height: 32px; background: #fff; border: 1px solid #bdc3c7; position: relative; overflow: hidden; 
        background-image: linear-gradient(to right, #f1f2f6 1px, transparent 1px);
        background-size: 4.166666% 100%;
    }
    .timeline-header { display: flex; width: 100%; border-bottom: 2px solid #bdc3c7; margin-bottom: 5px; height: 20px; }
    .time-label { width: 4.166666%; font-size: 10px; color: #7f8c8d; text-align: left; border-left: 1px solid #ecf0f1; padding-left: 2px; line-height: 18px; font-weight: 700; }

    .bar-segment { height: 65%; top: 17.5%; position: absolute; display: flex; align-items: center; padding-left: 5px; font-size: 11px; font-weight: 600; color: white; border-radius: 3px; }
    .bar-green { background: #27ae60; z-index: 10; }
    .bar-orange { background: #e67e22; z-index: 5; }
    
    div[data-testid="stHorizontalBlock"] button { border: none; background: transparent; padding: 0; font-size: 18px; color: #95a5a6; }
    div[data-testid="stHorizontalBlock"] button:hover { color: #2c3e50; background: #ecf0f1; border-radius: 4px; }
    .edit-header { font-size: 24px; font-weight: bold; color: #2c3e50; margin-bottom: 20px; border-bottom: 2px solid #3498db; padding-bottom: 10px; }
    
    .desc-tooltip { background-color: #f8f9fa; border: 1px solid #ddd; border-radius: 4px; height: 34px; padding: 0 8px; font-size: 13px; color: #555; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; line-height: 32px; cursor: help; font-weight: 500; }
    div[data-testid="stTooltipContent"] { background-color: #2c3e50; color: white; }
    </style>
""", unsafe_allow_html=True)

# --- 2. BASE DE DATOS UNIFICADA (Agenda + Usuarios) ---
DB_FILE = 'agenda_v21.sqlite'

def get_db_connection(): return sqlite3.connect(DB_FILE, check_same_thread=False)

def init_db():
    conn = get_db_connection()
    c = conn.cursor()
    
    # Tabla Agenda
    c.execute('''CREATE TABLE IF NOT EXISTS agenda (id_unico TEXT PRIMARY KEY, n_pt TEXT, area_zonal TEXT, area TEXT, tipo TEXT, fecha_inicio TEXT, hora_inicio TEXT, fecha_termino TEXT, hora_termino TEXT, se_linea TEXT, componente TEXT, descripcion TEXT, recurso_op TEXT, programador TEXT, aviso_cen TEXT, sodi TEXT, observacion TEXT, requiere_estudio INTEGER, to1 INTEGER, to2 INTEGER, e1 TEXT, e2 TEXT)''')
    
    # Tabla Usuarios
    c.execute('''CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password TEXT, role TEXT, color TEXT)''')
    
    # Usuario Admin por defecto si no existe ninguno
    c.execute("SELECT count(*) FROM users")
    if c.fetchone()[0] == 0:
        c.execute("INSERT INTO users VALUES (?, ?, ?, ?)", ('admin', 'admin123', 'Administrador', '#e74c3c'))
        
    conn.commit()
    conn.close()

# --- GESTIÓN DE USUARIOS ---
def check_login(username, password):
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT role FROM users WHERE username = ? AND password = ?", (username, password))
    res = c.fetchone()
    conn.close()
    return res[0] if res else None

def get_user_color(username):
    # Busca color por nombre de usuario (o iniciales si coinciden con el username)
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT color FROM users WHERE username = ?", (str(username).strip(),))
    res = c.fetchone()
    conn.close()
    # Si no encuentra usuario, color gris por defecto
    if res: return res[0]
    return "#6c757d"

def create_user(u, p, r, c_hex):
    try:
        conn = get_db_connection()
        conn.execute("INSERT INTO users VALUES (?, ?, ?, ?)", (u, p, r, c_hex))
        conn.commit(); conn.close()
        return True
    except: return False

def update_user(u_old, p, r, c_hex):
    conn = get_db_connection()
    conn.execute("UPDATE users SET password=?, role=?, color=? WHERE username=?", (p, r, c_hex, u_old))
    conn.commit(); conn.close()

def delete_user(u):
    conn = get_db_connection()
    conn.execute("DELETE FROM users WHERE username=?", (u,))
    conn.commit(); conn.close()

def get_all_users():
    conn = get_db_connection()
    df = pd.read_sql("SELECT * FROM users", conn)
    conn.close()
    return df

# --- LÓGICA AGENDA ---
def save_agenda_to_db(df):
    conn = get_db_connection()
    df_save = df.copy()
    df_save['Fecha inicio'] = df_save['Fecha inicio'].astype(str)
    df_save['Fecha termino'] = df_save['Fecha termino'].astype(str)
    df_save['N° PT'] = df_save['N° PT'].astype(str)
    def t_str(t): return t.strftime("%H:%M:%S") if isinstance(t, time) else "00:00:00"
    df_save['Hora Inicio'] = df_save['Hora Inicio'].apply(t_str)
    df_save['Hora termino'] = df_save['Hora termino'].apply(t_str)
    
    col_map = {"ID_UNICO": "id_unico", "N° PT": "n_pt", "Área Zonal - Tercero": "area_zonal", "Área": "area", "Tipo": "tipo", "Fecha inicio": "fecha_inicio", "Hora Inicio": "hora_inicio", "Fecha termino": "fecha_termino", "Hora termino": "hora_termino", "SE o Linea": "se_linea", "Componente": "componente", "Descripción": "descripcion", "Recurso de operación": "recurso_op", "Programador": "programador", "Aviso CEN": "aviso_cen", "SODI": "sodi", "Observación": "observacion", "Requiere Estudio": "requiere_estudio", "TO1": "to1", "TO2": "to2", "E1": "e1", "E2": "e2"}
    for c in col_map.keys():
        if c not in df_save.columns: df_save[c] = 0 if c in ["TO1","TO2","Requiere Estudio"] else ""
    df_save.rename(columns=col_map, inplace=True)
    df_save.to_sql('agenda', conn, if_exists='replace', index=False)
    conn.close()

def load_agenda_from_db():
    if not os.path.exists(DB_FILE): return pd.DataFrame()
    conn = get_db_connection()
    try: df = pd.read_sql('SELECT * FROM agenda', conn)
    except: return pd.DataFrame()
    conn.close()
    if df.empty: return df
    
    col_map_inv = {"id_unico": "ID_UNICO", "n_pt": "N° PT", "area_zonal": "Área Zonal - Tercero", "area": "Área", "tipo": "Tipo", "fecha_inicio": "Fecha inicio", "hora_inicio": "Hora Inicio", "fecha_termino": "Fecha termino", "hora_termino": "Hora termino", "se_linea": "SE o Linea", "componente": "Componente", "descripcion": "Descripción", "recurso_op": "Recurso de operación", "programador": "Programador", "aviso_cen": "Aviso CEN", "sodi": "SODI", "observacion": "Observación", "requiere_estudio": "Requiere Estudio", "to1": "TO1", "to2": "TO2", "e1": "E1", "e2": "E2"}
    df.rename(columns=col_map_inv, inplace=True)
    df["Fecha inicio"] = pd.to_datetime(df["Fecha inicio"], errors='coerce').dt.date
    df["Fecha termino"] = pd.to_datetime(df["Fecha termino"], errors='coerce').dt.date
    df["Hora Inicio"] = df["Hora Inicio"].apply(str_to_time)
    df["Hora termino"] = df["Hora termino"].apply(str_to_time)
    df["Requiere Estudio"] = df["Requiere Estudio"].apply(lambda x: True if x in [1,'1',True,'True'] else False)
    for c in ["N° PT","Programador","Descripción","Aviso CEN","SODI","Área Zonal - Tercero","Área","Tipo","SE o Linea","Componente","Recurso de operación","Observación","E1","E2"]:
        if c in df.columns: df[c] = df[c].fillna("").astype(str).replace(["nan","None"], "")
    return df

def reset_db():
    if os.path.exists(DB_FILE): os.remove(DB_FILE)
    st.session_state.clear()
    st.rerun()

# --- UTILERIA ---
def normalize_str(s): return unicodedata.normalize('NFD', str(s)).encode('ascii', 'ignore').decode("utf-8").lower().strip()
def fecha_larga(dt): 
    DIAS={0:"Lunes",1:"Martes",2:"Miércoles",3:"Jueves",4:"Viernes",5:"Sábado",6:"Domingo"}
    MESES={1:"Enero",2:"Febrero",3:"Marzo",4:"Abril",5:"Mayo",6:"Junio",7:"Julio",8:"Agosto",9:"Septiembre",10:"Octubre",11:"Noviembre",12:"Diciembre"}
    try: return f"{DIAS[dt.weekday()]} {dt.day} de {MESES[dt.month]} de {dt.year}"
    except: return str(dt)
def str_to_time(val):
    if isinstance(val, time): return val
    if isinstance(val, datetime): return val.time()
    val = str(val).strip()
    if not val or val == "nan": return time(0,0)
    try:
        if ":" in val: return datetime.strptime(val, "%H:%M:%S" if len(val.split(":"))==3 else "%H:%M").time()
    except: pass
    return time(0,0)
def safe_strftime(val): return val.strftime("%H:%M") if isinstance(val, time) else "00:00"
def sanitize_filename(text): return str(text).replace("/", "-").replace("\\", "-").replace(":", "")

def clean_excel(df):
    rename_map = {"fecha fin":"Fecha termino","hora fin":"Hora termino","fecha inicio":"Fecha inicio","hora inicio":"Hora Inicio","n° pt":"N° PT","pt":"N° PT","área zonal / tercero":"Área Zonal - Tercero","se o línea":"SE o Linea","componente":"Componente","descripción":"Descripción","tipo":"Tipo","área":"Área"}
    df.columns = df.columns.str.strip()
    new_cols = {}
    for col in df.columns:
        norm = normalize_str(col)
        for k,v in rename_map.items(): 
            if norm==normalize_str(k): new_cols[col]=v; break
    df.rename(columns=new_cols, inplace=True)
    if "Fecha inicio" not in df.columns: return pd.DataFrame()
    df["Fecha inicio"] = pd.to_datetime(df["Fecha inicio"], errors='coerce').dt.date
    df["Fecha termino"] = pd.to_datetime(df["Fecha termino"], errors='coerce').dt.date
    for c in ["Hora Inicio","Hora termino"]: df[c] = df[c].apply(str_to_time) if c in df.columns else time(0,0)
    if "N° PT" in df.columns: df["N° PT"] = df["N° PT"].astype(str).replace(["nan","0.0"], "")
    else: df["N° PT"] = ""
    for c in ["Programador","Aviso CEN","SODI","E1","E2","Observación","Área","Tipo","SE o Linea","Componente","Descripción","Área Zonal - Tercero","Recurso de operación"]:
        if c not in df.columns: df[c] = ""
        df[c] = df[c].astype(str).replace(["nan","None","NaT"], "")
    for c in ["TO1","TO2"]:
        if c not in df.columns: df[c] = 0
        df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0).astype(int)
    df["Requiere Estudio"] = False
    df["ID_UNICO"] = [str(uuid.uuid4()) for _ in range(len(df))]
    return df

def calcular_gantt(row):
    try:
        f = row.get('Fecha inicio')
        if not isinstance(f, (datetime, pd.Timestamp, type(datetime.now().date()))): f = datetime.now().date()
        start = datetime.combine(f, row['Hora Inicio']); end = datetime.combine(f, row['Hora termino'])
        if row['Hora Inicio'] == time(0,0) and row['Hora termino'] == time(0,0): return {"err":False,"l_t1":0,"w_t1":0,"l_wk":0,"w_wk":0,"l_t2":0,"w_t2":0}
        if end < start: return {"err":True}
        to1_s = start - timedelta(hours=int(row['TO1'])); to2_e = end + timedelta(hours=int(row['TO2']))
        def pct(dt): return ((dt.hour * 60 + dt.minute) / 1440.0) * 100
        return {"err":False,"l_t1":max(0, pct(to1_s)),"w_t1":pct(start)-pct(to1_s),"l_wk":max(0, pct(start)),"w_wk":pct(end)-pct(start),"l_t2":max(0, pct(end)),"w_t2":pct(to2_e)-pct(end)}
    except: return {"err":True}

def generar_excel(row):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        campos = ["N° PT","Área Zonal - Tercero","Área","Tipo","Fecha inicio","Hora Inicio","Fecha termino","Hora termino","SE o Linea","Componente","Descripción","Recurso de operación","Programador","Aviso CEN","SODI","Observación","Requiere Estudio"]
        d = {k: row.get(k, "") for k in campos}
        pd.DataFrame(list(d.items()), columns=["Campo","Valor"]).to_excel(writer, sheet_name='Carátula', index=False)
        writer.book.add_worksheet('GM').write('A1', f"GM PT {row['N° PT']}")
    return output.getvalue()

def get_timeline_html():
    html = '<div class="timeline-header">'
    for h in range(24): html += f'<div class="time-label">{h}</div>'
    html += '</div>'
    return html

# --- SESIÓN ---
if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.user_role = None
    st.session_state.user_name = None

def logout():
    st.session_state.logged_in = False
    st.session_state.user_role = None
    st.session_state.user_name = None
    st.rerun()

# --- APP START ---
init_db()

if not st.session_state.logged_in:
    c1, c2, c3 = st.columns([1,2,1])
    with c2:
        st.markdown("<br><br><h1 style='text-align: center;'>⚡ PROGAT 2026</h1>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown("### 🔐 Iniciar Sesión")
            u = st.text_input("Usuario")
            p = st.text_input("Contraseña", type="password")
            if st.button("Ingresar", type="primary", use_container_width=True):
                role = check_login(u, p)
                if role:
                    st.session_state.logged_in = True
                    st.session_state.user_role = role
                    st.session_state.user_name = u
                    st.rerun()
                else:
                    st.error("Usuario o contraseña incorrectos")
else:
    role = st.session_state.user_role
    is_admin = role == "Administrador"
    is_editor = role in ["Administrador", "Programador"]
    is_guest = role == "Visita"

    if 'data' not in st.session_state: st.session_state.data = load_agenda_from_db()
    if not st.session_state.data.empty:
        if "ID_UNICO" not in st.session_state.data.columns: st.session_state.data["ID_UNICO"] = [str(uuid.uuid4()) for _ in range(len(st.session_state.data))]
        st.session_state.data = st.session_state.data.drop_duplicates(subset=["ID_UNICO"]).reset_index(drop=True)
    if 'edit_idx' not in st.session_state: st.session_state.edit_idx = None

    # --- EDICIÓN DEDICADA ---
    if st.session_state.edit_idx is not None and is_editor:
        uuid_target = st.session_state.edit_idx
        mask = st.session_state.data["ID_UNICO"] == uuid_target
        if mask.any():
            idx_real = st.session_state.data.index[mask][0]
            row = st.session_state.data.iloc[idx_real]
            st.markdown('<div class="edit-header">📄 Subestacion_PT</div>', unsafe_allow_html=True)
            with st.container(border=True):
                c_top1, c_top2 = st.columns([8, 2])
                c_top1.markdown(f"### Editando PT: {row['N° PT']}")
                fn = f"{sanitize_filename(row['SE o Linea'])}_{sanitize_filename(row['Componente'])}_{sanitize_filename(row['N° PT'])}_{row['Fecha inicio']}.xlsx"
                c_top2.download_button("📥 Descargar .xlsx", generar_excel(row), fn, type="primary", use_container_width=True)
                st.divider()
                with st.form("full_edit_form"):
                    st.subheader("Información General")
                    c1, c2, c3 = st.columns(3)
                    n_pt = c1.text_input("N° PT", row["N° PT"])
                    n_az = c2.text_input("Área Zonal", row["Área Zonal - Tercero"])
                    n_ar = c3.text_input("Área", row["Área"])
                    c4, c5 = st.columns(2)
                    n_ti = c4.text_input("Tipo", row["Tipo"])
                    n_re = c5.text_input("Recurso", row["Recurso de operación"])
                    st.subheader("Ubicación y Equipo")
                    c6, c7 = st.columns(2)
                    n_se = c6.text_input("SE o Línea", row["SE o Linea"])
                    n_co = c7.text_input("Componente", row["Componente"])
                    n_de = st.text_area("Descripción", row["Descripción"])
                    st.subheader("Programación")
                    c8, c9, c10, c11 = st.columns(4)
                    n_fi = c8.date_input("F. Inicio", row["Fecha inicio"])
                    n_hi = c9.time_input("H. Inicio", row["Hora Inicio"])
                    n_ff = c10.date_input("F. Fin", row["Fecha termino"])
                    n_hf = c11.time_input("H. Fin", row["Hora termino"])
                    c12, c13, c14, c15 = st.columns(4)
                    n_pr = c12.text_input("Prog", row["Programador"])
                    n_ce = c13.text_input("CEN", row["Aviso CEN"])
                    n_so = c14.text_input("SODI", row["SODI"])
                    n_rq = c15.checkbox("Estudio", row["Requiere Estudio"])
                    st.subheader("Operaciones")
                    c16, c17, c18, c19 = st.columns(4)
                    n_t1 = c16.number_input("TO1", value=int(row["TO1"]), min_value=0)
                    n_e1 = c17.text_input("E1", row["E1"])
                    n_t2 = c18.number_input("TO2", value=int(row["TO2"]), min_value=0)
                    n_e2 = c19.text_input("E2", row["E2"])
                    n_ob = st.text_area("Observación", row["Observación"])
                    if st.form_submit_button("💾 Guardar", type="primary", use_container_width=True):
                        st.session_state.data.at[idx_real,"N° PT"]=n_pt; st.session_state.data.at[idx_real,"Área Zonal - Tercero"]=n_az
                        st.session_state.data.at[idx_real,"Área"]=n_ar; st.session_state.data.at[idx_real,"Tipo"]=n_ti
                        st.session_state.data.at[idx_real,"Recurso de operación"]=n_re; st.session_state.data.at[idx_real,"SE o Linea"]=n_se
                        st.session_state.data.at[idx_real,"Componente"]=n_co; st.session_state.data.at[idx_real,"Descripción"]=n_de
                        st.session_state.data.at[idx_real,"Fecha inicio"]=n_fi; st.session_state.data.at[idx_real,"Hora Inicio"]=n_hi
                        st.session_state.data.at[idx_real,"Fecha termino"]=n_ff; st.session_state.data.at[idx_real,"Hora termino"]=n_hf
                        st.session_state.data.at[idx_real,"Programador"]=n_pr; st.session_state.data.at[idx_real,"Aviso CEN"]=n_ce
                        st.session_state.data.at[idx_real,"SODI"]=n_so; st.session_state.data.at[idx_real,"Requiere Estudio"]=n_rq
                        st.session_state.data.at[idx_real,"TO1"]=n_t1; st.session_state.data.at[idx_real,"E1"]=n_e1
                        st.session_state.data.at[idx_real,"TO2"]=n_t2; st.session_state.data.at[idx_real,"E2"]=n_e2
                        st.session_state.data.at[idx_real,"Observación"]=n_ob
                        save_agenda_to_db(st.session_state.data); st.session_state.edit_idx=None; st.rerun()
            if st.button("⬅️ Volver"): st.session_state.edit_idx=None; st.rerun()
    else:
        # --- VISTA PRINCIPAL ---
        with st.sidebar:
            st.markdown(f"👤 **{st.session_state.user_name}** ({role})")
            if st.button("Cerrar Sesión"): logout()
            st.divider()
            
            # ADMIN: Reset DB
            if is_admin:
                if st.button("⚠️ Borrar DB", type="primary"): reset_db()
                st.divider()

            # ADMIN: GESTIÓN DE USUARIOS
            if is_admin:
                st.header("👥 Gestión Usuarios")
                tab1, tab2, tab3 = st.tabs(["Crear", "Editar", "Borrar"])
                with tab1:
                    with st.form("new_user"):
                        nu = st.text_input("Usuario")
                        np = st.text_input("Pass", type="password")
                        nr = st.selectbox("Rol", ["Programador", "Administrador", "Visita"])
                        nc = st.color_picker("Color (Solo Progs)", "#3498db")
                        if st.form_submit_button("Crear"):
                            if create_user(nu, np, nr, nc): st.success("OK"); st.rerun()
                            else: st.error("Error/Existe")
                with tab2:
                    users_df = get_all_users()
                    if not users_df.empty:
                        target = st.selectbox("Selec. Usuario", users_df["username"])
                        curr_u = users_df[users_df["username"]==target].iloc[0]
                        with st.form("edit_user"):
                            ep = st.text_input("Pass", curr_u["password"], type="password")
                            er = st.selectbox("Rol", ["Programador", "Administrador", "Visita"], index=["Programador", "Administrador", "Visita"].index(curr_u["role"]))
                            ec = st.color_picker("Color", curr_u["color"])
                            if st.form_submit_button("Actualizar"):
                                update_user(target, ep, er, ec); st.success("OK"); st.rerun()
                with tab3:
                    if not users_df.empty:
                        u_del = st.selectbox("Eliminar", users_df["username"], key="del_u")
                        if st.button("Borrar Usuario"):
                            delete_user(u_del); st.rerun()
                st.divider()

            # Filtro (Todos)
            st.header("🔍 Filtro")
            if not st.session_state.data.empty:
                min_d, max_d = st.session_state.data["Fecha inicio"].min(), st.session_state.data["Fecha inicio"].max()
                if pd.isna(min_d): min_d=datetime.now().date(); max_d=min_d+timedelta(days=30)
                if pd.isna(max_d): max_d=min_d
            else: min_d, max_d = datetime.now().date(), datetime.now().date()+timedelta(days=30)
            date_filter = st.date_input("Fechas", value=(min_d, max_d))

            # Carga Masiva (Editores)
            if is_editor:
                st.divider()
                st.header("📂 Carga")
                up = st.file_uploader("Excel", type=["xlsx"])
                if up:
                    try:
                        ndf = pd.read_excel(up, dtype=str); ndf = clean_excel(ndf)
                        if not ndf.empty:
                            curr = st.session_state.data
                            keys_ex = set(zip(curr["N° PT"].astype(str), curr["Fecha inicio"])) if not curr.empty else set()
                            to_add = []
                            for _, row in ndf.iterrows():
                                if pd.isna(row["Fecha inicio"]): continue
                                if (str(row["N° PT"]), row["Fecha inicio"]) not in keys_ex: to_add.append(row)
                            if to_add:
                                df_new = pd.DataFrame(to_add)
                                st.session_state.data = pd.concat([curr, df_new], ignore_index=True) if not curr.empty else df_new
                                save_agenda_to_db(st.session_state.data); st.success(f"✅ {len(to_add)} ok"); st.rerun()
                    except Exception as e: st.error(f"Err: {e}")
                
                if st.button("➕ PT Vacío"):
                    nr = {c: "" for c in st.session_state.data.columns} if not st.session_state.data.empty else {}
                    nr.update({"N° PT":"NUEVO","ID_UNICO":str(uuid.uuid4()),"Fecha inicio":datetime.now().date(),"Hora Inicio":time(8,0),"Hora termino":time(12,0),"TO1":0,"TO2":0})
                    st.session_state.data = pd.concat([st.session_state.data, pd.DataFrame([nr])], ignore_index=True) if not st.session_state.data.empty else pd.DataFrame([nr])
                    save_agenda_to_db(st.session_state.data); st.rerun()

        # --- GRID PRINCIPAL ---
        if not st.session_state.data.empty:
            df_v = st.session_state.data.copy()
            if isinstance(date_filter, tuple) and len(date_filter)==2: df_v = df_v[(df_v["Fecha inicio"]>=date_filter[0])&(df_v["Fecha inicio"]<=date_filter[1])]
            elif isinstance(date_filter, tuple) and len(date_filter)==1: df_v = df_v[df_v["Fecha inicio"]>=date_filter[0]]
            
            df_v = df_v.sort_values(["Fecha inicio", "Hora Inicio"])
            
            for f in df_v["Fecha inicio"].unique():
                st.markdown(f"<div class='date-separator'>{fecha_larga(f)}</div>", unsafe_allow_html=True)
                cols = st.columns([0.55, 0.40, 0.05])
                with cols[0]:
                    sc = st.columns([1.5, 1.0, 1.5, 1.8, 0.8, 1.0, 1.0, 0.6, 0.9, 0.6, 0.9])
                    for i, h in enumerate(["PT","Prog","Desc","CEN","SODI","Ini","Fin","TO1","E1","TO2","E2"]): sc[i].markdown(f"<div class='col-header'>{h}</div>", unsafe_allow_html=True)
                
                with cols[1]: st.markdown(get_timeline_html(), unsafe_allow_html=True)
                with cols[2]: st.markdown("<div class='col-header'>Acc</div>", unsafe_allow_html=True)
                
                for _, row in df_v[df_v["Fecha inicio"]==f].iterrows():
                    uid = row["ID_UNICO"]
                    if uid not in st.session_state.data["ID_UNICO"].values: continue
                    idx = st.session_state.data.index[st.session_state.data["ID_UNICO"]==uid][0]
                    
                    mc = st.columns([0.55, 0.40, 0.05])
                    with mc[0]:
                        cc = st.columns([1.5, 1.0, 1.5, 1.8, 0.8, 1.0, 1.0, 0.6, 0.9, 0.6, 0.9])
                        
                        user_color = get_user_color(row.get('Programador'))
                        html_pt = f"""<div style='text-align:center; line-height:1.2'><span style='color:{user_color}; font-weight:bold; font-size:14px'>{row['N° PT']}</span><br><span style='color:#2c3e50; font-size:11px; font-weight:800; display:block; margin-top:2px'>{row.get('SE o Linea','')}</span></div>"""
                        cc[0].markdown(html_pt, unsafe_allow_html=True)
                        
                        dis = is_guest
                        npr = cc[1].text_input("P", row.get("Programador",""), key=f"p_{uid}", label_visibility="collapsed", disabled=dis)
                        if not dis and npr!=row.get("Programador"): st.session_state.data.at[idx,"Programador"]=npr; save_agenda_to_db(st.session_state.data); st.rerun()
                        
                        desc_text = row.get("Descripción","")
                        html_desc = f"""<div class="desc-tooltip" title="{desc_text.replace('"', '&quot;')}">{desc_text}</div>"""
                        cc[2].markdown(html_desc, unsafe_allow_html=True)
                        
                        cen = cc[3].text_input("C", row.get("Aviso CEN",""), key=f"c_{uid}", label_visibility="collapsed", max_chars=3000, disabled=dis, help=row.get("Aviso CEN",""))
                        if not dis and cen!=row.get("Aviso CEN"): st.session_state.data.at[idx,"Aviso CEN"]=cen; save_agenda_to_db(st.session_state.data); st.rerun()
                        
                        sod = cc[4].text_input("S", row.get("SODI",""), key=f"s_{uid}", label_visibility="collapsed", disabled=dis)
                        if not dis and sod!=row.get("SODI"): st.session_state.data.at[idx,"SODI"]=sod; save_agenda_to_db(st.session_state.data); st.rerun()
                        
                        ni = cc[5].text_input("I", safe_strftime(row["Hora Inicio"]), key=f"ti_{uid}", label_visibility="collapsed", disabled=dis)
                        nf = cc[6].text_input("F", safe_strftime(row["Hora termino"]), key=f"tf_{uid}", label_visibility="collapsed", disabled=dis)
                        if not dis and str_to_time(ni)!=row["Hora Inicio"]: st.session_state.data.at[idx,"Hora Inicio"]=str_to_time(ni); save_agenda_to_db(st.session_state.data); st.rerun()
                        if not dis and str_to_time(nf)!=row["Hora termino"]: st.session_state.data.at[idx,"Hora termino"]=str_to_time(nf); save_agenda_to_db(st.session_state.data); st.rerun()
                        
                        t1 = cc[7].text_input("T1", str(row.get("TO1",0)), key=f"t1_{uid}", label_visibility="collapsed", disabled=dis)
                        if not dis and str(t1)!=str(row.get("TO1",0)): st.session_state.data.at[idx,"TO1"]=int(t1) if t1.isdigit() else 0; save_agenda_to_db(st.session_state.data); st.rerun()
                        
                        e1 = cc[8].text_input("E1", row.get("E1",""), key=f"e1_{uid}", label_visibility="collapsed", max_chars=5, disabled=dis)
                        if not dis and e1!=row.get("E1"): st.session_state.data.at[idx,"E1"]=e1; save_agenda_to_db(st.session_state.data); st.rerun()
                        
                        t2 = cc[9].text_input("T2", str(row.get("TO2",0)), key=f"t2_{uid}", label_visibility="collapsed", disabled=dis)
                        if not dis and str(t2)!=str(row.get("TO2",0)): st.session_state.data.at[idx,"TO2"]=int(t2) if t2.isdigit() else 0; save_agenda_to_db(st.session_state.data); st.rerun()
                        
                        e2 = cc[10].text_input("E2", row.get("E2",""), key=f"e2_{uid}", label_visibility="collapsed", max_chars=5, disabled=dis)
                        if not dis and e2!=row.get("E2"): st.session_state.data.at[idx,"E2"]=e2; save_agenda_to_db(st.session_state.data); st.rerun()

                    with mc[1]:
                        c_g = calcular_gantt(row)
                        if c_g["err"]: st.markdown("<div class='gantt-wrapper' style='border:1px solid red'></div>", unsafe_allow_html=True)
                        else: st.markdown(f"""<div class="gantt-wrapper"><div class="bar-segment bar-green" style="left:{c_g['l_t1']}%; width:{c_g['w_t1']}%;">{row.get('E1','')}</div><div class="bar-segment bar-orange" style="left:{c_g['l_wk']}%; width:{c_g['w_wk']}%;"></div><div class="bar-segment bar-green" style="left:{c_g['l_t2']}%; width:{c_g['w_t2']}%;">{row.get('E2','')}</div></div>""", unsafe_allow_html=True)

                    with mc[2]:
                        b1, b2, b3, b4 = st.columns(4)
                        fn_main = f"{sanitize_filename(row['SE o Linea'])}_{sanitize_filename(row['Componente'])}_{sanitize_filename(row['N° PT'])}_{row['Fecha inicio']}.xlsx"
                        with b1: st.download_button("📥", generar_excel(row), fn_main, key=f"dl_{uid}")
                        if is_editor:
                            with b2: 
                                if st.button("✏️", key=f"ed_{uid}"): st.session_state.edit_idx = uid; st.rerun()
                            with b3: 
                                if st.button("📋", key=f"cp_{uid}"):
                                    cp = st.session_state.data.loc[idx].copy(); cp["ID_UNICO"] = str(uuid.uuid4())
                                    st.session_state.data = pd.concat([st.session_state.data, pd.DataFrame([cp])], ignore_index=True)
                                    save_agenda_to_db(st.session_state.data); st.rerun()
                            with b4: 
                                if st.button("🗑️", key=f"rm_{uid}"):
                                    st.session_state.data = st.session_state.data.drop(idx).reset_index(drop=True)
                                    save_agenda_to_db(st.session_state.data); st.rerun()
        else: st.info("👋 Bienvenue! Sube un Excel o crea un PT vacío para comenzar.")