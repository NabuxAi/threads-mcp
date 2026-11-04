"""MCP tools for connected Threads accounts."""
from __future__ import annotations
from typing import Optional
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.fastmcp import FastMCP
from .db import Database,get_db
from .threads import ThreadsError
from .token_manager import client_for_account

_db:Database|None=None
def db():return _db or get_db()
def _owner_id():
    t=get_access_token(); oid=int(getattr(t,"owner_id",0) or 0) if t else 0
    if not oid: raise ThreadsError("Not authenticated. Connect Threads first.")
    return oid
def _mine():return [a for a in db().accounts_for_owner(_owner_id()) if a.get("connected")]
def resolve_account(account:Optional[str]=None):
    mine=_mine()
    if not mine:raise ThreadsError("No Threads account is connected")
    if not account:return mine[0]
    key=str(account).strip().lstrip("@").lower()
    for i,a in enumerate(mine,1):
        if key in {str(i),str(a["id"]),str(a["threads_user_id"]),str(a.get("account_key") or "").lower(),str(a.get("username") or "").lower()}:return a
    raise ThreadsError(f"No connected Threads account matches {account!r}")
def _safe(a):return {"account_key":a.get("account_key"),"threads_user_id":a.get("threads_user_id"),"username":a.get("username"),"default":bool(a.get("is_default")),"connected":bool(a.get("connected")),"token_expires_at":a.get("token_expires_at")}
async def _client(a):return await client_for_account(db(),a)

def register(mcp:FastMCP,database:Database|None=None):
    global _db; _db=database or get_db()
    @mcp.tool()
    async def threads_accounts()->dict:
        """List this user's connected Threads accounts."""
        return {"ok":True,"accounts":[_safe(a) for a in _mine()]}
    @mcp.tool()
    async def threads_profile(account:str|None=None)->dict:
        a=resolve_account(account); return {"ok":True,"account":_safe(a),"profile":await (await _client(a)).profile()}
    @mcp.tool()
    async def threads_list_posts(account:str|None=None,limit:int=25)->dict:
        a=resolve_account(account); data=await (await _client(a)).list_threads(limit); return {"ok":True,"account":_safe(a),"count":len(data),"posts":data}
    @mcp.tool()
    async def threads_publish_text(text:str,account:str|None=None,reply_control:str|None=None)->dict:
        a=resolve_account(account); r=await (await _client(a)).publish_text(text,reply_control); return {"ok":True,"account":_safe(a),**r}
    @mcp.tool()
    async def threads_publish_image(image_url:str,text:str="",alt_text:str|None=None,account:str|None=None,reply_control:str|None=None)->dict:
        a=resolve_account(account); r=await (await _client(a)).publish_image(image_url,text,alt_text,reply_control); return {"ok":True,"account":_safe(a),**r}
    @mcp.tool()
    async def threads_publish_video(video_url:str,text:str="",alt_text:str|None=None,account:str|None=None,reply_control:str|None=None)->dict:
        a=resolve_account(account); r=await (await _client(a)).publish_video(video_url,text,alt_text,reply_control); return {"ok":True,"account":_safe(a),**r}
    @mcp.tool()
    async def threads_get_replies(thread_id:str,account:str|None=None,limit:int=50)->dict:
        a=resolve_account(account); rows=await (await _client(a)).replies(thread_id,limit); return {"ok":True,"account":_safe(a),"count":len(rows),"replies":rows}
    @mcp.tool()
    async def threads_reply(thread_id:str,text:str,account:str|None=None)->dict:
        a=resolve_account(account); r=await (await _client(a)).reply(thread_id,text); return {"ok":True,"account":_safe(a),**r}
    @mcp.tool()
    async def threads_hide_reply(reply_id:str,hide:bool=True,account:str|None=None)->dict:
        a=resolve_account(account); r=await (await _client(a)).hide_reply(reply_id,hide); return {"ok":True,"account":_safe(a),**r}
    @mcp.tool()
    async def threads_manage_pending_reply(reply_id:str,approve:bool=True,account:str|None=None)->dict:
        a=resolve_account(account); r=await (await _client(a)).manage_pending_reply(reply_id,approve); return {"ok":True,"account":_safe(a),**r}
    @mcp.tool()
    async def threads_mentions(account:str|None=None,limit:int=50)->dict:
        a=resolve_account(account); rows=await (await _client(a)).mentions(limit); return {"ok":True,"account":_safe(a),"count":len(rows),"mentions":rows}
    @mcp.tool()
    async def threads_keyword_search(query:str,account:str|None=None,search_type:str="TOP",search_mode:str="KEYWORD",limit:int=25)->dict:
        a=resolve_account(account); rows=await (await _client(a)).keyword_search(query,search_type,limit,search_mode); return {"ok":True,"account":_safe(a),"count":len(rows),"results":rows}
    @mcp.tool()
    async def threads_account_insights(account:str|None=None,metrics:str="views,likes,replies,reposts,quotes,followers_count")->dict:
        a=resolve_account(account); r=await (await _client(a)).account_insights(metrics); return {"ok":True,"account":_safe(a),"insights":r.get("data",r)}
    @mcp.tool()
    async def threads_post_insights(thread_id:str,account:str|None=None,metrics:str="views,likes,replies,reposts,quotes,shares")->dict:
        a=resolve_account(account); r=await (await _client(a)).post_insights(thread_id,metrics); return {"ok":True,"account":_safe(a),"insights":r.get("data",r)}
