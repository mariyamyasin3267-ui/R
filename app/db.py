import os
import re
import json
import base64
import secrets
import string
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bcrypt
import jwt
import httpx
from dotenv import load_dotenv
from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from supabase import create_client, Client

load_dotenv()

# Environment Variables
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
JWT_SECRET = os.getenv("JWT_SECRET", "rushearn-super-secret-change-in-prod")
JWT_FALLBACK_SECRET = os.getenv("JWT_FALLBACK_SECRET", "")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()

# Supabase Client (Service Role Key দিয়ে RLS বাইপাস করে কাজ করবে)
supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

# Templates Directory
BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


# ========================
# ১. Flash Message (Top-Left Animated Toast)
# ========================
def set_flash(response: RedirectResponse, message: str, category: str = "success"):
    payload = base64.urlsafe_b64encode(
        json.dumps({"msg": message, "type": category}).encode("utf-8")
    ).decode("utf-8")
    response.set_cookie(key="rush_flash", value=payload, max_age=30, httponly=True, samesite="lax")
    return response


def redirect_with_flash(url: str, message: str, category: str = "success"):
    resp = RedirectResponse(url=url, status_code=303)
    return set_flash(resp, message, category)


# ========================
# ২. Site Settings & Template Render Helper
# ========================
def get_site_settings() -> dict:
    try:
        res = supabase.table("site_settings").select("*").eq("id", 1).limit(1).execute()
        if res.data:
            s = res.data[0]
            s.setdefault("global_notice", "")
            s.setdefault("payment_notice", "পেমেন্ট করার আগে নম্বরটি যাচাই করে Send Money করুন এবং সঠিক TrxID দিন।")
            s.setdefault("free_min_withdraw", 300.0)
            s.setdefault("free_withdraw_fee_percent", 2.0)
            s.setdefault("free_required_refers", 4)
            s.setdefault("gmail_rate", 15.0)
            s.setdefault("fb_rate", 20.0)
            return s
    except Exception:
        pass
    return {
        "global_notice": "",
        "payment_notice": "পেমেন্ট করার আগে নম্বরটি যাচাই করে Send Money করুন এবং সঠিক TrxID দিন।",
        "referred_user_bonus": 10.0,
        "referrer_bonus": 5.0,
        "withdraw_commission_percent": 10.0,
        "min_withdraw": 300.0,
        "free_min_withdraw": 300.0,
        "free_withdraw_fee_percent": 2.0,
        "free_required_refers": 4,
        "gmail_rate": 15.0,
        "fb_rate": 20.0,
        "telegram_channel": "https://t.me/rushearn_official",
        "telegram_support": "https://t.me/rushearn_support",
    }


def render(request: Request, template_name: str, context: dict = None):
    ctx = {
        "request": request,
        "flash": getattr(request.state, "flash", None),
        "settings": get_site_settings(),
        "current_path": request.url.path,
    }
    if context:
        ctx.update(context)
    return templates.TemplateResponse(request=request, name=template_name, context=ctx)


# ========================
# ৩. Security (Password, JWT Auth & Cross-Subdomain Cookie)
# ========================
def get_cookie_domain(request: Request) -> str | None:
    host = (request.headers.get("host") or "").split(":")[0].lower()
    if host == "rushearn.online" or host.endswith(".rushearn.online"):
        return ".rushearn.online"
    return None


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def create_jwt(data: dict, days: int = 30) -> str:
    payload = data.copy()
    payload["exp"] = datetime.now(timezone.utc) + timedelta(days=days)
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def decode_jwt(token: str) -> dict | None:
    secrets_to_try = [JWT_SECRET]
    if JWT_FALLBACK_SECRET:
        secrets_to_try.append(JWT_FALLBACK_SECRET)
    if "rushearn-super-secret-change-in-prod" not in secrets_to_try:
        secrets_to_try.append("rushearn-super-secret-change-in-prod")

    for sec in secrets_to_try:
        try:
            return jwt.decode(token, sec, algorithms=["HS256"])
        except Exception:
            continue
    return None


def get_current_user(request: Request) -> dict | None:
    token = request.cookies.get("rush_token")
    if not token:
        return None
    payload = decode_jwt(token)
    if not payload or "sub" not in payload:
        return None
    res = supabase.table("users").select("*").eq("id", payload["sub"]).limit(1).execute()
    if not res.data:
        return None
    user = res.data[0]
    if user.get("is_banned"):
        return None
    return user


