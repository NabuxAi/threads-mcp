"""Threads long-lived token lifecycle."""
from __future__ import annotations
import asyncio, time
from . import config
from .db import Database, get_db
from .threads import ThreadsClient, refresh_token

async def client_for_account(database:Database,account:dict)->ThreadsClient:
    token=database.account_token(int(account["id"])); exp=account.get("token_expires_at")
    if exp and int(exp)-int(time.time())<=config.TOKEN_REFRESH_BEFORE:
        token,new_exp=await refresh_token(token); database.update_account_token(int(account["id"]),token,new_exp)
    return ThreadsClient(token)

async def refresh_due(database:Database|None=None)->dict:
    database=database or get_db(); now=int(time.time()); refreshed=failed=0
    rows=database._all("SELECT * FROM threads_accounts WHERE connected=1")
    for row in rows:
        a=dict(row); exp=a.get("token_expires_at")
        if exp and int(exp)-now>config.TOKEN_REFRESH_BEFORE: continue
        try:
            token=database.account_token(int(a["id"])); new_token,new_exp=await refresh_token(token); database.update_account_token(int(a["id"]),new_token,new_exp); refreshed+=1
        except Exception: failed+=1
    return {"refreshed":refreshed,"failed":failed}

async def refresh_loop(database:Database|None=None):
    database=database or get_db()
    while True:
        try: await refresh_due(database)
        finally: await asyncio.sleep(config.TOKEN_REFRESH_INTERVAL)
