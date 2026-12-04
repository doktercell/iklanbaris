import streamlit as st
import io, os, time, base64, requests
from PIL import Image, ImageOps
from datetime import datetime
from typing import Optional
from sqlmodel import Field, Session, SQLModel, create_engine, select
from passlib.context import CryptContext

st.set_page_config(page_title="LapakBaris", page_icon="📢", layout="centered", initial_sidebar_state="collapsed")

st.markdown("""<style>
.block-container { max-width: 480px; padding-top: 1.5rem; padding-bottom: 4rem; }
#MainMenu, footer, header { visibility: hidden; }
.ad-card { border: 1px solid #e5e7eb; border-radius: 12px; padding: 14px; margin-bottom: 14px; background: #fff; }
.ad-card-featured { border: 2px solid #f59e0b; border-radius: 12px; padding: 14px; margin-bottom: 14px; background: linear-gradient(to bottom, #fffbeb, #fff); }
.featured-tag { background: #f59e0b; color: #fff; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 700; }
.ad-img { width: 100%; max-height: 240px; object-fit: cover; border-radius: 8px; margin-bottom: 10px; }
.ad-badge { background: #ecfdf5; color: #047857; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 600; text-transform: uppercase; }
.ad-price { color: #059669; font-size: 18px; font-weight: 800; margin: 4px 0; }
.wa-btn { display: block; width: 100%; text-align: center; background: #16a34a; color: #fff !important; text-decoration: none; padding: 9px; border-radius: 8px; font-weight: 600; font-size: 13px; margin-top: 10px; }
.pay-btn { display: block; width: 100%; text-align: center; background: #d97706; color: #fff !important; text-decoration: none; padding: 9px; border-radius: 8px; font-weight: 700; font-size: 13px; margin: 8px 0; }
</style>""", unsafe_allow_html=True)

def compress_image(uploaded_file, max_width=800, quality=75) -> str:
    img = ImageOps.exif_transpose(Image.open(uploaded_file))
    if img.mode in ("RGBA", "P"): img = img.convert("RGB")
    if img.width > max_width:
        img = img.resize((max_width, int(img.height * (max_width / img.width))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=quality, optimize=True)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode("utf-8")

def get_midtrans():
    key = st.secrets.get("MIDTRANS_SERVER_KEY", os.getenv("MIDTRANS_SERVER_KEY", ""))
    prod = st.secrets.get("MIDTRANS_IS_PRODUCTION", False)
    price = int(st.secrets.get("FEATURED_PRICE", 15000))
    snap = "https://midtrans.com" if prod else "https://midtrans.com"
    stat = "https://midtrans.com" if prod else "https://midtrans.com"
    auth = base64.b64encode(f"{key}:".encode()).decode()
    headers = {"Accept": "application/json", "Content-Type": "application/json", "Authorization": f"Basic {auth}"}
    return key, snap, stat, headers, price

def create_payment(ad_id: int, email: str):
    key, snap, _, headers, amount = get_midtrans()
    if not key or "XXXX" in key: return None, None
    oid = f"LAPAK-{ad_id}-{int(time.time())}"
    payload = {"transaction_details": {"order_id": oid, "gross_amount": amount}, "item_details": [{"id": f"FEAT-{ad_id}", "price": amount, "quantity": 1, "name": f"Iklan Prioritas #{ad_id}"}], "customer_details": {"email": email}}
    try:
        r = requests.post(snap, json=payload, headers=headers, timeout=10)
        if r.status_code in (200, 201): return oid, r.json().get("redirect_url")
    except Exception: pass
    return None, None

def verify_payment(oid: str) -> bool:
    key, _, stat, headers, _ = get_midtrans()
    if not key or not oid: return False
    try:
        r = requests.get(f"{stat}/{oid}/status", headers=headers, timeout=10)
        if r.status_code == 200 and r.json().get("transaction_status") in ("settlement", "capture"): return True
    except Exception: pass
    return False

# --- MODEL DATABASE DENGAN EXTEND_EXISTING AGAR AMAN SAAT STREAMLIT RERUN ---
class User(SQLModel, table=True):
    __tablename__ = "users"
    __table_args__ = {"extend_existing": True}
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True)
    hashed_password: str
    created_at: datetime = Field(default_factory=datetime.utcnow)

class Ad(SQLModel, table=True):
    __tablename__ = "ads"
    __table_args__ = {"extend_existing": True}
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    category: str
    price: int
    whatsapp: str
    location: str
    description: str
    image_base64: Optional[str] = Field(default=None)
    is_featured: bool = Field(default=False, index=True)
    order_id: Optional[str] = Field(default=None, index=True)
    payment_url: Optional[str] = Field(default=None)
    user_id: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=datetime.utcnow)

