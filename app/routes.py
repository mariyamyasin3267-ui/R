import hashlib
import time
import random
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Request, Form, File, UploadFile
from fastapi.responses import RedirectResponse, JSONResponse, Response
from app.db import (
    supabase,
    ADMIN_EMAIL,
    get_current_user,
    get_site_settings,
    get_cookie_domain,
    render,
    redirect_with_flash,
    set_flash,
    hash_password,
    verify_password,
    create_jwt,
    decode_jwt,
    generate_referral_code,
    update_user_balance,
    upload_to_imgbb,
)

router = APIRouter()


# ========================
# ১. Landing, Signup (/join), Login, Logout
# ========================
@router.get("/")
def landing_page(request: Request):
    user = get_current_user(request)
    if user:
        return RedirectResponse("/app", status_code=303)
    return render(request, "landing.html")


@router.get("/join")
def join_page(request: Request, ref: str = ""):
    if get_current_user(request):
        return RedirectResponse("/app", status_code=303)
    return render(request, "join.html", {"ref_code": ref})

@router.get("/join")
def join_page(request: Request, ref: str = ""):
    if get_current_user(request):
        return RedirectResponse("/app", status_code=303)
    return render(request, "join.html", {"ref_code": ref})


@router.post("/join")
def join_submit(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    referral_code: str = Form(""),
    device_fingerprint: str = Form(""),
    lock_token: str = Form(""),
):
    import random
    import secrets

    clean_email = email.strip().lower()
    clean_name = name.strip()
    clean_ref = referral_code.strip().upper()

    if not clean_name or not clean_email:
        return redirect_with_flash("/join", "দয়া করে সঠিক নাম ও ইমেইল দিন!", "error")
    if len(password.strip()) < 6:
        return redirect_with_flash("/join", "পাসওয়ার্ড কমপক্ষে ৬ অক্ষরের হতে হবে!", "error")

    # Vercel Proxy থেকে আসল Client IP নেওয়া
    forwarded = request.headers.get("x-forwarded-for", "")
    client_ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "")

    # ৪-লেয়ার Lock Token এবং Device Fingerprint পড়া
    lock_clean = lock_token.strip() or request.cookies.get("rush_lock_token") or ""
    device_clean = device_fingerprint.strip() or request.cookies.get("rush_device") or ""
    if len(device_clean) < 8:
        ua = request.headers.get("user-agent", "")
        lang = request.headers.get("accept-language", "")
        device_clean = hashlib.sha256(f"{ua}|{lang}|{client_ip}".encode()).hexdigest()[:32]

    # ১. Cookie OR 4-Layer Persistent Lock Check (Cookies ডিলিট করলেও ধরবে)
    if request.cookies.get("rush_registered") == "1" or lock_clean:
        return redirect_with_flash(
            "/join",
            "এই ডিভাইস থেকে ইতিমধ্যেই একটি অ্যাকাউন্ট খোলা হয়েছে!",
            "error",
        )

    # ২. Combined (Same Device Fingerprint + Same IP) Check
    # (একই মডেলের ২ জন ভিন্ন জায়গার মানুষের ফোন ক্লাশ করবে না, কিন্তু একই নেটওয়ার্কে Incognito/২য় ব্রাউজার ধরবে)
    if client_ip:
        try:
            same_ip_users = (
                supabase.table("users")
                .select("device_fingerprint")
                .eq("signup_ip", client_ip)
                .execute()
                .data or []
            )
            if any(u.get("device_fingerprint") == device_clean for u in same_ip_users):
                return redirect_with_flash(
                    "/join",
                    "একই ডিভাইসে একাধিক অ্যাকাউন্ট খোলা অনুমোদিত নয়!",
                    "error",
                )
        except Exception:
            pass

    # ৩. ইমেইল ডুপ্লিকেট চেক
    if supabase.table("users").select("id").eq("email", clean_email).limit(1).execute().data:
        return redirect_with_flash("/join", "এই ইমেইল দিয়ে আগেই অ্যাকাউন্ট খোলা হয়েছে!", "error")

    # ৪. রেফারেল কোড চেক (যদি দেওয়া হয়)
    referrer = None
    if clean_ref:
        ref_res = supabase.table("users").select("id, name").eq("referral_code", clean_ref).limit(1).execute()
        if not ref_res.data:
            return redirect_with_flash("/join", "রেফারেল কোডটি সঠিক নয়!", "error")
        referrer = ref_res.data[0]

    # ৫. ইউনিক ৮-অক্ষরের রেফারেল কোড এবং ৬-ডিজিট UID তৈরি
    my_ref_code = generate_referral_code()
    while supabase.table("users").select("id").eq("referral_code", my_ref_code).limit(1).execute().data:
        my_ref_code = generate_referral_code()

    my_uid = random.randint(100000, 999999)
    while supabase.table("users").select("id").eq("uid_number", my_uid).limit(1).execute().data:
        my_uid = random.randint(100000, 999999)

    settings = get_site_settings()
    referred_bonus = float(settings.get("referred_user_bonus", 10.0)) if referrer else 0.0
    referrer_bonus = float(settings.get("referrer_bonus", 5.0))
    role = "admin" if (ADMIN_EMAIL and clean_email == ADMIN_EMAIL) else "user"
    new_lock_token = secrets.token_hex(16)

    user_payload = {
        "name": clean_name,
        "email": clean_email,
        "password_hash": hash_password(password.strip()),
        "role": role,
        "device_fingerprint": device_clean,
        "signup_ip": client_ip or None,
        "lock_token": new_lock_token,
        "balance": referred_bonus,
        "total_earned": referred_bonus,
        "referral_code": my_ref_code,
        "uid_number": my_uid,
        "referred_by": referrer["id"] if referrer else None,
    }

    try:
        new_user_res = supabase.table("users").insert(user_payload).execute()
    except Exception:
        user_payload.pop("lock_token", None)
        try:
            new_user_res = supabase.table("users").insert(user_payload).execute()
        except Exception:
            return redirect_with_flash(
                "/join",
                "অ্যাকাউন্ট তৈরি করা যায়নি! একই ডিভাইসে আগে থেকেই অ্যাকাউন্ট থাকতে পারে।",
                "error",
            )

    if not new_user_res.data:
        return redirect_with_flash("/join", "সার্ভার ত্রুটি! দয়া করে আবার চেষ্টা করুন।", "error")

    new_user = new_user_res.data[0]

    # ৬. রেফারেল বোনাস ও কমিশন লগ (১০৳ নতুন ইউজার, ৫৳ যে রেফার করেছে)
    if referrer:
        supabase.table("referral_commissions").insert({
            "referrer_id": referrer["id"],
            "referred_user_id": new_user["id"],
            "commission_type": "signup_referred",
            "amount": referred_bonus,
        }).execute()
        supabase.table("transactions").insert({
            "user_id": new_user["id"],
            "type": "referral_bonus",
            "amount": referred_bonus,
            "description": "রেফারেল জয়েনিং বোনাস",
        }).execute()

        update_user_balance(
            referrer["id"],
            referrer_bonus,
            "referral_bonus",
            f"{clean_name} কে রেফার করার বোনাস",
            ref_id=new_user["id"],
        )
        supabase.table("referral_commissions").insert({
            "referrer_id": referrer["id"],
            "referred_user_id": new_user["id"],
            "commission_type": "signup_referrer",
            "amount": referrer_bonus,
        }).execute()

    # ৭. Auth কুকি + ৫ বছরের Persistent Lock Cookies (rushearn.online ও www.rushearn.online দুই জায়গায় কাজ করবে)
    cookie_dom = get_cookie_domain(request)
    token = create_jwt({"sub": new_user["id"]})

    resp = RedirectResponse("/app", status_code=303)
    resp.set_cookie("rush_token", token, max_age=60 * 60 * 24 * 30, httponly=True, samesite="lax", domain=cookie_dom)
    resp.set_cookie("rush_device", device_clean, max_age=60 * 60 * 24 * 365 * 5, samesite="lax", domain=cookie_dom)
    resp.set_cookie("rush_registered", "1", max_age=60 * 60 * 24 * 365 * 5, samesite="lax", domain=cookie_dom)
    resp.set_cookie("rush_lock_token", new_lock_token, max_age=60 * 60 * 24 * 365 * 5, samesite="lax", domain=cookie_dom)

    msg = f"স্বাগতম {clean_name}! রেফার বোনাস {referred_bonus}৳ যুক্ত হয়েছে।" if referrer else f"স্বাগতম {clean_name}! অ্যাকাউন্ট তৈরি সফল হয়েছে।"
    return set_flash(resp, msg, "success")
    @router.get("/login")
