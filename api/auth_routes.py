from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from core.auth import hash_password, verify_password, create_token, decode_token
from core.database import Database

# هنا نقوم بتعريف الـ router الذي يبحث عنه السيرفر
router = APIRouter(prefix="/auth", tags=["auth"])
db = Database()
security = HTTPBearer()

class LoginReq(BaseModel):
    username: str
    password: str

class TokenResp(BaseModel):
    access_token: str
    token_type: str = "bearer"

@router.post("/login", response_model=TokenResp)
def login(req: LoginReq):
    user = db.fetchone("SELECT * FROM users WHERE username=?", (req.username,))
    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="اسم المستخدم أو كلمة المرور غير صحيحة")
    token = create_token(user["id"], user["username"])
    return TokenResp(access_token=token)

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = decode_token(credentials.credentials)
        return payload
    except Exception:
        raise HTTPException(status_code=401, detail="رمز غير صالح أو منتهي الصلاحية")