"""Browser UI, Threads OAuth login, dashboard, and trusted internal API."""
from __future__ import annotations
import html,hmac
from typing import Optional
from starlette.requests import Request
from starlette.responses import HTMLResponse,JSONResponse,RedirectResponse,Response
from . import config,security
from .db import Database,get_db
from .oauth import ThreadsOAuthProvider
from .threads import ThreadsClient,ThreadsError,authorization_url,exchange_code
from .token_manager import client_for_account
COOKIE="thmcp_session"
def e(v):return html.escape(str(v if v is not None else ""),quote=True)
_CSS="body{margin:0;background:#0b0d12;color:#f5f5f5;font:15px/1.6 -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif}main{max-width:820px;margin:5vh auto;padding:16px}.card{background:#151821;border:1px solid #2a2f3a;border-radius:18px;padding:28px}p{color:#a9b0bc}.btn,button{display:inline-block;padding:11px 17px;border:0;border-radius:11px;background:#fff;color:#111;text-decoration:none;font-weight:700;cursor:pointer}.sec{background:transparent!important;color:#fff!important;border:1px solid #39404c!important}code{display:block;background:#0b0d12;border:1px solid #2a2f3a;border-radius:9px;padding:9px;word-break:break-all}table{width:100%;border-collapse:collapse}td,th{padding:9px;border-bottom:1px solid #2a2f3a;text-align:left}.ok{padding:10px;border:1px solid #34d399;border-radius:10px}.err{padding:10px;border:1px solid #fb7185;border-radius:10px;color:#fb7185}"
def page(title,body):return HTMLResponse(f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{e(title)} · {e(config.APP_NAME)}</title><style>{_CSS}</style></head><body><main><div class='card'>{body}</div><p style='text-align:center'>Powered by Meta's official Threads API · MCP gateway by Nabux</p></main></body></html>",headers={"Cache-Control":"no-store","X-Frame-Options":"DENY"})
def set_cookie(resp:Response,owner_id:int):resp.set_cookie(COOKIE,security.sign_cookie(owner_id),max_age=config.COOKIE_TTL,httponly=True,secure=config.PUBLIC_BASE_URL.startswith("https://"),samesite="lax",path="/")
def owner_id(req):return security.verify_cookie(req.cookies.get(COOKIE))
def csrf(req):return security.csrf_token(req.cookies.get(COOKIE,""))
def csrf_ok(req,val):return security.check_csrf(req.cookies.get(COOKIE),val)
def _require_internal(req):
    expected=f"Bearer {config.INTERNAL_SERVICE_TOKEN}"; return bool(config.INTERNAL_SERVICE_TOKEN) and hmac.compare_digest(req.headers.get("authorization",""),expected)
def _public(a):return {"account_key":a.get("account_key"),"threads_user_id":a.get("threads_user_id"),"username":a.get("username"),"connected":bool(a.get("connected")),"default":bool(a.get("is_default")),"token_expires_at":a.get("token_expires_at")}

def register(mcp,provider:ThreadsOAuthProvider,database:Database|None=None):
    database=database or get_db()
    @mcp.custom_route("/",methods=["GET"])
    async def landing(req:Request):
        oid=owner_id(req); body=f"<h1>Threads MCP Gateway</h1><p>Threads accountهای خودت را با OAuth رسمی Meta وصل کن و از ChatGPT، Claude، Cursor و Nabux استفاده کن.</p><div class='ok'><b>Official API:</b> بدون password، cookie، scraper یا private API.</div><h2>MCP endpoint</h2><code>{e(config.PUBLIC_BASE_URL)}{e(config.MCP_PATH)}</code><p><a class='btn' href='/dashboard'>{'Dashboard' if oid else 'Connect Threads'}</a></p>"
        return page("Threads MCP",body)
    @mcp.custom_route("/connect",methods=["GET"])
    async def connect(req:Request):
        txn=req.query_params.get("txn") or None; oid=owner_id(req)
        if txn and oid and provider.get_transaction(txn) and database.accounts_for_owner(oid):
            try:return RedirectResponse(provider.complete_transaction(txn,oid),302)
            except ValueError:pass
        state=security.new_token(24); database.save_meta_state(state,owner_id=oid,mcp_txn=txn,return_to="/dashboard")
        return RedirectResponse(authorization_url(state),302)
    @mcp.custom_route("/threads/add",methods=["GET"])
    async def add(req:Request):
        oid=owner_id(req)
        if not oid:return RedirectResponse("/connect",302)
        state=security.new_token(24); database.save_meta_state(state,owner_id=oid,mcp_txn=None,return_to="/dashboard"); return RedirectResponse(authorization_url(state),302)
    @mcp.custom_route("/threads/callback",methods=["GET"])
    async def callback(req:Request):
        if req.query_params.get("error"):return page("Threads error",f"<h1>اتصال لغو شد</h1><div class='err'>{e(req.query_params.get('error_description') or req.query_params.get('error'))}</div>")
        st=database.pop_meta_state(req.query_params.get("state") or ""); code=req.query_params.get("code") or ""
        if not st or not code:return page("Expired","<h1>لینک نامعتبر یا منقضی است</h1><a class='btn' href='/connect'>Connect again</a>")
        try:
            token,exp=await exchange_code(code); profile=await ThreadsClient(token).profile(); uid=str(profile["id"]); existing=database.account_by_threads_id(uid)
            oid=int(st.get("owner_id") or (existing["owner_id"] if existing else 0) or database.create_owner())
            database.upsert_account(owner_id=oid,threads_user_id=uid,username=profile.get("username"),access_token=token,expires_at=exp); database.touch_owner(oid)
        except (ThreadsError,ValueError) as exc:return page("Threads error",f"<h1>اتصال انجام نشد</h1><div class='err'>{e(exc)}</div>")
        if st.get("mcp_txn"):
            try:target=provider.complete_transaction(st["mcp_txn"],oid); resp=RedirectResponse(target,302); set_cookie(resp,oid); return resp
            except ValueError as exc:return page("Expired",f"<div class='err'>{e(exc)}</div>")
        resp=RedirectResponse(st.get("return_to") or "/dashboard",303); set_cookie(resp,oid); return resp
    @mcp.custom_route("/dashboard",methods=["GET"])
    async def dashboard(req:Request):
        oid=owner_id(req)
        if not oid or not database.get_owner(oid):return RedirectResponse("/connect",302)
        rows="".join(f"<tr><td>@{e(a.get('username') or a['threads_user_id'])}</td><td><code>{e(a['account_key'])}</code></td><td>{'default' if a.get('is_default') else ''}</td></tr>" for a in database.accounts_for_owner(oid) if a.get("connected"))
        body=f"<h1>Threads MCP Dashboard</h1><p>Threads tokenها رمزنگاری‌شده روی سرور می‌مانند.</p><table><tr><th>Account</th><th>Account Key</th><th></th></tr>{rows}</table><p><a class='btn' href='/threads/add'>+ Connect another Threads account</a></p><h2>MCP</h2><code>{e(config.PUBLIC_BASE_URL)}{e(config.MCP_PATH)}</code><form method='post' action='/dashboard/token'><input type='hidden' name='csrf' value='{e(csrf(req))}'><button class='sec'>Generate personal MCP token</button></form>"
        return page("Dashboard",body)
    @mcp.custom_route("/dashboard/token",methods=["POST"])
    async def token(req:Request):
        oid=owner_id(req); form=await req.form()
        if not oid or not csrf_ok(req,form.get("csrf")):return RedirectResponse("/connect",302)
        t=provider.issue_personal_token(oid); return page("Token",f"<h1>Personal MCP token</h1><p>فقط همین یک‌بار نمایش داده می‌شود.</p><code>{e(t)}</code><h2>Endpoint</h2><code>{e(config.PUBLIC_BASE_URL)}{e(config.MCP_PATH)}</code>")
    @mcp.custom_route("/internal/v1/accounts/{account_key}",methods=["GET"])
    async def internal_account(req:Request):
        if not _require_internal(req):return JSONResponse({"detail":"unauthorized"},401)
        a=database.account_by_key(req.path_params["account_key"])
        if not a or not a.get("connected"):return JSONResponse({"detail":"account_not_found"},404)
        return JSONResponse({"ok":True,"account":_public(a)})
    @mcp.custom_route("/internal/v1/accounts/{account_key}/publish/text",methods=["POST"])
    async def internal_text(req:Request):
        if not _require_internal(req):return JSONResponse({"detail":"unauthorized"},401)
        a=database.account_by_key(req.path_params["account_key"])
        if not a:return JSONResponse({"detail":"account_not_found"},404)
        try:d=await req.json(); c=await client_for_account(database,a); r=await c.publish_text(str(d.get("text") or ""),d.get("reply_control")); return JSONResponse({"ok":True,**r})
        except ThreadsError as exc:return JSONResponse({"detail":str(exc)},400)
    @mcp.custom_route("/internal/v1/accounts/{account_key}/publish/image",methods=["POST"])
    async def internal_image(req:Request):
        if not _require_internal(req):return JSONResponse({"detail":"unauthorized"},401)
        a=database.account_by_key(req.path_params["account_key"])
        if not a:return JSONResponse({"detail":"account_not_found"},404)
        try:d=await req.json(); c=await client_for_account(database,a); r=await c.publish_image(str(d.get("image_url") or ""),str(d.get("text") or ""),d.get("alt_text"),d.get("reply_control")); return JSONResponse({"ok":True,**r})
        except ThreadsError as exc:return JSONResponse({"detail":str(exc)},400)
