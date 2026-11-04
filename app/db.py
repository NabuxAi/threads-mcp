"""SQLite persistence for the multi-user Threads MCP gateway."""
from __future__ import annotations
import json, sqlite3, threading, time
from contextlib import contextmanager
from typing import Iterator, Optional
from . import config, security

_SCHEMA = """
CREATE TABLE IF NOT EXISTS owners(id INTEGER PRIMARY KEY AUTOINCREMENT, created_at INTEGER NOT NULL, last_seen_at INTEGER);
CREATE TABLE IF NOT EXISTS threads_accounts(
 id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER NOT NULL, account_key TEXT UNIQUE NOT NULL,
 threads_user_id TEXT UNIQUE NOT NULL, username TEXT, token_enc TEXT NOT NULL, token_expires_at INTEGER,
 is_default INTEGER NOT NULL DEFAULT 0, connected INTEGER NOT NULL DEFAULT 1,
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
 FOREIGN KEY(owner_id) REFERENCES owners(id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS threads_accounts_owner ON threads_accounts(owner_id,id);
CREATE TABLE IF NOT EXISTS oauth_clients(client_id TEXT PRIMARY KEY,data_json TEXT NOT NULL,created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS auth_codes(code TEXT PRIMARY KEY,client_id TEXT NOT NULL,owner_id INTEGER NOT NULL,data_json TEXT NOT NULL,expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tokens(token_hash TEXT PRIMARY KEY,kind TEXT NOT NULL,client_id TEXT NOT NULL,owner_id INTEGER NOT NULL,scopes TEXT NOT NULL,pair_id TEXT NOT NULL,label TEXT,expires_at INTEGER,revoked INTEGER NOT NULL DEFAULT 0,created_at INTEGER NOT NULL,last_used_at INTEGER);
CREATE INDEX IF NOT EXISTS tokens_owner ON tokens(owner_id);
CREATE INDEX IF NOT EXISTS tokens_pair ON tokens(pair_id);
CREATE TABLE IF NOT EXISTS meta_states(state TEXT PRIMARY KEY,owner_id INTEGER,mcp_txn TEXT,return_to TEXT,pkce_verifier TEXT,expires_at INTEGER NOT NULL);
"""