def login_page(request: Request):
    if get_current_user(request):
        return RedirectResponse("/app", status_code=303)
    return render(request, "login.html")


@router.post("/login")
def login_submit(request: Request, email: str = Form(...), password: str = Form(...)):
    clean_email = email.strip().lower()
    if not clean_email or not password:
        return redirect_with_flash("/login", "ইমেইল এবং পাসওয়ার্ড দিন!", "error")

    res = supabase.table("users").select("*").eq("email", clean_email).limit(1).execute()
    if not res.data:
        return redirect_with_flash("/login", "ইমেইল বা পাসওয়ার্ড ভুল হয়েছে!", "error")

    user = res.data[0]
    pw_hash = user.get("password_hash", "")

    # পাসওয়ার্ড ভেরিফাই (স্পেস সহ/ছাড়া উভয় ক্ষেত্রে সেফ চেক)
    if not (verify_password(password, pw_hash) or verify_password(password.strip(), pw_hash)):
        return redirect_with_flash("/login", "ইমেইল বা পাসওয়ার্ড ভুল হয়েছে!", "error")

    if user.get("is_banned"):
        return redirect_with_flash("/login", "আপনার অ্যাকাউন্টটি ব্যান করা হয়েছে!", "error")

    cookie_dom = get_cookie_domain(request)
    token = create_jwt({"sub": user["id"]})

    resp = RedirectResponse("/app", status_code=303)
    resp.set_cookie(
        "rush_token",
        token,
        max_age=60 * 60 * 24 * 30,
        httponly=True,
        samesite="lax",
        domain=cookie_dom,
    )

    # ডিভাইস লক টোকেনগুলোও কুকিতে রি-সিংক রাখা (যাতে লগইনের পরও ৪-লেয়ার লক সক্রিয় থাকে)
    resp.set_cookie("rush_registered", "1", max_age=60 * 60 * 24 * 365 * 5, samesite="lax", domain=cookie_dom)
    if user.get("device_fingerprint"):
        resp.set_cookie(
            "rush_device",
            user["device_fingerprint"],
            max_age=60 * 60 * 24 * 365 * 5,
            samesite="lax",
            domain=cookie_dom,
        )
    if user.get("lock_token"):
        resp.set_cookie(
            "rush_lock_token",
            user["lock_token"],
            max_age=60 * 60 * 24 * 365 * 5,
            samesite="lax",
            domain=cookie_dom,
        )

    return set_flash(resp, f"স্বাগতম {user['name']}!", "success")


@router.get("/logout")
def logout(request: Request):
    cookie_dom = get_cookie_domain(request)
    resp = RedirectResponse("/login", status_code=303)

    # ডোমেইন ও হোস্ট-অনলি উভয় কুকি থেকেই rush_token ক্লিয়ার করা (লক কুকিগুলো থাকবে)
    resp.delete_cookie("rush_token")
    if cookie_dom:
        resp.delete_cookie("rush_token", domain=cookie_dom)

    return set_flash(resp, "সফলভাবে লগআউট হয়েছেন।", "success")
    
