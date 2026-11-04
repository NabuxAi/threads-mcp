import os,tempfile
os.environ.setdefault("APP_SECRET_KEY","test-secret-that-is-long-enough-for-fernet-123456")
os.environ.setdefault("PUBLIC_BASE_URL","http://localhost:8000")
os.environ.setdefault("TH_APP_ID","test-app")
os.environ.setdefault("TH_APP_SECRET","test-secret")
os.environ.setdefault("INTERNAL_SERVICE_TOKEN","internal-test-token")
from app.db import Database

def test_threads_tokens_encrypted_and_owner_scoped():
    with tempfile.TemporaryDirectory() as tmp:
        db=Database(f"{tmp}/t.db"); a=db.create_owner(); b=db.create_owner()
        x=db.upsert_account(owner_id=a,threads_user_id="100",username="alice",access_token="secret-platform-token",expires_at=9999999999)
        assert x["account_key"].startswith("th_")
        assert x["token_enc"]!="secret-platform-token"
        assert db.account_token(x["id"])=="secret-platform-token"
        try: db.upsert_account(owner_id=b,threads_user_id="100",username="alice",access_token="other",expires_at=None)
        except ValueError: pass
        else: raise AssertionError("cross-owner account move must be rejected")
        assert len(db.accounts_for_owner(a))==1 and len(db.accounts_for_owner(b))==0
        db.close()

def test_default_order_and_mcp_tokens_hashed():
    with tempfile.TemporaryDirectory() as tmp:
        db=Database(f"{tmp}/t.db"); o=db.create_owner()
        a=db.upsert_account(owner_id=o,threads_user_id="1",username="one",access_token="a",expires_at=None)
        b=db.upsert_account(owner_id=o,threads_user_id="2",username="two",access_token="b",expires_at=None)
        assert db.default_account(o)["id"]==a["id"]
        db.set_default_account(o,b["id"]); assert db.default_account(o)["id"]==b["id"]
        db.save_token("mcp-raw",kind="access",client_id="x",owner_id=o,scopes=["threads"],pair_id="p",expires_at=None)
        assert db.get_token("mcp-raw")["owner_id"]==o
        raw=db._one("SELECT token_hash FROM tokens LIMIT 1")["token_hash"]
        assert raw!="mcp-raw"
        db.close()
