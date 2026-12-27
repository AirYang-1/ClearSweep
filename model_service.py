"""Opt-in Chat Completions client. No implicit requests, discovery, retries or redirects."""
from dataclasses import dataclass, field
import ipaddress
import json
from pathlib import Path
import re
import stat
from threading import Event, Timer
from time import monotonic
from urllib.parse import urlsplit

from config_history import _local_data, require_local
import desktop_account
from operations import settings_lock, write_atomic

ACTION="ask-https-model"
PURPOSE=b"ClearSweep.AssistantService.v1"
CONFIG_LIMIT=16*1024
REPLY_LIMIT=96*1024
MAX_TIME=45
BAD_ENDPOINT="请填写受信任的公网 HTTPS 服务地址，使用默认端口，不要包含账号、密钥或参数。"
BAD_MODEL="请输入服务提供的模型标识。"
BAD_KEY="请检查 API 密钥格式。不要在服务地址或模型名里填写密钥。"
PRIVATE="问题中可能包含个人路径、联系方式或密钥，请移除后再预览。"
UNREADABLE="无法读取已保存的服务。可仅本次使用，或核对当前账户和本机设置。"
UNSAVED="无法保存模型服务，请检查目录权限或占用。"
CONFLICT="已保存的服务发生变化，请重新载入并检查目标。"
EMPTY="请先设置外部服务。"
STALE="提交内容或目标服务已变化，请重新预览。"
REFUSED="仅允许公网 HTTPS 服务，未提交请求。"
UNAVAILABLE="无法连接指定服务，请检查网络、证书与服务地址。"
REDIRECT="已拒绝服务跳转。请核对目标地址。"
AUTH="服务拒绝了授权，请核对密钥和模型权限。"
RATE="服务暂时限流，请稍后手动重试。"
TIMEOUT="等待外部服务超时。未自动重试。"
INVALID="未取得有效的纯文本答复，请核对服务与模型。"
SENT="外部服务已回复"
QUESTION="请输入 1 到 600 个字的问题。"
ERRORS={BAD_ENDPOINT,BAD_MODEL,BAD_KEY,PRIVATE,UNREADABLE,UNSAVED,CONFLICT,EMPTY,STALE,REFUSED,
        UNAVAILABLE,REDIRECT,AUTH,RATE,TIMEOUT,INVALID,QUESTION}
_MODEL=re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}")
_KEY=re.compile(r"[A-Za-z0-9._~+/\-]{1,512}={0,2}")
_DOMAIN=re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_PRIVATE=re.compile(
    r"(?:[A-Za-z]:[\\/]|\\\\|(?:HKCU|HKLM|HKEY_[A-Z_]+)\\|%[A-Z0-9_]+%|(?:file|https?)://"
    r"|/(?:home|Users|mnt|var|etc|root|private)/|[\w.-]+@[\w.-]+\.[A-Za-z]+|\b(?:sk|ghp|github_pat)[-_][A-Za-z0-9_-]{6,}"
    r"|(?:api[_ -]?key|password|access[_ -]?token|secret|授权码|密码|密钥)\s*[:=：]|\bbearer\s+\S+)",re.I)
_CONTROL=re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")


def endpoint(value):
    """Accept a server root, /v1-style base or an exact chat/completions URL."""
    if (not isinstance(value,str) or not 1<=len(value)<=300 or not value.isascii()
            or not value.startswith("https://") or re.search(r"[^a-zA-Z0-9_.:/-]",value)):
        raise ValueError(BAD_ENDPOINT)
    url=urlsplit(value)
    host=url.hostname or ""
    labels=host.split(".")
    if (not 2<=len(labels)<=12 or len(host)>253 or not re.fullmatch("[a-z]{2,63}",labels[-1])
            or any(not _DOMAIN.fullmatch(t) or t.startswith("xn--") for t in labels)
            or labels[-1] in {"local","localhost","internal","intranet","lan","home","localdomain","onion","invalid"}
            or url.netloc.lower() not in (host,host+":443") or "//" in url.path):
        raise ValueError(BAD_ENDPOINT)
    path=url.path.removesuffix("/")
    if ((path and any(not re.fullmatch("[a-zA-Z0-9_-]{1,48}",part) for part in path.split("/")[1:]))
            or re.search(r"(?i)(?:^|[./])(?:sk-|ghp_|github_pat_)",value)):
        raise ValueError(BAD_ENDPOINT)
    if not path:
        path="/v1"
    if not path.endswith("/chat/completions"):
        path+="/chat/completions"
    result="https://"+host+path
    if len(result)>300:
        raise ValueError(BAD_ENDPOINT)
    return result


@dataclass(frozen=True,slots=True)
class Service:
    url:str
    model:str
    key:str=field(repr=False)


