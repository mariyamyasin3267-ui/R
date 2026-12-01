from datetime import datetime, timezone
from fastapi import APIRouter, Request, Form
from fastapi.responses import RedirectResponse
from app.db import (
    supabase,
    get_current_user,
    get_site_settings,
    render,
    redirect_with_flash,
    extract_youtube_id,
    update_user_balance,
)

admin_router = APIRouter(prefix="/admin")


def require_admin(request: Request):
    user = get_current_user(request)
    if not user or user.get("role") != "admin":
        return None
    return user


@admin_router.get("")
def admin_dashboard(request: Request, tab: str = "overview"):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    users_count = len(supabase.table("users").select("id").execute().data or [])
    tasks = supabase.table("tasks").select("*").order("id", desc=True).execute().data or []
    videos = supabase.table("youtube_videos").select("*").order("id", desc=True).execute().data or []
    imgbb_keys = supabase.table("imgbb_api_keys").select("*").order("created_at", desc=True).execute().data or []

    task_subs = supabase.table("task_submissions").select("*, users(name, email), tasks(title)").eq("status", "pending").order("created_at", desc=True).execute().data or []
    gmail_subs = supabase.table("gmail_submissions").select("*, users(name, email)").eq("status", "pending").order("created_at", desc=True).execute().data or []
    fb_subs = supabase.table("fb_submissions").select("*, users(name, email)").eq("status", "pending").order("created_at", desc=True).execute().data or []
    withdrawals = supabase.table("withdrawals").select("*, users(name, email)").order("created_at", desc=True).limit(50).execute().data or []

    return render(request, "admin.html", {
        "user": admin,
        "tab": tab,
        "users_count": users_count,
        "tasks": tasks,
        "videos": videos,
        "imgbb_keys": imgbb_keys,
        "task_subs": task_subs,
        "gmail_subs": gmail_subs,
        "fb_subs": fb_subs,
        "withdrawals": withdrawals,
    })


