"""Internal service contract used by Nabux Social Core."""
from __future__ import annotations
import hmac
from starlette.requests import Request
from starlette.responses import JSONResponse
from . import config
from .db import Database,get_db
from .threads import ThreadsError
from .token_manager import client_for_account

def _ok(req:Request)->bool:return bool(config.INTERNAL_SERVICE_TOKEN) and hmac.compare_digest(req.headers.get("authorization",""),f"Bearer {config.INTERNAL_SERVICE_TOKEN}")
def register(mcp,database:Database|None=None):
    database=database or get_db()
    @mcp.custom_route("/internal/v1/accounts/{account_key}/publish",methods=["POST"])
    async def publish(req:Request):
        if not _ok(req):return JSONResponse({"detail":"unauthorized"},401)
        a=database.account_by_key(req.path_params["account_key"])
        if not a or not a.get("connected"):return JSONResponse({"detail":"account_not_found"},404)
        try:body=await req.json()
        except Exception:return JSONResponse({"detail":"invalid_json"},400)
        kind=str(body.get("kind") or "text").lower();text=str(body.get("text") or "");media=body.get("media_url");extra=body.get("extra") or {};reply_control=extra.get("reply_control") if isinstance(extra,dict) else None
        try:
            client=await client_for_account(database,a)
            if kind=="text":result=await client.publish_text(text,reply_control)
            elif kind=="image":
                if not media:return JSONResponse({"detail":"media_url_required"},400)
                result=await client.publish_image(str(media),text,extra.get("alt_text") if isinstance(extra,dict) else None,reply_control)
            elif kind=="video":
                if not media:return JSONResponse({"detail":"media_url_required"},400)
                result=await client.publish_video(str(media),text,extra.get("alt_text") if isinstance(extra,dict) else None,reply_control)
            else:return JSONResponse({"detail":"unsupported_publish_kind","supported":["text","image","video"]},400)
        except ThreadsError as exc:return JSONResponse({"detail":str(exc)},502)
        remote=None
        if isinstance(result,dict):remote=result.get("id") or (result.get("data") or {}).get("id") if isinstance(result.get("data"),dict) else result.get("id")
        return JSONResponse({"ok":True,"provider":"threads","kind":kind,"remote_id":str(remote) if remote else None,"result":result})