def service(url,model,key):
    dest=endpoint(url)
    if (not isinstance(model,str) or not _MODEL.fullmatch(model)
            or model.lower().startswith(("sk-","ghp_","github_pat_"))):
        raise ValueError(BAD_MODEL)
    if (not isinstance(key,str) or key and (not _KEY.fullmatch(key)
            or key in dest or key in model)):
        raise ValueError(BAD_KEY)
    return Service(dest,model,key)


def _read(path):
    require_local(path)
    try:
        info=path.lstat()
    except FileNotFoundError:
        return b""
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or not 0<info.st_size<=CONFIG_LIMIT
            or info.st_file_attributes&(0x400|0x1000|0x40000|0x400000)):
        raise ValueError(UNREADABLE)
    with path.open("rb") as f:
        blob=f.read(CONFIG_LIMIT+1)
    if len(blob)!=info.st_size:
        raise ValueError(UNREADABLE)
    return blob


@dataclass(repr=False,slots=True,frozen=True)
class Ticket:
    service:Service
    body:str
    summary:str
    sid:str
    path:Path|None
    revision:bytes
    closed:Event=field(default_factory=Event)

    def valid(self):
        if self.closed.is_set():
            raise ValueError(STALE)
        desktop_account.require_account(self.sid)
        if self.path and _read(self.path)!=self.revision:
            raise ValueError(CONFLICT)


class Profile:
    """One optional user-bound service. The stored key is never returned to QML."""
    def __init__(self,path):
        self.path=Path(path)
        self.reset()

    def reset(self):
        self.active=None
        self.persisted=False
        self.revision=None

    def public(self,problem=""):
        v=self.active
        return dict(ready=bool(v),saved=self.persisted,stored=bool(self.revision),
                    writable=self.revision is not None,hasKey=bool(v and v.key),
                    endpoint=v.url if v else "",model=v.model if v else "",error=problem)

    def load(self,sid):
        self.reset()
        try:
            desktop_account.require_account(sid)
            self.revision=_read(self.path)
            if self.revision:
                raw=json.loads(_local_data(self.revision,True,purpose=PURPOSE).decode("utf-8"))
                if (not isinstance(raw,dict) or set(raw)!={"account","endpoint","model","key"}
                        or raw["account"]!=sid):
                    raise ValueError()
                self.active=service(raw["endpoint"],raw["model"],raw["key"])
                self.persisted=True
        except (OSError,ValueError,TypeError,RecursionError):
            return self.public(UNREADABLE)
        return self.public()

    def _write(self,sid,value):
        if self.revision is None:
            raise ValueError(UNREADABLE)
        try:
            desktop_account.require_account(sid)
            require_local(self.path)
            with settings_lock(self.path,CONFLICT):
                if _read(self.path)!=self.revision:
                    raise ValueError(CONFLICT)
                if value is None:
                    if self.revision:
                        desktop_account.require_account(sid)
                        self.path.unlink()
                    self.revision=b""
                else:
                    raw=json.dumps(dict(account=sid,endpoint=value.url,model=value.model,key=value.key),
                                   ensure_ascii=True,separators=(",",":")).encode("utf-8")
                    blob=_local_data(raw,purpose=PURPOSE)
                    if len(blob)>CONFIG_LIMIT:
                        raise ValueError(UNSAVED)
                    desktop_account.require_account(sid)
                    write_atomic(self.path,blob)
                    self.revision=blob
        except (OSError,ValueError) as error:
            raise ValueError(CONFLICT if str(error)==CONFLICT else UNSAVED) from None

    def configure(self,sid,url,model,key,save):
        desktop_account.require_account(sid)
        if type(save) is not bool:
            raise ValueError(UNSAVED)
        value=service(url.strip(),model.strip(),key.strip())
        if save:
            self._write(sid,value)
        self.active=value
        self.persisted=save
        return self.public()

    def forget(self,sid):
        self._write(sid,None)
        self.active=None
        self.persisted=False
        return self.public()

    def preview(self,sid,question,summary,instruction):
        v=self.active
        if not v:
            raise ValueError(EMPTY)
        question=question.strip()
        if not 1<=len(question)<=600:
            raise ValueError(QUESTION)
        if (_PRIVATE.search(question) or _CONTROL.search(question)
                or v.key and v.key in question):
            raise ValueError(PRIVATE)
        body=json.dumps(dict(model=v.model,stream=False,messages=[
            dict(role="system",content=instruction),dict(role="user",content=summary+"\n\n"+question)]),
            ensure_ascii=False,indent=2)
        if v.key and v.key in body:
            raise ValueError(PRIVATE)
        ticket=Ticket(v,body,summary,sid,self.path if self.persisted else None,self.revision or b"")
        ticket.valid()
        header="POST "+v.url+"\nContent-Type: application/json"
        if v.key:
            header+="\nAuthorization: Bearer ••••••••"
        return ticket,dict(external=True,endpoint=v.url,model=v.model,summary=summary,question=question,
                           instruction=instruction,hasKey=bool(v.key),preview=header+"\n\n"+body)


