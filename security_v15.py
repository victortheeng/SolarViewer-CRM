"""TOTP with per-admin secret, encrypted at rest, and replay protection."""
import base64, hashlib, hmac, struct, time
from sqlalchemy import Column,String,Integer,update

def register(Base):
    class AdminMFA(Base):
        __tablename__='platform_admin_mfa_v15'
        admin_id=Column(String,primary_key=True)
        secret=Column(String,nullable=False)
        last_step=Column(Integer,default=-1,nullable=False)
    return AdminMFA

def code(secret,step):
    key=base64.b32decode(secret,casefold=True)
    mac=hmac.new(key,struct.pack('>Q',step),hashlib.sha1).digest();offset=mac[-1]&15
    return f'{(struct.unpack(">I",mac[offset:offset+4])[0]&0x7fffffff)%1000000:06d}'

def verify(d,model,row,fernet,value):
    if not fernet or len(value)!=6 or not value.isascii() or not value.isdigit():return False
    try:secret=fernet.decrypt(row.secret.encode()).decode()
    except Exception:return False
    now=int(time.time())//30
    for step in (now,now-1,now+1):
        if hmac.compare_digest(code(secret,step),value):
            return d.execute(update(model).where(model.admin_id==row.admin_id,model.last_step<step).values(last_step=step)).rowcount==1
    return False
