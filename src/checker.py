import asyncio
import contextlib
import io
import logging
import shutil
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

from telethon import TelegramClient, functions
from telethon.errors import (
    AuthKeyDuplicatedError,
    AuthKeyUnregisteredError,
    PhoneNumberBannedError,
    SessionPasswordNeededError,
    SessionRevokedError,
    UserDeactivatedBanError,
    UserDeactivatedError,
)

from .discover import Account, Kind

log = logging.getLogger(__name__)


class Bucket(str, Enum):
    VALID = "valid"
    VALID_PREM = "valid_prem"
    VALID_GIFTS = "valid_gifts"
    INVALID = "invalid"
    ERROR = "error"


BUCKET_FOLDERS = {
    Bucket.VALID: "valid",
    Bucket.VALID_PREM: "valid_prem",
    Bucket.VALID_GIFTS: "valid_gifts",
    Bucket.INVALID: "invalid",
    Bucket.ERROR: "errors",
}


@dataclass
class Result:
    account: Account
    bucket: Bucket
    reason: str = ""
    user_id: Optional[int] = None
    username: Optional[str] = None
    phone: Optional[str] = None
    first_name: Optional[str] = None
    premium: Optional[bool] = None
    stars: Optional[int] = None
    gifts_count: Optional[int] = None
    gifts: list = field(default_factory=list)
    dialogs: Optional[int] = None
    admin_in: Optional[int] = None
    has_2fa: Optional[bool] = None
    dc_id: Optional[int] = None
    extra: dict = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return self.bucket in (Bucket.VALID, Bucket.VALID_PREM, Bucket.VALID_GIFTS)


_OPENTELE_PATCHED = False


def _patch_opentele_for_desktop5():
    global _OPENTELE_PATCHED
    if _OPENTELE_PATCHED:
        return

    from opentele.td.account import StorageAccount

    def patched_readMapWith(self, localKey, *args, **kwargs):
        self._StorageAccount__localKey = localKey
        try:
            self.mapData.read(localKey, *args, **kwargs)
        except Exception as e:
            log.debug("mapData.read skipped: %s", e)
        try:
            self.readMtpData()
        except Exception as e:
            log.warning("readMtpData failed: %s", e)
            return False
        return True

    StorageAccount.readMapWith = patched_readMapWith
    _OPENTELE_PATCHED = True


async def _tdata_to_session(account, workdir):
    _patch_opentele_for_desktop5()

    from opentele.api import UseCurrentSession
    from opentele.td import TDesktop

    log.info("[%s] opening tdata: %s", account.name, account.path)

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        tdesk = TDesktop(str(account.path))
        if not tdesk.isLoaded():
            raise RuntimeError("tdata_not_loaded")
        session_path = workdir / f"{account.name}.session"
        client = await tdesk.ToTelethon(
            session=str(session_path),
            flag=UseCurrentSession,
        )
        try:
            await client.disconnect()
        except Exception:
            pass
    return session_path


async def _open_client(session_path, proxy, api_id, api_hash):
    kwargs = {}
    if proxy:
        kwargs["proxy"] = proxy.telethon_tuple()
    client = TelegramClient(
        str(session_path.with_suffix("")),
        api_id=api_id,
        api_hash=api_hash,
        device_model="Desktop",
        system_version="Windows 10",
        app_version="4.16.8",
        lang_code="en",
        **kwargs,
    )
    await client.connect()
    return client


async def _collect_details(client):
    out = {}

    me = await client.get_me()
    out["user_id"] = me.id
    out["username"] = me.username
    out["phone"] = me.phone
    out["first_name"] = me.first_name
    out["premium"] = bool(getattr(me, "premium", False))
    out["dc_id"] = client.session.dc_id

    stars = None
    try:
        from telethon.tl.functions.payments import GetStarsStatusRequest
        from telethon.tl.types import InputPeerSelf
        st = await client(GetStarsStatusRequest(peer=InputPeerSelf()))
        balance = getattr(st, "balance", None)
        stars = getattr(balance, "amount", balance)
    except Exception as e:
        log.debug("stars fail: %s", e)
    out["stars"] = stars if isinstance(stars, int) else None

    gifts_count = None
    gifts_list = []
    try:
        from telethon.tl.functions.payments import GetSavedStarGiftsRequest
        from telethon.tl.types import InputPeerSelf
        res = await client(GetSavedStarGiftsRequest(peer=InputPeerSelf(), offset="", limit=100))
        gifts_count = getattr(res, "count", None)
        raw_gifts = getattr(res, "gifts", []) or []
        if gifts_count is None:
            gifts_count = len(raw_gifts)

        for g in raw_gifts:
            gift = getattr(g, "gift", None) or g
            item = {
                "id": getattr(gift, "id", None),
                "stars": getattr(gift, "stars", None),
                "convert_stars": getattr(gift, "convert_stars", None),
                "limited": bool(getattr(gift, "limited", False)),
                "title": getattr(gift, "title", None),
                "slug": getattr(gift, "slug", None),
                "num": getattr(gift, "num", None),
                "unique": gift.__class__.__name__ == "StarGiftUnique",
                "hidden": bool(getattr(g, "name_hidden", False)),
                "pinned": bool(getattr(g, "pinned_to_top", False)),
                "converted": bool(getattr(g, "converted", False)),
                "refunded": bool(getattr(g, "refunded", False)),
            }
            sticker = getattr(gift, "sticker", None)
            if sticker is not None:
                for attr in getattr(sticker, "attributes", []) or []:
                    alt = getattr(attr, "alt", None)
                    if alt:
                        item["emoji"] = alt
                        break
            gifts_list.append({k: v for k, v in item.items() if v not in (None, False, "")})
    except Exception as e:
        log.debug("gifts fail: %s", e)
    out["gifts_count"] = gifts_count
    out["gifts"] = gifts_list

    try:
        dialogs = await client.get_dialogs(limit=None)
        out["dialogs"] = len(dialogs)
        admin_cnt = 0
        for d in dialogs:
            ent = d.entity
            if getattr(ent, "creator", False):
                admin_cnt += 1
            elif getattr(ent, "admin_rights", None):
                admin_cnt += 1
        out["admin_in"] = admin_cnt
    except Exception as e:
        log.debug("dialogs fail: %s", e)

    try:
        pwd = await client(functions.account.GetPasswordRequest())
        out["has_2fa"] = bool(getattr(pwd, "has_password", False) or getattr(pwd, "current_algo", None))
    except Exception as e:
        log.debug("2fa fail: %s", e)

    return out