class Database:
    def __init__(self, path: Optional[str]=None):
        self.path=str(path or config.DB_PATH); self._lock=threading.RLock()
        self._conn=sqlite3.connect(self.path,check_same_thread=False,isolation_level=None)
        self._conn.row_factory=sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL"); self._conn.execute("PRAGMA foreign_keys=ON")
        with self._lock: self._conn.executescript(_SCHEMA)
    @contextmanager
    def _tx(self)->Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN")
            try: yield self._conn; self._conn.execute("COMMIT")
            except Exception: self._conn.execute("ROLLBACK"); raise
    def _one(self,sql,args=()):
        with self._lock: return self._conn.execute(sql,args).fetchone()
    def _all(self,sql,args=()):
        with self._lock: return self._conn.execute(sql,args).fetchall()
    def close(self): self._conn.close()
    def create_owner(self):
        now=int(time.time())
        with self._tx() as c: return int(c.execute("INSERT INTO owners(created_at,last_seen_at) VALUES(?,?)",(now,now)).lastrowid)
    def get_owner(self,owner_id):
        r=self._one("SELECT * FROM owners WHERE id=?",(owner_id,)); return dict(r) if r else None
    def touch_owner(self,owner_id):
        with self._tx() as c: c.execute("UPDATE owners SET last_seen_at=? WHERE id=?",(int(time.time()),owner_id))
    def account_by_threads_id(self,user_id):
        r=self._one("SELECT * FROM threads_accounts WHERE threads_user_id=?",(str(user_id),)); return dict(r) if r else None
    def account_by_key(self,key):
        r=self._one("SELECT * FROM threads_accounts WHERE account_key=?",(key,)); return dict(r) if r else None
    def account_by_id(self,account_id):
        r=self._one("SELECT * FROM threads_accounts WHERE id=?",(account_id,)); return dict(r) if r else None
    def accounts_for_owner(self,owner_id):
        return [dict(r) for r in self._all("SELECT * FROM threads_accounts WHERE owner_id=? ORDER BY is_default DESC,id ASC",(owner_id,))]
    def default_account(self,owner_id):
        r=self._one("SELECT * FROM threads_accounts WHERE owner_id=? AND connected=1 ORDER BY is_default DESC,id ASC LIMIT 1",(owner_id,)); return dict(r) if r else None
    def upsert_account(self,*,owner_id,threads_user_id,username,access_token,expires_at):
        now=int(time.time()); enc=security.encrypt(access_token)
        with self._tx() as c:
            row=c.execute("SELECT * FROM threads_accounts WHERE threads_user_id=?",(str(threads_user_id),)).fetchone()
            if row:
                if int(row["owner_id"])!=int(owner_id): raise ValueError("This Threads account is already connected to another user")
                c.execute("UPDATE threads_accounts SET username=?,token_enc=?,token_expires_at=?,connected=1,updated_at=? WHERE id=?",(username,enc,expires_at,now,row["id"])); aid=int(row["id"])
            else:
                count=c.execute("SELECT COUNT(*) FROM threads_accounts WHERE owner_id=?",(owner_id,)).fetchone()[0]
                key="th_"+security.new_token(18)
                aid=int(c.execute("INSERT INTO threads_accounts(owner_id,account_key,threads_user_id,username,token_enc,token_expires_at,is_default,connected,created_at,updated_at) VALUES(?,?,?,?,?,?,?,1,?,?)",(owner_id,key,str(threads_user_id),username,enc,expires_at,1 if count==0 else 0,now,now)).lastrowid)
        return self.account_by_id(aid) or {}
    def account_token(self,account_id):
        a=self.account_by_id(account_id)
        if not a or not a.get("connected"): raise KeyError("Threads account is not connected")
        return security.decrypt(a["token_enc"])
    def update_account_token(self,account_id,token,expires_at):
        with self._tx() as c: c.execute("UPDATE threads_accounts SET token_enc=?,token_expires_at=?,updated_at=? WHERE id=?",(security.encrypt(token),expires_at,int(time.time()),account_id))
    def set_default_account(self,owner_id,account_id):
        with self._tx() as c:
            row=c.execute("SELECT id FROM threads_accounts WHERE id=? AND owner_id=? AND connected=1",(account_id,owner_id)).fetchone()
            if not row:return False
            c.execute("UPDATE threads_accounts SET is_default=0 WHERE owner_id=?",(owner_id,)); c.execute("UPDATE threads_accounts SET is_default=1 WHERE id=?",(account_id,)); return True
    def save_meta_state(self,state,*,owner_id,mcp_txn,return_to,pkce_verifier=None):
        with self._tx() as c:
            c.execute("DELETE FROM meta_states WHERE expires_at<?",(int(time.time()),))
            c.execute("INSERT INTO meta_states(state,owner_id,mcp_txn,return_to,pkce_verifier,expires_at) VALUES(?,?,?,?,?,?)",(state,owner_id,mcp_txn,return_to,pkce_verifier,int(time.time())+config.META_STATE_TTL))
    def pop_meta_state(self,state):
        with self._tx() as c:
            r=c.execute("SELECT * FROM meta_states WHERE state=?",(state,)).fetchone()
            if not r:return None
            c.execute("DELETE FROM meta_states WHERE state=?",(state,))
        d=dict(r); return None if d["expires_at"]<time.time() else d
    def save_client(self,client_id,data):
        with self._tx() as c:c.execute("INSERT OR REPLACE INTO oauth_clients(client_id,data_json,created_at) VALUES(?,?,?)",(client_id,json.dumps(data),int(time.time())))
    def get_client(self,client_id):
        r=self._one("SELECT data_json FROM oauth_clients WHERE client_id=?",(client_id,)); return json.loads(r["data_json"]) if r else None
    def save_auth_code(self,code,client_id,owner_id,data,expires_at):
        with self._tx() as c:c.execute("INSERT INTO auth_codes(code,client_id,owner_id,data_json,expires_at) VALUES(?,?,?,?,?)",(code,client_id,owner_id,json.dumps(data),expires_at))
    def peek_auth_code(self,code):
        r=self._one("SELECT * FROM auth_codes WHERE code=?",(code,));
        if not r:return None
        d=json.loads(r["data_json"]); d.update({"code":r["code"],"client_id":r["client_id"],"owner_id":r["owner_id"],"expires_at":r["expires_at"]}); return d
    def pop_auth_code(self,code):
        with self._tx() as c:
            r=c.execute("SELECT * FROM auth_codes WHERE code=?",(code,)).fetchone()
            if not r:return None
            c.execute("DELETE FROM auth_codes WHERE code=?",(code,))
        d=json.loads(r["data_json"]); d.update({"code":r["code"],"client_id":r["client_id"],"owner_id":r["owner_id"],"expires_at":r["expires_at"]}); return d
    def save_token(self,token,*,kind,client_id,owner_id,scopes,pair_id,expires_at,label=None):
        with self._tx() as c:c.execute("INSERT INTO tokens(token_hash,kind,client_id,owner_id,scopes,pair_id,label,expires_at,revoked,created_at) VALUES(?,?,?,?,?,?,?,?,0,?)",(security.hash_token(token),kind,client_id,owner_id," ".join(scopes),pair_id,label,expires_at,int(time.time())))
    def get_token(self,token,kind=None):
        r=self._one("SELECT * FROM tokens WHERE token_hash=?",(security.hash_token(token),));
        if not r:return None
        d=dict(r)
        if kind and d["kind"]!=kind:return None
        if d["revoked"] or (d["expires_at"] and d["expires_at"]<time.time()):return None
        d["scopes"]=d["scopes"].split() if d["scopes"] else []; return d
    def revoke_pair(self,pair_id):
        with self._tx() as c:c.execute("UPDATE tokens SET revoked=1 WHERE pair_id=?",(pair_id,))
    def purge_expired(self):
        with self._tx() as c:
            c.execute("DELETE FROM auth_codes WHERE expires_at<?",(time.time(),)); c.execute("DELETE FROM meta_states WHERE expires_at<?",(int(time.time()),)); c.execute("DELETE FROM tokens WHERE revoked=1 OR (expires_at IS NOT NULL AND expires_at<?)",(int(time.time())-604800,))

_db: Optional[Database]=None
def get_db():
    global _db
    if _db is None:_db=Database()
    return _db
def set_db(db):
    global _db; _db=db