# ========================
# ২. Dashboard (/app), Work (/work), History, Profile
# ========================
@router.get("/app")
def app_home(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    tx_res = supabase.table("transactions").select("*").eq("user_id", user["id"]).order("created_at", desc=True).limit(5).execute()
    ref_count = len(supabase.table("users").select("id").eq("referred_by", user["id"]).execute().data or [])
    active_tasks = len(supabase.table("tasks").select("id").eq("is_active", True).execute().data or [])

    return render(request, "home.html", {
        "user": user,
        "recent_tx": tx_res.data or [],
        "ref_count": ref_count,
        "active_tasks": active_tasks,
    })


@router.get("/work")
def work_hub(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    return render(request, "work.html", {"user": user})

@router.get("/history")
def history_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    txs = (
        supabase.table("transactions")
        .select("*")
        .eq("user_id", user["id"])
        .order("created_at", desc=True)
        .limit(100)
        .execute()
        .data or []
    )
    withdrawals = (
        supabase.table("withdrawals")
        .select("*")
        .eq("user_id", user["id"])
        .order("created_at", desc=True)
        .limit(50)
        .execute()
        .data or []
    )
    task_subs = (
        supabase.table("task_submissions")
        .select("*, tasks(title, category)")
        .eq("user_id", user["id"])
        .order("created_at", desc=True)
        .limit(30)
        .execute()
        .data or []
    )

    return render(request, "history.html", {
        "user": user,
        "transactions": txs,
        "withdrawals": withdrawals,
        "task_submissions": task_subs,
    })

@router.get("/profile")
def profile_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    referrals = (
        supabase.table("users")
        .select("name, created_at")
        .eq("referred_by", user["id"])
        .order("created_at", desc=True)
        .execute()
        .data or []
    )

    # শুধুমাত্র এই ইউজার যে কমিশনগুলো নিজে পেয়েছে (রেফারার হিসেবে বা উইথড্র কমিশন হিসেবে) সেগুলোর যোগফল
    comm_res = (
        supabase.table("referral_commissions")
        .select("amount")
        .eq("referrer_id", user["id"])
        .in_("commission_type", ["signup_referrer", "withdraw_commission"])
        .execute()
        .data or []
    )
    total_ref_comm = sum(float(c["amount"]) for c in comm_res)

    # যদি কোনো কারণে কমিশনের টেবিল মিস হয়, তবে ট্রানজেকশন টেবিল থেকে ক্রস-চেক ফলব্যাক
    if total_ref_comm == 0 and len(referrals) > 0:
        settings = get_site_settings()
        ref_rate = float(settings.get("referrer_bonus", 5.0))
        total_ref_comm = len(referrals) * ref_rate

    recent_tx = (
        supabase.table("transactions")
        .select("*")
        .eq("user_id", user["id"])
        .order("created_at", desc=True)
        .limit(5)
        .execute()
        .data or []
    )

    base_url = str(request.base_url).rstrip("/")
    ref_link = f"{base_url}/join?ref={user['referral_code']}"

    return render(request, "profile.html", {
        "user": user,
        "referrals": referrals,
        "total_ref_comm": round(total_ref_comm, 2),
        "recent_tx": recent_tx,
        "ref_link": ref_link,
    })
@router.post("/profile/photo")
async def profile_photo_upload(request: Request, profile_image: UploadFile = File(None)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    if not profile_image or not profile_image.filename:
        return redirect_with_flash("/profile", "দয়া করে একটি ছবি সিলেক্ট করুন!", "error")

    img_bytes = await profile_image.read()
    if len(img_bytes) == 0:
        return redirect_with_flash("/profile", "সঠিক ছবি আপলোড করুন!", "error")

    up = await upload_to_imgbb(img_bytes)
    if not up.get("url"):
        return redirect_with_flash("/profile", "ছবি আপলোড ব্যর্থ হয়েছে! অ্যাডমিন প্যানেলে ImgBB API Key চেক করুন।", "error")

    try:
        supabase.table("users").update({"profile_pic": up["url"]}).eq("id", user["id"]).execute()
    except Exception:
        return redirect_with_flash("/profile", "ডাটাবেসে profile_pic কলাম পাওয়া যায়নি!", "error")

    return redirect_with_flash("/profile", "প্রোফাইল পিকচার সফলভাবে আপডেট হয়েছে!", "success")


@router.post("/profile/update")
def profile_update(request: Request, name: str = Form(...)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    clean_name = name.strip()
    if not clean_name:
        return redirect_with_flash("/profile", "নাম খালি রাখা যাবে না!", "error")

    supabase.table("users").update({"name": clean_name}).eq("id", user["id"]).execute()
    return redirect_with_flash("/profile", "আপনার নাম সফলভাবে পরিবর্তন হয়েছে!", "success")


@router.post("/profile/change-password")
def profile_change_password(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    if not verify_password(current_password, user["password_hash"]):
        return redirect_with_flash("/profile", "বর্তমান পাসওয়ার্ডটি সঠিক নয়!", "error")

    if len(new_password.strip()) < 6:
        return redirect_with_flash("/profile", "নতুন পাসওয়ার্ড কমপক্ষে ৬ অক্ষরের হতে হবে!", "error")

    if new_password != confirm_password:
        return redirect_with_flash("/profile", "নতুন পাসওয়ার্ড দুটি মিলেনি!", "error")

    supabase.table("users").update({"password_hash": hash_password(new_password.strip())}).eq("id", user["id"]).execute()
    return redirect_with_flash("/profile", "পাসওয়ার্ড সফলভাবে পরিবর্তন হয়েছে!", "success")

def generate_simulated_withdraw():
    """
    মেথড: 65% bKash, 28% Nagad, 5% Rocket, 2% Upay
    স্ট্যাটাস: 49% Approved, 48% Pending, 3% Rejected
    অ্যামাউন্ট: 0 এবং 5 উভয় শেষ ডিজিটের রাউন্ড ফিগার + 6% নন-রাউন্ড ফিগার
    """
    method = random.choices(
        ["bkash", "nagad", "rocket", "upay"],
        weights=[65, 28, 5, 2]
    )[0]

    st_roll = random.random() * 100
    if st_roll < 55:
        status = "approved"
    elif st_roll < 98:
        status = "pending"
    else:
        status = "rejected"

    amt_roll = random.random() * 100
    if amt_roll < 60:
        # 60%: 300 - 500 (0 এবং 5 উভয় শেষে আসবে)
        amount = random.randrange(300, 505, 5)
    elif amt_roll < 80:
        # 20%: 500 - 1000 (0 এবং 5)
        amount = random.randrange(500, 1005, 5)
    elif amt_roll < 90:
        # 10%: 1000 - 1500 (0 এবং 5)
        amount = random.randrange(1000, 1505, 5)
    elif amt_roll < 96:
        # 6%: 100 - 700 (নন-রাউন্ড ফিগার, যেমন 237, 483)
        amount = random.randint(101, 699)
        if amount % 5 == 0:
            amount += random.choice([1, 2, 3, 4])
    else:
        # 4%: 50 - 300 (0 এবং 5)
        amount = random.randrange(50, 305, 5)

    prefixes = ["017", "018", "019", "016", "013", "015"]
    masked_num = f"{random.choice(prefixes)}*****{random.randint(100, 999)}"
    uid = random.randint(100000, 999999)

    return {
        "uid": str(uid),
        "method": method,
        "account_masked": masked_num,
        "amount": amount,
        "status": status,
        "is_user": False,
        "time_str": "এইমাত্র",
    }

@router.get("/live-payouts")
def live_payouts_page(request: Request):
    user = get_current_user(request)
    my_uid = None
    if user:
        if not user.get("uid_number"):
            new_uid = random.randint(100000, 999999)
            supabase.table("users").update({"uid_number": new_uid}).eq("id", user["id"]).execute()
            user["uid_number"] = new_uid
        my_uid = str(user.get("uid_number"))

    # আসল রিয়েল উইথড্রগুলো ডাটাবেস থেকে আনা
    real_wds = (
        supabase.table("withdrawals")
        .select("id, user_id, method, account_number, amount, status, created_at, users(uid_number)")
        .order("created_at", desc=True)
        .limit(20)
        .execute()
        .data or []
    )

    payouts = []
    for w in real_wds:
        u_info = w.get("users") or {}
        uid_val = str(u_info.get("uid_number") or random.randint(100000, 999999))
        num = str(w["account_number"])
        masked = (num[:3] + "*****" + num[-3:]) if len(num) >= 7 else (num[:2] + "***" + num[-2:])
        is_me = bool(user and str(w["user_id"]) == str(user["id"]))

        payouts.append({
            "uid": uid_val,
            "method": w["method"],
            "account_masked": masked,
            "amount": float(w["amount"]),
            "status": w["status"],
            "is_user": is_me,
            "time_str": w["created_at"][11:16],
        })

    # প্রাথমিক ২০টি ডাটা নিশ্চিত করা
    while len(payouts) < 20:
        payouts.append(generate_simulated_withdraw())

    return render(request, "live_payouts.html", {
        "user": user,
        "my_uid": my_uid,
        "initial_payouts": payouts,
    })
@router.get("/io")
def income_origin_page(request: Request):
    user = get_current_user(request)
    return render(request, "io.html", {"user": user})

# ========================
# ১০. User & Public Reviews (/reviews)
# ========================
@router.get("/reviews")
def reviews_page(request: Request):
    user = get_current_user(request)

    # অ্যাডমিনের তৈরি করা সব রিভিউ (সবাই দেখতে পাবে)
    admin_reviews = (
        supabase.table("reviews")
        .select("*")
        .eq("is_admin_created", True)
        .order("custom_created_at", desc=True)
        .execute()
        .data or []
    )

    # লগইন থাকা ইউজারের নিজস্ব রিভিউ (শুধু সে নিজেই দেখবে)
    my_reviews = []
    if user:
        my_reviews = (
            supabase.table("reviews")
            .select("*")
            .eq("user_id", user["id"])
            .eq("is_admin_created", False)
            .order("created_at", desc=True)
            .execute()
            .data or []
        )

    # ইউজারের রিভিউগুলো সবার উপরে থাকবে, এরপর অ্যাডমিনের রিভিউ
    all_visible_reviews = my_reviews + admin_reviews

    return render(request, "reviews.html", {
        "user": user,
        "reviews": all_visible_reviews,
        "my_reviews": my_reviews,
    })


@router.post("/reviews/submit")
async def review_user_submit(
    request: Request,
    rating: int = Form(...),
    comment: str = Form(...),
    proof_image: UploadFile = File(None),
):
    user = get_current_user(request)
    if not user:
        return redirect_with_flash("/login", "রিভিউ দিতে আগে লগইন করুন!", "error")

    clean_comment = comment.strip()
    if not clean_comment:
        return redirect_with_flash("/reviews", "মন্তব্য খালি রাখা যাবে না!", "error")

    rating_val = max(1, min(5, int(rating)))

    # ইমেজ আপলোড (ImgBB Balancer)
    image_url = None
    if proof_image and proof_image.filename:
        img_bytes = await proof_image.read()
        if len(img_bytes) > 0:
            up = await upload_to_imgbb(img_bytes)
            image_url = up.get("url")

    supabase.table("reviews").insert({
        "user_id": user["id"],
        "author_name": user["name"],
        "rating": rating_val,
        "comment": clean_comment,
        "image_url": image_url,
        "is_admin_created": False, # ইউজারের রিভিউ তাই এটি শুধু এই ইউজারই দেখবে
    }).execute()

    return redirect_with_flash("/reviews", "আপনার মূল্যবান রিভিউ জমা হয়েছে! ধন্যবাদ।", "success")
    
@router.get("/api/live-stream")
def api_live_stream(request: Request):
    user = get_current_user(request)

    # আসল কোনো নতুন উইথড্র থাকলে ৩৫% চান্সে পুশ হবে
    real = (
        supabase.table("withdrawals")
        .select("id, user_id, method, account_number, amount, status, created_at, users(uid_number)")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
        .data or []
    )

    if real and random.random() < 0.35:
        w = real[0]
        u_info = w.get("users") or {}
        uid_val = str(u_info.get("uid_number") or random.randint(100000, 999999))
        num = str(w["account_number"])
        masked = (num[:3] + "*****" + num[-3:]) if len(num) >= 7 else (num[:2] + "***" + num[-2:])
        is_me = bool(user and str(w["user_id"]) == str(user["id"]))
        return JSONResponse({
            "uid": uid_val,
            "method": w["method"],
            "account_masked": masked,
            "amount": float(w["amount"]),
            "status": w["status"],
            "is_user": is_me,
            "time_str": "এইমাত্র",
        })

    return JSONResponse(generate_simulated_withdraw())    

# ========================
# ৩. Micro Tasks, Typing Task, Google Map Review (/task, /task/{id})
# ========================
@router.get("/task")
def task_list(request: Request, category: str = "all"):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    query = supabase.table("tasks").select("*").eq("is_active", True)
    if category != "all":
        query = query.eq("category", category)
    tasks = query.order("id", desc=True).execute().data or []

    subs = supabase.table("task_submissions").select("task_id, status").eq("user_id", user["id"]).execute().data or []
    sub_map = {s["task_id"]: s["status"] for s in subs}

    return render(request, "tasks.html", {
        "user": user,
        "tasks": tasks,
        "sub_map": sub_map,
        "active_category": category,
    })


@router.get("/task/{task_id}")
def task_detail(request: Request, task_id: int):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    task_res = supabase.table("tasks").select("*").eq("id", task_id).limit(1).execute()
    if not task_res.data:
        return redirect_with_flash("/task", "টাস্কটি পাওয়া যায়নি!", "error")

    task = task_res.data[0]
    sub_res = supabase.table("task_submissions").select("*").eq("task_id", task_id).eq("user_id", user["id"]).limit(1).execute()
    submission = sub_res.data[0] if sub_res.data else None

    return render(request, "task_detail.html", {
        "user": user,
        "task": task,
        "submission": submission,
    })

# ========================
# ১১. Help & FAQ Page (/help)
# ========================
@router.get("/help")
def help_page(request: Request):
    user = get_current_user(request)
    return render(request, "help.html", {"user": user})
    
@router.post("/task/{task_id}")
async def task_submit(
    request: Request,
    task_id: int,
    proof_text: str = Form(""),
    proof_image: UploadFile = File(None),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    task_res = supabase.table("tasks").select("*").eq("id", task_id).eq("is_active", True).limit(1).execute()
    if not task_res.data:
        return redirect_with_flash("/task", "টাস্কটি আর অ্যাক্টিভ নেই!", "error")
    task = task_res.data[0]

    # ডুপ্লিকেট সাবমিশন চেক
    existing = supabase.table("task_submissions").select("id").eq("task_id", task_id).eq("user_id", user["id"]).limit(1).execute()
    if existing.data:
        return redirect_with_flash(f"/task/{task_id}", "আপনি এই টাস্কটি আগেই সাবমিট করেছেন!", "error")

    # স্লট পূর্ণ কি না চেক
    if task.get("max_slots") and int(task["completed_slots"]) >= int(task["max_slots"]):
        return redirect_with_flash("/task", "দুঃখিত, এই টাস্কের স্লট পূর্ণ হয়ে গেছে!", "error")

    clean_text = proof_text.strip()
    is_typing = (task.get("category") == "typing_task")

    # ভ্যালিডেশন: টাইপিং হলে টেক্সট লাগবে, অন্য টাস্ক হলে স্ক্রিনশট (SS) লাগবে
    if is_typing:
        if not clean_text:
            return redirect_with_flash(f"/task/{task_id}", "দয়া করে ছবি দেখে টেক্সট টাইপ করুন!", "error")
        proof_url = None
        is_dummy = False
    else:
        if not proof_image or not proof_image.filename:
            return redirect_with_flash(f"/task/{task_id}", "কাজের স্ক্রিনশট (SS) আপলোড করা বাধ্যতামূলক!", "error")
        
        proof_url = None
        is_dummy = False
        img_bytes = await proof_image.read()
        if len(img_bytes) > 0:
            upload_result = await upload_to_imgbb(img_bytes)
            proof_url = upload_result["url"]
            is_dummy = upload_result["is_dummy"]

    supabase.table("task_submissions").insert({
        "task_id": task_id,
        "user_id": user["id"],
        "proof_text": clean_text if is_typing else None,
        "proof_image_url": proof_url,
        "is_dummy_proof": is_dummy,
        "reward_amount": task["rate"],
        "status": "pending",
    }).execute()

    return redirect_with_flash(f"/task/{task_id}", "প্রুফ সফলভাবে সাবমিট হয়েছে! রিভিউয়ের পর টাকা যোগ হবে।", "success")
    
# ========================
# ৪. YouTube Video View (Embed + 40s Timer + Hide Claimed)
# ========================
@router.get("/youtube")
def youtube_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    claims = supabase.table("youtube_claims").select("video_id").eq("user_id", user["id"]).execute().data or []
    claimed_ids = {c["video_id"] for c in claims}

    videos = supabase.table("youtube_videos").select("*").eq("is_active", True).order("id", desc=True).execute().data or []
    available_videos = [v for v in videos if v["id"] not in claimed_ids]

    return render(request, "youtube.html", {
        "user": user,
        "videos": available_videos,
    })


@router.post("/youtube/start/{video_id}")
def youtube_start_watch(request: Request, video_id: int):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"ok": False, "message": "লগইন করুন"}, status_code=401)
    token = create_jwt({"uid": user["id"], "vid": video_id, "iat": int(time.time())}, days=1)
    return JSONResponse({"ok": True, "token": token})


@router.post("/youtube/claim/{video_id}")
async def youtube_claim(request: Request, video_id: int):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"ok": False, "message": "লগইন করুন"}, status_code=401)

    try:
        body = await request.json()
    except Exception:
        body = {}

    watch_token = body.get("token", "")
    decoded = decode_jwt(watch_token)

    vid_res = supabase.table("youtube_videos").select("*").eq("id", video_id).eq("is_active", True).limit(1).execute()
    if not vid_res.data:
        return JSONResponse({"ok": False, "message": "ভিডিওটি পাওয়া যায়নি!"}, status_code=404)
    video = vid_res.data[0]

    req_sec = int(video.get("watch_seconds", 40))
    if not decoded or decoded.get("uid") != user["id"] or decoded.get("vid") != video_id:
        return JSONResponse({"ok": False, "message": "অবৈধ সেশন! আবার ভিডিও দেখুন।"}, status_code=400)
    if int(time.time()) - int(decoded.get("iat", 0)) < (req_sec - 2):
        return JSONResponse({"ok": False, "message": f"দয়া করে পুরো {req_sec} সেকেন্ড ভিডিও দেখুন!"}, status_code=400)

    already = supabase.table("youtube_claims").select("id").eq("video_id", video_id).eq("user_id", user["id"]).limit(1).execute()
    if already.data:
        return JSONResponse({"ok": False, "message": "এই ভিডিও আগেই ক্লেইম করেছেন!"}, status_code=400)

    rate = float(video["rate"])
    supabase.table("youtube_claims").insert({
        "video_id": video_id,
        "user_id": user["id"],
        "reward_amount": rate,
    }).execute()

    update_user_balance(user["id"], rate, "youtube", f"YouTube ভিডিও ভিউ: {video['title']}", ref_id=video_id)
    new_bal = round(float(user["balance"]) + rate, 2)
    return JSONResponse({"ok": True, "message": f"অভিনন্দন! {rate}৳ আপনার ব্যালেন্সে যোগ হয়েছে।", "new_balance": new_bal})


# ========================
# ৫. Gmail Sell (Duplicate Lock + Filterable History)
# ========================
@router.get("/gmail-sell")
def gmail_sell_page(request: Request, status: str = "all"):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    query = supabase.table("gmail_submissions").select("*").eq("user_id", user["id"])
    if status in ("pending", "approved", "rejected"):
        query = query.eq("status", status)
    history = query.order("created_at", desc=True).execute().data or []

    return render(request, "gmail_sell.html", {
        "user": user,
        "history": history,
        "active_status": status,
    })


@router.post("/gmail-sell")
def gmail_sell_submit(
    request: Request,
    gmail_address: str = Form(...),
    gmail_password: str = Form(...),
    recovery_email: str = Form(""),
    other_notes: str = Form(""),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    clean_gmail = gmail_address.strip().lower()
    if not clean_gmail.endswith("@gmail.com"):
        return redirect_with_flash("/gmail-sell", "সঠিক @gmail.com অ্যাড্রেস দিন!", "error")

    dup = supabase.table("gmail_submissions").select("id").ilike("gmail_address", clean_gmail).limit(1).execute()
    if dup.data:
        return redirect_with_flash("/gmail-sell", "এই Gmail টি আগেই সাবমিট করা হয়েছে! এক ইমেইল দুইবার দেওয়া যাবে না।", "error")

    settings = get_site_settings()
    try:
        supabase.table("gmail_submissions").insert({
            "user_id": user["id"],
            "gmail_address": clean_gmail,
            "gmail_password": gmail_password.strip(),
            "recovery_email": recovery_email.strip(),
            "other_credentials": {"notes": other_notes.strip()},
            "rate": float(settings.get("gmail_rate", 15.0)),
            "status": "pending",
        }).execute()
    except Exception:
        return redirect_with_flash("/gmail-sell", "এই Gmail টি আগেই সাবমিট করা হয়েছে!", "error")

    return redirect_with_flash("/gmail-sell", "Gmail সফলভাবে সাবমিট হয়েছে! চেক করার পর পেমেন্ট পাবেন।", "success")


# ========================
# ৬. FB Sell (Duplicate Lock + Filterable History)
# ========================
@router.get("/fb-sell")
def fb_sell_page(request: Request, status: str = "all"):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    query = supabase.table("fb_submissions").select("*").eq("user_id", user["id"])
    if status in ("pending", "approved", "rejected"):
        query = query.eq("status", status)
    history = query.order("created_at", desc=True).execute().data or []

    return render(request, "fb_sell.html", {
        "user": user,
        "history": history,
        "active_status": status,
    })


@router.post("/fb-sell")
def fb_sell_submit(
    request: Request,
    fb_identifier: str = Form(...),
    fb_password: str = Form(...),
    two_factor_key: str = Form(""),
    other_notes: str = Form(""),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    clean_fb = fb_identifier.strip().lower()
    dup = supabase.table("fb_submissions").select("id").ilike("fb_identifier", clean_fb).limit(1).execute()
    if dup.data:
        return redirect_with_flash("/fb-sell", "এই FB আইডি আগেই সাবমিট করা হয়েছে! এক আইডি দুইবার দেওয়া যাবে না।", "error")

    settings = get_site_settings()
    try:
        supabase.table("fb_submissions").insert({
            "user_id": user["id"],
            "fb_identifier": clean_fb,
            "fb_password": fb_password.strip(),
            "two_factor_key": two_factor_key.strip(),
            "other_credentials": {"notes": other_notes.strip()},
            "rate": float(settings.get("fb_rate", 20.0)),
            "status": "pending",
        }).execute()
    except Exception:
        return redirect_with_flash("/fb-sell", "এই FB আইডি আগেই সাবমিট করা হয়েছে!", "error")

    return redirect_with_flash("/fb-sell", "Facebook আইডি সফলভাবে সাবমিট হয়েছে!", "success")

# হেল্পার: ইউজারের অ্যাক্টিভ বুস্ট ও উইথড্র শর্ত বের করা
def get_user_withdraw_rules(user_id: str) -> dict:
    settings = get_site_settings()
    now_utc = datetime.now(timezone.utc)
    active_boost = None

    try:
        ub_res = (
            supabase.table("user_boosts")
            .select("*, boost_packages(*)")
            .eq("user_id", user_id)
            .eq("is_active", True)
            .order("expires_at", desc=True)
            .limit(1)
            .execute()
        )
        if ub_res.data:
            ub = ub_res.data[0]
            exp = datetime.fromisoformat(ub["expires_at"].replace("Z", "+00:00"))
            if exp > now_utc:
                active_boost = ub
    except Exception:
        pass

    ref_count = len(supabase.table("users").select("id").eq("referred_by", user_id).execute().data or [])

    if active_boost and active_boost.get("boost_packages"):
        pkg = active_boost["boost_packages"]
        return {
            "active_boost": active_boost,
            "ref_count": ref_count,
            "min_withdraw": float(pkg["min_withdraw"]),
            "fee_percent": float(pkg["withdraw_fee_percent"]),
            "required_refers": 0 if not pkg.get("requires_refer", False) else int(settings.get("free_required_refers", 4)),
        }

    return {
        "active_boost": None,
        "ref_count": ref_count,
        "min_withdraw": float(settings.get("free_min_withdraw", 300.0)),
        "fee_percent": float(settings.get("free_withdraw_fee_percent", 2.0)),
        "required_refers": int(settings.get("free_required_refers", 4)),
    }


@router.get("/withdraw")
def withdraw_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    rules = get_user_withdraw_rules(user["id"])
    history = supabase.table("withdrawals").select("*").eq("user_id", user["id"]).order("created_at", desc=True).execute().data or []

    return render(request, "withdraw.html", {
        "user": user,
        "history": history,
        **rules,
    })

# ========================
# ১৩. Vimeo & FB Video / Reels Hub (/video)
# ========================
@router.get("/video")
def video_hub_page(request: Request, ratio: str = "all"):
    user = get_current_user(request)
    query = supabase.table("site_videos").select("*").eq("is_active", True)
    if ratio in ("16:9", "9:16"):
        query = query.eq("aspect_ratio", ratio)
    videos = query.order("id", desc=True).execute().data or []

    return render(request, "video.html", {
        "user": user,
        "videos": videos,
        "active_ratio": ratio,
    })


# ========================
# ১৫. Drive Offer & 20% Commission Recharge (/drive, /drive/checkout)
# ========================
@router.get("/drive")
def drive_page(request: Request, operator: str = "all"):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    query = supabase.table("drive_packages").select("*").eq("is_active", True)
    if operator != "all":
        query = query.eq("operator", operator)
    packages = query.order("id", desc=True).execute().data or []

    orders = (
        supabase.table("drive_orders")
        .select("*, drive_packages(title)")
        .eq("user_id", user["id"])
        .order("created_at", desc=True)
        .limit(15)
        .execute()
        .data or []
    )

    return render(request, "drive.html", {
        "user": user,
        "packages": packages,
        "orders": orders,
        "active_operator": operator,
    })

# ========================
# ১৬. Client / Advertiser Give Work Page (/give-work)
# ========================
@router.get("/give-work")
def give_work_page(request: Request):
    user = get_current_user(request)
    return render(request, "give_work.html", {"user": user})


@router.post("/give-work")
def give_work_submit(
    request: Request,
    name: str = Form(...),
    contact_info: str = Form(...),
    email: str = Form(""),
    service_type: str = Form(...),
    quantity_budget: str = Form(""),
    message: str = Form(...),
):
    try:
        supabase.table("client_inquiries").insert({
            "name": name.strip(),
            "contact_info": contact_info.strip(),
            "email": email.strip(),
            "service_type": service_type.strip(),
            "quantity_budget": quantity_budget.strip(),
            "message": message.strip(),
        }).execute()
    except Exception:
        pass

    return redirect_with_flash(
        "/give-work",
        "ধন্যবাদ! আপনার কাজের রিকোয়েস্ট রিসিভ হয়েছে। আমাদের টিম শীঘ্রই আপনার সাথে যোগাযোগ করবে।",
        "success",
    )
@router.get("/drive/checkout")
def drive_checkout_page(
    request: Request,
    type: str = "offer",
    pkg_id: int = 0,
    operator: str = "Grameenphone",
    phone: str = "",
    amount: float = 0.0,
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    methods = supabase.table("payment_methods").select("*").eq("is_enabled", True).order("id", desc=False).execute().data or []

    if type == "recharge":
        if amount < 20 or not phone.strip():
            return redirect_with_flash("/drive", "সঠিক ফোন নম্বর এবং কমপক্ষে ২০৳ রিচার্জ পরিমাণ দিন!", "error")
        orig = round(float(amount), 2)
        comm = round(orig * 0.20, 2)
        payable = round(orig - comm, 2)
        return render(request, "drive_checkout.html", {
            "user": user,
            "order_type": "recharge",
            "operator": operator,
            "phone": phone.strip(),
            "original_amount": orig,
            "commission_amount": comm,
            "payable_amount": payable,
            "pkg": None,
            "methods": methods,
        })
    else:
        pkg_res = supabase.table("drive_packages").select("*").eq("id", pkg_id).eq("is_active", True).limit(1).execute()
        if not pkg_res.data:
            return redirect_with_flash("/drive", "ড্রাইভ প্যাকেজটি পাওয়া যায়নি!", "error")
        pkg = pkg_res.data[0]
        return render(request, "drive_checkout.html", {
            "user": user,
            "order_type": "offer",
            "operator": pkg["operator"],
            "phone": "",
            "original_amount": float(pkg.get("regular_price") or pkg["offer_price"]),
            "commission_amount": 0.0,
            "payable_amount": float(pkg["offer_price"]),
            "pkg": pkg,
            "methods": methods,
        })


@router.post("/drive/checkout")
def drive_checkout_submit(
    request: Request,
    order_type: str = Form(...),
    pkg_id: int = Form(0),
    operator: str = Form(...),
    target_phone: str = Form(...),
    recharge_amount: float = Form(0.0),
    payment_method: str = Form(...),
    sender_number: str = Form(...),
    trx_id: str = Form(...),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    clean_phone = target_phone.strip()
    if len(clean_phone) < 10:
        return redirect_with_flash("/drive", "সঠিক ১১ ডিজিটের মোবাইল নম্বর দিন!", "error")

    if order_type == "recharge":
        if recharge_amount < 20:
            return redirect_with_flash("/drive", "সর্বনিম্ন রিচার্জ ২০৳!", "error")
        orig = round(float(recharge_amount), 2)
        comm = round(orig * 0.20, 2)
        payable = round(orig - comm, 2)
        db_pkg_id = None
    else:
        pkg_res = supabase.table("drive_packages").select("*").eq("id", pkg_id).eq("is_active", True).limit(1).execute()
        if not pkg_res.data:
            return redirect_with_flash("/drive", "প্যাকেজটি পাওয়া যায়নি!", "error")
        pkg = pkg_res.data[0]
        orig = float(pkg.get("regular_price") or pkg["offer_price"])
        comm = 0.0
        payable = float(pkg["offer_price"])
        operator = pkg["operator"]
        db_pkg_id = pkg_id

    supabase.table("drive_orders").insert({
        "user_id": user["id"],
        "order_type": order_type,
        "package_id": db_pkg_id,
        "operator": operator.strip(),
        "target_phone": clean_phone,
        "original_amount": orig,
        "commission_amount": comm,
        "payable_amount": payable,
        "payment_method": payment_method.strip(),
        "sender_number": sender_number.strip(),
        "trx_id": trx_id.strip(),
        "status": "pending",
    }).execute()

    return redirect_with_flash("/drive", "অর্ডার সফলভাবে সাবমিট হয়েছে! অ্যাডমিন যাচাই করে শীঘ্রই পাঠিয়ে দেবে।", "success")
    
@router.post("/withdraw")
def withdraw_submit(
    request: Request,
    method: str = Form(...),
    account_number: str = Form(...),
    amount: float = Form(...),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    rules = get_user_withdraw_rules(user["id"])
    min_w = rules["min_withdraw"]
    fee_pct = rules["fee_percent"]
    req_ref = rules["required_refers"]
    ref_count = rules["ref_count"]

    if req_ref > 0 and ref_count < req_ref:
        return redirect_with_flash("/withdraw", f"ফ্রি অ্যাকাউন্ট থেকে উইথড্র করতে {req_ref}টি রেফার লাগবে (আছে {ref_count}টি)! অথবা Boost নিন।", "error")
    if amount < min_w:
        return redirect_with_flash("/withdraw", f"সর্বনিম্ন উইথড্র {min_w}৳!", "error")
    if float(user["balance"]) < amount:
        return redirect_with_flash("/withdraw", "আপনার অ্যাকাউন্টে পর্যাপ্ত ব্যালেন্স নেই!", "error")

    fee_amt = round(amount * (fee_pct / 100.0), 2)
    net_amt = round(amount - fee_amt, 2)
    note = f"চার্জ: {fee_amt}৳ ({fee_pct}%) • প্রাপ্য: {net_amt}৳"

    ok = update_user_balance(user["id"], -amount, "withdraw", f"উইথড্র ({method}: {account_number}) • {note}", is_earned=False)
    if not ok:
        return redirect_with_flash("/withdraw", "ব্যালেন্স আপডেটে সমস্যা হয়েছে!", "error")

    supabase.table("withdrawals").insert({
        "user_id": user["id"],
        "method": method,
        "account_number": account_number.strip(),
        "amount": round(amount, 2),
        "admin_note": note,
        "status": "pending",
    }).execute()

    return redirect_with_flash("/withdraw", f"উইথড্র রিকোয়েস্ট সফল! চার্জ বাদে {net_amt}৳ পাবেন।", "success")
    
# ========================
# ৮. FB Group Job Post Task (/job-post)
# ========================
@router.get("/job-post")
def job_post_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    jobs = supabase.table("job_posts").select("*").eq("is_active", True).order("id", desc=True).execute().data or []
    all_subs = supabase.table("job_post_submissions").select("job_id, user_id, status").execute().data or []
    my_history = (
        supabase.table("job_post_submissions")
        .select("*, job_posts(title, reward)")
        .eq("user_id", user["id"])
        .order("created_at", desc=True)
        .execute()
        .data or []
    )

    available_jobs = []
    for job in jobs:
        jid = job["id"]
        filled = sum(1 for s in all_subs if s["job_id"] == jid and s["status"] in ("pending", "approved"))
        remaining = max(0, int(job["total_needed"]) - filled)
        already_done = any(s["job_id"] == jid and s["user_id"] == user["id"] for s in all_subs)

        if remaining > 0 and not already_done:
            job["filled"] = filled
            job["remaining"] = remaining
            available_jobs.append(job)

    return render(request, "job_post.html", {
        "user": user,
        "jobs": available_jobs,
        "history": my_history,
    })

# ========================
# ১৭. Referral Page (/refer & /reffer — 20 per page Pagination)
# ========================
@router.get("/refer")
@router.get("/reffer")
def refer_page(request: Request, page: int = 1):
    import math
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    per_page = 20
    page = max(1, page)
    start = (page - 1) * per_page
    end = start + per_page - 1

    ref_res = (
        supabase.table("users")
        .select("name, uid_number, created_at", count="exact")
        .eq("referred_by", user["id"])
        .order("created_at", desc=True)
        .range(start, end)
        .execute()
    )
    referrals = ref_res.data or []
    total_referrals = ref_res.count if ref_res.count is not None else len(referrals)
    total_pages = max(1, math.ceil(total_referrals / per_page))

    comm_res = supabase.table("referral_commissions").select("amount").eq("referrer_id", user["id"]).execute().data or []
    total_ref_comm = sum(float(c["amount"]) for c in comm_res)

    base_url = str(request.base_url).rstrip("/")
    ref_link = f"{base_url}/join?ref={user['referral_code']}"

    return render(request, "refer.html", {
        "user": user,
        "referrals": referrals,
        "total_referrals": total_referrals,
        "total_ref_comm": round(total_ref_comm, 2),
        "ref_link": ref_link,
        "page": page,
        "total_pages": total_pages,
    })
    
@router.post("/job-post/{job_id}")
async def job_post_submit(
    request: Request,
    job_id: int,
    note: str = Form(""),
    proof_image: UploadFile = File(None),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    if not proof_image or not proof_image.filename:
        return redirect_with_flash("/job-post", "দয়া করে পোস্টের স্ক্রিনশট (SS) আপলোড করুন!", "error")

    job_res = supabase.table("job_posts").select("*").eq("id", job_id).eq("is_active", True).limit(1).execute()
    if not job_res.data:
        return redirect_with_flash("/job-post", "কাজটি পাওয়া যায়নি!", "error")
    job = job_res.data[0]

    dup = supabase.table("job_post_submissions").select("id").eq("job_id", job_id).eq("user_id", user["id"]).limit(1).execute()
    if dup.data:
        return redirect_with_flash("/job-post", "আপনি এই কাজটি আগেই সাবমিট করেছেন!", "error")

    active_subs = (
        supabase.table("job_post_submissions")
        .select("id")
        .eq("job_id", job_id)
        .in_("status", ["pending", "approved"])
        .execute()
        .data or []
    )
    if len(active_subs) >= int(job["total_needed"]):
        return redirect_with_flash("/job-post", "দুঃখিত, এই কাজের সবগুলো স্লট পূর্ণ হয়ে গেছে!", "error")

    proof_url = None
    is_dummy = False
    img_bytes = await proof_image.read()
    if len(img_bytes) > 0:
        up = await upload_to_imgbb(img_bytes)
        proof_url = up["url"]
        is_dummy = up["is_dummy"]

    supabase.table("job_post_submissions").insert({
        "job_id": job_id,
        "user_id": user["id"],
        "proof_image_url": proof_url,
        "is_dummy_proof": is_dummy,
        "note": note.strip(),
        "reward_amount": job["reward"],
        "status": "pending",
    }).execute()

    return redirect_with_flash("/job-post", "স্ক্রিনশট সফলভাবে সাবমিট হয়েছে! অ্যাপ্রুভ হলেই পেমেন্ট পাবেন।", "success")

def can_use_wallet_purchase(user_id: str) -> bool:
    """২য় থেকে শেষ প্যাকেজের যেকোনো একটি পেমেন্ট করে কিনলে ওয়ালেট দিয়ে Drive/Boost কেনা আনলক হবে"""
    try:
        pkgs = supabase.table("boost_packages").select("id, price").eq("is_active", True).order("price", desc=False).execute().data or []
        min_price = float(pkgs[0]["price"]) if pkgs else 150.0

        # পেমেন্ট করে কেনা (wallet ছাড়া) ২য় বা তার বড় প্যাকেজ অ্যাপ্রুভ হয়েছে কি না
        orders = (
            supabase.table("boost_orders")
            .select("amount, payment_method")
            .eq("user_id", user_id)
            .eq("status", "approved")
            .execute()
            .data or []
        )
        for o in orders:
            if o.get("payment_method") != "wallet" and float(o.get("amount", 0)) > min_price:
                return True

        # অথবা অ্যাক্টিভ বুস্ট ২য় বা বড় প্যাকেজ কি না
        ub_res = (
            supabase.table("user_boosts")
            .select("is_active, expires_at, boost_packages(price)")
            .eq("user_id", user_id)
            .eq("is_active", True)
            .execute()
            .data or []
        )
        now_utc = datetime.now(timezone.utc)
        for ub in ub_res:
            exp = datetime.fromisoformat(ub["expires_at"].replace("Z", "+00:00"))
            pkg_p = float((ub.get("boost_packages") or {}).get("price", 0))
            if exp > now_utc and pkg_p > min_price:
                return True
    except Exception:
        pass
    return False

@router.get("/boost")
def boost_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    packages = supabase.table("boost_packages").select("*").eq("is_active", True).order("price", desc=False).execute().data or []
    methods = supabase.table("payment_methods").select("*").eq("is_enabled", True).order("id", desc=False).execute().data or []

    now_utc = datetime.now(timezone.utc)
    bd_tz = timezone(timedelta(hours=6))
    today_bd = now_utc.astimezone(bd_tz).date()

    active_boost = None
    claimed_today = False
    days_left = 0

    ub_res = (
        supabase.table("user_boosts")
        .select("*, boost_packages(*)")
        .eq("user_id", user["id"])
        .eq("is_active", True)
        .order("expires_at", desc=True)
        .limit(1)
        .execute()
    )
    if ub_res.data:
        ub = ub_res.data[0]
        exp = datetime.fromisoformat(ub["expires_at"].replace("Z", "+00:00"))
        if exp > now_utc:
            active_boost = ub
            days_left = max(1, (exp - now_utc).days + 1)
            if ub.get("last_claimed_at"):
                lc = datetime.fromisoformat(ub["last_claimed_at"].replace("Z", "+00:00")).astimezone(bd_tz).date()
                if lc == today_bd:
                    claimed_today = True

    orders = (
        supabase.table("boost_orders")
        .select("*, boost_packages(name, price)")
        .eq("user_id", user["id"])
        .order("created_at", desc=True)
        .limit(10)
        .execute()
        .data or []
    )

    can_wallet_buy = can_use_wallet_purchase(user["id"])

    return render(request, "boost.html", {
        "user": user,
        "packages": packages,
        "methods": methods,
        "active_boost": active_boost,
        "claimed_today": claimed_today,
        "days_left": days_left,
        "orders": orders,
        "can_wallet_buy": can_wallet_buy,
    })


@router.post("/boost/buy/{pkg_id}")
def boost_buy_submit(
    request: Request,
    pkg_id: int,
    payment_method: str = Form(...),
    sender_number: str = Form(""),
    trx_id: str = Form(""),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    pkg_res = supabase.table("boost_packages").select("*").eq("id", pkg_id).eq("is_active", True).limit(1).execute()
    if not pkg_res.data:
        return redirect_with_flash("/boost", "প্যাকেজটি পাওয়া যায়নি!", "error")
    pkg = pkg_res.data[0]
    price = float(pkg["price"])

    # ওয়ালেট ব্যালেন্স দিয়ে সরাসরি ক্রয় (যদি আনলক করা থাকে)
    if payment_method.strip() == "wallet":
        if not can_use_wallet_purchase(user["id"]):
            return redirect_with_flash("/boost", "ওয়ালেট দিয়ে কিনতে আগে ২য়–৫ম প্যাকেজের যেকোনো একটি পেমেন্ট করে কিনুন!", "error")
        if float(user["balance"]) < price:
            return redirect_with_flash("/boost", f"আপনার ওয়ালেটে পর্যাপ্ত ব্যালেন্স ({price}৳) নেই!", "error")

        ok = update_user_balance(user["id"], -price, "withdraw", f"ওয়ালেট দিয়ে {pkg['name']} ক্রয়", ref_id=pkg_id, is_earned=False)
        if not ok:
            return redirect_with_flash("/boost", "ব্যালেন্স কাটতে সমস্যা হয়েছে!", "error")

        now_utc = datetime.now(timezone.utc)
        exp_utc = now_utc + timedelta(days=int(pkg["validity_days"]))

        supabase.table("boost_orders").insert({
            "user_id": user["id"],
            "package_id": pkg_id,
            "payment_method": "wallet",
            "sender_number": "WALLET",
            "trx_id": f"WALLET_{int(now_utc.timestamp())}",
            "amount": price,
            "status": "approved",
        }).execute()

        supabase.table("user_boosts").update({"is_active": False}).eq("user_id", user["id"]).execute()
        supabase.table("user_boosts").insert({
            "user_id": user["id"],
            "package_id": pkg_id,
            "started_at": now_utc.isoformat(),
            "expires_at": exp_utc.isoformat(),
            "is_active": True,
        }).execute()

        return redirect_with_flash("/boost", f"অভিনন্দন! ওয়ালেট ব্যালেন্স থেকে {pkg['name']} সাথে সাথেই অ্যাক্টিভ হয়েছে।", "success")

    # সাধারণ পেমেন্ট গেটওয়ে (bKash, Nagad, Rocket, Binance)
    if not sender_number.strip() or not trx_id.strip():
        return redirect_with_flash("/boost", "দয়া করে সেন্ডার নম্বর এবং TrxID দিন!", "error")

    supabase.table("boost_orders").insert({
        "user_id": user["id"],
        "package_id": pkg_id,
        "payment_method": payment_method.strip(),
        "sender_number": sender_number.strip(),
        "trx_id": trx_id.strip(),
        "amount": price,
        "status": "pending",
    }).execute()

    return redirect_with_flash("/boost", f"{pkg['name']} অর্ডার সাবমিট হয়েছে! অ্যাডমিন যাচাই করে অ্যাক্টিভ করে দেবে।", "success")
# ========================
# ১৪. Special Tasks (/specail) — Boost অথবা ৩ বারের বেশি Withdraw ইউজারদের জন্য
# ========================
def check_special_access(user: dict) -> dict:
    now_utc = datetime.now(timezone.utc)
    has_boost = False
    try:
        ub_res = (
            supabase.table("user_boosts")
            .select("id, expires_at")
            .eq("user_id", user["id"])
            .eq("is_active", True)
            .order("expires_at", desc=True)
            .limit(1)
            .execute()
        )
        if ub_res.data:
            exp = datetime.fromisoformat(ub_res.data[0]["expires_at"].replace("Z", "+00:00"))
            if exp > now_utc:
                has_boost = True
    except Exception:
        pass

    wd_res = (
        supabase.table("withdrawals")
        .select("id", count="exact")
        .eq("user_id", user["id"])
        .eq("status", "approved")
        .execute()
    )
    approved_withdraws = wd_res.count if wd_res.count is not None else len(wd_res.data or [])

    # শর্ত: অ্যাক্টিভ Boost থাকতে হবে অথবা ৩ বারের বেশি (৪+ বার) সফল Withdraw থাকতে হবে (অ্যাডমিনও দেখতে পারবে)
    is_unlocked = has_boost or (approved_withdraws > 3) or (user.get("role") == "admin")
    return {
        "is_unlocked": is_unlocked,
        "has_boost": has_boost,
        "approved_withdraws": approved_withdraws,
    }


@router.get("/specail")
@router.get("/special")
def special_tasks_page(request: Request, category: str = "all"):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    access = check_special_access(user)

    # লক অবস্থাতেও সব Special Tasks দেখানোর জন্য বাইরে ফেচ করা হলো
    all_tasks = supabase.table("special_tasks").select("*").eq("is_active", True).order("id", desc=True).execute().data or []
    categories = sorted({t["category"] for t in all_tasks if t.get("category")})
    tasks = [t for t in all_tasks if category == "all" or t["category"] == category]

    sub_map = {}
    if access["is_unlocked"]:
        subs = supabase.table("special_task_submissions").select("task_id, status").eq("user_id", user["id"]).execute().data or []
        sub_map = {s["task_id"]: s["status"] for s in subs}

    return render(request, "special.html", {
        "user": user,
        "tasks": tasks,
        "sub_map": sub_map,
        "categories": categories,
        "active_category": category,
        **access,
    })
@router.post("/specail/{task_id}")
@router.post("/special/{task_id}")
async def special_task_submit(
    request: Request,
    task_id: int,
    proof_text: str = Form(""),
    proof_image: UploadFile = File(None),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    access = check_special_access(user)
    if not access["is_unlocked"]:
        return redirect_with_flash("/specail", "Special Task আনলক করতে Boost নিন অথবা ৩ বারের বেশি Withdraw করুন!", "error")

    t_res = supabase.table("special_tasks").select("*").eq("id", task_id).eq("is_active", True).limit(1).execute()
    if not t_res.data:
        return redirect_with_flash("/specail", "টাস্কটি পাওয়া যায়নি!", "error")
    task = t_res.data[0]

    dup = supabase.table("special_task_submissions").select("id").eq("task_id", task_id).eq("user_id", user["id"]).limit(1).execute()
    if dup.data:
        return redirect_with_flash("/specail", "আপনি এই Special Task-টি আগেই সাবমিট করেছেন!", "error")

    proof_url = None
    is_dummy = False
    if proof_image and proof_image.filename:
        img_bytes = await proof_image.read()
        if len(img_bytes) > 0:
            up = await upload_to_imgbb(img_bytes)
            proof_url = up["url"]
            is_dummy = up["is_dummy"]

    supabase.table("special_task_submissions").insert({
        "task_id": task_id,
        "user_id": user["id"],
        "proof_text": proof_text.strip(),
        "proof_image_url": proof_url,
        "is_dummy_proof": is_dummy,
        "reward_amount": task["rate"],
        "status": "pending",
    }).execute()

    return redirect_with_flash("/specail", "Special Task সফলভাবে সাবমিট হয়েছে!", "success")
    
@router.post("/boost/claim")
def boost_daily_claim(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    now_utc = datetime.now(timezone.utc)
    bd_tz = timezone(timedelta(hours=6))
    today_bd = now_utc.astimezone(bd_tz).date()

    ub_res = (
        supabase.table("user_boosts")
        .select("*, boost_packages(*)")
        .eq("user_id", user["id"])
        .eq("is_active", True)
        .order("expires_at", desc=True)
        .limit(1)
        .execute()
    )
    if not ub_res.data:
        return redirect_with_flash("/boost", "আপনার কোনো অ্যাক্টিভ বুস্ট প্যাকেজ নেই!", "error")

    ub = ub_res.data[0]
    exp = datetime.fromisoformat(ub["expires_at"].replace("Z", "+00:00"))
    if exp <= now_utc:
        return redirect_with_flash("/boost", "আপনার বুস্ট প্যাকেজের মেয়াদ শেষ হয়ে গেছে!", "error")

    if ub.get("last_claimed_at"):
        lc = datetime.fromisoformat(ub["last_claimed_at"].replace("Z", "+00:00")).astimezone(bd_tz).date()
        if lc == today_bd:
            return redirect_with_flash("/boost", "আজকের ডেইলি ফ্রি ক্লেইম আগেই নিয়েছেন!", "error")

    pkg = ub["boost_packages"]
    claim_amt = float(pkg["daily_claim"])
    supabase.table("user_boosts").update({"last_claimed_at": now_utc.isoformat()}).eq("id", ub["id"]).execute()
    update_user_balance(user["id"], claim_amt, "boost_claim", f"{pkg['name']} ডেইলি ফ্রি ক্লেইম", ref_id=ub["id"])

    return redirect_with_flash("/boost", f"অভিনন্দন! আজকের {claim_amt}৳ ফ্রি ক্লেইম ব্যালেন্সে যোগ হয়েছে।", "success")


# ========================
# ১২. Official App Config (/manifest.json, /sw.js, /install)
# ========================
@router.get("/manifest.json")
def app_manifest():
    icon_url = "https://i.ibb.co.com/xSdrHK5L/Add-Text-12-04-12-40-16.jpg"
    return JSONResponse(
        content={
            "name": "RushEarn",
            "short_name": "RushEarn",
            "description": "RushEarn — বিনা ডিপোজিটে ১০০% ফ্রি Withdraw গ্যারান্টি",
            "start_url": "/app",
            "scope": "/",
            "display": "standalone",
            "orientation": "portrait",
            "background_color": "#fffaf5",
            "theme_color": "#f97316",
            "icons": [
                {"src": icon_url, "sizes": "192x192", "type": "image/jpeg", "purpose": "any maskable"},
                {"src": icon_url, "sizes": "512x512", "type": "image/jpeg", "purpose": "any maskable"},
            ],
        },
        media_type="application/manifest+json",
    )


@router.get("/sw.js")
def app_service_worker():
    sw_code = """
self.addEventListener('install', (e) => {
  self.skipWaiting();
});
self.addEventListener('activate', (e) => {
  e.waitUntil(clients.claim());
});
self.addEventListener('fetch', (e) => {
  // লাইভ সার্ভার থেকে ফ্রেশ ডাটা নিশ্চিত করতে সরাসরি নেটওয়ার্ক রিকোয়েস্ট
  return;
});
"""
    return Response(content=sw_code.strip(), media_type="application/javascript")


@router.get("/install")
def install_app_page(request: Request):
    user = get_current_user(request)
    return render(request, "install.html", {"user": user})
    