def _pick_bucket(details):
    if details.get("gifts_count"):
        return Bucket.VALID_GIFTS
    if details.get("premium"):
        return Bucket.VALID_PREM
    return Bucket.VALID


async def check_one(account, proxy_pool, api_id, api_hash, workdir):
    proxy = proxy_pool.next()
    session_path = None
    client = None

    try:
        if account.kind == Kind.TDATA:
            try:
                session_path = await _tdata_to_session(account, workdir)
            except BaseException as e:
                if isinstance(e, (KeyboardInterrupt, SystemExit)):
                    raise
                msg = str(e).splitlines()[0] if str(e) else ""
                reason = f"tdata_convert:{type(e).__name__}"
                if msg:
                    reason += f" | {msg[:200]}"
                return Result(account=account, bucket=Bucket.INVALID, reason=reason)
        else:
            session_path = account.path

        try:
            client = await _open_client(session_path, proxy, api_id, api_hash)
        except Exception as e:
            return Result(account=account, bucket=Bucket.ERROR, reason=f"connect:{type(e).__name__}")

        try:
            if not await client.is_user_authorized():
                return Result(account=account, bucket=Bucket.INVALID, reason="not_authorized")
        except (AuthKeyUnregisteredError, SessionRevokedError, AuthKeyDuplicatedError) as e:
            return Result(account=account, bucket=Bucket.INVALID, reason=type(e).__name__)
        except (UserDeactivatedBanError, UserDeactivatedError, PhoneNumberBannedError) as e:
            return Result(account=account, bucket=Bucket.INVALID, reason=f"banned:{type(e).__name__}")
        except SessionPasswordNeededError:
            pass
        except Exception as e:
            return Result(account=account, bucket=Bucket.ERROR, reason=f"auth_check:{type(e).__name__}")

        try:
            details = await _collect_details(client)
        except Exception as e:
            return Result(account=account, bucket=Bucket.ERROR, reason=f"details:{type(e).__name__}")

        bucket = _pick_bucket(details)
        return Result(
            account=account,
            bucket=bucket,
            reason="ok",
            user_id=details.get("user_id"),
            username=details.get("username"),
            phone=details.get("phone"),
            first_name=details.get("first_name"),
            premium=details.get("premium"),
            stars=details.get("stars"),
            gifts_count=details.get("gifts_count"),
            gifts=details.get("gifts") or [],
            dialogs=details.get("dialogs"),
            admin_in=details.get("admin_in"),
            has_2fa=details.get("has_2fa"),
            dc_id=details.get("dc_id"),
        )
    finally:
        if client is not None:
            try:
                await client.disconnect()
            except Exception:
                pass


async def run_batch(accounts, proxy_pool, api_id, api_hash, threads, on_done):
    sem = asyncio.Semaphore(threads)
    results = []
    workdir = Path(tempfile.mkdtemp(prefix="tg_sessions_"))

    async def worker(a):
        async with sem:
            try:
                r = await check_one(a, proxy_pool, api_id, api_hash, workdir)
            except BaseException as e:
                if isinstance(e, (KeyboardInterrupt, SystemExit)):
                    raise
                r = Result(account=a, bucket=Bucket.ERROR, reason=f"exc:{type(e).__name__}")
            results.append(r)
            on_done(r)

    try:
        await asyncio.gather(*(worker(a) for a in accounts))
    finally:
        try:
            shutil.rmtree(workdir, ignore_errors=True)
        except Exception:
            pass
    return results