# ========================
# ৪. Wallet & Helpers
# ========================
def generate_referral_code() -> str:
    chars = string.ascii_uppercase + string.digits
    return "RE" + "".join(secrets.choice(chars) for _ in range(6))


def extract_youtube_id(url: str) -> str:
    patterns = [
        r"(?:[?&]v=)([0-9A-Za-z_-]{11})",
        r"youtu\.be\/([0-9A-Za-z_-]{11})",
        r"shorts\/([0-9A-Za-z_-]{11})",
        r"embed\/([0-9A-Za-z_-]{11})",
        r"live\/([0-9A-Za-z_-]{11})",
    ]
    for pattern in patterns:
        match = re.search(pattern, url.strip())
        if match:
            return match.group(1)
    return url.strip()[:11]


def update_user_balance(
    user_id: str,
    amount: float,
    tx_type: str,
    description: str,
    ref_id: str = None,
    is_earned: bool = True,
):
    res = supabase.table("users").select("balance, total_earned").eq("id", user_id).limit(1).execute()
    if not res.data:
        return False
    u = res.data[0]
    new_balance = round(float(u["balance"]) + float(amount), 2)
    if new_balance < 0:
        return False

    update_data = {"balance": new_balance}
    if amount > 0 and is_earned:
        update_data["total_earned"] = round(float(u["total_earned"]) + float(amount), 2)

    supabase.table("users").update(update_data).eq("id", user_id).execute()
    supabase.table("transactions").insert({
        "user_id": user_id,
        "type": tx_type,
        "amount": round(float(amount), 2),
        "description": description,
        "reference_id": str(ref_id) if ref_id else None,
    }).execute()
    return True

async def upload_to_imgbb(image_bytes: bytes) -> dict:
    """
    সুপার ফাস্ট ImgBB আপলোডার:
    - টাইমআউট মাত্র ৩.৫ সেকেন্ড (Vercel-এ কোনো লোডিং ল্যাগ হবে না)।
    - সর্বোচ্চ ২টি অ্যাক্টিভ কী ট্রাই করবে।
    - স্লো বা ফেইল হলে সাথে সাথে সেফ ডামি সাবমিট রিটার্ন করবে।
    """
    if not image_bytes or len(image_bytes) == 0:
        return {"url": None, "is_dummy": True}

    try:
        keys_res = (
            supabase.table("imgbb_api_keys")
            .select("id, api_key, usage_count, fail_count")
            .eq("is_active", True)
            .order("usage_count", desc=False)
            .limit(2)
            .execute()
        )
        keys = keys_res.data or []
    except Exception:
        return {"url": None, "is_dummy": True}

    if not keys:
        return {"url": None, "is_dummy": True}

    b64_img = base64.b64encode(image_bytes).decode("utf-8")

    # ৩.৫ সেকেন্ড দ্রুত টাইমআউট
    async with httpx.AsyncClient(timeout=3.5) as client:
        for key_row in keys:
            try:
                resp = await client.post(
                    "https://api.imgbb.com/1/upload",
                    data={"key": key_row["api_key"], "image": b64_img},
                )
                data = resp.json()
                if resp.status_code == 200 and data.get("success"):
                    # সফল হলে ব্যাকগ্রাউন্ড কাউন্ট আপডেট
                    try:
                        supabase.table("imgbb_api_keys").update({
                            "usage_count": int(key_row.get("usage_count", 0)) + 1,
                            "last_used_at": datetime.now(timezone.utc).isoformat(),
                        }).eq("id", key_row["id"]).execute()
                    except Exception:
                        pass
                    return {"url": data["data"]["url"], "is_dummy": False}
                else:
                    raise Exception("ImgBB rejected")
            except Exception:
                try:
                    supabase.table("imgbb_api_keys").update({
                        "fail_count": int(key_row.get("fail_count", 0)) + 1,
                    }).eq("id", key_row["id"]).execute()
                except Exception:
                    pass
                continue

    # স্লো বা ফেইল হলে সাথে সাথে ডামি সাবমিট রিটার্ন (ইউজার ১ সেকেন্ডেই সাকসেস পাবে)
    return {"url": None, "is_dummy": True}
    
