import base64
import json
from fastapi import FastAPI, Request
from app.routes import router as user_router
from app.admin import admin_router

app = FastAPI(title="RushEarn")


@app.middleware("http")
async def flash_middleware(request: Request, call_next):
    request.state.flash = None
    raw_flash = request.cookies.get("rush_flash")
    if raw_flash:
        try:
            decoded = base64.urlsafe_b64decode(raw_flash.encode("utf-8")).decode("utf-8")
            request.state.flash = json.loads(decoded)
        except Exception:
            request.state.flash = None

    response = await call_next(request)

    if raw_flash:
        set_cookies = response.headers.getlist("set-cookie")
        has_new_flash = any("rush_flash=" in c for c in set_cookies)
        if not has_new_flash:
            response.delete_cookie("rush_flash")

    return response


@app.get("/health")
def health_check():
    return {"status": "ok", "app": "RushEarn"}


app.include_router(user_router)
app.include_router(admin_router)
