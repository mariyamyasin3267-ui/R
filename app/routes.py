import hashlib
import time
from fastapi import APIRouter, Request, Form, File, UploadFile
from fastapi.responses import RedirectResponse, JSONResponse
from app.db import (
    supabase,
    ADMIN_EMAIL,
    get_current_user,
    get_site_settings,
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


@router.post("/join")
def join_submit(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    referral_code: str = Form(""),
    device_fingerprint: str = Form(""),
):
    clean_email = email.strip().lower()
    clean_name = name.strip()
    clean_ref = referral_code.strip().upper()
    client_ip = request.client.host if request.client else "unknown"

    # ডিভাইস আইডি না এলে IP + User-Agent হ্যাশ ব্যবহার হবে
    fp = device_fingerprint.strip()
    if not fp:
        ua = request.headers.get("user-agent", "unknown")
        fp = hashlib.sha256(f"{client_ip}:{ua}".encode()).hexdigest()

    # ১. ইমেইল চেক
    if supabase.table("users").select("id").eq("email", clean_email).limit(1).execute().data:
        return redirect_with_flash("/join", "এই ইমেইল দিয়ে আগেই অ্যাকাউন্ট খোলা হয়েছে!", "error")

    # ২. এক ডিভাইসে এক অ্যাকাউন্ট চেক
    if supabase.table("users").select("id").eq("device_fingerprint", fp).limit(1).execute().data:
        return redirect_with_flash("/join", "একটি ডিভাইসে একটার বেশি অ্যাকাউন্ট খোলা যাবে না!", "error")

    # ৩. রেফারেল কোড চেক (যদি দেওয়া হয়)
    referrer = None
    if clean_ref:
        ref_res = supabase.table("users").select("id, name").eq("referral_code", clean_ref).limit(1).execute()
        if not ref_res.data:
            return redirect_with_flash("/join", "রেফারেল কোডটি সঠিক নয়!", "error")
        referrer = ref_res.data[0]

    # ৪. ইউনিক রেফারেল কোড তৈরি
    my_ref_code = generate_referral_code()
    while supabase.table("users").select("id").eq("referral_code", my_ref_code).limit(1).execute().data:
        my_ref_code = generate_referral_code()

    settings = get_site_settings()
    referred_bonus = float(settings.get("referred_user_bonus", 10.0)) if referrer else 0.0
    referrer_bonus = float(settings.get("referrer_bonus", 5.0))
    role = "admin" if (ADMIN_EMAIL and clean_email == ADMIN_EMAIL) else "user"

    new_user_res = supabase.table("users").insert({
        "name": clean_name,
        "email": clean_email,
        "password_hash": hash_password(password),
        "role": role,
        "device_fingerprint": fp,
        "signup_ip": client_ip,
        "balance": referred_bonus,
        "total_earned": referred_bonus,
        "referral_code": my_ref_code,
        "referred_by": referrer["id"] if referrer else None,
    }).execute()

    new_user = new_user_res.data[0]

    # ৫. রেফারেল বোনাস ও কমিশন লগ (১০৳ নতুন ইউজার, ৫৳ যে রেফার করেছে)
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

    token = create_jwt({"sub": new_user["id"]})
    resp = RedirectResponse("/app", status_code=303)
    resp.set_cookie("rush_token", token, max_age=60 * 60 * 24 * 30, httponly=True, samesite="lax")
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
    res = supabase.table("users").select("*").eq("email", clean_email).limit(1).execute()
    if not res.data or not verify_password(password, res.data[0]["password_hash"]):
        return redirect_with_flash("/login", "ইমেইল বা পাসওয়ার্ড ভুল হয়েছে!", "error")

    user = res.data[0]
    if user.get("is_banned"):
        return redirect_with_flash("/login", "আপনার অ্যাকাউন্টটি ব্যান করা হয়েছে!", "error")

    token = create_jwt({"sub": user["id"]})
    resp = RedirectResponse("/app", status_code=303)
    resp.set_cookie("rush_token", token, max_age=60 * 60 * 24 * 30, httponly=True, samesite="lax")
    return set_flash(resp, f"স্বাগতম {user['name']}!", "success")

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
        # Approved + Pending মিলে মোট স্লট গণনা (Rejected বাদ)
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


@router.post("/job-post/{job_id}")
async def job_post_submit(
    request: Request,
    job_id: int,
    note: str = Form(""),
    proof_image: UploadFile = File(...),
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    job_res = supabase.table("job_posts").select("*").eq("id", job_id).eq("is_active", True).limit(1).execute()
    if not job_res.data:
        return redirect_with_flash("/job-post", "কাজটি পাওয়া যায়নি!", "error")
    job = job_res.data[0]

    # একই ইউজার আগে করেছে কি না চেক
    dup = supabase.table("job_post_submissions").select("id").eq("job_id", job_id).eq("user_id", user["id"]).limit(1).execute()
    if dup.data:
        return redirect_with_flash("/job-post", "আপনি এই কাজটি আগেই সাবমিট করেছেন!", "error")

    # Approved + Pending মিলে Full হয়ে গেছে কি না চেক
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

    # ImgBB Load Balancer + Dummy Submit
    proof_url = None
    is_dummy = False
    if proof_image and proof_image.filename:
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
    
@router.get("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie("rush_token")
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

    txs = supabase.table("transactions").select("*").eq("user_id", user["id"]).order("created_at", desc=True).limit(50).execute().data or []
    task_subs = supabase.table("task_submissions").select("*, tasks(title, category)").eq("user_id", user["id"]).order("created_at", desc=True).limit(30).execute().data or []

    return render(request, "history.html", {
        "user": user,
        "transactions": txs,
        "task_submissions": task_subs,
    })


@router.get("/profile")
def profile_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    referrals = supabase.table("users").select("name, created_at").eq("referred_by", user["id"]).order("created_at", desc=True).execute().data or []
    comm_res = supabase.table("referral_commissions").select("amount").eq("referrer_id", user["id"]).execute().data or []
    total_ref_comm = sum(float(c["amount"]) for c in comm_res)

    base_url = str(request.base_url).rstrip("/")
    ref_link = f"{base_url}/join?ref={user['referral_code']}"

    return render(request, "profile.html", {
        "user": user,
        "referrals": referrals,
        "total_ref_comm": round(total_ref_comm, 2),
        "ref_link": ref_link,
    })


@router.post("/profile/update")
def profile_update(request: Request, name: str = Form(...), new_password: str = Form("")):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    update_data = {"name": name.strip()}
    if new_password.strip():
        update_data["password_hash"] = hash_password(new_password.strip())

    supabase.table("users").update(update_data).eq("id", user["id"]).execute()
    return redirect_with_flash("/profile", "প্রোফাইল আপডেট হয়েছে!", "success")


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

    # আগে সাবমিট করেছে কি না চেক
    existing = supabase.table("task_submissions").select("id").eq("task_id", task_id).eq("user_id", user["id"]).limit(1).execute()
    if existing.data:
        return redirect_with_flash(f"/task/{task_id}", "আপনি এই টাস্কটি আগেই সাবমিট করেছেন!", "error")

    # স্লট চেক
    if task.get("max_slots") and int(task["completed_slots"]) >= int(task["max_slots"]):
        return redirect_with_flash("/task", "দুঃখিত, এই টাস্কের স্লট পূর্ণ হয়ে গেছে!", "error")

    # ImgBB Load Balancer + Dummy Submit
    proof_url = None
    is_dummy = False
    if proof_image and proof_image.filename:
        img_bytes = await proof_image.read()
        if len(img_bytes) > 0:
            upload_result = await upload_to_imgbb(img_bytes)
            proof_url = upload_result["url"]
            is_dummy = upload_result["is_dummy"]

    supabase.table("task_submissions").insert({
        "task_id": task_id,
        "user_id": user["id"],
        "proof_text": proof_text.strip(),
        "proof_image_url": proof_url,
        "is_dummy_proof": is_dummy,
        "reward_amount": task["rate"],
        "status": "pending",
    }).execute()

    return redirect_with_flash(f"/task/{task_id}", "টাস্ক সফলভাবে সাবমিট হয়েছে! অ্যাডমিন রিভিউয়ের পর টাকা যোগ হবে।", "success")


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

    body = await request.json()
    watch_token = body.get("token", "")
    decoded = decode_jwt(watch_token)

    vid_res = supabase.table("youtube_videos").select("*").eq("id", video_id).eq("is_active", True).limit(1).execute()
    if not vid_res.data:
        return JSONResponse({"ok": False, "message": "ভিডিওটি পাওয়া যায়নি!"}, status_code=404)
    video = vid_res.data[0]

    # সার্ভার-সাইড ৪০ সেকেন্ড টাইম ভেরিফিকেশন
    req_sec = int(video.get("watch_seconds", 40))
    if not decoded or decoded.get("uid") != user["id"] or decoded.get("vid") != video_id:
        return JSONResponse({"ok": False, "message": "অবৈধ সেশন! আবার ভিডিও দেখুন।"}, status_code=400)
    if int(time.time()) - int(decoded.get("iat", 0)) < (req_sec - 2):
        return JSONResponse({"ok": False, "message": f"দয়া করে পুরো {req_sec} সেকেন্ড ভিডিও দেখুন!"}, status_code=400)

    # ডুপ্লিকেট ক্লেইম চেক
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

    # এক ইমেইল দুইবার সাবমিট ব্লক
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


# ========================
# ৭. Withdraw (/withdraw)
# ========================
@router.get("/withdraw")
def withdraw_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    history = supabase.table("withdrawals").select("*").eq("user_id", user["id"]).order("created_at", desc=True).execute().data or []
    return render(request, "withdraw.html", {"user": user, "history": history})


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

    settings = get_site_settings()
    min_w = float(settings.get("min_withdraw", 50.0))

    if amount < min_w:
        return redirect_with_flash("/withdraw", f"সর্বনিম্ন উইথড্র {min_w}৳!", "error")
    if float(user["balance"]) < amount:
        return redirect_with_flash("/withdraw", "আপনার অ্যাকাউন্টে পর্যাপ্ত ব্যালেন্স নেই!", "error")

    # ব্যালেন্স কেটে উইথড্র রিকোয়েস্ট তৈরি
    ok = update_user_balance(user["id"], -amount, "withdraw", f"উইথড্র রিকোয়েস্ট ({method}: {account_number})", is_earned=False)
    if not ok:
        return redirect_with_flash("/withdraw", "ব্যালেন্স আপডেটে সমস্যা হয়েছে!", "error")

    supabase.table("withdrawals").insert({
        "user_id": user["id"],
        "method": method,
        "account_number": account_number.strip(),
        "amount": round(amount, 2),
        "status": "pending",
    }).execute()

    return redirect_with_flash("/withdraw", "উইথড্র রিকোয়েস্ট পাঠানো হয়েছে! শীঘ্রই পেমেন্ট পাবেন।", "success")