@st.cache_resource
def init_db():
    url = st.secrets.get("DATABASE_URL", os.getenv("DATABASE_URL"))
    if url:
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql://", 1)
        eng = create_engine(url, pool_pre_ping=True)
    else:
        eng = create_engine("sqlite:///lapak_local.db", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(eng)
    return eng

engine = init_db()
pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")

if "order_id" in st.query_params:
    oid_q = st.query_params["order_id"]
    if verify_payment(oid_q):
        with Session(engine) as s:
            ad_u = s.exec(select(Ad).where(Ad.order_id == oid_q)).first()
            if ad_u and not ad_u.is_featured:
                ad_u.is_featured = True; s.add(ad_u); s.commit()
                st.toast("Pembayaran lunas! Iklan Prioritas aktif.", icon="⭐")
    st.query_params.clear()

if "user_id" not in st.session_state:
    st.session_state.user_id, st.session_state.user_email = None, None

c_t, c_u = st.columns([3, 2])
with c_t: st.markdown("### 📢 LapakBaris")
with c_u:
    if st.session_state.user_email:
        st.caption(f"👤 {st.session_state.user_email.split('@')[0]}")
        if st.button("Keluar", use_container_width=True):
            st.session_state.user_id, st.session_state.user_email = None, None; st.rerun()

t_feed, t_post, t_my, t_adm = st.tabs(["🔍 Jelajah", "➕ Pasang Iklan", "📁 Akun Saya", "⚙️ Admin"])

with t_feed:
    q = st.text_input("Cari", placeholder="Cari barang, jasa, atau kota...", label_visibility="collapsed")
    with Session(engine) as s:
        stmt = select(Ad).order_by(Ad.is_featured.desc(), Ad.created_at.desc())
        if q: stmt = stmt.where(Ad.title.contains(q) | Ad.location.contains(q) | Ad.category.contains(q))
        ads = s.exec(stmt).all()
    if not ads: st.info("Belum ada iklan. Buka tab Pasang Iklan!")
    for ad in ads:
        hrg = f"Rp {ad.price:,.0f}".replace(",", ".")
        wa = f"https://wa.me{ad.whatsapp.lstrip('0').lstrip('+')}?text=Halo,%20tertarik%20iklan%20*{ad.title}*"
        cls = "ad-card-featured" if ad.is_featured else "ad-card"
        ftag = '<span class="featured-tag">⭐ PRIORITAS</span> ' if ad.is_featured else ""
        img = f'<img src="{ad.image_base64}" class="ad-img">' if ad.image_base64 else ""
        st.markdown(f'<div class="{cls}">{img}<div style="display:flex;justify-content:space-between;"><div>{ftag}<span class="ad-badge">{ad.category}</span></div><span style="font-size:12px;color:#6b7280;">📍 {ad.location}</span></div><div style="font-weight:700;font-size:16px;margin-top:6px;">{ad.title}</div><div class="ad-price">{hrg}</div><div style="font-size:13px;color:#4b5563;">{ad.description}</div><a href="{wa}" target="_blank" class="wa-btn">💬 Hubungi via WhatsApp</a></div>', unsafe_allow_html=True)

with t_post:
    st.markdown("#### Pasang Iklan Baru")
    _, _, _, _, f_price = get_midtrans()
    p_str = f"Rp {f_price:,.0f}".replace(",", ".")
    with st.form("f_post", clear_on_submit=True):
        photo = st.file_uploader("Foto Produk (Opsional)", type=["jpg", "jpeg", "png", "webp"])
        title = st.text_input("Judul Iklan*")
        c1, c2 = st.columns(2)
        cat = c1.selectbox("Kategori", ["Elektronik", "Kendaraan", "Properti", "Jasa & Lowongan", "Lainnya"])
        price = c2.number_input("Harga (Rp)*", min_value=0, step=50000, value=100000)
        c3, c4 = st.columns(2)
        wa_in = c3.text_input("No. WhatsApp*", placeholder="08123456789")
        loc_in = c4.text_input("Kota / Lokasi*", placeholder="Tasikmalaya")
        desc = st.text_area("Deskripsi Singkat*", height=80)
        want_feat = st.checkbox(f"⭐ Jadikan Iklan Prioritas ({p_str} via QRIS/VA)")
        em_in, pw_in = None, None
        if not st.session_state.user_id:
            st.markdown("🔐 **Akun Otomatis** *(Daftar baru / Login langsung)*")
            em_in = st.text_input("Email Anda*")
            pw_in = st.text_input("Password*", type="password")
        if st.form_submit_button("🚀 Terbitkan Iklan Sekarang", use_container_width=True, type="primary"):
            if not title or not wa_in or not loc_in or not desc: st.error("Lengkapi kolom bertanda (*).")
            elif not st.session_state.user_id and (not em_in or not pw_in): st.error("Email dan Password wajib diisi.")
            else:
                img_b64 = compress_image(photo) if photo else None
                with Session(engine) as s:
                    uid, uem = st.session_state.user_id, st.session_state.user_email
                    if not uid:
                        u = s.exec(select(User).where(User.email == em_in.strip())).first()
                        if u:
                            if not pwd_ctx.verify(pw_in, u.hashed_password): st.error("Password salah."); st.stop()
                            uid, uem = u.id, u.email
                        else:
                            nu = User(email=em_in.strip(), hashed_password=pwd_ctx.hash(pw_in))
