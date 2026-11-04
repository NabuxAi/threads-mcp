"""Official Meta Threads API client."""
from __future__ import annotations
import time
from urllib.parse import urlencode, urlparse
import httpx
from . import config

FIELDS="id,media_product_type,media_type,media_url,permalink,owner,username,text,timestamp,shortcode,thumbnail_url,children,is_quote_post,quoted_post,reposted_post,has_replies,alt_text,link_attachment_url"

class ThreadsError(RuntimeError): pass

def _https(url:str)->str:
    u=urlparse(url or "")
    if u.scheme!="https" or not u.netloc: raise ThreadsError("Media URL must be public HTTPS")
    return url

def authorization_url(state:str)->str:
    q={"client_id":config.TH_APP_ID,"redirect_uri":config.TH_REDIRECT_URI,"scope":",".join(config.TH_SCOPES),"response_type":"code","state":state}
    return config.TH_AUTH_URL+"?"+urlencode(q)

async def exchange_code(code:str)->tuple[str,int|None]:
    async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as c:
        r=await c.post(config.TH_TOKEN_URL,data={"client_id":config.TH_APP_ID,"client_secret":config.TH_APP_SECRET,"grant_type":"authorization_code","redirect_uri":config.TH_REDIRECT_URI,"code":code})
        if r.status_code>=400: raise ThreadsError(f"Threads token exchange failed: {r.text[:500]}")
        short=r.json().get("access_token")
        if not short: raise ThreadsError("Threads did not return an access token")
        lr=await c.get(f"{config.TH_GRAPH_BASE}/access_token",params={"grant_type":"th_exchange_token","client_secret":config.TH_APP_SECRET,"access_token":short})
        if lr.status_code>=400: return short, int(time.time())+3600
        data=lr.json(); token=data.get("access_token") or short; exp=data.get("expires_in")
        return token, int(time.time())+int(exp) if exp else None

async def refresh_token(token:str)->tuple[str,int|None]:
    async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as c:
        r=await c.get(f"{config.TH_GRAPH_BASE}/refresh_access_token",params={"grant_type":"th_refresh_token","access_token":token})
        if r.status_code>=400: raise ThreadsError(f"Threads token refresh failed: {r.text[:500]}")
        d=r.json() if r.content else {}; t=d.get("access_token") or token; exp=d.get("expires_in")
        return t, int(time.time())+int(exp) if exp else int(time.time())+60*24*3600

class ThreadsClient:
    def __init__(self,token:str): self.token=token
    async def _req(self,method,path,*,params=None):
        p=dict(params or {}); p["access_token"]=self.token
        async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as c:
            r=await c.request(method,f"{config.TH_GRAPH_BASE}/{path.lstrip('/')}",params=p)
        if r.status_code>=400: raise ThreadsError(f"Threads API {r.status_code}: {r.text[:800]}")
        return r.json() if r.content else {"success":True}
    async def profile(self):
        return await self._req("GET","me",params={"fields":"id,username,name,threads_profile_picture_url,threads_biography"})
    async def list_threads(self,limit=25):
        d=await self._req("GET","me/threads",params={"fields":FIELDS,"limit":max(1,min(limit,100))}); return d.get("data",[])
    async def create_container(self,*,media_type="TEXT",text="",image_url=None,video_url=None,reply_to_id=None,quote_post_id=None,reply_control=None,alt_text=None,auto_publish_text=False):
        p={"media_type":media_type.upper()}
        if text:p["text"]=text
        if image_url:p["image_url"]=_https(image_url)
        if video_url:p["video_url"]=_https(video_url)
        if reply_to_id:p["reply_to_id"]=reply_to_id
        if quote_post_id:p["quote_post_id"]=quote_post_id
        if reply_control:p["reply_control"]=reply_control
        if alt_text:p["alt_text"]=alt_text
        if auto_publish_text:p["auto_publish_text"]="true"
        return await self._req("POST","me/threads",params=p)
    async def publish(self,creation_id): return await self._req("POST","me/threads_publish",params={"creation_id":creation_id})
    async def publish_text(self,text,reply_control=None):
        c=await self.create_container(media_type="TEXT",text=text,reply_control=reply_control)
        return await self.publish(c["id"])
    async def publish_image(self,image_url,text="",alt_text=None,reply_control=None):
        c=await self.create_container(media_type="IMAGE",text=text,image_url=image_url,alt_text=alt_text,reply_control=reply_control); return await self.publish(c["id"])
    async def publish_video(self,video_url,text="",alt_text=None,reply_control=None):
        c=await self.create_container(media_type="VIDEO",text=text,video_url=video_url,alt_text=alt_text,reply_control=reply_control); return await self.publish(c["id"])
    async def replies(self,thread_id,limit=50):
        d=await self._req("GET",f"{thread_id}/replies",params={"fields":FIELDS,"limit":max(1,min(limit,100)),"reverse":"false"}); return d.get("data",[])
    async def reply(self,thread_id,text):
        c=await self.create_container(media_type="TEXT",text=text,reply_to_id=thread_id); return await self.publish(c["id"])
    async def hide_reply(self,reply_id,hide=True): return await self._req("POST",f"{reply_id}/manage_reply",params={"hide":str(bool(hide)).lower()})
    async def manage_pending_reply(self,reply_id,approve=True): return await self._req("POST",f"{reply_id}/manage_pending_reply",params={"approve":str(bool(approve)).lower()})
    async def mentions(self,limit=50):
        d=await self._req("GET","me/mentions",params={"fields":FIELDS,"limit":max(1,min(limit,100))}); return d.get("data",[])
    async def keyword_search(self,q,search_type="TOP",limit=25,search_mode="KEYWORD"):
        d=await self._req("GET","keyword_search",params={"q":q,"search_type":search_type.upper(),"search_mode":search_mode.upper(),"fields":FIELDS,"limit":max(1,min(limit,100))}); return d.get("data",[])
    async def account_insights(self,metrics="views,likes,replies,reposts,quotes,followers_count"):
        return await self._req("GET","me/threads_insights",params={"metric":metrics})
    async def post_insights(self,thread_id,metrics="views,likes,replies,reposts,quotes,shares"):
        return await self._req("GET",f"{thread_id}/insights",params={"metric":metrics})
