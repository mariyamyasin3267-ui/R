import re
import math
import random
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Request, Form, File, UploadFile
from fastapi.responses import RedirectResponse
from app.db import (
    supabase,
    get_current_user,
    get_site_settings,
    render,
    redirect_with_flash,
    extract_youtube_id,
    update_user_balance,
    upload_to_imgbb,
)

# নোট: /settings এবং /withdrawal সহ /admin/* সব রাউট সাপোর্ট করার জন্য prefix খালি রাখা হয়েছে
admin_router = APIRouter()


def require_admin(request: Request):
    user = get_current_user(request)
    if not user or user.get("role") != "admin":
        return None
    return user


def parse_vimeo_fb_embed(url: str) -> tuple[str, str]:
    clean = url.strip()
    if "vimeo.com" in clean.lower():
        m = re.search(r"vimeo\.com/(?:.*\/)?(\d+)", clean)
        vid = m.group(1) if m else ""
        embed = f"https://player.vimeo.com/video/{vid}?dnt=1" if vid else clean
        return "vimeo", embed
    encoded = urllib.parse.quote(clean, safe="")
    embed = f"https://www.facebook.com/plugins/video.php?href={encoded}&show_text=false"
    return "facebook", embed


# ========================
# ১. Admin Main Dashboard (/admin)
# ========================
@admin_router.get("/admin")
def admin_dashboard(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    bd_tz = timezone(timedelta(hours=6))
    now_bd = datetime.now(bd_tz)
    today_date = now_bd.date()
    yesterday_date = today_date - timedelta(days=1)

    today_start = datetime.combine(today_date, datetime.min.time(), tzinfo=bd_tz).astimezone(timezone.utc).isoformat()
    yesterday_start = datetime.combine(yesterday_date, datetime.min.time(), tzinfo=bd_tz).astimezone(timezone.utc).isoformat()

    # মেম্বার পরিসংখ্যান
    total_members_res = supabase.table("users").select("id", count="exact").execute()
    total_members = total_members_res.count if total_members_res.count is not None else len(total_members_res.data or [])

    today_members_res = supabase.table("users").select("id", count="exact").gte("created_at", today_start).execute()
    today_members = today_members_res.count if today_members_res.count is not None else len(today_members_res.data or [])

    yest_members_res = (
        supabase.table("users")
        .select("id", count="exact")
        .gte("created_at", yesterday_start)
        .lt("created_at", today_start)
        .execute()
    )
    yesterday_members = yest_members_res.count if yest_members_res.count is not None else len(yest_members_res.data or [])

    # টাস্ক সাবমিশন পরিসংখ্যান (Micro Task + Job Post)
    t_today_res = supabase.table("task_submissions").select("id", count="exact").gte("created_at", today_start).execute()
    j_today_res = supabase.table("job_post_submissions").select("id", count="exact").gte("created_at", today_start).execute()
    today_submissions = (t_today_res.count or 0) + (j_today_res.count or 0)

    t_yest_res = supabase.table("task_submissions").select("id", count="exact").gte("created_at", yesterday_start).lt("created_at", today_start).execute()
    j_yest_res = supabase.table("job_post_submissions").select("id", count="exact").gte("created_at", yesterday_start).lt("created_at", today_start).execute()
    yesterday_submissions = (t_yest_res.count or 0) + (j_yest_res.count or 0)

    # পেন্ডিং কাউন্ট (Quick Badges এর জন্য)
    pending_withdrawals = supabase.table("withdrawals").select("id", count="exact").eq("status", "pending").execute().count or 0
    pending_tasks = supabase.table("task_submissions").select("id", count="exact").eq("status", "pending").execute().count or 0
    pending_jobs = supabase.table("job_post_submissions").select("id", count="exact").eq("status", "pending").execute().count or 0
    pending_gmail = supabase.table("gmail_submissions").select("id", count="exact").eq("status", "pending").execute().count or 0
    pending_fb = supabase.table("fb_submissions").select("id", count="exact").eq("status", "pending").execute().count or 0
    pending_boost = supabase.table("boost_orders").select("id", count="exact").eq("status", "pending").execute().count or 0

    return render(request, "admin.html", {
        "user": admin,
        "total_members": total_members,
        "today_members": today_members,
        "yesterday_members": yesterday_members,
        "today_submissions": today_submissions,
        "yesterday_submissions": yesterday_submissions,
        "pending_withdrawals": pending_withdrawals,
        "pending_submissions": pending_tasks + pending_jobs,
        "pending_gmail": pending_gmail,
        "pending_fb": pending_fb,
        "pending_boost": pending_boost,
    })


# ========================
# ২. Global Notice, Video Links & Payment Panel (/settings ও /admin/settings)
# ========================
@admin_router.get("/settings")
@admin_router.get("/admin/settings")
def admin_settings_page(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    payment_methods = supabase.table("payment_methods").select("*").order("id", desc=False).execute().data or []
    site_videos = supabase.table("site_videos").select("*").order("id", desc=True).execute().data or []
    yt_videos = supabase.table("youtube_videos").select("*").order("id", desc=True).execute().data or []
    boost_orders = supabase.table("boost_orders").select("*, users(name, email), boost_packages(name, price)").eq("status", "pending").order("created_at", desc=True).execute().data or []
    reviews = supabase.table("reviews").select("*").eq("is_admin_created", True).order("custom_created_at", desc=True).execute().data or []

    return render(request, "admin_settings.html", {
        "user": admin,
        "payment_methods": payment_methods,
        "site_videos": site_videos,
        "yt_videos": yt_videos,
        "boost_orders": boost_orders,
        "reviews": reviews,
    })


@admin_router.post("/admin/settings/global")
def admin_update_global_settings(
    request: Request,
    global_notice: str = Form(""),
    payment_notice: str = Form(""),
    referred_user_bonus: float = Form(10.0),
    referrer_bonus: float = Form(5.0),
    withdraw_commission_percent: float = Form(10.0),
    free_min_withdraw: float = Form(300.0),
    free_withdraw_fee_percent: float = Form(2.0),
    free_required_refers: int = Form(4),
    gmail_rate: float = Form(15.0),
    fb_rate: float = Form(20.0),
    telegram_channel: str = Form("https://t.me/rushearn_official"),
    telegram_support: str = Form("https://t.me/rushearn_support"),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    payload = {
        "payment_notice": payment_notice.strip(),
        "referred_user_bonus": referred_user_bonus,
        "referrer_bonus": referrer_bonus,
        "withdraw_commission_percent": withdraw_commission_percent,
        "min_withdraw": free_min_withdraw,
        "free_min_withdraw": free_min_withdraw,
        "free_withdraw_fee_percent": free_withdraw_fee_percent,
        "free_required_refers": free_required_refers,
        "gmail_rate": gmail_rate,
        "fb_rate": fb_rate,
        "telegram_channel": telegram_channel.strip(),
        "telegram_support": telegram_support.strip(),
    }

    try:
        supabase.table("site_settings").update({**payload, "global_notice": global_notice.strip()}).eq("id", 1).execute()
    except Exception:
        # যদি global_notice / gmail_rate কলাম না থাকে, সেফ ফলব্যাক
        for k in ("gmail_rate", "fb_rate"):
            try:
                supabase.table("site_settings").update(payload).eq("id", 1).execute()
                break
            except Exception:
                payload.pop(k, None)

    return redirect_with_flash("/settings", "গ্লোবাল নোটিশ ও সেটিংস আপডেট হয়েছে!", "success")

# ========================
# ১১. Special Tasks Management (/admin/sp)
# ========================
SPECIAL_CATEGORIES = [
    "YouTube Subscribe",
    "YouTube Watch & Like",
    "Facebook Page Follow",
    "Facebook Post Share",
    "Telegram Channel Join",
    "Instagram Follow",
    "TikTok Follow & Like",
    "Google Map Review",
    "App Download & Review",
    "Website Visit",
    "Account Signup",
    "Survey / Easy Task",
]


@admin_router.get("/admin/sp")
def admin_special_page(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    tasks = supabase.table("special_tasks").select("*").order("id", desc=True).execute().data or []
    subs = (
        supabase.table("special_task_submissions")
        .select("*, users(name, email, uid_number), special_tasks(title, category)")
        .eq("status", "pending")
        .order("created_at", desc=False)
        .execute()
        .data or []
    )

    return render(request, "admin_sp.html", {
        "user": admin,
        "tasks": tasks,
        "subs": subs,
        "categories": SPECIAL_CATEGORIES,
    })

# ========================
# ১৪. Admin Review Management (/admin/review)
# ========================
@admin_router.get("/admin/review")
@admin_router.get("/admin/reviews")
def admin_review_page(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    public_reviews = (
        supabase.table("reviews")
        .select("*")
        .eq("is_admin_created", True)
        .order("custom_created_at", desc=True)
        .execute()
        .data or []
    )
    user_reviews = (
        supabase.table("reviews")
        .select("*")
        .eq("is_admin_created", False)
        .order("created_at", desc=True)
        .limit(30)
        .execute()
        .data or []
    )

    return render(request, "admin_review.html", {
        "user": admin,
        "public_reviews": public_reviews,
        "user_reviews": user_reviews,
    })


@admin_router.post("/admin/reviews/add")
async def admin_add_fake_review(
    request: Request,
    fake_name: str = Form(...),
    rating: int = Form(5),
    comment: str = Form(...),
    fake_date: str = Form(""),
    image_url_direct: str = Form(""),
    review_image: UploadFile = File(None),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    final_img = image_url_direct.strip()
    if review_image and review_image.filename:
        img_bytes = await review_image.read()
        if len(img_bytes) > 0:
            up = await upload_to_imgbb(img_bytes)
            if up.get("url"):
                final_img = up["url"]

    created_at_dt = datetime.now(timezone.utc)
    if fake_date.strip():
        try:
            created_at_dt = datetime.strptime(fake_date.strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            pass

    supabase.table("reviews").insert({
        "author_name": fake_name.strip(),
        "rating": max(1, min(5, int(rating))),
        "comment": comment.strip(),
        "image_url": final_img or None,
        "is_admin_created": True,
        "custom_created_at": created_at_dt.isoformat(),
    }).execute()

    return redirect_with_flash("/admin/review", "পাবলিক রিভিউ সফলভাবে পাবলিশ হয়েছে!", "success")


@admin_router.post("/admin/reviews/delete/{review_id}")
def admin_delete_review(request: Request, review_id: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("reviews").delete().eq("id", review_id).execute()
    return redirect_with_flash("/admin/review", "রিভিউ ডিলিট করা হয়েছে!", "success")

@admin_router.post("/admin/sp/add")
def admin_add_special_task(
    request: Request,
    title: str = Form(...),
    category: str = Form(...),
    rate: float = Form(...),
    task_link: str = Form(""),
    description: str = Form(""),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    supabase.table("special_tasks").insert({
        "title": title.strip(),
        "category": category.strip(),
        "rate": rate,
        "task_link": task_link.strip(),
        "description": description.strip() or "সহজ কাজটি সম্পন্ন করে স্ক্রিনশট দিন।",
    }).execute()
    return redirect_with_flash("/admin/sp", "নতুন Special Task যুক্ত হয়েছে!", "success")


@admin_router.post("/admin/sp/delete/{sp_id}")
def admin_delete_special_task(request: Request, sp_id: int):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("special_tasks").delete().eq("id", sp_id).execute()
    return redirect_with_flash("/admin/sp", "Special Task ডিলিট হয়েছে!", "success")


@admin_router.post("/admin/sp/submissions/{sub_id}/{action}")
def admin_special_sub_action(request: Request, sub_id: str, action: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("special_task_submissions").select("*").eq("id", sub_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/admin/sp", "সাবমিশন পাওয়া যায়নি!", "error")

    sub = res.data[0]
    if action == "approve":
        supabase.table("special_task_submissions").update({"status": "approved"}).eq("id", sub_id).execute()
        update_user_balance(sub["user_id"], float(sub["reward_amount"]), "special_task", f"Special Task #{sub['task_id']} অ্যাপ্রুভাল", ref_id=sub_id)
        return redirect_with_flash("/admin/sp", "Special Task অ্যাপ্রুভ ও পেমেন্ট যুক্ত হয়েছে!", "success")
    else:
        supabase.table("special_task_submissions").update({"status": "rejected"}).eq("id", sub_id).execute()
        return redirect_with_flash("/admin/sp", "Special Task রিজেক্ট করা হয়েছে।", "success")
        
@admin_router.post("/admin/payment-methods/update")
def admin_update_payment_method(
    request: Request,
    method_id: int = Form(...),
    account_number: str = Form(...),
    account_type: str = Form("Personal (Send Money)"),
    is_enabled: str = Form("off"),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    supabase.table("payment_methods").update({
        "account_number": account_number.strip(),
        "account_type": account_type.strip(),
        "is_enabled": is_enabled == "on",
    }).eq("id", method_id).execute()

    return redirect_with_flash("/settings", "পেমেন্ট গেটওয়ে আপডেট হয়েছে!", "success")
# ========================
# ১৪. Admin Review Management (/admin/review)
# ========================
@admin_router.get("/admin/review")
@admin_router.get("/admin/reviews")
def admin_review_page(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    public_reviews = (
        supabase.table("reviews")
        .select("*")
        .eq("is_admin_created", True)
        .order("custom_created_at", desc=True)
        .execute()
        .data or []
    )
    user_reviews = (
        supabase.table("reviews")
        .select("*")
        .eq("is_admin_created", False)
        .order("created_at", desc=True)
        .limit(30)
        .execute()
        .data or []
    )

    return render(request, "admin_review.html", {
        "user": admin,
        "public_reviews": public_reviews,
        "user_reviews": user_reviews,
    })


@admin_router.post("/admin/reviews/add")
async def admin_add_fake_review(
    request: Request,
    fake_name: str = Form(...),
    rating: int = Form(5),
    comment: str = Form(...),
    fake_date: str = Form(""),
    image_url_direct: str = Form(""),
    review_image: UploadFile = File(None),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    final_img = image_url_direct.strip()
    if review_image and review_image.filename:
        img_bytes = await review_image.read()
        if len(img_bytes) > 0:
            up = await upload_to_imgbb(img_bytes)
            if up.get("url"):
                final_img = up["url"]

    created_at_dt = datetime.now(timezone.utc)
    if fake_date.strip():
        try:
            created_at_dt = datetime.strptime(fake_date.strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            pass

    supabase.table("reviews").insert({
        "author_name": fake_name.strip(),
        "rating": max(1, min(5, int(rating))),
        "comment": comment.strip(),
        "image_url": final_img or None,
        "is_admin_created": True,
        "custom_created_at": created_at_dt.isoformat(),
    }).execute()

    return redirect_with_flash("/admin/review", "পাবলিক রিভিউ সফলভাবে পাবলিশ হয়েছে!", "success")


@admin_router.post("/admin/reviews/delete/{review_id}")
def admin_delete_review(request: Request, review_id: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("reviews").delete().eq("id", review_id).execute()
    return redirect_with_flash("/admin/review", "রিভিউ ডিলিট করা হয়েছে!", "success")

# ---- Vimeo / FB Video Links (/video) ----
@admin_router.post("/admin/site-videos/add")
def admin_add_site_video(
    request: Request,
    title: str = Form(...),
    video_url: str = Form(...),
    aspect_ratio: str = Form("16:9"),
    description: str = Form(""),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    platform, embed_url = parse_vimeo_fb_embed(video_url)
    ratio = aspect_ratio if aspect_ratio in ("16:9", "9:16") else "16:9"

    supabase.table("site_videos").insert({
        "title": title.strip(),
        "platform": platform,
        "video_url": video_url.strip(),
        "embed_url": embed_url,
        "aspect_ratio": ratio,
        "description": description.strip(),
    }).execute()
    return redirect_with_flash("/settings", "Vimeo/FB ভিডিও যুক্ত হয়েছে!", "success")

# ========================
# ১৩. YouTube Task Management (/admin/yt — শুধু লিংক ও রেট)
# ========================
@admin_router.get("/admin/yt")
def admin_yt_page(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    videos = supabase.table("youtube_videos").select("*").order("id", desc=True).execute().data or []
    claims = supabase.table("youtube_claims").select("video_id").execute().data or []
    claim_counts = {}
    for c in claims:
        vid = c["video_id"]
        claim_counts[vid] = claim_counts.get(vid, 0) + 1

    for v in videos:
        v["claim_count"] = claim_counts.get(v["id"], 0)

    return render(request, "admin_yt.html", {
        "user": admin,
        "videos": videos,
    })


@admin_router.post("/admin/yt/add")
async def admin_yt_add(
    request: Request,
    video_url: str = Form(...),
    rate: float = Form(...),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    import httpx
    clean_url = video_url.strip()
    yt_id = extract_youtube_id(clean_url)
    auto_title = f"YouTube Video ({yt_id})"

    # অটোমেটিক YouTube থেকে টাইটেল আনা (ফেইল করলে ফলব্যাক টাইটেল থাকবে)
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={yt_id}&format=json")
            if r.status_code == 200:
                t = r.json().get("title")
                if t:
                    auto_title = t[:250]
    except Exception:
        pass

    supabase.table("youtube_videos").insert({
        "title": auto_title,
        "video_url": clean_url,
        "youtube_video_id": yt_id,
        "rate": rate,
        "watch_seconds": 40,
    }).execute()

    return redirect_with_flash("/admin/yt", "YouTube ভিডিও যুক্ত হয়েছে!", "success")


@admin_router.post("/admin/yt/delete/{video_id}")
def admin_yt_delete(request: Request, video_id: int):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("youtube_videos").delete().eq("id", video_id).execute()
    return redirect_with_flash("/admin/yt", "YouTube ভিডিও ডিলিট হয়েছে!", "success")
    
@admin_router.post("/admin/site-videos/delete/{vid_id}")
def admin_delete_site_video(request: Request, vid_id: int):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("site_videos").delete().eq("id", vid_id).execute()
    return redirect_with_flash("/settings", "ভিডিও ডিলিট করা হয়েছে!", "success")


# ---- YouTube 40s Reward Videos (/youtube) ----
@admin_router.post("/admin/youtube/add")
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
    return redirect_with_flash("/settings", "YouTube ৪০ সেকেন্ডের ভিডিও যুক্ত হয়েছে!", "success")


@admin_router.post("/admin/youtube/delete/{video_id}")
def admin_delete_youtube(request: Request, video_id: int):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("youtube_videos").delete().eq("id", video_id).execute()
    return redirect_with_flash("/settings", "YouTube ভিডিও ডিলিট হয়েছে!", "success")


# ========================
# ৩. Withdrawal Management (/withdrawal ও /admin/withdrawal)
#    20 per page, Reject গুলো হাইড, প্রতি ইউজার কতবার Reject হয়েছে তা দেখাবে
# ========================
@admin_router.get("/withdrawal")
@admin_router.get("/admin/withdrawal")
def admin_withdrawal_page(request: Request, page: int = 1, status: str = "all"):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    per_page = 20
    page = max(1, page)
    start = (page - 1) * per_page
    end = start + per_page - 1

    # প্রতি ইউজার মোট কতবার Reject হয়েছে তার হিসাব বের করা
    rej_rows = supabase.table("withdrawals").select("user_id").eq("status", "rejected").execute().data or []
    reject_counts = {}
    for r in rej_rows:
        uid = r["user_id"]
        reject_counts[uid] = reject_counts.get(uid, 0) + 1

    # Reject হওয়াগুলো হাইড থাকবে (শুধু pending এবং approved দেখাবে)
    query = supabase.table("withdrawals").select("*, users(name, email, uid_number)", count="exact").neq("status", "rejected")
    if status in ("pending", "approved"):
        query = query.eq("status", status)

    res = query.order("created_at", desc=True).range(start, end).execute()
    withdrawals = res.data or []
    total_items = res.count if res.count is not None else len(withdrawals)
    total_pages = max(1, math.ceil(total_items / per_page))

    for w in withdrawals:
        w["user_reject_count"] = reject_counts.get(w["user_id"], 0)

    return render(request, "admin_withdrawal.html", {
        "user": admin,
        "withdrawals": withdrawals,
        "page": page,
        "total_pages": total_pages,
        "total_items": total_items,
        "active_status": status,
    })


@admin_router.post("/admin/withdraw/{w_id}/{action}")
async def admin_withdraw_action(
    request: Request,
    w_id: str,
    action: str,
    proof_url_direct: str = Form(""),
    proof_image: UploadFile = File(None),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("withdrawals").select("*").eq("id", w_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/withdrawal", "রিকোয়েস্ট পাওয়া যায়নি বা আগেই প্রসেস হয়েছে!", "error")

    w = res.data[0]
    amt = float(w["amount"])
    now_iso = datetime.now(timezone.utc).isoformat()

    if action == "approve":
        final_proof_url = proof_url_direct.strip()
        if proof_image and proof_image.filename:
            img_bytes = await proof_image.read()
            if len(img_bytes) > 0:
                up = await upload_to_imgbb(img_bytes)
                if up.get("url"):
                    final_proof_url = up["url"]

        update_payload = {
            "status": "approved",
            "processed_at": now_iso,
        }
        if final_proof_url:
            update_payload["proof_image_url"] = final_proof_url

        try:
            supabase.table("withdrawals").update(update_payload).eq("id", w_id).execute()
        except Exception:
            update_payload.pop("proof_image_url", None)
            supabase.table("withdrawals").update(update_payload).eq("id", w_id).execute()

        u_res = supabase.table("users").select("referred_by, total_withdrawn, name").eq("id", w["user_id"]).limit(1).execute()
        if u_res.data:
            u = u_res.data[0]
            supabase.table("users").update({"total_withdrawn": round(float(u["total_withdrawn"]) + amt, 2)}).eq("id", w["user_id"]).execute()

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

        msg = "উইথড্র অ্যাপ্রুভ ও পেমেন্ট প্রুফ যুক্ত হয়েছে!" if final_proof_url else "উইথড্র অ্যাপ্রুভ ও ১০% রেফার কমিশন যুক্ত হয়েছে!"
        return redirect_with_flash("/withdrawal", msg, "success")

    else:
        supabase.table("withdrawals").update({"status": "rejected", "processed_at": now_iso}).eq("id", w_id).execute()
        update_user_balance(w["user_id"], amt, "admin_adjust", "উইথড্র রিজেক্ট হওয়ায় ব্যালেন্স রিফান্ড", ref_id=w_id, is_earned=False)
        return redirect_with_flash("/withdrawal", "উইথড্র রিজেক্ট ও হাইড করা হয়েছে (ব্যালেন্স রিফান্ড সম্পন্ন)।", "success")
        
# ========================
# ৪. Pending Gmail Sell (/admin/gmail)
#    Instant Copy, Reject করলে আর দেখাবে না
# ========================
@admin_router.get("/admin/gmail")
def admin_gmail_page(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    gmail_subs = (
        supabase.table("gmail_submissions")
        .select("*, users(name, email, uid_number)")
        .eq("status", "pending")
        .order("created_at", desc=False)
        .execute()
        .data or []
    )

    return render(request, "admin_gmail.html", {
        "user": admin,
        "gmail_subs": gmail_subs,
    })


@admin_router.post("/admin/gmail/{sub_id}/{action}")
def admin_gmail_action(request: Request, sub_id: str, action: str, rate: float = Form(0)):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("gmail_submissions").select("*").eq("id", sub_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/admin/gmail", "পাওয়া যায়নি!", "error")

    sub = res.data[0]
    pay_rate = rate if rate > 0 else float(sub["rate"])
    if action == "approve":
        supabase.table("gmail_submissions").update({"status": "approved", "rate": pay_rate}).eq("id", sub_id).execute()
        update_user_balance(sub["user_id"], pay_rate, "gmail_sell", f"Gmail সেল অ্যাপ্রুভ ({sub['gmail_address']})", ref_id=sub_id)
        return redirect_with_flash("/admin/gmail", "Gmail অ্যাপ্রুভ ও পেমেন্ট যুক্ত হয়েছে!", "success")
    else:
        supabase.table("gmail_submissions").update({"status": "rejected"}).eq("id", sub_id).execute()
        return redirect_with_flash("/admin/gmail", "Gmail রিজেক্ট করা হয়েছে (লিস্ট থেকে সরানো হয়েছে)।", "success")


# ========================
# ৫. Pending FB Sell (/admin/fb)
#    Instant Copy, Reject করলে আর দেখাবে না
# ========================
@admin_router.get("/admin/fb")
def admin_fb_page(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    fb_subs = (
        supabase.table("fb_submissions")
        .select("*, users(name, email, uid_number)")
        .eq("status", "pending")
        .order("created_at", desc=False)
        .execute()
        .data or []
    )

    return render(request, "admin_fb.html", {
        "user": admin,
        "fb_subs": fb_subs,
    })


@admin_router.post("/admin/fb/{sub_id}/{action}")
def admin_fb_action(request: Request, sub_id: str, action: str, rate: float = Form(0)):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("fb_submissions").select("*").eq("id", sub_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/admin/fb", "পাওয়া যায়নি!", "error")

    sub = res.data[0]
    pay_rate = rate if rate > 0 else float(sub["rate"])
    if action == "approve":
        supabase.table("fb_submissions").update({"status": "approved", "rate": pay_rate}).eq("id", sub_id).execute()
        update_user_balance(sub["user_id"], pay_rate, "fb_sell", f"FB সেল অ্যাপ্রুভ ({sub['fb_identifier']})", ref_id=sub_id)
        return redirect_with_flash("/admin/fb", "FB আইডি অ্যাপ্রুভ ও পেমেন্ট যুক্ত হয়েছে!", "success")
    else:
        supabase.table("fb_submissions").update({"status": "rejected"}).eq("id", sub_id).execute()
        return redirect_with_flash("/admin/fb", "FB আইডি রিজেক্ট করা হয়েছে (লিস্ট থেকে সরানো হয়েছে)।", "success")


# ========================
# ৬. Task Management (/admin/task)
#    Add Task, View Tasks, Edit Task + FB Job Posts
# ========================
@admin_router.get("/admin/task")
def admin_task_page(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    tasks = supabase.table("tasks").select("*").order("id", desc=True).execute().data or []
    job_posts = supabase.table("job_posts").select("*").order("id", desc=True).execute().data or []
    all_job_subs = supabase.table("job_post_submissions").select("job_id, status").execute().data or []
    for jp in job_posts:
        jp["approved_count"] = sum(1 for s in all_job_subs if s["job_id"] == jp["id"] and s["status"] == "approved")
        jp["pending_count"] = sum(1 for s in all_job_subs if s["job_id"] == jp["id"] and s["status"] == "pending")

    return render(request, "admin_task.html", {
        "user": admin,
        "tasks": tasks,
        "job_posts": job_posts,
    })
    
# ========================
# ১২. Drive Offer & Recharge Management (/admin/drive)
# ========================
@admin_router.get("/admin/drive")
def admin_drive_page(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    packages = supabase.table("drive_packages").select("*").order("id", desc=True).execute().data or []
    pending_orders = (
        supabase.table("drive_orders")
        .select("*, users(name, email, uid_number), drive_packages(title)")
        .eq("status", "pending")
        .order("created_at", desc=False)
        .execute()
        .data or []
    )

    return render(request, "admin_drive.html", {
        "user": admin,
        "packages": packages,
        "pending_orders": pending_orders,
    })


@admin_router.post("/admin/drive/packages/add")
def admin_add_drive_package(
    request: Request,
    operator: str = Form(...),
    title: str = Form(...),
    offer_price: float = Form(...),
    regular_price: str = Form(""),
    validity: str = Form("৩০ দিন"),
    description: str = Form(""),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    reg_val = float(regular_price) if regular_price.strip() else None
    supabase.table("drive_packages").insert({
        "operator": operator.strip(),
        "title": title.strip(),
        "offer_price": offer_price,
        "regular_price": reg_val,
        "validity": validity.strip() or "৩০ দিন",
        "description": description.strip(),
    }).execute()
    return redirect_with_flash("/admin/drive", "নতুন ড্রাইভ প্যাকেজ পাবলিশ হয়েছে!", "success")


@admin_router.post("/admin/drive/packages/delete/{pkg_id}")
def admin_delete_drive_package(request: Request, pkg_id: int):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("drive_packages").delete().eq("id", pkg_id).execute()
    return redirect_with_flash("/admin/drive", "ড্রাইভ প্যাকেজ ডিলিট হয়েছে!", "success")


@admin_router.post("/admin/drive/orders/{order_id}/{action}")
def admin_drive_order_action(request: Request, order_id: str, action: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("drive_orders").select("*").eq("id", order_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/admin/drive", "অর্ডার পাওয়া যায়নি!", "error")

    new_status = "approved" if action == "approve" else "rejected"
    supabase.table("drive_orders").update({"status": new_status}).eq("id", order_id).execute()
    msg = "অর্ডার সফলভাবে সম্পন্ন (Approved) হয়েছে!" if action == "approve" else "অর্ডার রিজেক্ট করা হয়েছে।"
    return redirect_with_flash("/admin/drive", msg, "success")

# ---- টাস্ক যুক্ত করার সময় টাইপিং ইমেজ আপলোড হ্যান্ডলার ----
@admin_router.post("/admin/task/add")
async def admin_add_task(
    request: Request,
    title: str = Form(...),
    category: str = Form(...),
    description: str = Form(...),
    rate: float = Form(...),
    task_link: str = Form(""),
    typing_text: str = Form(""),
    typing_image_url_fallback: str = Form(""),
    typing_image: UploadFile = File(None),
    max_slots: str = Form(""),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    typing_img = typing_image_url_fallback.strip()
    if typing_image and typing_image.filename:
        img_bytes = await typing_image.read()
        if len(img_bytes) > 0:
            up = await upload_to_imgbb(img_bytes)
            if up.get("url"):
                typing_img = up["url"]

    slots_val = int(max_slots) if max_slots.strip().isdigit() and int(max_slots) > 0 else None
    supabase.table("tasks").insert({
        "title": title.strip(),
        "category": category,
        "description": description.strip(),
        "rate": rate,
        "task_link": task_link.strip(),
        "typing_text": typing_text.strip(),
        "typing_image_url": typing_img or None,
        "max_slots": slots_val,
    }).execute()
    return redirect_with_flash("/admin/task", "নতুন টাস্ক যুক্ত হয়েছে!", "success")


# ---- টাস্ক এডিট করার হ্যান্ডলার ----
@admin_router.post("/admin/task/edit/{task_id}")
async def admin_edit_task(
    request: Request,
    task_id: int,
    title: str = Form(...),
    category: str = Form(...),
    description: str = Form(...),
    rate: float = Form(...),
    task_link: str = Form(""),
    typing_text: str = Form(""),
    typing_image_url_fallback: str = Form(""),
    typing_image: UploadFile = File(None),
    max_slots: str = Form(""),
    is_active: str = Form("on"),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    update_payload = {
        "title": title.strip(),
        "category": category,
        "description": description.strip(),
        "rate": rate,
        "task_link": task_link.strip(),
        "typing_text": typing_text.strip(),
        "max_slots": int(max_slots) if max_slots.strip().isdigit() and int(max_slots) > 0 else None,
        "is_active": is_active == "on",
    }

    if typing_image and typing_image.filename:
        img_bytes = await typing_image.read()
        if len(img_bytes) > 0:
            up = await upload_to_imgbb(img_bytes)
            if up.get("url"):
                update_payload["typing_image_url"] = up["url"]
    elif typing_image_url_fallback.strip():
        update_payload["typing_image_url"] = typing_image_url_fallback.strip()

    supabase.table("tasks").update(update_payload).eq("id", task_id).execute()
    return redirect_with_flash("/admin/task", "টাস্ক সফলভাবে এডিট হয়েছে!", "success")
    
@admin_router.post("/admin/task/delete/{task_id}")
def admin_delete_task(request: Request, task_id: int):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("tasks").delete().eq("id", task_id).execute()
    return redirect_with_flash("/admin/task", "টাস্ক ডিলিট হয়েছে!", "success")


# ---- FB Group Job Posts Add / Delete ----
@admin_router.post("/admin/job-posts/add")
async def admin_add_job_post(
    request: Request,
    title: str = Form(...),
    caption: str = Form(...),
    total_needed: int = Form(...),
    reward: float = Form(...),
    image_url_fallback: str = Form(""),
    post_image: UploadFile = File(None),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    final_img_url = image_url_fallback.strip()
    if post_image and post_image.filename:
        img_bytes = await post_image.read()
        if len(img_bytes) > 0:
            up = await upload_to_imgbb(img_bytes)
            if up.get("url"):
                final_img_url = up["url"]

    if not final_img_url:
        return redirect_with_flash("/admin/task", "ImgBB API Key যুক্ত করুন অথবা ছবির ডাইরেক্ট লিংক দিন!", "error")

    supabase.table("job_posts").insert({
        "title": title.strip(),
        "caption": caption.strip(),
        "image_url": final_img_url,
        "total_needed": total_needed,
        "reward": reward,
    }).execute()
    return redirect_with_flash("/admin/task", "নতুন FB Job Post যুক্ত হয়েছে!", "success")


@admin_router.post("/admin/job-posts/delete/{job_id}")
def admin_delete_job_post(request: Request, job_id: int):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("job_posts").delete().eq("id", job_id).execute()
    return redirect_with_flash("/admin/task", "Job Post ডিলিট হয়েছে!", "success")


# ========================
# ৭. All Submissions, Bulk Approve & 50-এর মধ্যে Random 5 Reject (/admin/submit)
# ========================
@admin_router.get("/admin/submit")
def admin_submit_page(request: Request, status: str = "pending"):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    t_query = supabase.table("task_submissions").select("*, users(name, email, uid_number), tasks(title, category)")
    if status in ("pending", "approved", "rejected"):
        t_query = t_query.eq("status", status)
    task_subs = t_query.order("created_at", desc=False).limit(100).execute().data or []

    j_query = supabase.table("job_post_submissions").select("*, users(name, email, uid_number), job_posts(title)")
    if status in ("pending", "approved", "rejected"):
        j_query = j_query.eq("status", status)
    job_subs = j_query.order("created_at", desc=False).limit(100).execute().data or []

    return render(request, "admin_submit.html", {
        "user": admin,
        "task_subs": task_subs,
        "job_subs": job_subs,
        "active_status": status,
    })


def _approve_single_task_sub(sub: dict):
    supabase.table("task_submissions").update({"status": "approved"}).eq("id", sub["id"]).execute()
    update_user_balance(sub["user_id"], float(sub["reward_amount"]), "task", f"টাস্ক #{sub['task_id']} অ্যাপ্রুভাল", ref_id=sub["id"])
    t_res = supabase.table("tasks").select("completed_slots").eq("id", sub["task_id"]).limit(1).execute()
    if t_res.data:
        supabase.table("tasks").update({"completed_slots": int(t_res.data[0]["completed_slots"]) + 1}).eq("id", sub["task_id"]).execute()


@admin_router.post("/admin/submissions/{sub_id}/{action}")
def admin_task_sub_action(request: Request, sub_id: str, action: str, admin_note: str = Form("")):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("task_submissions").select("*").eq("id", sub_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/admin/submit", "সাবমিশন পাওয়া যায়নি!", "error")

    sub = res.data[0]
    if action == "approve":
        _approve_single_task_sub(sub)
        return redirect_with_flash("/admin/submit", "টাস্ক অ্যাপ্রুভ হয়েছে!", "success")
    else:
        supabase.table("task_submissions").update({
            "status": "rejected",
            "admin_note": admin_note.strip() or "সঠিক প্রুফ পাওয়া যায়নি",
        }).eq("id", sub_id).execute()
        return redirect_with_flash("/admin/submit", "টাস্ক রিজেক্ট করা হয়েছে।", "success")


@admin_router.post("/admin/submit/bulk-approve")
def admin_bulk_approve_tasks(request: Request, sub_ids: List[str] = Form(default=[])):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    if not sub_ids:
        return redirect_with_flash("/admin/submit", "অ্যাপ্রুভ করার জন্য কমপক্ষে একটি সাবমিশন সিলেক্ট করুন!", "error")

    res = supabase.table("task_submissions").select("*").in_("id", sub_ids).eq("status", "pending").execute()
    rows = res.data or []
    for sub in rows:
        _approve_single_task_sub(sub)

    return redirect_with_flash("/admin/submit", f"মোট {len(rows)}টি টাস্ক একসাথে অ্যাপ্রুভ হয়েছে!", "success")


@admin_router.post("/admin/submit/random-batch")
def admin_random_reject_5_of_50(
    request: Request,
    batch_size: int = Form(50),
    reject_count: int = Form(5),
    approve_rest: str = Form("yes"),
):
    """
    সর্বোচ্চ ৫০টি (batch_size) পেন্ডিং সাবমিশন থেকে র‍্যান্ডম ৫টি (reject_count) Reject করবে
    এবং বাকিগুলো (৪৫টি) অটোমেটিক Approve করবে!
    """
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = (
        supabase.table("task_submissions")
        .select("*")
        .eq("status", "pending")
        .order("created_at", desc=False)
        .limit(max(1, min(100, batch_size)))
        .execute()
    )
    batch = res.data or []
    if not batch:
        return redirect_with_flash("/admin/submit", "কোনো পেন্ডিং টাস্ক সাবমিশন নেই!", "error")

    actual_reject_num = min(reject_count, len(batch))
    to_reject = random.sample(batch, actual_reject_num)
    reject_ids = {r["id"] for r in to_reject}

    for r in to_reject:
        supabase.table("task_submissions").update({
            "status": "rejected",
            "admin_note": "ভেরিফিকেশনে প্রুফ অসম্পূর্ণ পাওয়া গেছে",
        }).eq("id", r["id"]).execute()

    approved_cnt = 0
    if approve_rest == "yes":
        for sub in batch:
            if sub["id"] not in reject_ids:
                _approve_single_task_sub(sub)
                approved_cnt += 1

    msg = f"ব্যাচ প্রসেস সম্পন্ন: {actual_reject_num}টি র‍্যান্ডম রিজেক্ট এবং {approved_cnt}টি অ্যাপ্রুভ করা হয়েছে!"
    return redirect_with_flash("/admin/submit", msg, "success")


@admin_router.post("/admin/job-submissions/{sub_id}/{action}")
def admin_job_sub_action(request: Request, sub_id: str, action: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("job_post_submissions").select("*").eq("id", sub_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/admin/submit", "সাবমিশন পাওয়া যায়নি!", "error")

    sub = res.data[0]
    if action == "approve":
        supabase.table("job_post_submissions").update({"status": "approved"}).eq("id", sub_id).execute()
        update_user_balance(sub["user_id"], float(sub["reward_amount"]), "job_post", f"Job Post #{sub['job_id']} অ্যাপ্রুভাল", ref_id=sub_id)
        return redirect_with_flash("/admin/submit", "Job Post অ্যাপ্রুভ ও পেমেন্ট যুক্ত হয়েছে!", "success")
    else:
        supabase.table("job_post_submissions").update({"status": "rejected"}).eq("id", sub_id).execute()
        return redirect_with_flash("/admin/submit", "Job Post রিজেক্ট করা হয়েছে—স্লট খালি হয়েছে।", "success")


# ========================
# ৮. ImgBB API Management (/admin/imgbb)
# ========================
@admin_router.get("/admin/imgbb")
def admin_imgbb_page(request: Request):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    keys = supabase.table("imgbb_api_keys").select("*").order("usage_count", desc=False).execute().data or []
    return render(request, "admin_imgbb.html", {"user": admin, "keys": keys})


@admin_router.post("/admin/imgbb/add")
def admin_add_imgbb(request: Request, label: str = Form(""), api_key: str = Form(...)):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    try:
        supabase.table("imgbb_api_keys").insert({
            "label": label.strip() or "ImgBB Key",
            "api_key": api_key.strip(),
        }).execute()
        return redirect_with_flash("/admin/imgbb", "ImgBB API Key যুক্ত হয়েছে!", "success")
    except Exception:
        return redirect_with_flash("/admin/imgbb", "এই API Key টি আগেই যুক্ত আছে!", "error")


@admin_router.post("/admin/imgbb/toggle/{key_id}")
def admin_toggle_imgbb(request: Request, key_id: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    res = supabase.table("imgbb_api_keys").select("is_active").eq("id", key_id).limit(1).execute()
    if res.data:
        new_state = not bool(res.data[0]["is_active"])
        supabase.table("imgbb_api_keys").update({"is_active": new_state}).eq("id", key_id).execute()
    return redirect_with_flash("/admin/imgbb", "API Key স্ট্যাটাস পরিবর্তন হয়েছে!", "success")


@admin_router.post("/admin/imgbb/reset/{key_id}")
def admin_reset_imgbb(request: Request, key_id: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("imgbb_api_keys").update({"fail_count": 0, "usage_count": 0}).eq("id", key_id).execute()
    return redirect_with_flash("/admin/imgbb", "Usage ও Fail কাউন্ট রিসেট হয়েছে!", "success")


@admin_router.post("/admin/imgbb/delete/{key_id}")
def admin_delete_imgbb(request: Request, key_id: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("imgbb_api_keys").delete().eq("id", key_id).execute()
    return redirect_with_flash("/admin/imgbb", "ImgBB Key ডিলিট হয়েছে!", "success")


# ========================
# ৯. User Management (/admin/user)
#    Search, Delete, Add/Deduct Balance, Ban, 50 Pre/Next Pagination
# ========================
@admin_router.get("/admin/user")
def admin_user_page(request: Request, q: str = "", page: int = 1):
    admin = require_admin(request)
    if not admin:
        return redirect_with_flash("/app", "অ্যাডমিন অ্যাক্সেস নেই!", "error")

    per_page = 50
    page = max(1, page)
    start = (page - 1) * per_page
    end = start + per_page - 1

    query = supabase.table("users").select("*", count="exact")
    clean_q = q.strip()
    if clean_q:
        if clean_q.isdigit():
            query = query.or_(f"name.ilike.%{clean_q}%,email.ilike.%{clean_q}%,uid_number.eq.{int(clean_q)}")
        else:
            query = query.or_(f"name.ilike.%{clean_q}%,email.ilike.%{clean_q}%,referral_code.ilike.%{clean_q}%")

    res = query.order("created_at", desc=True).range(start, end).execute()
    users = res.data or []
    total_users = res.count if res.count is not None else len(users)
    total_pages = max(1, math.ceil(total_users / per_page))

    return render(request, "admin_user.html", {
        "user": admin,
        "users": users,
        "q": clean_q,
        "page": page,
        "total_pages": total_pages,
        "total_users": total_users,
    })


@admin_router.post("/admin/user/{target_id}/balance")
def admin_user_balance(
    request: Request,
    target_id: str,
    amount: float = Form(...),
    action_type: str = Form("add"),
    note: str = Form("অ্যাডমিন ব্যালেন্স আপডেট"),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    if amount <= 0:
        return redirect_with_flash("/admin/user", "সঠিক পরিমাণ লিখুন!", "error")

    delta = amount if action_type == "add" else -amount
    ok = update_user_balance(
        target_id,
        delta,
        "admin_adjust",
        note.strip() or "অ্যাডমিন ব্যালেন্স অ্যাডজাস্ট",
        is_earned=(action_type == "add"),
    )
    if not ok:
        return redirect_with_flash("/admin/user", "ব্যালেন্স আপডেট করা যায়নি (ব্যালেন্স মাইনাস হতে পারবে না)!", "error")
    return redirect_with_flash("/admin/user", f"ইউজারের ব্যালেন্সে {delta:+.2f}৳ আপডেট হয়েছে!", "success")


@admin_router.post("/admin/user/{target_id}/toggle-ban")
def admin_user_toggle_ban(request: Request, target_id: str):
    admin = require_admin(request)
    if not admin:
        return RedirectResponse("/app", status_code=303)
    if str(admin["id"]) == str(target_id):
        return redirect_with_flash("/admin/user", "নিজেকে ব্যান করা যাবে না!", "error")

    res = supabase.table("users").select("is_banned").eq("id", target_id).limit(1).execute()
    if res.data:
        new_ban = not bool(res.data[0]["is_banned"])
        supabase.table("users").update({"is_banned": new_ban}).eq("id", target_id).execute()
    return redirect_with_flash("/admin/user", "ইউজারের ব্যান স্ট্যাটাস পরিবর্তন হয়েছে!", "success")


@admin_router.post("/admin/user/{target_id}/delete")
def admin_user_delete(request: Request, target_id: str):
    admin = require_admin(request)
    if not admin:
        return RedirectResponse("/app", status_code=303)
    if str(admin["id"]) == str(target_id):
        return redirect_with_flash("/admin/user", "নিজের অ্যাডমিন অ্যাকাউন্ট ডিলিট করা যাবে না!", "error")

    supabase.table("users").delete().eq("id", target_id).execute()
    return redirect_with_flash("/admin/user", "ইউজার সম্পূর্ণ ডিলিট হয়েছে!", "success")


# ========================
# ১০. Boost Orders ও Fake Reviews ম্যানেজমেন্ট
# ========================
@admin_router.post("/admin/boost-orders/{order_id}/{action}")
def admin_boost_order_action(request: Request, order_id: str, action: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    res = supabase.table("boost_orders").select("*, boost_packages(*)").eq("id", order_id).limit(1).execute()
    if not res.data or res.data[0]["status"] != "pending":
        return redirect_with_flash("/settings", "অর্ডার পাওয়া যায়নি!", "error")

    order = res.data[0]
    if action == "approve":
        pkg = order["boost_packages"]
        now_utc = datetime.now(timezone.utc)
        exp_utc = now_utc + timedelta(days=int(pkg["validity_days"]))

        supabase.table("boost_orders").update({"status": "approved"}).eq("id", order_id).execute()
        supabase.table("user_boosts").update({"is_active": False}).eq("user_id", order["user_id"]).execute()
        supabase.table("user_boosts").insert({
            "user_id": order["user_id"],
            "package_id": order["package_id"],
            "started_at": now_utc.isoformat(),
            "expires_at": exp_utc.isoformat(),
            "is_active": True,
        }).execute()
        return redirect_with_flash("/settings", f"Boost প্যাকেজ ({pkg['name']}) অ্যাক্টিভ হয়েছে!", "success")
    else:
        supabase.table("boost_orders").update({"status": "rejected"}).eq("id", order_id).execute()
        return redirect_with_flash("/settings", "Boost অর্ডার রিজেক্ট করা হয়েছে।", "success")


@admin_router.post("/admin/reviews/add")
async def admin_add_fake_review(
    request: Request,
    fake_name: str = Form(...),
    rating: int = Form(5),
    comment: str = Form(...),
    fake_date: str = Form(""),
    image_url_direct: str = Form(""),
    review_image: UploadFile = File(None),
):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)

    final_img = image_url_direct.strip()
    if review_image and review_image.filename:
        img_bytes = await review_image.read()
        if len(img_bytes) > 0:
            up = await upload_to_imgbb(img_bytes)
            if up.get("url"):
                final_img = up["url"]

    created_at_dt = datetime.now(timezone.utc)
    if fake_date.strip():
        try:
            created_at_dt = datetime.strptime(fake_date.strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            pass

    supabase.table("reviews").insert({
        "author_name": fake_name.strip(),
        "rating": max(1, min(5, int(rating))),
        "comment": comment.strip(),
        "image_url": final_img or None,
        "is_admin_created": True,
        "custom_created_at": created_at_dt.isoformat(),
    }).execute()

    return redirect_with_flash("/settings", "পাবলিক রিভিউ পাবলিশ হয়েছে!", "success")


@admin_router.post("/admin/reviews/delete/{review_id}")
def admin_delete_review(request: Request, review_id: str):
    if not require_admin(request):
        return RedirectResponse("/app", status_code=303)
    supabase.table("reviews").delete().eq("id", review_id).execute()
    return redirect_with_flash("/settings", "রিভিউ ডিলিট করা হয়েছে!", "success")
