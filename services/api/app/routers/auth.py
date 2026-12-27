from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import auth_rate_limit, current_user
from ..models import User
from ..security import create_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)

    @field_validator("password")
    @classmethod
    def bcrypt_byte_limit(cls, password: str) -> str:
        if len(password.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 UTF-8 bytes.")
        return password


class UserOut(BaseModel):
    id: str
    email: str
    ai_consent: bool


class TokenOut(BaseModel):
    access_token: str
    user: UserOut


def _out(u: User) -> UserOut:
    return UserOut(id=str(u.id), email=u.email, ai_consent=u.ai_consent)


@router.post("/register", status_code=201, response_model=TokenOut, dependencies=[Depends(auth_rate_limit)])
def register(body: Credentials, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists.")
    u = User(email=email, password_hash=hash_password(body.password))
    db.add(u); db.commit()
    return TokenOut(access_token=create_token(u.id), user=_out(u))


@router.post("/login", response_model=TokenOut, dependencies=[Depends(auth_rate_limit)])
def login(body: Credentials, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Email or password is incorrect.")
    return TokenOut(access_token=create_token(u.id), user=_out(u))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return _out(user)


class Consent(BaseModel):
    ai_consent: bool


@router.put("/consent", response_model=UserOut)
def consent(body: Consent, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Consent to send document text to external AI providers. Analysis endpoints check this."""
    user.ai_consent = body.ai_consent
    db.add(user); db.commit()
    return _out(user)
