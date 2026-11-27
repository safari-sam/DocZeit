"""Shared scanner/workstation sessions. Passive polling never extends idle time."""
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import os
import hmac
import secrets
from threading import RLock
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from .demo import USERS, public_user
from .models import Model, User

COOKIE='clinical_capture_session'
IDLE_SECONDS=30*60
sessions={}
session_lock=RLock()
actor_context=ContextVar('clinical_actor',default=None)
router=APIRouter(prefix='/auth',tags=['Authentication'])


class Login(Model):
    username: str
    pin: str


def utcnow(): return datetime.now(timezone.utc)


def session_user(request, touch=False):
    token=request.cookies.get(COOKIE)
    at=utcnow()
    with session_lock:
        entry=sessions.get(token)
        if not entry or entry['expires']<=at:
            sessions.pop(token,None)
            raise HTTPException(401,'Your session has ended. Sign in again.')
        if touch: entry['expires']=at+timedelta(seconds=IDLE_SECONDS)
        return entry['user'].model_copy(deep=True),entry['expires']


def current_user():
    user=actor_context.get()
    if user is None: raise HTTPException(401,'Sign in to Clinical Capture')
    return user


def physician():
    user=current_user()
    if user.role!='physician': raise HTTPException(403,'Only a physician may review, approve, transfer, or use the receiving workstation')
    return user


def session_response(user,expires): return {**user.model_dump(),'can_code':user.role in {r.strip() for r in os.getenv('KIS_CODING_ROLES','physician').split(',')},'expires_at':expires.isoformat(),'idle_timeout_seconds':IDLE_SECONDS}


@router.post('/login')
def login(body: Login, request: Request, response: Response):
    found=USERS.get(body.username)
    if not found or not hmac.compare_digest(body.pin,found['pin']): raise HTTPException(401,'Username or PIN is incorrect')
    user=User(**public_user(body.username))
    expires=utcnow()+timedelta(seconds=IDLE_SECONDS)
    token=secrets.token_urlsafe(32)
    with session_lock:
        for key in [key for key,value in sessions.items() if value['expires']<=utcnow()]: sessions.pop(key,None)
        sessions.pop(request.cookies.get(COOKIE),None)
        sessions[token]={'user':user,'expires':expires}
    secure=request.url.scheme=='https' or request.headers.get('x-forwarded-proto','').split(',')[0].strip()=='https'
    response.set_cookie(COOKIE,token,httponly=True,secure=secure,samesite='lax',path='/')
    response.headers['Cache-Control']='no-store'
    return session_response(user,expires)


@router.post('/logout')
def logout(request: Request,response: Response):
    with session_lock: sessions.pop(request.cookies.get(COOKIE),None)
    response.delete_cookie(COOKIE,path='/')
    response.headers['Cache-Control']='no-store'
    return {'signed_out':True}


@router.get('/me')
def me(request: Request,response: Response):
    user,expires=session_user(request)
    response.headers['Cache-Control']='no-store'
    return session_response(user,expires)


@router.post('/activity')
def activity(request: Request,response: Response):
    user,expires=session_user(request,touch=True)
    response.headers['Cache-Control']='no-store'
    return session_response(user,expires)