# ---- Micro Task Add / Toggle / Delete ----
@admin_router.post("/tasks/add")
def admin_add_task(
    request: Request,
    title: str = Form(...),
    category: str = Form(...),
    description: str = Form(...),
    rate: float = Form(...),
    task_link: str = Form(""),
    typing_text: str = Form(""),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    supabase.table("tasks").insert({
        "title": title.strip(),
        "category": category,
        "description": description.strip(),
        "rate": rate,
        "task_link": task_link.strip(),
        "typing_text": typing_text.strip(),
    }).execute()
    return redirect_with_flash("/admin?tab=tasks", "নতুন টাস্ক যুক্ত হয়েছে!", "success")


@admin_router.post("/tasks/delete/{task_id}")
def admin_delete_task(request: Request, task_id: int):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("tasks").delete().eq("id", task_id).execute()
    return redirect_with_flash("/admin?tab=tasks", "টাস্ক ডিলিট হয়েছে!", "success")


# ---- Task Submission Approve / Reject ----
@admin_router.post("/submissions/{sub_id}/{action}")
def admin_task_sub_action(request: Request, sub_id: str, action: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("task_submissions").select("*").eq("id", sub_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/admin?tab=submissions", "সাবমিশন পাওয়া যায়নি!", "error")

    sub = res.data[0]
    if action == "approve":
        supabase.table("task_submissions").update({"status": "approved"}).eq("id", sub_id).execute()
        update_user_balance(sub["user_id"], float(sub["reward_amount"]), "task", f"টাস্ক #{sub['task_id']} অ্যাপ্রুভাল", ref_id=sub_id)
        t_res = supabase.table("tasks").select("completed_slots").eq("id", sub["task_id"]).limit(1).execute()
        if t_res.data:
            supabase.table("tasks").update({"completed_slots": int(t_res.data[0]["completed_slots"]) + 1}).eq("id", sub["task_id"]).execute()
        return redirect_with_flash("/admin?tab=submissions", "টাস্ক অ্যাপ্রুভ হয়েছে ও পেমেন্ট যুক্ত হয়েছে!", "success")
    else:
        supabase.table("task_submissions").update({"status": "rejected"}).eq("id", sub_id).execute()
        return redirect_with_flash("/admin?tab=submissions", "টাস্ক রিজেক্ট করা হয়েছে।", "success")


# ---- YouTube Video Add / Delete ----
@admin_router.post("/youtube/add")
def admin_add_youtube(request: Request, title: str = Form(...), video_url: str = Form(...), rate: float = Form(...)):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    yt_id = extract_youtube_id(video_url)
    supabase.table("youtube_videos").insert({
        "title": title.strip(),
        "video_url": video_url.strip(),
        "youtube_video_id": yt_id,
        "rate": rate,
        "watch_seconds": 40,
    }).execute()
    return redirect_with_flash("/admin?tab=youtube", "YouTube ভিডিও যুক্ত হয়েছে!", "success")


@admin_router.post("/youtube/delete/{video_id}")
def admin_delete_youtube(request: Request, video_id: int):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("youtube_videos").delete().eq("id", video_id).execute()
    return redirect_with_flash("/admin?tab=youtube", "ভিডিও ডিলিট হয়েছে!", "success")


# ---- Gmail & FB Sell Approve / Reject ----
@admin_router.post("/gmail/{sub_id}/{action}")
def admin_gmail_action(request: Request, sub_id: str, action: str, rate: float = Form(0)):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("gmail_submissions").select("*").eq("id", sub_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/admin?tab=accounts", "পাওয়া যায়নি!", "error")

    sub = res.data[0]
    pay_rate = rate if rate > 0 else float(sub["rate"])
    if action == "approve":
        supabase.table("gmail_submissions").update({"status": "approved", "rate": pay_rate}).eq("id", sub_id).execute()
        update_user_balance(sub["user_id"], pay_rate, "gmail_sell", f"Gmail সেল অ্যাপ্রুভ ({sub['gmail_address']})", ref_id=sub_id)
        return redirect_with_flash("/admin?tab=accounts", "Gmail অ্যাপ্রুভ ও পেমেন্ট যুক্ত হয়েছে!", "success")
    else:
        supabase.table("gmail_submissions").update({"status": "rejected"}).eq("id", sub_id).execute()
        return redirect_with_flash("/admin?tab=accounts", "Gmail রিজেক্ট হয়েছে।", "success")


@admin_router.post("/fb/{sub_id}/{action}")
def admin_fb_action(request: Request, sub_id: str, action: str, rate: float = Form(0)):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("fb_submissions").select("*").eq("id", sub_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/admin?tab=accounts", "পাওয়া যায়নি!", "error")

    sub = res.data[0]
    pay_rate = rate if rate > 0 else float(sub["rate"])
    if action == "approve":
        supabase.table("fb_submissions").update({"status": "approved", "rate": pay_rate}).eq("id", sub_id).execute()
        update_user_balance(sub["user_id"], pay_rate, "fb_sell", f"FB সেল অ্যাপ্রুভ ({sub['fb_identifier']})", ref_id=sub_id)
        return redirect_with_flash("/admin?tab=accounts", "FB আইডি অ্যাপ্রুভ ও পেমেন্ট যুক্ত হয়েছে!", "success")
    else:
        supabase.table("fb_submissions").update({"status": "rejected"}).eq("id", sub_id).execute()
        return redirect_with_flash("/admin?tab=accounts", "FB আইডি রিজেক্ট হয়েছে।", "success")


# ---- Withdraw Approve (+ 10% Referral Commission) / Reject (Refund) ----
@admin_router.post("/withdraw/{w_id}/{action}")
def admin_withdraw_action(request: Request, w_id: str, action: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("withdrawals").select("*").eq("id", w_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/admin?tab=withdrawals", "রিকোয়েস্ট পাওয়া যায়নি!", "error")

    w = res.data[0]
    amt = float(w["amount"])
    now_iso = datetime.now(timezone.utc).isoformat()

    if action == "approve":
        supabase.table("withdrawals").update({"status": "approved", "processed_at": now_iso}).eq("id", w_id).execute()
        u_res = supabase.table("users").select("referred_by, total_withdrawn, name").eq("id", w["user_id"]).limit(1).execute()
        if u_res.data:
            u = u_res.data[0]
            supabase.table("users").update({"total_withdrawn": round(float(u["total_withdrawn"]) + amt, 2)}).eq("id", w["user_id"]).execute()

            # রেফারার থাকলে ১০% উইথড্র কমিশন যুক্ত হবে
            if u.get("referred_by"):
                settings = get_site_settings()
                pct = float(settings.get("withdraw_commission_percent", 10.0))
                comm = round(amt * (pct / 100.0), 2)
                if comm > 0:
                    update_user_balance(
                        u["referred_by"],
                        comm,
                        "withdraw_commission",
                        f"{u['name']} এর উইথড্র থেকে {pct}% কমিশন",
                        ref_id=w_id,
                    )
                    supabase.table("referral_commissions").insert({
                        "referrer_id": u["referred_by"],
                        "referred_user_id": w["user_id"],
                        "commission_type": "withdraw_commission",
                        "amount": comm,
                        "withdrawal_id": w_id,
                    }).execute()

        return redirect_with_flash("/admin?tab=withdrawals", "উইথড্র অ্যাপ্রুভ ও ১০% রেফার কমিশন যুক্ত হয়েছে!", "success")
    else:
        supabase.table("withdrawals").update({"status": "rejected", "processed_at": now_iso}).eq("id", w_id).execute()
        update_user_balance(w["user_id"], amt, "admin_adjust", "উইথড্র রিজেক্ট হওয়ায় ব্যালেন্স রিফান্ড", ref_id=w_id, is_earned=False)
        return redirect_with_flash("/admin?tab=withdrawals", "উইথড্র রিজেক্ট হয়েছে এবং ব্যালেন্স ফেরত দেওয়া হয়েছে।", "success")


# ---- ImgBB API Keys (Load Balancer Management) & Settings ----
@admin_router.post("/imgbb/add")
def admin_add_imgbb(request: Request, label: str = Form(""), api_key: str = Form(...)):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    try:
        supabase.table("imgbb_api_keys").insert({"label": label.strip() or "ImgBB Key", "api_key": api_key.strip()}).execute()
        return redirect_with_flash("/admin?tab=settings", "ImgBB API Key যুক্ত হয়েছে!", "success")
    except Exception:
        return redirect_with_flash("/admin?tab=settings", "এই API Key টি আগেই যুক্ত আছে!", "error")


@admin_router.post("/imgbb/delete/{key_id}")
def admin_delete_imgbb(request: Request, key_id: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("imgbb_api_keys").delete().eq("id", key_id).execute()
    return redirect_with_flash("/admin?tab=settings", "ImgBB Key ডিলিট হয়েছে!", "success")


@admin_router.post("/settings")
def admin_update_settings(
    request: Request,
    referred_user_bonus: float = Form(10.0),
    referrer_bonus: float = Form(5.0),
    withdraw_commission_percent: float = Form(10.0),
    min_withdraw: float = Form(50.0),
    telegram_channel: str = Form("https://t.me/rushearn_official"),
    telegram_support: str = Form("https://t.me/rushearn_support"),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    supabase.table("site_settings").update({
        "referred_user_bonus": referred_user_bonus,
        "referrer_bonus": referrer_bonus,
        "withdraw_commission_percent": withdraw_commission_percent,
        "min_withdraw": min_withdraw,
        "telegram_channel": telegram_channel.strip(),
        "telegram_support": telegram_support.strip(),
    }).eq("id", 1).execute()
    return redirect_with_flash("/admin?tab=settings", "সাইট সেটিংস আপডেট হয়েছে!", "success")