def _addresses(host):
    import socket
    entries=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM,proto=socket.IPPROTO_TCP)
    if not entries:
        raise ValueError(REFUSED)
    for family,_,_,_,address in entries:
        ip=ipaddress.ip_address(address[0])
        if (family not in (socket.AF_INET,socket.AF_INET6) or address[1]!=443 or not ip.is_global
                or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                or ip.version==6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip.scope_id
                                      or ip.is_site_local or address[3])):
            raise ValueError(REFUSED)
    return entries


def _remaining(deadline):
    remaining=deadline-monotonic()
    if remaining<=0:
        raise TimeoutError()
    return remaining


def _connect(host,deadline):
    """Use only the verified DNS answer for the socket. TLS still checks the original hostname."""
    import socket
    addresses=_addresses(host)
    for family,kind,protocol,_,address in addresses[:4]:
        raw=socket.socket(family,kind,protocol)
        try:
            raw.settimeout(min(6,_remaining(deadline)))
            raw.connect(address)
            if ipaddress.ip_address(raw.getpeername()[0])!=ipaddress.ip_address(address[0]):
                raise ValueError(REFUSED)
            return raw
        except OSError:
            raw.close()
        except Exception:
            raw.close()
            raise
    raise OSError(UNAVAILABLE)


def _Connection(host,deadline):
    """Load the TLS client only when a confirmed request reaches its worker."""
    import http.client
    import ssl

    class VerifiedConnection(http.client.HTTPSConnection):
        def connect(self):
            raw=_connect(self.host,deadline)
            try:
                raw.settimeout(min(10,_remaining(deadline)))
                self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
            except Exception:
                raw.close()
                raise

    # Do not honor SSLKEYLOGFILE for requests that may include credentials.
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    context.set_alpn_protocols(["http/1.1"])
    return VerifiedConnection(host,443,timeout=12,context=context)


def _answer(response,secret):
    code=response.status
    if 300<=code<400:
        raise ValueError(REDIRECT)
    if code in (401,403):
        raise ValueError(AUTH)
    if code==429:
        raise ValueError(RATE)
    if code!=200:
        raise ValueError(INVALID)
    size=response.getheader("Content-Length")
    content_type=(response.getheader("Content-Type") or "").split(";")[0].strip().lower()
    if (content_type!="application/json" or response.getheader("Content-Encoding") not in (None,"identity")
            or size is not None and (not re.fullmatch(r"[0-9]{1,8}",size)
                                     or int(size)>REPLY_LIMIT or response.getheader("Transfer-Encoding"))):
        raise ValueError(INVALID)
    raw=response.read(REPLY_LIMIT+1)
    if len(raw)>REPLY_LIMIT or size is not None and len(raw)!=int(size):
        raise ValueError(INVALID)
    data=json.loads(raw.decode("utf-8"))
    choices=data.get("choices") if isinstance(data,dict) and "error" not in data else None
    if not isinstance(choices,list) or len(choices)!=1 or not isinstance(choices[0],dict):
        raise ValueError(INVALID)
    msg=choices[0].get("message")
    if (choices[0].get("finish_reason") not in (None,"stop") or not isinstance(msg,dict)
            or msg.get("role")!="assistant" or msg.get("tool_calls") or msg.get("function_call")):
        raise ValueError(INVALID)
    text=msg.get("content")
    if (not isinstance(text,str) or not text.strip() or len(text)>12000 or _CONTROL.search(text)
            or secret and secret in text):
        raise ValueError(INVALID)
    return text.strip()


def ask(ticket):
    """The only network entry. Called once, after the visible preview is consumed."""
    import http.client
    import socket
    connection=timer=None
    deadline=monotonic()+MAX_TIME
    try:
        ticket.valid()
        url=urlsplit(ticket.service.url)
        connection=_Connection(url.hostname,deadline)
        connection.connect()
        stream=connection.sock
        def expire():
            try:
                stream.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer=Timer(_remaining(deadline),expire)
        timer.daemon=True
        timer.start()
        headers={"Content-Type":"application/json","Accept":"application/json","Connection":"close"}
        secret=ticket.service.key
        if secret:
            headers["Authorization"]="Bearer "+secret
        ticket.valid()
        stream.settimeout(_remaining(deadline))
        connection.request("POST",url.path,body=ticket.body.encode("utf-8"),headers=headers)
        with connection.getresponse() as response:
            text=_answer(response,secret)
        ticket.valid()
        return text
    except TimeoutError:
        reason=TIMEOUT
    except (OSError,http.client.HTTPException):
        reason=TIMEOUT if monotonic()>=deadline else UNAVAILABLE
    except (ValueError,TypeError,RecursionError) as error:
        reason=TIMEOUT if monotonic()>=deadline else str(error) if str(error) in ERRORS else INVALID
    finally:
        ticket.closed.set()
        if timer:
            timer.cancel()
        if connection:
            connection.close()
    raise RuntimeError(reason)
